"""Fixed UTC-4 (Venezuela Standard Time) helpers and active-window predicates."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

VET_TZ = timezone(timedelta(hours=-4), name="VET")
ACTIVE_START_HOUR = 7
ACTIVE_END_HOUR = 20


def now_vet() -> datetime:
    """Return the current timestamp in fixed UTC-4 (VET)."""
    return datetime.now(VET_TZ)


def to_vet(dt: datetime) -> datetime:
    """Convert an aware datetime to VET or attach VET_TZ to a naive datetime."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=VET_TZ)
    return dt.astimezone(VET_TZ)


def format_vet_iso(now: datetime | None = None) -> str:
    """Format a datetime (or current VET time) as ISO-8601 seconds in UTC-4."""
    current = to_vet(now) if now is not None else now_vet()
    return current.isoformat(timespec="seconds")


def is_self_ping_allowed(now: datetime | None = None) -> bool:
    """Return True when VET time falls within [07:00, 20:00)."""
    current = to_vet(now) if now is not None else now_vet()
    return ACTIVE_START_HOUR <= current.hour < ACTIVE_END_HOUR
