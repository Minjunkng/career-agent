import os
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ValidationError


class Mode(BaseModel):
    value: Literal["demo", "live_dry_run", "live_enabled"]


@dataclass(frozen=True)
class Settings:
    mode: str
    owner_token: str | None

    @classmethod
    def from_environment(cls) -> "Settings":
        try:
            mode = Mode(value=os.getenv("CAREER_AGENT_MODE", "demo")).value
        except ValidationError:
            raise ValueError("Invalid CAREER_AGENT_MODE") from None
        token = os.getenv("CAREER_AGENT_OWNER_TOKEN") or None
        if token and (len(token) < 32 or not token.isascii() or any(c.isspace() for c in token)):
            raise ValueError("The owner token must contain at least 32 non-whitespace ASCII chars")
        if mode != "demo" and token is None:
            raise ValueError("Live modes require CAREER_AGENT_OWNER_TOKEN")
        if mode == "live_enabled":
            raise ValueError("Live submission requires a verified and authorized adapter")
        return cls(mode, token)
