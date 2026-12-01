import argparse
import json
import logging
import os
import signal
import time
from contextlib import ExitStack
from threading import Event

import httpx
from sqlalchemy.exc import SQLAlchemyError

from career_agent.browser import ControlledATS
from career_agent.browser_broker import IsolatedATS
from career_agent.controlled_demo import ControlledMatchProvider, seed_controlled_demo
from career_agent.discovery import Source, discover, poll_once
from career_agent.documents import configured_compiler, generate_once
from career_agent.isolated_browser import ORIGIN
from career_agent.local_matching import LocalMatchProvider
from career_agent.matching import (
    activate_match_config,
    analyze_once,
    configured_ai,
    synthetic_provider_smoke,
)
from career_agent.notifications import configured_sender
from career_agent.preparation import prepare_controlled_once
from career_agent.privacy import prune_import_sources
from career_agent.rendered_careers import rendered_browser
from career_agent.review import (
    claim_one,
    deliver_one,
    freeze_restored_queue,
    inbox_delivery,
    invalidate_one,
    now_utc,
    reconcile_one,
    recover_one,
    run_intent,
    stage_manual_once,
)
from career_agent.settings import Settings
from career_agent.storage import database, database_url
from career_agent.worker_health import write_heartbeat


def review_once(engine, mode, sender, adapter=None, browser=None, now=now_utc, public_client=None):
    worked = recover_one(engine, now())
    worked |= invalidate_one(engine, now())
    if mode == "live_dry_run":
        worked |= stage_manual_once(engine, now(), public_client=public_client)
    worked |= deliver_one(engine, sender, now)
    if mode == "demo" and adapter:
        if intent := claim_one(engine, mode, now()):
            run_intent(engine, intent, adapter.submit, now,
                       verify=lambda frozen, pdf: adapter.verify(browser, frozen, pdf))
            worked = True
        worked |= reconcile_one(engine, adapter.reconcile, now())
        worked |= prepare_controlled_once(engine, adapter, browser, now)
    return worked


