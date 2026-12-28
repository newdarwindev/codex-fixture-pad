"""Validate reviewed evaluation records, then pin a reference set and a blind schedule."""

import re
from collections import Counter, defaultdict

from . import COHORTS, PROTOCOL, SPECIALISTS, SPLITS
from .common import (
    Invalid,
    canonical,
    digest,
    distinct_ids,
    integer,
    keys,
    name,
    require,
)
from .contract import BASELINES, UNKNOWN, supported, validate_payload, words

ATTESTATIONS = {
    "fictional_english",
    "non_sensitive",
    "non_operational",
    "rights_verified",
    "reference_complete",
    "independent_reference",
    "duplicate_reviewed",
    "evaluation_only",
}
TEST_ATTESTATIONS = (ATTESTATIONS - {"independent_reference", "rights_verified"}) | {
    "synthetic_reference",
    "test_only",
}
HEADER = (
    "protocol mode edition expected_cases training_registry quality "
    "source_exclusions comparators cases"
)
CASE_FIELDS = (
    "case_id decision family cluster split specialist cohort source rights origin "
    "reference_source reviewer attestations views"
)
ROLES = ("general", "specialist", "ablation", "luna", "sol")
MAX_CASES = 8060


def _quality(value):
    if value is None:
        return
    keys(value, "rubric reviewers floor_bps margin_bps min_families")
    name(value["rubric"])
    require(len(distinct_ids(value["reviewers"])) == 2, "two_reviewers_required")
    integer(value["floor_bps"], 1, 10000)
    integer(value["margin_bps"], 0, 10000)
    integer(value["min_families"], 2, MAX_CASES)


def _validate_header(data):
    keys(data, HEADER)
    require(data["protocol"] == PROTOCOL, "wrong_protocol")
    require(data["mode"] in ("independent", "test"), "wrong_mode")
    name(data["edition"])
    require(data["edition"].startswith("test-") == (data["mode"] == "test"), "edition_mode")
    if data["expected_cases"] is not None:
        integer(data["expected_cases"], 0, 10**9)
    registry = data["training_registry"]
    keys(registry, "sources families")
    distinct_ids(registry["sources"])
    distinct_ids(registry["families"])
    sources = data["source_exclusions"]
    require(type(sources) is list, "bad_source_exclusions")
    for item in sources:
        keys(item, "source reason owner_decision")
        name(item["source"])
        name(item["reason"])
        require(item["owner_decision"] in ("exclude", "pending"), "bad_source_decision")
    distinct_ids([item["source"] for item in sources])
    _quality(data["quality"])
    require(type(data["cases"]) is list and len(data["cases"]) <= MAX_CASES, "case_limit")


def _case(row, data):
    keys(row, CASE_FIELDS, "incomplete_metadata")
    for key in ("family", "cluster", "source", "rights", "reference_source", "reviewer"):
        name(row[key], "missing_provenance")
    require(row["specialist"] in SPECIALISTS, "unknown_specialist")
    require(row["split"] in SPLITS and row["cohort"] in COHORTS, "unknown_stratum")
    registry = data["training_registry"]
    blocked = set(registry["sources"]) | {x["source"] for x in data["source_exclusions"]}
    require(row["family"] not in registry["families"], "training_overlap")
    require(not blocked.intersection([row["source"], row["reference_source"]]), "source_overlap")
    tags = distinct_ids(row["attestations"])
    if data["mode"] == "test":
        require(row["origin"] == "test" and row["case_id"].startswith("test-"), "test_only")
        require("provider_export" not in tags, "test_export")
        require(tags == TEST_ATTESTATIONS, "missing_review")
    else:
        require(ATTESTATIONS <= tags <= ATTESTATIONS | {"provider_export"}, "missing_review")
        require(row["origin"] in ("human", "licensed"), "unverified_origin")
        require(not row["case_id"].startswith("test-"), "reserved_test_id")
    views = row["views"]
    pair = row["cohort"] == "changed"
    require(type(views) is list and len(views) == (2 if pair else 1), "wrong_view_count")
    for view in views:
        keys(view, "input gold reason", "incomplete_reference")
        validate_payload(view["input"])
        require(supported(view["gold"], view["input"]), "unavailable_reference")
        if view["gold"] == UNKNOWN:
            require(view["reason"] in ("ambiguous", "missing", "unavailable"), "unknown_reason")
        else:
            require(view["reason"] == "supported", "wrong_reason")
    if pair:
        a, b = views
        require(a["input"]["revision"] != b["input"]["revision"], "revision_unchanged")
        require(_context(a) != _context(b), "context_unchanged")
        require(canonical(a["gold"]) != canonical(b["gold"]), "no_reference_change")
    else:
        require((views[0]["gold"] == UNKNOWN) == (row["cohort"] == "missing"), "cohort_mismatch")


