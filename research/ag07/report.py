"""Aggregate paper tables. No descriptions, predictions or reviewer identifiers."""

import csv
import io

from . import SPECIALISTS
from .score import METRICS

PRIMARY = ("repeat_agreement", "invalid_or_unsupported", "change_sensitivity", "proper_unknown")


def display_rate(result):
    if not result["d"]:
        return "—"
    return f'{result["n"]}/{result["d"]} ({result["rate"]:.1%})'


def show(value):
    return "unknown" if value is None else str(value)


def _groups(item):
    yield "all", "all", item["overall"]
    yield "split", "holdout", item["holdout"]["summary"]
    yield "split", "validation", item["validation"]
    yield "subset", "ambiguous", item["ambiguity"]
    for code, result in item["holdout_by_specialist"].items():
        yield "specialist_holdout", code, result["summary"]
    for group in ("specialist", "cohort"):
        for label, subset in item["by_" + group].items():
            yield group, label, subset


def table(summary):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    counts = (
        "eligible_cases",
        "families",
        "complete_cases",
        "repeated_cases",
        "planned_slots",
        "attempted",
        "successful",
        "failed",
        "not_requested",
    )
    writer.writerow(
        [
            "protocol",
            "set_id",
            "mode",
            "comparator",
            "model",
            "effort",
            "group",
            "stratum",
            *counts,
            *[f"{metric}_{k}" for metric in METRICS for k in ("n", "d", "rate")],
        ]
    )
    intake = summary["intake"]
    for cid, item in summary["comparators"].items():
        for group, label, subset in _groups(item):
            writer.writerow(
                [
                    intake["protocol"],
                    intake["set_id"],
                    intake["mode"],
                    cid,
                    item["model"],
                    item["effort"],
                    group,
                    label,
                    *[subset[k] for k in counts],
                    *[
                        subset["metrics"][metric][k]
                        for metric in METRICS
                        for k in ("n", "d", "rate")
                    ],
                ]
            )
    return out.getvalue()


