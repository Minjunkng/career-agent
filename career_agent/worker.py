import argparse
import json
import logging
import os
import time
from contextlib import ExitStack

import httpx
from sqlalchemy.exc import SQLAlchemyError

from career_agent.browser import ControlledATS
from career_agent.discovery import Source, discover, poll_once
from career_agent.documents import configured_compiler, generate_once
from career_agent.matching import (
    analyze_once,
    configured_budget,
    configured_provider,
    synthetic_provider_smoke,
)
from career_agent.notifications import configured_sender
from career_agent.review import (
    claim_one,
    deliver_one,
    freeze_restored_queue,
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


def main():
    parser = argparse.ArgumentParser(description="Run the independent public job discovery worker")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--smoke", nargs=2, metavar=("ADAPTER", "BOARD"))
    action.add_argument("--freeze-restored-queue", action="store_true")
    action.add_argument("--paid-ai-smoke", action="store_true")
    parser.add_argument("--role", choices=("all", "discovery", "analysis", "materials", "review"),
                        default="all")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    if args.freeze_restored_queue:
        count = freeze_restored_queue(database(database_url()), now_utc())
        print(f"Submission paused; {count} restored applications require owner review.")
        return
    if args.paid_ai_smoke:
        provider = configured_provider()
        if provider is None:
            parser.error("Configure the OpenAI key, matching model and budget first")
        print(json.dumps(synthetic_provider_smoke(provider, configured_budget())))
        return
    with (httpx.Client(timeout=15, follow_redirects=False, trust_env=False) as client,
          ExitStack() as resources):
        if args.smoke:
            source = Source(adapter=args.smoke[0], board=args.smoke[1], employer="Smoke test")
            postings = discover(source, client)
            print(f"{source.adapter}: {len(postings)} normalized public postings")
            return
        settings = Settings.from_environment()
        provider = configured_provider() if (
            settings.mode != "demo" and args.role in {"all", "analysis"}
        ) else None
        limit = int(os.getenv("CAREER_AGENT_MATCH_DAILY_LIMIT", "0")) if provider else 0
        if provider and not 1 <= limit <= 100:
            raise ValueError("AI matching requires an explicit daily call limit from 1 to 100")
        budget = configured_budget() if provider else None
        compiler = configured_compiler() if (
            settings.mode != "demo" and args.role in {"all", "materials"}
        ) else None
        threshold = int(os.getenv("CAREER_AGENT_RESUME_MINIMUM_SCORE", "80"))
        if not 1 <= threshold <= 100:
            raise ValueError("The résumé generation threshold must be between 1 and 100")
        engine = database(database_url())
        review = args.role in {"all", "review"}
        sender = configured_sender() if review else None
        controlled = os.getenv("CAREER_AGENT_CONTROLLED_ATS_ORIGIN") if review else None
        adapter = browser = None
        if controlled:
            if settings.mode != "demo":
                raise ValueError("Controlled ATS can only run in demo mode")
            from playwright.sync_api import sync_playwright

            adapter = ControlledATS(controlled)
            playwright = resources.enter_context(sync_playwright())
            channel = os.getenv("CAREER_AGENT_BROWSER_TEST_CHANNEL")
            browser = playwright.chromium.launch(channel=channel)
            resources.callback(browser.close)
        capabilities = {
            "discovery": settings.mode != "demo" and args.role in {"all", "discovery"},
            "analysis": provider is not None, "materials": compiler is not None,
            "review": review, "controlled_portal": adapter is not None,
        }
        last_heartbeat = float("-inf")
        while True:
            worked = False
            try:
                if time.monotonic() - last_heartbeat >= 30:
                    write_heartbeat(engine, args.role, capabilities, now_utc())
                    last_heartbeat = time.monotonic()
                if review:
                    worked |= recover_one(engine, now_utc())
                    worked |= invalidate_one(engine, now_utc())
                    if settings.mode == "live_dry_run":
                        worked |= stage_manual_once(engine, now_utc())
                    worked |= deliver_one(engine, sender)
                    if adapter and (intent := claim_one(engine, settings.mode, now_utc())):
                        run_intent(
                            engine, intent, adapter.submit,
                            verify=lambda frozen, pdf: adapter.verify(browser, frozen, pdf),
                        )
                        worked = True
                    if adapter:
                        worked |= reconcile_one(engine, adapter.reconcile, now_utc())
                if settings.mode != "demo":
                    if args.role in {"all", "discovery"}:
                        worked |= poll_once(engine, client)
                    if provider:
                        worked |= analyze_once(engine, provider, limit, budget)
                    if compiler:
                        worked |= generate_once(engine, compiler, threshold)
            except SQLAlchemyError:
                logging.error("Worker database operation failed; retrying")
                worked = False
            if not worked:
                time.sleep(5)


if __name__ == "__main__":
    main()
