"""Shared estimated spend and request reservations for paid provider tasks."""

import json
import os
import re
from datetime import timedelta
from decimal import ROUND_CEILING, Decimal, InvalidOperation
from typing import NamedTuple
from uuid import uuid4

from sqlalchemy import select

from career_agent.storage import outbox

TASKS = ("matching", "resume-evidence-extraction", "material-drafting", "synthetic-smoke")
REQUEST_LEASE = timedelta(minutes=5)
FLIGHT_ID = "ai-in-flight"
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}")


class ProviderBusy(ValueError):
    pass


class TaskModel(NamedTuple):
    model: str | None
    input_rate: str | Decimal | None
    output_rate: str | Decimal | None


def configured_task_model(task):
    if task not in TASKS:
        raise ValueError("Unrecognized AI task")
    try:
        configured = json.loads(os.getenv("CAREER_AGENT_AI_TASK_MODELS") or "{}",
                                parse_float=Decimal)
    except (ValueError, RecursionError):
        raise ValueError("AI task model settings must be a JSON object") from None
    if not isinstance(configured, dict) or configured.keys() - set(TASKS):
        raise ValueError("AI task model settings must use recognized task names")
    models = {}
    for name, entry in configured.items():
        if not isinstance(entry, dict) or entry.keys() != {
            "model", "input_usd_per_million", "output_usd_per_million",
        }:
            raise ValueError("Each AI model override needs a model ID and both token rates")
        model = entry["model"]
        if not isinstance(model, str) or not MODEL_ID.fullmatch(model):
            raise ValueError("AI model overrides need a valid model ID")
        models[name] = TaskModel(
            model, decimal_amount(entry["input_usd_per_million"]),
            decimal_amount(entry["output_usd_per_million"]),
        )
    return models.get(task) or models.get("matching") or TaskModel(
        os.getenv("CAREER_AGENT_MATCH_MODEL") or None,
        os.getenv("CAREER_AGENT_MATCH_INPUT_USD_PER_MILLION"),
        os.getenv("CAREER_AGENT_MATCH_OUTPUT_USD_PER_MILLION"),
    )


def decimal_amount(value):
    if type(value) not in (int, str, Decimal):
        raise ValueError("AI budgets and rates must be decimal amounts")
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise ValueError("AI budgets and rates must be decimal amounts") from None
    if not amount.is_finite() or not 0 < amount <= 10000:
        raise ValueError("AI budgets and rates must be positive and finite")
    return amount


def token_cost(input_tokens, output_tokens, input_rate, output_rate):
    return int((input_tokens * input_rate + output_tokens * output_rate).to_integral_value(
        rounding=ROUND_CEILING,
    ))


def call_limit(value):
    if type(value) is not int or not 0 <= value <= 100_000:
        raise ValueError("AI daily call limits must be integers from 0 to 100000")
    return value


def spend_limit(value, maximum):
    if not (type(value) in (int, str) or isinstance(value, Decimal)):
        raise ValueError("AI task spend limits must be decimal USD amounts")
    try:
        dollars = Decimal(value)
    except InvalidOperation:
        raise ValueError("AI task spend limits must be decimal USD amounts") from None
    if not dollars.is_finite() or not Decimal("0.000001") <= dollars <= 10000:
        raise ValueError("AI task spend limits must be positive finite USD amounts")
    micros = int(dollars * 1_000_000)
    if micros > maximum:
        raise ValueError("AI task spend limits cannot exceed shared limits")
    return micros


class Budget:
    def __init__(self, monthly_usd, input_per_million, output_per_million, daily_usd=None,
                 *, daily_calls=None, task_limits=None, concurrency=None, model=None):
        if daily_usd in (None, ""):
            daily_usd = monthly_usd
        monthly, self.input_rate, self.output_rate, daily = map(decimal_amount, (
            monthly_usd, input_per_million, output_per_million, daily_usd,
        ))
        self.model = model
        self.monthly_micros = int(monthly * 1_000_000)
        self.daily_micros = int(daily * 1_000_000)
        if not self.monthly_micros or not self.daily_micros:
            raise ValueError("The AI budget is below the minimum supported precision")
        if self.daily_micros > self.monthly_micros:
            raise ValueError("The daily AI budget cannot exceed the monthly budget")
        self.daily_calls = None if daily_calls is None else call_limit(daily_calls)
        self.task_limits = self.parse_task_limits(task_limits or "{}")
        if concurrency is not None and (
            type(concurrency) is not int or not 1 <= concurrency <= 100
        ):
            raise ValueError("The shared AI concurrency limit must be an integer from 1 to 100")
        self.concurrency = concurrency

    def parse_task_limits(self, raw):
        try:
            configured = json.loads(raw, parse_float=Decimal)
        except (ValueError, RecursionError):
            raise ValueError("AI task limits must be a JSON object") from None
        if not isinstance(configured, dict) or configured.keys() - set(TASKS):
            raise ValueError("AI task limits must use recognized task names")
        limits = {}
        for task, values in configured.items():
            if not isinstance(values, dict) or values.keys() - {
                "daily_usd", "monthly_usd", "daily_calls",
            }:
                raise ValueError("AI task limits accept daily_usd, monthly_usd and daily_calls")
            entry = {}
            if "monthly_usd" in values:
                entry["monthly_limit_micros"] = spend_limit(
                    values["monthly_usd"], self.monthly_micros,
                )
            if "daily_usd" in values:
                entry["daily_limit_micros"] = spend_limit(values["daily_usd"], min(
                    self.daily_micros, entry.get("monthly_limit_micros", self.monthly_micros),
                ))
            if "daily_calls" in values:
                entry["daily_calls"] = call_limit(values["daily_calls"])
            limits[task] = entry
        return limits

    def public_limits(self):
        return {
            "monthly_limit_micros": self.monthly_micros,
            "daily_limit_micros": self.daily_micros,
            "daily_calls": self.daily_calls,
            "task_limits": self.task_limits,
            "concurrency": self.concurrency,
        }

    def estimate(self, input_tokens, output_tokens):
        return token_cost(input_tokens, output_tokens, self.input_rate, self.output_rate)

    def public_model(self):
        return {
            "model": self.model,
            "input_usd_per_million": str(self.input_rate),
            "output_usd_per_million": str(self.output_rate),
        }