def main():
    parser = argparse.ArgumentParser(description="Run the independent public job discovery worker")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--smoke", nargs=2, metavar=("ADAPTER", "BOARD"))
    action.add_argument("--freeze-restored-queue", action="store_true")
    action.add_argument("--paid-ai-smoke", action="store_true")
    action.add_argument("--seed-controlled-demo", action="store_true")
    parser.add_argument("--role", choices=("all", "discovery", "analysis", "materials", "review"),
                        default="all")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    if args.freeze_restored_queue:
        count = freeze_restored_queue(database(database_url()), now_utc())
        print(f"Submission paused; {count} restored applications require owner review.")
        return
    if args.paid_ai_smoke:
        provider, budget = configured_ai("synthetic-smoke")
        if provider is None:
            parser.error("Configure the OpenAI key, model, token rates and budget first")
        print(json.dumps(synthetic_provider_smoke(
            provider, budget, database(database_url()),
        )))
        return
    with (httpx.Client(timeout=15, follow_redirects=False, trust_env=False) as client,
          ExitStack() as resources):
        if args.smoke:
            source = Source(adapter=args.smoke[0], board=args.smoke[1], employer="Smoke test")
            postings = discover(source, client)
            print(f"{source.adapter}: {len(postings)} normalized public postings")
            return
        settings = Settings.from_environment()
        controlled = os.getenv("CAREER_AGENT_CONTROLLED_ATS_ORIGIN")
        socket_path = os.getenv("CAREER_AGENT_CONTROLLED_BROWSER_SOCKET")
        if socket_path:
            if controlled not in (None, ORIGIN):
                raise ValueError("The isolated browser has a fixed controlled origin")
            controlled = ORIGIN
        if controlled and settings.mode != "demo":
            raise ValueError("Controlled ATS can only run in demo mode")
        engine = database(database_url())
        adapter = ControlledATS(controlled) if controlled else None
        if args.seed_controlled_demo:
            if not adapter:
                parser.error("Set CAREER_AGENT_CONTROLLED_ATS_ORIGIN for the local demo")
            changed = seed_controlled_demo(engine, adapter, now_utc())
            print("Seeded the controlled demo." if changed else "Controlled demo already seeded.")
            return
        provider = budget = fallback = None
        if args.role in {"all", "analysis"}:
            if controlled:
                provider = ControlledMatchProvider()
            elif settings.mode != "demo":
                fallback = LocalMatchProvider()
                provider, budget = configured_ai()
                if provider is None:
                    provider, fallback = fallback, None
        limit = 100 if controlled else (
            int(os.getenv("CAREER_AGENT_MATCH_DAILY_LIMIT", "0")) if budget else None
        )
        if budget and not 1 <= limit <= 100:
            raise ValueError("AI matching requires an explicit daily call limit from 1 to 100")
        concurrency = int(os.getenv("CAREER_AGENT_MATCH_CONCURRENCY", "1")) if provider else 1
        if provider and not 1 <= concurrency <= 10:
            raise ValueError("Set matching concurrency from 1 to 10")
        compiler = configured_compiler() if (
            (settings.mode != "demo" or controlled) and args.role in {"all", "materials"}
        ) else None
        threshold = int(os.getenv("CAREER_AGENT_RESUME_MINIMUM_SCORE", "80"))
        if not 1 <= threshold <= 100:
            raise ValueError("The résumé generation threshold must be between 1 and 100")
        review = args.role in {"all", "review"}
        sender = (inbox_delivery if controlled else configured_sender()) if review else None
        discovery = settings.mode != "demo" and args.role in {"all", "discovery"}
        renderer = None
        if discovery and os.getenv("CAREER_AGENT_RENDER_PUBLIC_PAGES") == "1":
            renderer = resources.enter_context(rendered_browser())
        browser = None
        if socket_path and review:
            broker = resources.enter_context(httpx.Client(
                transport=httpx.HTTPTransport(uds=socket_path), base_url="http://browser",
                trust_env=False, timeout=18,
            ))
            adapter = IsolatedATS(controlled, broker)
        elif adapter and review:
            from playwright.sync_api import sync_playwright

            playwright = resources.enter_context(sync_playwright())
            channel = os.getenv("CAREER_AGENT_BROWSER_TEST_CHANNEL")
            browser = playwright.chromium.launch(channel=channel)
            resources.callback(browser.close)
        capabilities = {
            "discovery": discovery, "rendered_discovery": renderer is not None,
            "analysis": provider is not None, "materials": compiler is not None,
            "local_matching": isinstance(provider, LocalMatchProvider),
            "review": review, "controlled_portal": review and adapter is not None,
            "isolated_browser": review and socket_path is not None,
            "smtp": sender is not None and sender is not inbox_delivery,
        }
        ai_limits = {
            "daily_matching_calls": limit, "matching_concurrency": concurrency,
            "matching_model": budget.public_model(),
            **budget.public_limits(),
        } if budget else None
        last_heartbeat = float("-inf")
        last_retention_check = float("-inf")
        config_registered = False
        stopping = Event()

        def stop(_signal, _frame):
            stopping.set()

        for signum in (signal.SIGINT, signal.SIGTERM):
            signal.signal(signum, stop)
        while not stopping.is_set():
            worked = False
            try:
                if provider and not config_registered:
                    activate_match_config(engine, provider, bool(controlled))
                    config_registered = True
                if time.monotonic() - last_heartbeat >= 30:
                    write_heartbeat(engine, args.role, capabilities, now_utc(), ai_limits=ai_limits)
                    last_heartbeat = time.monotonic()
                if review and not stopping.is_set():
                    worked |= review_once(engine, settings.mode, sender, adapter, browser,
                                          public_client=client)
                    if time.monotonic() - last_retention_check >= 3600:
                        prune_import_sources(engine, now_utc())
                        last_retention_check = time.monotonic()
                if not stopping.is_set() and discovery:
                    worked |= poll_once(engine, client, renderer)
                if provider and not stopping.is_set():
                    worked |= analyze_once(engine, provider, limit, budget,
                                           fixture_only=bool(controlled),
                                           concurrency_limit=concurrency, fallback=fallback)
                if compiler and not stopping.is_set():
                    worked |= generate_once(engine, compiler, threshold,
                                            fixture_only=bool(controlled))
            except SQLAlchemyError:
                logging.error("Worker database operation failed; retrying")
                worked = False
            if not worked:
                stopping.wait(5)


if __name__ == "__main__":
    main()
