"""Validate an independently reviewed *evaluation* register, then freeze metadata only."""

import re
from collections import Counter, defaultdict

from . import VERSION
from .classifiers import (
    COHORTS,
    CONTEXTS,
    LABELS,
    SPLITS,
    TAXONOMY,
    VARIANTS,
    cohort,
    normalize,
)
from .common import MAX_CASES, digest, fingerprint, integer, keys, require, slug, unit

PURPOSE = "independent-evaluation"
FIXTURES = "synthetic-test"
CASE_FIELDS = (
    "id source revision family scenario cluster context split variant language text "
    "fictional non_sensitive non_operational reference reviewer decision decision_record cohort repeats"
)
LIMIT_FIELDS = (
    "min_macro_f1 min_coverage max_selective_risk max_ece min_review_acceptance "
    "min_abstention_recall noninferiority_margin"
)
# Defense in depth. Independent upstream screening remains mandatory.
INELIGIBLE = re.compile(
    r"@|https?://|www\.|(?:\d[ -]?){10}|(?:sk|pk)-[a-z0-9_-]{12,}|"
    r"\b(?:api key|password|private key|ssh|sudo|shell command|send now|"
    r"send (?:this |the )?(?:mail|email)|execute|deploy|run the command|log in)\b",
    re.I,
)


def check_floor(floor):
    if floor is None:
        return
    require(
        keys(floor, "reviewer record min_per_class " + LIMIT_FIELDS)
        and slug(floor["reviewer"])
        and slug(floor["record"])
        and integer(floor["min_per_class"], 1, MAX_CASES)
        and all(unit(floor[k]) for k in LIMIT_FIELDS.split()),
        "invalid independent quality floor",
    )


def source_inventory(data):
    sources = {}
    training = data["training_source_ids"]
    require(
        isinstance(training, list) and all(map(slug, training)) and len(set(training)) == len(training),
        "invalid separate source inventory",
    )
    require(isinstance(data["sources"], list), "invalid evaluation sources")
    for item in data["sources"]:
        require(
            keys(item, "id revision kind rights approved allow_comparator")
            and slug(item["id"])
            and item["id"] not in sources,
            "invalid or duplicate source",
        )
        require(item["id"] not in training, "training and evaluation source overlap")
        require(type(item["allow_comparator"]) is bool, "invalid comparator rights")
        sources[item["id"]] = item
    return sources


def examine(case, sources, fixtures):
    """Return status/reason. Missing evidence never becomes an inferred rejection or approval."""
    if not isinstance(case, dict):
        return "undetermined", "malformed_case"
    if case.get("decision") == "reject":
        return "rejected", "reviewer_rejected"
    if not keys(case, CASE_FIELDS):
        return "undetermined", "missing_or_unrecognized_fields"
    if case["decision"] != "accept" or not all(slug(case[k]) for k in ("reviewer", "decision_record")):
        return "undetermined", "review_pending"
    if not all(slug(case[k]) for k in ("id", "source", "revision", "family", "scenario", "cluster")):
        return "undetermined", "incomplete_identity"
    source = sources.get(case["source"])
    if not source or not slug(source["revision"]) or not slug(source["rights"]):
        return "undetermined", "missing_rights_or_source"
    if source["approved"] is False:
        return "rejected", "unapproved"
    if source["approved"] is not True:
        return "undetermined", "rights_pending"
    if source["kind"] not in (("test-only",) if fixtures else ("human", "licensed")):
        return "rejected", "ineligible_provenance"
    if case["language"] != "en" or not all(
        case[k] is True for k in ("fictional", "non_sensitive", "non_operational")
    ):
        return "rejected", "scope_or_safety"
    text = case["text"]
    if (
        not isinstance(text, str)
        or not 1 <= len(text) <= 512
        or not text.isprintable()
        or not normalize(text)
        or INELIGIBLE.search(text)
    ):
        return "rejected", "excluded_text"
    if case["context"] not in CONTEXTS or case["variant"] not in VARIANTS or case["split"] not in SPLITS:
        return "undetermined", "invalid_context_or_partition"
    ref = case["reference"]
    if not (
        keys(ref, "record category complete independent")
        and slug(ref["record"])
        and ref["complete"] is True
        and ref["category"] in LABELS
    ):
        return "undetermined", "incomplete_reference"
    if ref["independent"] is not (not fixtures):
        return "rejected", "reference_provenance"
    if cohort(ref["category"]) != case["cohort"]:
        return "rejected", "cohort_reference_mismatch"
    if (case["variant"] in ("drift", "held_out_mixture") and case["split"] != "holdout") or (
        case["variant"] == "held_out_mixture" and case["cohort"] != "mixed"
    ):
        return "rejected", "invalid_holdout_slice"
    repeats = case["repeats"]
    if not (
        isinstance(repeats, list)
        and all(slug(r) and r != "primary" for r in repeats)
        and len(set(repeats)) == len(repeats)
    ):
        return "rejected", "invalid_repeat_ids"
    return "accepted", None


