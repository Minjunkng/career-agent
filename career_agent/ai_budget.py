"""Shared estimated spend and request reservations for paid provider tasks."""

from decimal import ROUND_CEILING, Decimal, InvalidOperation
from uuid import uuid4

from sqlalchemy import select

from career_agent.storage import outbox


class Budget:
    def __init__(self, monthly_usd, input_per_million, output_per_million, daily_usd=None):
        if daily_usd in (None, ""):
            daily_usd = monthly_usd
        try:
            values = [Decimal(value) for value in (
                monthly_usd, input_per_million, output_per_million, daily_usd,
            )]
        except (InvalidOperation, TypeError, ValueError):
            raise ValueError("Configure the monthly USD budget and model rates") from None
        if any(not value.is_finite() or not 0 < value <= 10000 for value in values):
            raise ValueError("AI budget and rates must be positive and finite")
        monthly, self.input_rate, self.output_rate, daily = values
        self.monthly_micros = int(monthly * 1_000_000)
        self.daily_micros = int(daily * 1_000_000)
        if not self.monthly_micros or not self.daily_micros:
            raise ValueError("The AI budget is below the minimum supported precision")
        if self.daily_micros > self.monthly_micros:
            raise ValueError("The daily AI budget cannot exceed the monthly budget")

    def estimate(self, input_tokens, output_tokens):
        return int((
            input_tokens * self.input_rate + output_tokens * self.output_rate
        ).to_integral_value(rounding=ROUND_CEILING))


def _quota(conn, ident):
    return conn.execute(select(outbox.c.data).where(outbox.c.id == ident)).scalar_one_or_none()


def monthly_usage(conn, month):
    current = _quota(conn, "ai-cost:" + month)
    if current is not None:
        return current
    legacy = _quota(conn, "match-cost:" + month) or {}
    return {**empty_usage(), "estimated_micros": legacy.get("estimated_micros", 0)}


def empty_usage():
    return {"estimated_micros": 0, "reserved_micros": 0, "calls": 0,
            "input_tokens": 0, "output_tokens": 0}


def daily_usage(conn, day):
    return _quota(conn, "ai-day:" + day) or empty_usage()


def reserve_request(conn, budget, task, now, estimated_micros):
    """Reserve before a provider call, within the workspace's serialized transaction."""
    day = now.date().isoformat()
    month = day[:7]
    buckets = (
        ("ai-cost:" + month, monthly_usage(conn, month), budget.monthly_micros),
        ("ai-day:" + day, daily_usage(conn, day), budget.daily_micros),
    )
    for _, usage, limit in buckets:
        allocated = usage["estimated_micros"] + usage["reserved_micros"]
        if allocated + estimated_micros > limit:
            return None
    for ident, usage, _ in buckets:
        usage = {
            **usage, "reserved_micros": usage["reserved_micros"] + estimated_micros,
            "calls": usage["calls"] + 1,
        }
        updated = conn.execute(outbox.update().where(outbox.c.id == ident).values(data=usage))
        if not updated.rowcount:
            conn.execute(outbox.insert().values(id=ident, status="quota", data=usage))
    reservation = "ai-reservation:" + uuid4().hex
    conn.execute(outbox.insert().values(id=reservation, status="quota", data={
        "task": task, "month": month, "day": day, "estimated_micros": estimated_micros,
    }))
    return reservation


def settle_request(conn, reservation, budget, usage):
    """Charge reported usage once. Keep the reserve when provider usage is unknown."""
    reserved = _quota(conn, reservation)
    if reserved is None:
        return
    actual = budget.estimate(usage["input_tokens"], usage["output_tokens"])
    buckets = ["ai-cost:" + reserved["month"]]
    if "day" in reserved:
        buckets.append("ai-day:" + reserved["day"])
    for ident in buckets:
        total = _quota(conn, ident)
        conn.execute(outbox.update().where(outbox.c.id == ident).values(
            data={
                **total, "estimated_micros": total["estimated_micros"] + actual,
                "reserved_micros": total["reserved_micros"] - reserved["estimated_micros"],
                "input_tokens": total["input_tokens"] + usage["input_tokens"],
                "output_tokens": total["output_tokens"] + usage["output_tokens"],
            },
        ))
    conn.execute(outbox.delete().where(outbox.c.id == reservation))
    return actual
