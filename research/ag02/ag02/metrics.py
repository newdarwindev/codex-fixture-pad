"""Offline accuracy, abstention, calibration and paired evaluation.

Each primary appears at most once in each denominator. A classified error, a
deliberate abstention, a transport failure and a missing request are distinct.
"""

import random
from collections import Counter, defaultdict
from math import exp, fsum, lgamma, log, sqrt

from .classifiers import COHORTS, FAMILIES, LABELS, SPLITS, STATES, VARIANTS
from .intake import PURPOSE

CONFIDENT = 0.8
RESAMPLES = 1000
SEED = 20261228


def ratio(a, b):
    return a / b if b else None


def wilson(k, n):
    if not n:
        return None
    z = 1.95996398454
    center = (k + z**2 / 2) / (n + z**2)
    half = z * sqrt(k * (1 - k / n) + z**2 / 4) / (n + z**2)
    return [max(0, center - half), min(1, center + half)]


def quantile(ordered, probability):
    if not ordered:
        return None
    x = probability * (len(ordered) - 1)
    i = int(x)
    return ordered[i] + (x - i) * (ordered[min(i + 1, len(ordered) - 1)] - ordered[i])


def calibration(observations):
    """Binary Brier for correctness of the predicted top label and ten-bin ECE."""
    bins = [[0, 0, 0.0] for _ in range(10)]
    brier = 0.0
    for p, correct in observations:
        row = bins[min(9, int(p * 10))]
        row[0] += 1
        row[1] += int(correct)
        row[2] += p
        brier += (p - correct) ** 2
    return {
        "n": len(observations),
        "ece": ratio(sum(abs(hits - total) for _, hits, total in bins), len(observations)),
        "top_label_brier": ratio(brier, len(observations)),
        "bins": [
            dict(lower=i / 10, n=n, accuracy=ratio(hits, n), mean_confidence=ratio(total, n))
            for i, (n, hits, total) in enumerate(bins)
        ],
    }


def risk_coverage(assigned, attempted):
    """Diagnostic operating points only. Never pick a threshold on the holdout."""
    rows = []
    for cut in (0, 0.25, 0.5, 0.75, 0.8, 0.9, 0.95, 1):
        decisions = [ok for p, ok in assigned if p >= cut]
        rows.append(
            dict(
                threshold=cut,
                assigned=len(decisions),
                coverage=ratio(len(decisions), attempted),
                risk=ratio(len(decisions) - sum(decisions), len(decisions)),
            )
        )
    return rows


def judged(result):
    return result.get("review", {}).get("accepted")


def review_summary(results, eligible, repeats=()):
    reviewed = [r["review"] for r in results if r.get("review")]
    n = len(reviewed)
    hits = sum(v["accepted"] for v in reviewed)
    a = sum(v["accept_a"] for v in reviewed)
    b = sum(v["accept_b"] for v in reviewed)
    observed = sum(v["accept_a"] == v["accept_b"] for v in reviewed)
    expected = a * b + (n - a) * (n - b)
    pairs = {(v.get("reviewer_a"), v.get("reviewer_b")) for v in reviewed}
    costs = [r.get("settled_usd") for r in (*results, *repeats)]
    return {
        "reviewed": n,
        "accepted": hits,
        "pending": eligible - n,
        "acceptance_among_reviewed": ratio(hits, n),
        "acceptance_all_eligible": ratio(hits, eligible) if n == eligible else None,
        "kappa": ratio(n * observed - expected, n * n - expected) if len(pairs) == 1 else None,
        "reviewer_pairs": len(pairs),
        "correction_minutes": sum(v["correction_minutes"] for v in reviewed) if n else None,
        "settled_cost_per_accepted_usd": ratio(fsum(costs), hits)
        if n == eligible and all(c is not None for c in costs)
        else None,
    }


def class_metrics(matrix):
    stats = {}
    for label in LABELS:
        row = matrix[label]
        support = sum(row.values())
        tp = row[label]
        predicted = sum(r[label] for r in matrix.values())
        stats[label] = dict(
            support=support,
            recall=ratio(tp, support),
            recall_ci95=wilson(tp, support),
            precision=ratio(tp, predicted),
            f1=ratio(2 * tp, support + predicted),
        )
    included = [r["f1"] for r in stats.values() if r["support"]]
    return {
        "per_class": stats,
        "macro_f1": ratio(fsum(included), len(included)),
        "represented_classes": len(included),
        "confusion": matrix,
    }


def label_of(result):
    return result["prediction"]["category"] if result["status"] == "ok" else result["status"]


