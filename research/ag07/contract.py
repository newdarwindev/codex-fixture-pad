"""Inert versioned references and rules. No catalog path, devices or execution."""

import re
import unicodedata

from .common import Invalid, canonical, decode, integer, keys, name, require

UNKNOWN = {"status": "unknown"}
# A backstop for obvious mistakes. The independent steward must screen the text.
BLOCKED = re.compile(
    r"[@/\\`$<>|{};]|\b(?:https?|ftp|ssh|sudo|powershell|curl|wget|"
    r"password|authorization|execute|deploy|install|dispatch|forward|send)\b"
    r"|(?:^|\s)\.[a-z]+|\b(?:sk-|ghp_|AKIA)[a-z0-9_-]{8,}",
    re.IGNORECASE,
)


def plain(text, limit):
    require(type(text) is str and 0 < len(text) <= limit, "text_length")
    require(text.isprintable() and text.strip() == text, "non_plain_text")
    require(not BLOCKED.search(unicodedata.normalize("NFKC", text)), "unsafe_text")


def fixture(item):
    keys(item, "id revision args", "invalid_fixture")
    name(item["id"])
    name(item["revision"])
    args = item["args"]
    require(type(args) is dict and len(args) <= 12, "invalid_arguments")
    for key, value in args.items():
        name(key)
        if type(value) is str:
            plain(value, 80)
        elif type(value) is not bool:
            integer(value, -(2**31), 2**31 - 1, "invalid_argument_type")


def validate_payload(payload):
    keys(payload, "description revision catalog")
    name(payload["revision"])
    plain(payload["description"], 2048)
    catalog = payload["catalog"]
    require(type(catalog) is list and len(catalog) <= 32, "invalid_catalog")
    for entry in catalog:
        keys(entry, "alias fixture")
        plain(entry["alias"], 128)
        require(words(entry["alias"]), "empty_alias")
        fixture(entry["fixture"])
    require(len({canonical(e) for e in catalog}) == len(catalog), "duplicate_entry")
    require(len(canonical(payload)) <= 8192, "oversize_payload")


def supported(output, payload):
    """Raise for malformed output. A valid but unsupported assertion returns False."""
    if output == UNKNOWN:
        return True
    keys(output, "status fixtures", "invalid_output")
    items = output["fixtures"]
    require(
        output["status"] == "known" and type(items) is list and 1 <= len(items) <= 16,
        "invalid_known",
    )
    available = {canonical(e["fixture"]) for e in payload["catalog"]}
    for item in items:
        fixture(item)
    return all(canonical(item) in available for item in items)


def classify(text, payload, reference):
    """Preserve the difference between syntax, grounding and reference agreement."""
    try:
        parsed = decode(text)
        if not supported(parsed, payload):
            return "unsupported", canonical(parsed)
    except Invalid:
        return "invalid", None
    if canonical(parsed) == canonical(reference):
        return "correct", canonical(parsed)
    if parsed == UNKNOWN:
        return "false_unknown", canonical(parsed)
    if reference == UNKNOWN:
        return "unsupported", canonical(parsed)
    return "wrong_reference", canonical(parsed)


def words(text):
    return tuple(re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold()))


def literal(payload):
    """Require one unambiguous catalog match at each non-overlapping mention."""
    tokens = words(payload["description"])
    if set(tokens) & {
        "unavailable",
        "missing",
        "unknown",
        "absent",
        "ambiguous",
        "without",
        "not",
        "or",
    }:
        return UNKNOWN
    matches = {}
    for entry in payload["catalog"]:
        phrase = words(entry["alias"])
        for start in range(len(tokens) - len(phrase) + 1):
            end = start + len(phrase)
            if tokens[start:end] == phrase:
                matches.setdefault((start, end), {})[canonical(entry["fixture"])] = entry["fixture"]
    result = []
    previous = 0
    for (start, end), choices in sorted(matches.items()):
        if start < previous or len(choices) != 1:
            return UNKNOWN
        result.append(next(iter(choices.values())))
        previous = end
    if not result or len(result) > 16:
        return UNKNOWN
    return {"status": "known", "fixtures": result}


BASELINES = {"abstain-v1": lambda payload: UNKNOWN, "literal-v1": literal}