def _context(view):
    payload = view["input"]
    return digest([words(payload["description"]), sorted(map(canonical, payload["catalog"]))])


def _conflicts(candidates):
    """Reject every implicated row, regardless of submission order."""
    groups = defaultdict(list)
    for row in candidates:
        for key in ("family", "source", "reference_source", "cluster"):
            group = "source" if key == "reference_source" else key
            groups[(group, row[key])].append(row)
        for view in row["views"]:
            groups[("context", _context(view))].append(row)
            groups[("description", words(view["input"]["description"]))].append(row)
    conflicts = {}
    for (key, _), group in groups.items():
        if len({row["case_id"] for row in group}) < 2:
            continue
        if key in ("cluster", "context"):
            reason = "duplicate_or_near_duplicate"
        elif len({row["split"] for row in group}) > 1:
            reason = "split_leakage"
        else:
            continue
        for row in group:
            case_id = row["case_id"]
            conflicts[case_id] = min(conflicts.get(case_id, reason), reason)
    return conflicts


def _comparators(entries, cases):
    require(type(entries) is list and len(entries) <= 12, "comparator_limit")
    by_id = {row["case_id"]: row for row in cases}
    seen = set(BASELINES)
    paid = {}
    for item in entries:
        keys(item, "id role model effort cases")
        for key in ("id", "model", "effort"):
            name(item[key])
        require(item["id"] not in seen and item["role"] in ROLES, "bad_comparator")
        seen.add(item["id"])
        ids = distinct_ids(item["cases"])
        require(ids and ids <= by_id.keys(), "unverified_scope")
        role = item["role"]
        if role in ("luna", "sol"):
            require(role not in paid, "duplicate_paid_arm")
            paid[role] = ids
            prefix = "gpt-6-luna" if role == "luna" else "gpt-6.2-sol"
            efforts = ("none", "low") if role == "luna" else ("low", "medium")
            require(
                re.fullmatch(
                    re.escape(prefix) + r"(?:-[0-9]{4}-[0-9]{2}-[0-9]{2})?", item["model"]
                ),
                "wrong_tier",
            )
            require(item["effort"] in efforts, "wrong_effort")
            require(
                all("provider_export" in by_id[i]["attestations"] for i in ids), "no_export_rights"
            )
        else:
            require(not item["model"].lower().startswith(("gpt-", "openai")), "undeclared_provider")
    require(paid.get("sol", set()) <= paid.get("luna", set()), "unpaired_sol")


def freeze(data):
    """Keep only eligible content. Rejected records contribute metadata and counts."""
    _validate_header(data)
    rows = data["cases"]
    for row in rows:
        require(isinstance(row, dict), "case_not_object")
        name(row.get("case_id"), "case_id_required")
    counts = Counter(row["case_id"] for row in rows)
    candidates, excluded, accepted = [], [], []

    def exclude(row, reason, status="rejected"):
        decision = row.get("decision")
        if decision not in ("accept", "reject", "pending"):
            decision = "pending"
        excluded.append(
            dict(case_id=row["case_id"], status=status, reason=reason, decision=decision)
        )

    for row in rows:
        if counts[row["case_id"]] > 1:
            exclude(row, "duplicate_id")
        elif row.get("decision") != "accept":
            status = "rejected" if row.get("decision") == "reject" else "unknown"
            exclude(row, name(row.get("reason", "no_decision")), status)
        else:
            try:
                _case(row, data)
            except Invalid as exc:
                reason = str(exc)
                unresolved = reason in {
                    "incomplete_metadata",
                    "missing_provenance",
                    "missing_review",
                    "incomplete_reference",
                    "unverified_origin",
                }
                exclude(row, reason, "unknown" if unresolved else "rejected")
            else:
                candidates.append(row)
    conflicts = _conflicts(candidates)
    for row in candidates:
        if row["case_id"] in conflicts:
            exclude(row, conflicts[row["case_id"]])
        else:
            accepted.append(row)
    accepted.sort(key=lambda row: row["case_id"])
    _comparators(data["comparators"], accepted)
    if data["expected_cases"] is not None:
        require(data["expected_cases"] >= len(accepted), "expected_below_accepted")
    manifest = dict(data, cases=accepted, exclusions=sorted(excluded, key=canonical))
    return dict(manifest, set_id=digest(manifest))


