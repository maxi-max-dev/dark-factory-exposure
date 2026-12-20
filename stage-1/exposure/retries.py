"""The `Idempotency-Key` machinery of §12.

A key belongs to the caller, not to the token: the store is keyed by the caller's stable
identity — its role, or its team — so a caller keeps its keys when it gets a new token.

What is remembered follows the order a request is checked in (spec §4): the refusals
before the repeated-key check are not remembered, and everything from it onwards is — the
replay itself, a `409 stale_time` and the refusals about the state the request needs.
"""
from __future__ import annotations

import hashlib
import json

from .errors import ApiError, validation_failed

MIN_KEY = 1
MAX_KEY = 200


def key_of(headers) -> str:
    """The key of a request, or a refusal: 1 to 200 characters (spec §12)."""
    key = headers.get("Idempotency-Key")
    if key is None:
        raise validation_failed("an Idempotency-Key of 1 to 200 characters is required")
    key = key.strip()
    if len(key) < MIN_KEY or len(key) > MAX_KEY:
        raise validation_failed("an Idempotency-Key of 1 to 200 characters is required")
    return key


def fingerprint(body) -> str:
    """What makes two bodies the same: their canonical JSON.

    The body is hashed rather than kept, so that remembering a request costs a fixed
    size however long its body is.
    """
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def lookup(state: dict, caller_id: str, key: str):
    """What the caller remembers under `key`, or None."""
    return state.get("keys", {}).get(caller_id, {}).get(key)


def remember(state: dict, caller_id: str, key: str, path: str, body_hash: str,
             status: int, payload) -> None:
    """What the caller remembers under `key` from now on."""
    state.setdefault("keys", {}).setdefault(caller_id, {})[key] = {
        "path": path, "body": body_hash, "status": status, "response": payload}


def reuse() -> ApiError:
    """The refusal for a key that was used for another request (spec §12)."""
    return ApiError(409, "idempotency_key_reuse", "that key was used for another request")
