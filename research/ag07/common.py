"""Small, strict primitives shared by the offline record formats."""

import hashlib
import json
import re
from datetime import datetime, timezone

ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}")
SHA = re.compile(r"[0-9a-f]{64}")
SENSITIVE = re.compile(
    r"@|https?://|/(?:home|users)/|authorization\s*[:=]|bearer\s+|"
    r"(?:sk-|ghp_|AKIA)[a-z0-9_-]{8,}|-----BEGIN [A-Z ]*PRIVATE KEY",
    re.IGNORECASE,
)


class Invalid(ValueError):
    """An error code safe to emit without leaking the input."""


def require(condition, code):
    if not condition:
        raise Invalid(code)


def keys(obj, fields, code="invalid_fields"):
    require(type(obj) is dict and set(obj) == set(fields.split()), code)


def name(value, code="invalid_identifier"):
    require(type(value) is str and ID.fullmatch(value) and not SENSITIVE.search(value), code)
    return value


def integer(value, low, high, code="invalid_count"):
    require(type(value) is int and low <= value <= high, code)
    return value


def distinct_ids(values):
    require(type(values) is list, "expected_list")
    for value in values:
        name(value)
    require(len(set(values)) == len(values), "duplicate_identifier")
    return set(values)


def canonical(obj):
    # No case folding, coercion of booleans to integers, or sorting of lists.
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(obj):
    return sha(canonical(obj).encode())


def _unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate_json_key")
    return obj


def _bad_number(_):
    raise Invalid("non_finite_number")


def decode(data):
    try:
        if isinstance(data, bytes):
            data = data.decode("utf-8")
        return json.loads(data, object_pairs_hook=_unique, parse_constant=_bad_number)
    except (ValueError, RecursionError) as exc:
        raise Invalid("invalid_json") from exc


def utc(value):
    require(isinstance(value, str) and value.endswith("Z"), "expected_utc")
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise Invalid("expected_utc") from exc


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