def report(summary):
    intake, ledger = summary["intake"], summary["ledger"]
    lines = [
        "# AG07 · Stable fixture interpretation",
        "",
        f'Protocol `{intake["protocol"]}` · Edition `{intake["edition"]}`',
        "",
        f'Frozen set `{intake["set_id"]}`',
        "",
    ]
    if intake["mode"] == "test":
        lines.append(
            "**Synthetic instrumentation only.** These results cannot establish model quality."
        )
    elif not intake["accepted_unique"]:
        lines.append(
            "**Evaluation stopped before comparison.** No submitted case qualified for the independent comparison. "
            "The empty set is an intake result. It supplies no estimate of repeatability or accuracy."
        )
    else:
        lines.append(
            "**Independent evaluation records.** Results apply only to the listed cases and completed subset."
        )
    lines += [
        "",
        "## Intake",
        "",
        f'Expected cases {show(intake["expected_cases"])}. '
        f'Submitted {intake["submitted"]}, accepted {intake["accepted_unique"]}, '
        f'rejected {intake["rejected"]}, unresolved {intake["unknown"]}. '
        f'Excluded source groups {intake["excluded_sources"]}.',
        "",
        "| Cohort | Unique cases |",
        "|---|---:|",
        *[f"| {key.capitalize()} | {v} |" for key, v in intake["by_cohort"].items()],
        "",
        f'Cases involving ambiguity {intake["ambiguous_cases"]}. Predeclared repeat slots {intake["repeat_slots"]}. '
        f'Validation families {intake["families"]["validation"]}, holdout families {intake["families"]["holdout"]}.',
        "",
        "## Primary outcomes",
        "",
        "A dash means the denominator is zero. Each entry shows the numerator and denominator. "
        "Repeat agreement can include a consistently wrong answer. Changed context requires two correct answers.",
        "",
        "| Arm | Complete / eligible | Repeat agreement | Invalid or unsupported | Change sensitivity | Proper unknown |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for cid, item in summary["comparators"].items():
        overall = item["overall"]
        rates = " | ".join(display_rate(overall["metrics"][k]) for k in PRIMARY)
        lines.append(
            f'| {cid} | {overall["complete_cases"]}/{overall["eligible_cases"]} | {rates} |'
        )
    lines += [
        "",
        "## Specialist coverage",
        "",
        "| Specialist | Eligible | "
        + " | ".join(f"{k} · exact cases" for k in summary["comparators"])
        + " |",
        "|---|---:|" + "---:|" * len(summary["comparators"]),
    ]
    for code, label in SPECIALISTS.items():
        cells = [
            display_rate(a["by_specialist"][code]["metrics"]["case_exact"])
            for a in summary["comparators"].values()
        ]
        lines.append(
            f'| {code} {label} | {intake["by_specialist"][code]} | ' + " | ".join(cells) + " |"
        )
    lines += [
        "",
        "## Holdout by specialist",
        "",
        "| Specialist | " + " | ".join(f"{k} · exact cases" for k in summary["comparators"]) + " |",
        "|---|" + "---:|" * len(summary["comparators"]),
    ]
    for code, label in SPECIALISTS.items():
        cells = [
            display_rate(a["holdout_by_specialist"][code]["summary"]["metrics"]["case_exact"])
            for a in summary["comparators"].values()
        ]
        lines.append(f"| {code} {label} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "Exact cases include every scheduled slot. Missing slots count against this conservative rate. "
        "The tables also give exact agreement among completed cases only.",
        "",
        "## Holdout and independent review",
        "",
        "| Arm | Model | Effort | Holdout exact | 95% family interval | Reviewed acceptance | Floor decision |",
        "|---|---|---|---:|---:|---:|---|",
    ]
    for cid, item in summary["comparators"].items():
        h = item["holdout"]
        rates = h["summary"]["metrics"]
        ci = rates["case_exact"]["ci95"]
        bounds = "—" if ci is None else f"{ci[0]:.1%} to {ci[1]:.1%}"
        lines.append(
            f'| {cid} | {item["model"]} | {item["effort"]} | {display_rate(rates["case_exact"])} | '
            f'{bounds} | {display_rate(rates["reviewed_acceptance"])} | {h["floor_status"].replace("_"," ")} |'
        )
    lines += [
        "",
        "Intervals resample whole families. Fewer than two contributing families yield no interval. "
        "The rule arms operate locally. A listed arm with no attempts supplies no measured performance.",
        "",
        "## Evidence and cost",
        "",
        f'Provider requests {ledger["requested"]}, successful {ledger["successful"]}, failed {ledger["failed"]}, '
        f'unrequested in the frozen plan {ledger["unrequested"]}. '
        f'Total recorded input {ledger["input_tokens"]} including {ledger["cached_input_tokens"]} cached. '
        f'Output including reasoning {ledger["output_including_reasoning"]}.',
        "",
        "| Cost evidence | USD |",
        "|---|---:|",
        f'| Standard assumption on recorded tokens | {ledger["standard_estimate_usd"]} |',
        f'| Trace model | {show(ledger["trace_modeled_usd"])} |',
        f'| Independent settlement | {show(ledger["settled_usd"])} |',
        f'| Outstanding request reserve | {ledger["reserved_pending_usd"]} |',
        f'| Original R1 expanded estimate | {ledger["planned"]["original_r1"]["expanded_estimate_usd"]} |',
        f'| Current cumulative authorization | {ledger["planned"]["preapproved_reservation_usd"]} |',
        f'| Earlier spend and outstanding commitments | {ledger["prior_committed_usd"]} |',
        f'| Remaining authorization | {ledger["remaining_authorized_usd"]} |',
        f'| Portfolio working budget | {ledger["planned"]["portfolio_working_usd"]} |',
        f'| Lane ceiling | {ledger["planned"]["hard_limit_usd"]} |',
        "",
    ]
    if not ledger["requested"]:
        lines.append(
            "No paid comparison ran. No trace or settlement was generated. Grant availability remains unverified."
        )
    elif not ledger["usage_complete"]:
        lines.append(
            "A failed attempt stopped comparison. Totals cover recorded successes only. Reconcile before further use."
        )
    if not intake["quality_preregistered"]:
        lines += [
            "",
            "An independent quality floor and blinded review are absent. No candidate can be accepted.",
        ]
    lines += [
        "",
        "All outputs are evaluation-only. External model hardware and unreported runtime remain unknown. "
        "Offline repeatability gives no evidence of execution reliability.",
        "",
    ]
    return "\n".join(lines)