def score(cases, results):
    matrix = {k: dict.fromkeys((*STATES, "invalid", "failed"), 0) for k in LABELS}
    calibration_rows, assigned, latencies, primary = [], [], [], []
    counts = Counter()
    errors, repeat_matches, repeat_results = [], [], []
    completed = Counter()
    for case in cases:
        case_id = case["id"]
        gold = case["reference"]["category"]
        first = results.get((case_id, "primary"))
        repetitions = [results.get((case_id, rid)) for rid in case["repeats"]]
        counts["repeated_unique"] += any(r for r in repetitions)
        for repeat in repetitions:
            if repeat is not None:
                repeat_results.append(repeat)
                counts["repeat_requests"] += 1
                if first and first["status"] == repeat["status"] == "ok":
                    repeat_matches.append(label_of(first) == label_of(repeat))
        if first is None:
            continue
        primary.append(first)
        label = label_of(first)
        matrix[gold][label] += 1
        correct = label == gold
        counts["correct"] += correct
        counts[first["status"]] += 1
        needs_abstention = gold not in FAMILIES
        counts["abstention_targets"] += needs_abstention
        counts["intentional_correct"] += needs_abstention and correct
        counts["in_scope"] += not needs_abstention
        if first.get("latency_ms") is not None:
            latencies.append(first["latency_ms"])
        high_error = False
        if first["status"] == "ok":
            completed[case["cohort"]] += 1
            prob = first["prediction"]["confidence"]
            calibration_rows.append((prob, correct))
            if label in FAMILIES:
                assigned.append((prob, correct))
                high_error = prob >= CONFIDENT and not correct
                counts["high"] += prob >= CONFIDENT
                counts["high_errors"] += high_error
                counts["unsupported_assigned"] += needs_abstention
            else:
                counts["abstained"] += 1
                counts["unnecessary_abstention"] += not needs_abstention
                counts["deferred"] += label == "defer"
        if not correct:
            errors.append({"id": case_id, "gold": gold, "observed": label, "false_confident": high_error})
    n = len(primary)
    latencies.sort()
    wrong = sum(not ok for _, ok in assigned)
    return {
        "eligible": len(cases),
        "requested_unique": n,
        "unrequested": len(cases) - n,
        "valid": counts["ok"],
        "invalid": counts["invalid"],
        "failed": counts["failed"],
        "validity": ratio(counts["ok"], n),
        "completed_by_cohort": {k: completed[k] for k in COHORTS},
        "missing_cohorts": [k for k in COHORTS if not completed[k]],
        "accuracy": ratio(counts["correct"], n),
        "accuracy_ci95": wilson(counts["correct"], n),
        "coverage": ratio(len(assigned), n),
        "selective_risk": ratio(wrong, len(assigned)),
        "risk_ci95": wilson(wrong, len(assigned)),
        "risk_coverage": risk_coverage(assigned, n),
        "false_confident": {
            "threshold": CONFIDENT,
            "errors": counts["high_errors"],
            "high_confidence_assignments": counts["high"],
            "rate_given_high": ratio(counts["high_errors"], counts["high"]),
            "rate_per_request": ratio(counts["high_errors"], n),
        },
        "abstention": {
            "rate": ratio(counts["abstained"], n),
            "count": counts["abstained"],
            "low_confidence": counts["deferred"],
            "correct": counts["intentional_correct"],
            "target_count": counts["abstention_targets"],
            "target_recall": ratio(counts["intentional_correct"], counts["abstention_targets"]),
            "unnecessary_rate": ratio(counts["unnecessary_abstention"], counts["in_scope"]),
            "unsupported_assignments": counts["unsupported_assigned"],
        },
        "repeats": {
            "requested": counts["repeat_requests"],
            "unique_cases": counts["repeated_unique"],
            "comparable": len(repeat_matches),
            "label_agreement": ratio(sum(repeat_matches), len(repeat_matches)),
        },
        "calibration": calibration(calibration_rows),
        "assignment_calibration": calibration(assigned),
        "latency_ms": {"p50": quantile(latencies, 0.5), "p95": quantile(latencies, 0.95)},
        "review": review_summary(primary, len(cases), repeat_results),
        "errors": errors,
        **class_metrics(matrix),
    }


def exact_mcnemar(a, b):
    """Two-sided exact conditional test on discordant pairs."""
    n = a + b
    if not n:
        return 1.0
    base = lgamma(n + 1) - n * log(2)
    tail = fsum(exp(base - lgamma(i + 1) - lgamma(n - i + 1)) for i in range(min(a, b) + 1))
    return min(1.0, 2 * tail)


