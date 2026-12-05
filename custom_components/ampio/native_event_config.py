"""Portable definitions for installation-wide Ampio events."""

from copy import deepcopy
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_NATIVE_EVENTS = 256


class NativeEventConfig(BaseModel):
    """Strict HA metadata, deliberately separate from module wire configuration."""

    model_config = ConfigDict(extra="forbid", strict=True)
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    name: str = Field(min_length=1, max_length=256)
    number: int = Field(ge=0, le=65535)
    format: Literal["classic", "valued"] = "classic"
    value: int = Field(default=1, ge=0, le=255)
    area: str = Field(default="", max_length=256)
    receive: bool = True
    send: bool = False

    @field_validator("name")
    @classmethod
    def nonempty_name(cls, value: str) -> str:
        """Reject names consisting only of whitespace."""
        if not value.strip():
            message = "Wpisz nazwę zdarzenia Ampio."
            raise ValueError(message)
        return value


def native_event_definitions(configuration: dict) -> list[NativeEventConfig]:
    """Validate the entire list before using any definition."""
    raw = configuration.get("native_events", [])
    if not isinstance(raw, list) or len(raw) > MAX_NATIVE_EVENTS:
        message = "native_events must be a list of at most 256 definitions"
        raise ValueError(message)
    events = [NativeEventConfig.model_validate(item) for item in raw]
    ids = [event.id for event in events]
    if len(set(ids)) != len(ids):
        message = "Powielony identyfikator zdarzenia Ampio."
        raise ValueError(message)
    return events


def native_event_uid(entry_id: str, identifier: str, domain: str) -> str:
    """Scope portable identities to a bridge, including multiple installations."""
    return f"{entry_id}_native_{domain}_{identifier}"


def native_event_exposure(configuration: dict, entry_id: str) -> dict[str, bool]:
    """Keep both definitions registered, allowing independent HA exposure."""
    return {
        f"{domain}|{native_event_uid(entry_id, event.id, domain)}": enabled
        for event in native_event_definitions(configuration)
        for domain, enabled in (("event", event.receive), ("button", event.send))
    }


def compile_native_events(source: dict, draft: list[NativeEventConfig]) -> list[dict]:
    """Keep omitted defaults unchanged when an existing definition is edited."""
    originals = {event["id"]: event for event in source.get("native_events", [])}
    events = []
    for event in draft:
        raw = originals.get(event.id)
        if raw is None:
            events.append(event.model_dump())
            continue
        previous = NativeEventConfig.model_validate(raw)
        updated = deepcopy(raw)
        for field in NativeEventConfig.model_fields:
            if getattr(previous, field) != getattr(event, field):
                updated[field] = getattr(event, field)
        events.append(updated)
    return events
