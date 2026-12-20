"""Versions and ranges (spec §3).

A version is `MAJOR.MINOR.PATCH`: three non-negative integers of at most nine digits,
separated by dots, with no leading zero. Versions compare component by component as
numbers, so `1.10.0` is newer than `1.9.0`. Anything else where a version is expected
is a refusal, not a version.
"""
from __future__ import annotations

import re

from .errors import validation_failed

VERSION_PATTERN = re.compile(r"^(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})$")


def want_version(value, name: str = "version") -> str:
    """The version as the text it is, or a refusal."""
    if not isinstance(value, str) or not VERSION_PATTERN.fullmatch(value):
        raise validation_failed(f"{name} is not a version")
    return value


def as_numbers(text: str) -> tuple:
    """A version as the three numbers it compares by."""
    major, minor, patch = text.split(".")
    return (int(major), int(minor), int(patch))


def want_range(value, name: str = "range") -> dict:
    """A range as `{"introduced": v|null, "fixed": v|null}`, checked.

    When both bounds are versions, `introduced` must be older than `fixed`; an equal
    pair is a refusal as well (spec §3).
    """
    if not isinstance(value, dict):
        raise validation_failed(f"{name} must be an object")
    for field in sorted(set(value) - {"introduced", "fixed"}):
        raise validation_failed(f"{name} has a field it does not name: {field}")
    for field in ("introduced", "fixed"):
        if field not in value:
            raise validation_failed(f"{name} is missing {field}")
    introduced = value["introduced"]
    fixed = value["fixed"]
    if introduced is not None:
        want_version(introduced, f"{name}.introduced")
    if fixed is not None:
        want_version(fixed, f"{name}.fixed")
    if introduced is not None and fixed is not None:
        if as_numbers(introduced) >= as_numbers(fixed):
            raise validation_failed(f"{name}.introduced must be older than {name}.fixed")
    return {"introduced": introduced, "fixed": fixed}


def inside(version: str, ranges: list) -> bool:
    """Whether `version` lies inside any of `ranges` (spec §3).

    A version is inside a range when `introduced` is null or the version is at least
    `introduced`, and `fixed` is null or the version is older than `fixed`.
    """
    at = as_numbers(version)
    for entry in ranges:
        low = entry["introduced"]
        high = entry["fixed"]
        if low is not None and at < as_numbers(low):
            continue
        if high is not None and at >= as_numbers(high):
            continue
        return True
    return False