def paired_interval(groups):
    """Resample scenario families together. A single family has no between-family interval."""
    if len(groups) < 2:
        return None
    clusters = [(fsum(values), len(values)) for values in groups.values()]
    rates = {total / size for total, size in clusters}
    if len(rates) == 1:
        return [next(iter(rates))] * 2
    rng = random.Random(SEED)
    estimates = []
    for _ in range(RESAMPLES):
        total, size = 0.0, 0
        for subtotal, n in rng.choices(clusters, k=len(clusters)):
            total += subtotal
            size += n
        estimates.append(total / size)
    estimates.sort()
    return [quantile(estimates, p) for p in (0.025, 0.975)]


def paired(cases, baseline, candidate, outcome="correct"):
    groups = defaultdict(list)
    wins = losses = 0
    for case in cases:
        key = (case["id"], "primary")
        if key not in baseline or key not in candidate:
            continue
        a, b = baseline[key], candidate[key]
        if outcome == "correct":
            gold = case["reference"]["category"]
            left, right = label_of(a) == gold, label_of(b) == gold
        elif outcome == "accepted":
            left, right = judged(a), judged(b)
        else:
            left, right = a.get("settled_usd"), b.get("settled_usd")
        if left is None or right is None:
            continue
        groups[case["family"]].append(right - left)
        wins += right > left
        losses += right < left
    n = sum(map(len, groups.values()))
    return {
        "pairs": n,
        "families": len(groups),
        "delta": ratio(fsum(fsum(g) for g in groups.values()), n),
        "paired_family_ci95": paired_interval(groups),
        "mcnemar_p": exact_mcnemar(wins, losses) if n and outcome != "settled_usd" else None,
        "candidate_only": wins if outcome != "settled_usd" else None,
        "baseline_only": losses if outcome != "settled_usd" else None,
    }


def decision(manifest, holdout, comparison):
    floor = manifest["floor"]
    holds = []
    if manifest["purpose"] != PURPOSE:
        holds.append("test_only")
    if not holdout["eligible"]:
        holds.append("no_holdout")
    if not floor:
        holds.append("independent_floor_missing")
    if holdout["valid"] != holdout["eligible"]:
        holds.append("incomplete_holdout")
    if holdout["review"]["acceptance_all_eligible"] is None:
        holds.append("independent_reviews_incomplete")
    if floor and any(v["support"] < floor["min_per_class"] for v in holdout["per_class"].values()):
        holds.append("insufficient_class_support")
    if holds:
        return dict(status="hold", reasons=holds)
    checks = {
        "min_macro_f1": holdout["macro_f1"],
        "min_coverage": holdout["coverage"],
        "max_selective_risk": holdout["selective_risk"],
        "max_ece": holdout["calibration"]["ece"],
        "min_review_acceptance": holdout["review"]["acceptance_all_eligible"],
        "min_abstention_recall": holdout["abstention"]["target_recall"],
    }
    if comparison is not None:
        pairs = comparison["accepted"]
        if pairs["pairs"] != holdout["eligible"] or pairs["paired_family_ci95"] is None:
            return dict(status="hold", reasons=["paired_review_incomplete"])
        checks["noninferiority_margin"] = -pairs["paired_family_ci95"][0]
    failed = [
        k for k, v in checks.items() if v is None or (v < floor[k] if k.startswith("min_") else v > floor[k])
    ]
    return dict(status="below_floor" if failed else "meets_floor_for_review", reasons=failed)


def evaluate(manifest, cases, by_model):
    report = {}
    holdout = [c for c in cases if c["split"] == "holdout"]
    for name, results in by_model.items():
        splits = {k: score([c for c in cases if c["split"] == k], results) for k in SPLITS}
        slices = {}
        for field, choices in (("cohort", COHORTS), ("variant", VARIANTS)):
            for key in choices:
                stats = score([c for c in holdout if c[field] == key], results)
                slices[key] = {
                    k: stats[k]
                    for k in ("eligible", "valid", "accuracy", "macro_f1", "coverage", "selective_risk")
                }

        def compare_to(reference):
            return {
                outcome: paired(holdout, by_model[reference], results, outcome)
                for outcome in ("correct", "accepted", "settled_usd")
            }

        comparison = compare_to("rules") if name != "rules" else None
        report[name] = dict(
            splits=splits,
            holdout_slices=slices,
            paired_vs_rules=comparison,
            paired_vs_luna=compare_to("luna") if name in ("sol", "astra") else None,
            decision=decision(manifest, splits["holdout"], comparison),
        )
    return report