def _quota(conn, ident):
    return conn.execute(select(outbox.c.data).where(outbox.c.id == ident)).scalar_one_or_none()


def _save_quota(conn, ident, data):
    updated = conn.execute(outbox.update().where(outbox.c.id == ident).values(data=data))
    if not updated.rowcount:
        conn.execute(outbox.insert().values(id=ident, status="quota", data=data))


def active_requests(conn, now):
    leases = _quota(conn, FLIGHT_ID) or {}
    cutoff = now.timestamp()
    return {ident: expiry for ident, expiry in leases.items() if expiry > cutoff}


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


def task_bucket(task, period):
    return f"ai-task:{task}:{period}"


def task_usage(conn, task, period):
    return _quota(conn, task_bucket(task, period)) or empty_usage()


def reserve_request(conn, budget, task, now, estimated_micros):
    """Reserve before a provider call, within the workspace's serialized transaction."""
    if task not in TASKS:
        raise ValueError("Unrecognized AI task")
    day = now.date().isoformat()
    month = day[:7]
    limits = budget.task_limits.get(task, {})
    buckets = (
        ("ai-cost:" + month, monthly_usage(conn, month), budget.monthly_micros, None),
        ("ai-day:" + day, daily_usage(conn, day), budget.daily_micros, budget.daily_calls),
        (task_bucket(task, month), task_usage(conn, task, month),
         limits.get("monthly_limit_micros"), None),
        (task_bucket(task, day), task_usage(conn, task, day),
         limits.get("daily_limit_micros"), limits.get("daily_calls")),
    )
    for _, usage, limit, calls in buckets:
        allocated = usage["estimated_micros"] + usage["reserved_micros"]
        if (limit is not None and allocated + estimated_micros > limit
                or calls is not None and usage["calls"] >= calls):
            return None
    leases = active_requests(conn, now)
    if budget.concurrency is not None and len(leases) >= budget.concurrency:
        raise ProviderBusy("All shared AI request slots are busy. Try again shortly.")
    for ident, usage, _, _ in buckets:
        _save_quota(conn, ident, {
            **usage, "reserved_micros": usage["reserved_micros"] + estimated_micros,
            "calls": usage["calls"] + 1,
        })
    reservation = "ai-reservation:" + uuid4().hex
    conn.execute(outbox.insert().values(id=reservation, status="quota", data={
        "task": task, "month": month, "day": day, "estimated_micros": estimated_micros,
        "task_metered": True, "pricing": budget.public_model(),
    }))
    leases[reservation] = (now + REQUEST_LEASE).timestamp()
    _save_quota(conn, FLIGHT_ID, leases)
    return reservation


def settle_request(conn, reservation, budget, usage):
    """Release this request's slot and charge reported usage once, if available."""
    reserved = _quota(conn, reservation)
    if reserved is None:
        return
    leases = _quota(conn, FLIGHT_ID) or {}
    if reservation in leases:
        del leases[reservation]
        _save_quota(conn, FLIGHT_ID, leases)
    if usage is None:
        return
    pricing = reserved.get("pricing")
    tokens = usage["input_tokens"], usage["output_tokens"]
    actual = (token_cost(*tokens, Decimal(pricing["input_usd_per_million"]),
                         Decimal(pricing["output_usd_per_million"]))
              if pricing else budget.estimate(*tokens))
    buckets = ["ai-cost:" + reserved["month"]]
    if "day" in reserved:
        buckets.append("ai-day:" + reserved["day"])
    if reserved.get("task_metered"):
        buckets.extend(task_bucket(reserved["task"], reserved[period])
                       for period in ("day", "month"))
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
