"""The checks a request body must pass (spec §3, §4).

A malformed body, a missing field, a wrong type, a value out of range or a field the
request does not name is a refusal, not a silent default.
"""
from __future__ import annotations

import re

from .errors import validation_failed

ID_PATTERN = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
PACKAGE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
ROLES = ("feed", "scanner")


def want_object(value, what: str = "body") -> dict:
    """The body as an object; a list or a string is a refusal."""
    if not isinstance(value, dict):
        raise validation_failed(f"{what} must be an object")
    return value


def want_list(value, what: str) -> list:
    """The body field as a list; anything else is a refusal."""
    if not isinstance(value, list):
        raise validation_failed(f"{what} must be a list")
    return value


def only_fields(body: dict, allowed: set, what: str = "body") -> None:
    """A field the request does not name is a refusal (spec §4)."""
    for name in sorted(set(body) - set(allowed)):
        raise validation_failed(f"{what} has a field it does not name: {name}")


def need_fields(body: dict, names, what: str = "body") -> None:
    """A field the request must name but does not is a refusal (spec §4)."""
    for name in names:
        if name not in body:
            raise validation_failed(f"{what} is missing {name}")


def want_id(value, name: str = "id") -> str:
    """An id: `^[A-Za-z0-9_.:-]{1,64}$` (spec §3)."""
    if not isinstance(value, str) or not ID_PATTERN.match(value):
        raise validation_failed(f"{name} is not an id")
    return value


def want_package(value, name: str = "package") -> str:
    """A package name: `^[a-z0-9][a-z0-9-]{0,63}$` (spec §3)."""
    if not isinstance(value, str) or not PACKAGE_PATTERN.match(value):
        raise validation_failed(f"{name} is not a package name")
    return value


def want_token(value, name: str = "token") -> str:
    """A token: a non-empty string (spec §4)."""
    if not isinstance(value, str) or not value:
        raise validation_failed(f"{name} must be a non-empty string")
    return value


def want_int(value, name: str, low: int, high: int) -> int:
    """An integer from `low` to `high`; a bool or a float is a wrong type."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise validation_failed(f"{name} must be an integer")
    if value < low or value > high:
        raise validation_failed(f"{name} must be from {low} to {high}")
    return value


def want_day(value, name: str = "day") -> int:
    """A day: an integer of zero or more (spec §3)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise validation_failed(f"{name} must be an integer")
    if value < 0:
        raise validation_failed(f"{name} must be zero or more")
    return value


def want_criticality(value, name: str = "criticality") -> int:
    """A criticality: an integer from 1 to 5 (spec §4)."""
    return want_int(value, name, 1, 5)


def want_windows(value, name: str = "windows") -> list:
    """Windows: a non-empty list of distinct days from 0 to 6 (spec §4)."""
    if not isinstance(value, list) or not value:
        raise validation_failed(f"{name} must be a non-empty list")
    days = []
    for entry in value:
        if isinstance(entry, bool) or not isinstance(entry, int):
            raise validation_failed(f"{name} must hold integers")
        if entry < 0 or entry > 6:
            raise validation_failed(f"{name} must hold days from 0 to 6")
        if entry in days:
            raise validation_failed(f"{name} must hold distinct days")
        days.append(entry)
    return days


def want_role(value, name: str = "role") -> str:
    """A role the ops may give a new token: the feed or the scanner (spec §5)."""
    if not isinstance(value, str) or value not in ROLES:
        raise validation_failed(f"{name} must be 'feed' or 'scanner'")
    return value
