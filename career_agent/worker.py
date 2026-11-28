import argparse
import logging
import os
import time

import httpx
from sqlalchemy.exc import SQLAlchemyError

from career_agent.discovery import Source, discover, poll_once
from career_agent.documents import configured_compiler, generate_once
from career_agent.matching import analyze_once, configured_budget, configured_provider
from career_agent.settings import Settings
from career_agent.storage import database, database_url


def main():
    parser = argparse.ArgumentParser(description="Run the independent public job discovery worker")
    parser.add_argument("--smoke", nargs=2, metavar=("ADAPTER", "BOARD"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    with httpx.Client(timeout=15, follow_redirects=False, trust_env=False) as client:
        if args.smoke:
            source = Source(adapter=args.smoke[0], board=args.smoke[1], employer="Smoke test")
            postings = discover(source, client)
            print(f"{source.adapter}: {len(postings)} normalized public postings")
            return
        settings = Settings.from_environment()
        provider = configured_provider() if settings.mode != "demo" else None
        limit = int(os.getenv("CAREER_AGENT_MATCH_DAILY_LIMIT", "0")) if provider else 0
        if provider and not 1 <= limit <= 100:
            raise ValueError("AI matching requires an explicit daily call limit from 1 to 100")
        budget = configured_budget() if provider else None
        compiler = configured_compiler() if provider else None
        threshold = int(os.getenv("CAREER_AGENT_RESUME_MINIMUM_SCORE", "80"))
        if not 1 <= threshold <= 100:
            raise ValueError("The résumé generation threshold must be between 1 and 100")
        engine = database(database_url())
        while True:
            if settings.mode != "demo":
                try:
                    if poll_once(engine, client):
                        continue
                    if compiler and generate_once(engine, compiler, threshold):
                        continue
                    if provider and analyze_once(engine, provider, limit, budget):
                        continue
                except SQLAlchemyError:
                    logging.error("Discovery database unavailable; retrying")
            time.sleep(5)


if __name__ == "__main__":
    main()
