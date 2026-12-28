"""Offline replay and scoring. Inputs alone enter the local comparators."""

import time
from collections import Counter, defaultdict

from . import COHORTS, SPECIALISTS, SPLITS
from .common import SENSITIVE, canonical, integer, keys, require
from .contract import BASELINES, UNKNOWN, classify
from .grant import TIERS, provider_arms, reconcile
from .intake import inventory, schedule
from .statistics import interval, kappa, paired, percentiles, ratio

METRICS = (
    "case_exact",
    "completed_case_exact",
    "reference_agreement",
    "invalid_or_unsupported",
    "invalid",
    "unsupported",
    "proper_unknown",
    "abstention",
    "repeat_agreement",
    "raw_repeat",
    "supported_repeat",
    "correct_repeat",
    "change_sensitivity",
    "changed_output",
    "reviewed_acceptance",
    "reviewed_repeat",
)
ISSUES = ("invalid", "unsupported", "wrong_reference", "false_unknown", "failed", "not_requested")


def comparators(manifest):
    ids = [case["case_id"] for case in manifest["cases"]]
    rules = [dict(id=k, model=k, role="rule", effort="none", cases=ids) for k in BASELINES]
    return rules + manifest["comparators"]


def run_rules(plan):
    rows = []
    for cid, rule in BASELINES.items():
        for task in plan:
            start = time.perf_counter_ns()
            text = canonical(rule(task["payload"]))
            elapsed = (time.perf_counter_ns() - start + 999999) // 1000000
            rows.append(
                dict(
                    comparator=cid,
                    model=cid,
                    effort="none",
                    task=task["task"],
                    input_sha256=task["input_sha256"],
                    outcome="ok",
                    text=text,
                    latency_ms=elapsed,
                    started=None,
                    meter=None,
                )
            )
    return rows


def validate_responses(manifest, rows, plan, verify_rules=True):
    """Join by comparator, task and payload hash. Unknown or repeated attempts are errors."""
    tasks = {t["task"]: t for t in plan}
    arms = {a["id"]: a for a in comparators(manifest)}
    scopes = {cid: set(a["cases"]) for cid, a in arms.items()}
    require(type(rows) is list, "invalid_responses")
    index = {}
    for row in rows:
        keys(row, "comparator model effort task input_sha256 outcome text latency_ms started meter")
        cid, tid = row["comparator"], row["task"]
        require(
            isinstance(cid, str) and cid in arms and isinstance(tid, str) and tid in tasks,
            "unexpected_response",
        )
        arm, task = arms[cid], tasks[tid]
        require((cid, tid) not in index, "repeat_attempt")
        require(task["case_id"] in scopes[cid], "outside_scope")
        require(row["model"] == arm["model"] and row["effort"] == arm["effort"], "model_drift")
        require(row["input_sha256"] == task["input_sha256"], "context_drift")
        if row["latency_ms"] is not None:
            integer(row["latency_ms"], 0, 86400000, "invalid_duration")
        require(
            row["outcome"] in ("ok", "failed", "rate_limit", "timeout", "meter_error"),
            "bad_outcome",
        )
        if row["outcome"] == "ok":
            require(
                isinstance(row["text"], str) and len(canonical(row["text"])) <= 32768,
                "bad_response",
            )
            require(not SENSITIVE.search(row["text"]), "sensitive_response")
        else:
            require(row["text"] is None and row["meter"] is None, "failure_has_content")
        if arm["role"] not in TIERS:
            require(row["meter"] is None and row["started"] is None, "unexpected_provider_fields")
        if cid in BASELINES:
            require(verify_rules, "cannot_submit_baseline")
            expected = canonical(BASELINES[cid](task["payload"]))
            require(row["text"] == expected, "baseline_drift")
        index[cid, tid] = row
    if verify_rules:
        require(all((cid, tid) in index for cid in BASELINES for tid in tasks), "missing_baseline")
    return index


def _observation(task, view, response, reviews):
    label, value, raw = "not_requested", None, None
    if response:
        label = "failed"
        if response["outcome"] == "ok":
            raw = response["text"]
            label, value = classify(raw, task["payload"], view["gold"])
    return dict(
        task=task["task"],
        label=label,
        raw=raw,
        value=value,
        expected_unknown=view["gold"] == UNKNOWN,
        reviewed=len(reviews) == 2,
        votes=[v["accept"] for v in reviews],
        correction_seconds=sum(v["correction_seconds"] for v in reviews),
        latency_ms=response["latency_ms"] if response else None,
    )