def conflicts(candidates):
    """Quarantine every member of a conflict. Input order must never pick the winner."""
    groups = defaultdict(list)
    for i, row in candidates.items():
        for field in ("family", "scenario", "cluster"):
            groups[field, row[field]].append(i)
        norm = normalize(row["text"])
        groups["normalized", norm].append(i)
        groups["word_bag", tuple(sorted(norm.split()))].append(i)
    bad = {}
    for (field, _), indices in groups.items():
        if len(indices) < 2:
            continue
        if field in ("family", "scenario"):
            if len({candidates[i]["split"] for i in indices}) > 1:
                bad.update(dict.fromkeys(indices, "split_leakage"))
        else:
            for i in indices:
                bad.setdefault(i, "duplicate_or_near_duplicate")
    return bad


def counted(cases, field, choices):
    values = Counter(row[field] for row in cases)
    return {name: values[name] for name in choices}


def freeze(data, limit=MAX_CASES):
    require(
        keys(data, "version purpose expected_unique sources training_source_ids floor cases")
        and slug(data["version"])
        and data["purpose"] in (PURPOSE, FIXTURES),
        "invalid register",
    )
    fixtures = data["purpose"] == FIXTURES
    check_floor(data["floor"])
    sources = source_inventory(data)
    rows = data["cases"]
    require(isinstance(rows, list) and len(rows) <= limit, "case capacity exceeded")
    expected = data["expected_unique"]
    require(expected is None or integer(expected, 0, MAX_CASES), "invalid expected count")
    ids = Counter(r["id"] for r in rows if isinstance(r, dict) and slug(r.get("id")))
    candidates, excluded = {}, []

    def exclude(i, state, reason):
        row = rows[i] if isinstance(rows[i], dict) else {}
        excluded.append(
            {
                "row": i,
                "case_hash": digest(row.get("id")),
                "status": state,
                "reason": reason,
                "owner_decision": row.get("decision")
                if row.get("decision") in ("accept", "reject")
                else "unknown",
                "cohort": row.get("cohort") if row.get("cohort") in COHORTS else "unassigned",
            }
        )

    for i, row in enumerate(rows):
        state, reason = examine(row, sources, fixtures)
        if state != "accepted":
            exclude(i, state, reason)
        elif ids[row["id"]] != 1:
            exclude(i, "rejected", "duplicate_id")
        else:
            candidates[i] = row
    for i, reason in conflicts(candidates).items():
        exclude(i, "rejected", reason)
        del candidates[i]
    cases = sorted(candidates.values(), key=lambda r: r["id"])
    repeats = sum(len(c["repeats"]) for c in cases)
    require(len(cases) + repeats <= limit, "repeat capacity exceeded")
    require(expected is None or expected >= len(cases), "expected count below accepted count")
    accepted = []
    for case in cases:
        meta = {k: v for k, v in case.items() if k != "text"}
        meta["input_sha256"] = digest([case["text"], case["context"], case["revision"]])
        accepted.append(meta)
    summary = {
        "expected_unique": expected,
        "submitted": len(rows),
        "accepted_unique": len(cases),
        "qualified_unique": 0 if fixtures else len(cases),
        "planned_repeats": repeats,
        "by_cohort": counted(cases, "cohort", COHORTS),
        "by_split": counted(cases, "split", SPLITS),
        "by_variant": counted(cases, "variant", VARIANTS),
        "excluded_counts": counted(excluded, "status", ("rejected", "undetermined")),
        "excluded_by_cohort": {
            s: counted([r for r in excluded if r["status"] == s], "cohort", COHORTS + ("unassigned",))
            for s in ("rejected", "undetermined")
        },
        "missing_cohorts": [k for k in COHORTS if not any(c["cohort"] == k for c in cases)],
        "independent_training_source_count": len(data["training_source_ids"]),
    }
    # Only source IDs and rights handles for approved rows are retained verbatim.
    used = {c["source"] for c in cases}
    manifest = {
        "version": data["version"],
        "purpose": data["purpose"],
        "taxonomy": TAXONOMY,
        "software": VERSION,
        "code_sha256": fingerprint(),
        "register_sha256": digest(data),
        "sources": [sources[k] for k in sorted(used)],
        "training_source_ids": data["training_source_ids"],
        "floor": data["floor"],
        "summary": summary,
        "accepted": accepted,
        "exclusions": sorted(excluded, key=lambda r: r["row"]),
    }
    manifest["snapshot"] = digest(manifest)
    return manifest, cases
