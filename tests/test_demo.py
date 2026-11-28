import asyncio

import httpx

from career_agent.main import app


def test_health() -> None:
    async def check() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}

    asyncio.run(check())


def test_synthetic_assessment_is_deterministic_and_keeps_unmatched_requirements() -> None:
    async def check() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.get("/demo/assessment")
            repeated = await client.get("/demo/assessment")
        assert response.status_code == 200
        assert response.json() == repeated.json()
        findings = response.json()["findings"]
        assert findings[0]["evidence"]["id"] == "demo-01"
        assert findings[-1] == {"requirement": "Airflow", "evidence": None}

    asyncio.run(check())