def case_scores(row, observations):
    """One denominator for the case, two only for explicitly slot-level measures."""
    ok = [o for o in observations if o["raw"] is not None]
    complete = len(ok) == len(observations)
    correct = complete and all(o["label"] == "correct" for o in ok)
    reviewed = complete and all(o["reviewed"] for o in ok)
    accepted = reviewed and all(all(o["votes"]) for o in ok)
    labels = Counter(o["label"] for o in observations)
    metrics = {k: (0, 0) for k in METRICS}
    metrics.update(
        case_exact=(int(correct), 1),
        completed_case_exact=(int(correct), int(complete)),
        reference_agreement=(labels["correct"], len(ok)),
        invalid_or_unsupported=(labels["invalid"] + labels["unsupported"], len(ok)),
        invalid=(labels["invalid"], len(ok)),
        unsupported=(labels["unsupported"], len(ok)),
        proper_unknown=(
            sum(o["expected_unknown"] and o["label"] == "correct" for o in ok),
            sum(o["expected_unknown"] for o in observations),
        ),
        abstention=(sum(o["value"] == canonical(UNKNOWN) for o in ok), len(ok)),
        reviewed_acceptance=(int(accepted), int(reviewed)),
    )
    if len(ok) == 2:
        a, b = ok
        valid = a["value"] is not None and b["value"] is not None
        same = valid and a["value"] == b["value"]
        if row["cohort"] == "stable":
            both_known = all(o["label"] in ("correct", "wrong_reference") for o in ok)
            metrics.update(
                repeat_agreement=(int(same), 1),
                raw_repeat=(int(a["raw"] == b["raw"]), 1),
                correct_repeat=(int(correct), 1),
                supported_repeat=(int(both_known and same), int(both_known)),
                reviewed_repeat=(int(accepted and same), int(accepted)),
            )
        else:
            metrics.update(
                change_sensitivity=(int(correct), 1), changed_output=(int(valid and not same), 1)
            )
    return dict(
        case_id=row["case_id"],
        family=row["family"],
        split=row["split"],
        specialist=row["specialist"],
        cohort=row["cohort"],
        ambiguous=any(v["reason"] == "ambiguous" for v in row["views"]),
        complete=complete,
        correct=correct,
        reviewed=reviewed,
        accepted=accepted,
        observations=observations,
        metrics=metrics,
    )


def _rate(cases, metric, uncertainty):
    values = [(c["family"], *c["metrics"][metric]) for c in cases]
    n, d = sum(v[1] for v in values), sum(v[2] for v in values)
    result = dict(n=n, d=d, rate=ratio(n, d))
    if uncertainty:
        result["ci95"] = interval(values)
    return result


def summarize(cases, uncertainty=False):
    observations = [o for c in cases for o in c["observations"]]
    counts = Counter(o["label"] for o in observations)
    return dict(
        eligible_cases=len(cases),
        families=len({c["family"] for c in cases}),
        complete_cases=sum(c["complete"] for c in cases),
        repeated_cases=sum(c["cohort"] == "stable" and c["complete"] for c in cases),
        planned_slots=len(observations),
        attempted=len(observations) - counts["not_requested"],
        successful=sum(o["raw"] is not None for o in observations),
        failed=counts["failed"],
        not_requested=counts["not_requested"],
        errors={k: counts[k] for k in ISSUES},
        latency_ms=percentiles([o["latency_ms"] for o in observations]),
        ratings=sum(len(o["votes"]) for o in observations),
        correction_seconds=(
            sum(o["correction_seconds"] for o in observations if o["votes"])
            if any(o["votes"] for o in observations)
            else None
        ),
        reviewer_kappa=kappa([o["votes"] for o in observations if o["reviewed"]]),
        metrics={metric: _rate(cases, metric, uncertainty) for metric in METRICS},
    )