def verify_manifest(manifest):
    keys(manifest, HEADER + " exclusions set_id")
    source = dict(manifest)
    fingerprint = source.pop("set_id")
    require(fingerprint == digest(source), "changed_set")
    exclusions = source.pop("exclusions")
    require(type(exclusions) is list, "invalid_exclusions")
    for item in exclusions:
        keys(item, "case_id decision status reason")
        name(item["case_id"])
        name(item["reason"])
        require(item["status"] in ("rejected", "unknown"), "wrong_status")
        require(item["decision"] in ("accept", "reject", "pending"), "wrong_decision")
    checked = freeze(source)
    require(not checked["exclusions"] and checked["cases"] == source["cases"], "ineligible_set")
    require(
        not {e["case_id"] for e in exclusions} & {r["case_id"] for r in source["cases"]},
        "inconsistent_exclusions",
    )


def schedule(manifest):
    """Repeat IDs live in the private schedule. Nothing identifies repeats in the input."""
    plan = []
    for row in manifest["cases"]:
        views = row["views"]
        stable = row["cohort"] == "stable"
        for slot, view in enumerate(views * 2 if stable else views):
            payload = {"protocol": PROTOCOL, "specialist": row["specialist"], **view["input"]}
            plan.append(
                dict(
                    task=digest([manifest["set_id"], row["case_id"], slot])[:24],
                    case_id=row["case_id"],
                    slot=slot,
                    repeat_id=row["case_id"] if stable else None,
                    input_sha256=digest(payload),
                    payload=payload,
                )
            )
    return plan


def blind_inputs(plan):
    return sorted(
        ({k: task[k] for k in ("task", "input_sha256", "payload")} for task in plan),
        key=lambda t: t["task"],
    )


def inventory(manifest):
    rows, rejected = manifest["cases"], manifest["exclusions"]
    plan = schedule(manifest)
    return dict(
        protocol=PROTOCOL,
        mode=manifest["mode"],
        edition=manifest["edition"],
        set_id=manifest["set_id"],
        expected_cases=manifest["expected_cases"],
        submitted=len(rows) + len(rejected),
        accepted_unique=len(rows),
        rejected=sum(e["status"] == "rejected" for e in rejected),
        unknown=sum(e["status"] == "unknown" for e in rejected),
        excluded_sources=len(manifest["source_exclusions"]),
        by_cohort={c: sum(row["cohort"] == c for row in rows) for c in COHORTS},
        by_specialist={s: sum(row["specialist"] == s for row in rows) for s in SPECIALISTS},
        by_split={s: sum(row["split"] == s for row in rows) for s in SPLITS},
        families={s: len({r["family"] for r in rows if r["split"] == s}) for s in SPLITS},
        ambiguous_cases=sum(any(v["reason"] == "ambiguous" for v in row["views"]) for row in rows),
        reference_views=sum(len(row["views"]) for row in rows),
        scheduled_slots=len(plan),
        repeat_slots=sum(t["repeat_id"] is not None and t["slot"] > 0 for t in plan),
        evaluation_sources=len({r["source"] for r in rows}),
        training_source_ids=len(manifest["training_registry"]["sources"]),
        quality_preregistered=manifest["quality"] is not None,
    )
