"""Prepare a local preview from a public Greenhouse question schema."""

import re
from dataclasses import asdict

import httpx

from career_agent.browser import Field, PreparedForm
from career_agent.discovery import plain_text, read_json
from career_agent.knowledge import Profile, profile_row, records
from career_agent.materials import ScreeningQuestion, plan_answer, sensitive_screening
from career_agent.vacancies import ats_posting_target, digest


def inspect_greenhouse(client, posting, source):
    target = ats_posting_target(posting, source)
    if not target or target[0] != "greenhouse":
        return None
    _, board, ident = target
    endpoint = f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{ident}"
    try:
        payload = read_json(client, endpoint, {"questions": "true"})
        if str(payload["id"]) != ident or not isinstance(payload.get("questions"), list):
            return None
        return payload
    except (httpx.HTTPError, OSError, ValueError, TypeError, AttributeError, KeyError):
        return None


def greenhouse_plan(conn, posting, raw, now):
    profile = Profile.model_validate(profile_row(conn).data)
    verified = conn.execute(records.select().where(
        records.c.profile_id == 1, records.c.state == "verified",
    )).mappings().all()
    bank = [record for record in verified if record.kind == "answer"]
    evidence = {row.id: row.revision for row in verified if row.kind not in {"bullet", "answer"}}
    name = profile.name.split()
    contacts = {
        "name": profile.name, "email": profile.email, "phone": profile.phone,
        "first_name": name[0] if len(name) == 2 else "",
        "last_name": name[1] if len(name) == 2 else "",
    }
    schema, fields, unresolved, answers = {}, {}, [], []
    groups = [(question, False) for question in raw["questions"]]
    for section in ("location_questions", "compliance"):
        groups.extend((question, True) for question in raw.get(section) or [])
    if len(groups) > 100:
        raise ValueError("Public form exceeds the local preview limit")
    for group, manual in groups:
        label = plain_text(group["label"])[:500]
        required = group.get("required") is True
        controls = group["fields"]
        if not label or not isinstance(controls, list) or not 1 <= len(controls) <= 8:
            raise ValueError("Public form returned invalid controls")
        filled = False
        names = []
        for control in controls:
            key, kind = control["name"], control["type"]
            if not re.fullmatch(r"[A-Za-z0-9_\[\]-]{1,160}", key) or key in schema:
                raise ValueError("Public form returned an invalid or duplicate field name")
            options = [option["label"][:500] for option in control.get("values") or []][:100]
            field = Field(key, label, kind, required, None, options, "")
            schema[key] = asdict(field)
            names.append(key)
            manual |= bool(sensitive_screening(label) or re.search(
                r"\b(?:acknowledg\w*|agree\w*|certif\w*|declara\w*|signature)\b",
                label, re.IGNORECASE,
            ))
            if manual or filled:
                continue
            value = None
            if kind == "input_text" and key in contacts:
                value = contacts[key]
            elif kind == "input_file" and key == "resume":
                value = "Attach the prepared résumé PDF"
            elif key.startswith("question_") and kind in {
                "input_text", "textarea", "multi_value_single_select",
            }:
                planned = plan_answer(ScreeningQuestion(question=label), posting, bank, evidence,
                                      now.date())
                value = planned.get("value")
                if value and kind == "multi_value_single_select" and value not in options:
                    value = None
                if value:
                    answers.append({**planned, "field": key})
            if value:
                fields[key] = value
                filled = True
        if required and not filled:
            unresolved.append(names[0])
    demographics = (raw.get("demographic_questions") or {}).get("questions") or []
    manual_groups = {
        "employer_demographics": ("Employer demographic questions",
                                  any(item.get("required") is True for item in demographics)),
        "employer_consent": ("Employer consent", any(
            any(item.get(name) is True for name in (
                "requires_consent", "requires_processing_consent", "requires_retention_consent",
            )) for item in raw.get("data_compliance") or []
        )),
    }
    for name, (label, required) in manual_groups.items():
        if required:
            schema[name] = asdict(Field(name, label, "owner_confirmation", True, None, [], ""))
            unresolved.append(name)
    return (PreparedForm(digest(schema), fields, "", tuple(unresolved), tuple(schema.values())),
            {"answers": answers})