def _holdout(cases, baseline, quality):
    hold = [c for c in cases if c["split"] == "holdout"]
    summary = summarize(hold, True)
    pairs = [(c, baseline[c["case_id"]]) for c in hold]
    exact = paired([(a["family"], a["correct"], b["correct"]) for a, b in pairs])
    reviewed = paired(
        [
            (a["family"], a["accepted"], b["accepted"])
            for a, b in pairs
            if a["reviewed"] and b["reviewed"]
        ]
    )
    result = dict(
        summary=summary,
        versus_literal=exact,
        reviewed_versus_literal=reviewed,
        floor_status="no_holdout",
    )
    if not hold:
        return result
    if not quality:
        result["floor_status"] = "no_floor"
    elif reviewed["cases"] != len(hold):
        result["floor_status"] = "awaiting_review"
    elif reviewed["families"] < quality["min_families"]:
        result["floor_status"] = "insufficient_families"
    else:
        floor_met = (
            summary["metrics"]["reviewed_acceptance"]["ci95"][0] >= quality["floor_bps"] / 10000
        )
        noninferior = reviewed["ci95"][0] >= -quality["margin_bps"] / 10000
        result.update(
            floor_met=floor_met,
            noninferior=noninferior,
            floor_status=(
                "meets_declared_bounds" if floor_met and noninferior else "below_declared_bounds"
            ),
        )
    return result


def _paired_cost(manifest, tasks, index):
    """Compare only complete, matched case totals. Trace costs are never settlement."""
    arms = provider_arms(manifest)
    deltas = []
    if "sol" in arms and "luna" in arms:
        families = {c["case_id"]: c["family"] for c in manifest["cases"]}
        for case_id in arms["sol"]["cases"]:
            totals = []
            for role in ("sol", "luna"):
                evidence = [index.get((arms[role]["id"], t["task"])) for t in tasks[case_id]]
                if all(r and r["outcome"] == "ok" for r in evidence):
                    totals.append(sum(float(r["meter"]["langfuse_usd"]) for r in evidence))
            if len(totals) == 2:
                deltas.append((families[case_id], totals[0] - totals[1], 1))
    return dict(
        complete_pairs=len(deltas),
        mean_usd=ratio(sum(d for _, d, _ in deltas), len(deltas)),
        ci95=interval(deltas),
    )


def compare(manifest, rows, approval=None, settlement=None, ratings=None):
    plan = schedule(manifest)
    index = validate_responses(manifest, rows, plan)
    ledger = reconcile(manifest, rows, approval, settlement)
    tasks = defaultdict(list)
    for task in plan:
        tasks[task["case_id"]].append(task)
    by_case = {r["case_id"]: r for r in manifest["cases"]}
    results = {}
    errors = []
    scores = {}
    for arm in comparators(manifest):
        cid = arm["id"]
        cases = []
        for case_id in arm["cases"]:
            row = by_case[case_id]
            observations = []
            for task in tasks[case_id]:
                key = cid, task["task"]
                view = row["views"][0 if row["cohort"] == "stable" else task["slot"]]
                observation = _observation(task, view, index.get(key), (ratings or {}).get(key, []))
                if observation["label"] != "correct":
                    errors.append(
                        dict(comparator=cid, task=task["task"], error=observation["label"])
                    )
                observations.append(observation)
            cases.append(case_scores(row, observations))
        scores[cid] = cases
    reference = {c["case_id"]: c for c in scores["literal-v1"]}
    for arm in comparators(manifest):
        cid = arm["id"]
        cases = scores[cid]
        summary = summarize(cases, True)
        results[cid] = dict(
            model=arm["model"],
            effort=arm["effort"],
            role=arm["role"],
            overall=summary,
            by_specialist={
                s: summarize([c for c in cases if c["specialist"] == s]) for s in SPECIALISTS
            },
            holdout_by_specialist={
                s: _holdout(
                    [c for c in cases if c["specialist"] == s], reference, manifest["quality"]
                )
                for s in SPECIALISTS
            },
            by_cohort={g: summarize([c for c in cases if c["cohort"] == g]) for g in COHORTS},
            ambiguity=summarize([c for c in cases if c["ambiguous"]]),
            validation=summarize([c for c in cases if c["split"] == SPLITS[0]]),
            holdout=_holdout(cases, reference, manifest["quality"]),
        )
    accepted = sum(
        c["accepted"]
        for arm in comparators(manifest)
        if arm["role"] in TIERS
        for c in scores[arm["id"]]
    )
    paid_cases = [
        c for arm in comparators(manifest) if arm["role"] in TIERS for c in scores[arm["id"]]
    ]
    ledger["sol_minus_luna_trace_cost_per_case"] = _paired_cost(manifest, tasks, index)
    ledger["reviewed_accepted_outcomes"] = accepted
    ledger["settled_per_accepted_usd"] = (
        float(ledger["settled_usd"]) / accepted
        if accepted and ledger["settled_usd"] is not None and all(c["reviewed"] for c in paid_cases)
        else None
    )
    return dict(intake=inventory(manifest), comparators=results, ledger=ledger, errors=errors)
