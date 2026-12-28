"""R1 planning and offline receipt reconciliation. This module cannot send a request."""

import re
from collections import Counter
from datetime import timedelta
from decimal import Decimal

from .common import SHA, integer, keys, name, require, sha, utc

D = Decimal
R1_ESTIMATE = D("2.41")
R1_WORKING = D("80.00")
RESERVATION = D("2.56")
HARD_CAP = D("5.00")
WORKING = D("85.00")
ABSOLUTE = D("100.00")
# Standard short-context assumptions, entirely separate from trace and settlement.
TIERS = {"luna": (1000, 400, D("0.10"), D("0.50")), "sol": (1500, 500, D("2"), D("10"))}
BASE = {"stable": 616, "changed": 539, "missing": 387}
PREMIUM = {"stable": 7, "changed": 6, "missing": 5}
CHECKS = (
    "terms eligibility funds_reconciled scope_signed_off standard_text "
    "price_confirmed provider_capacity storage_confirmed metering_ready"
)


def money(value):
    require(
        type(value) is str and re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,12})?", value), "bad_money"
    )
    return D(value)


def usd(value):
    return None if value is None else format(value, ".12f").rstrip("0").rstrip(".") or "0"


def price(role, inputs=None, outputs=None):
    i, o, pi, po = TIERS[role]
    if inputs is not None:
        i, o = inputs, outputs
    return (i * pi + o * po) / 10**6


def provider_arms(manifest):
    return {a["role"]: a for a in manifest["comparators"] if a["role"] in TIERS}


def _check_counts(luna, sol, ambiguous):
    extra = sum(max(0, luna[c] - BASE[c]) for c in BASE)
    # Only the $0.15 increase can enlarge the R1 envelope. Round down to whole calls.
    added = int((RESERVATION - R1_ESTIMATE) / price("luna"))
    require(luna["stable"] <= BASE["stable"], "stable_capacity")
    require(luna["missing"] - ambiguous <= BASE["missing"], "expansion_scope")
    require(extra <= 6000 + added and sum(luna.values()) <= 7542 + added, "luna_capacity")
    require(all(sol[c] <= PREMIUM[c] for c in PREMIUM), "sol_capacity")
    return extra


def capacity(manifest):
    """One attempt per scheduled input. No automatic or unreserved retries."""
    arms = provider_arms(manifest)
    rows = {r["case_id"]: r for r in manifest["cases"]}
    counts = {role: Counter() for role in TIERS}
    ambiguous = 0
    for role, arm in arms.items():
        for case_id in arm["cases"]:
            row = rows[case_id]
            group = row["cohort"]
            counts[role][group] += 1 if group == "missing" else 2
            if role == "luna" and group == "missing" and row["views"][0]["reason"] == "ambiguous":
                ambiguous += 1
    luna, sol = counts["luna"], counts["sol"]
    extra = _check_counts(luna, sol, ambiguous)
    calls = {role: sum(counts[role].values()) for role in TIERS}
    maximum = sum((calls[k] * price(k) for k in TIERS), D(0))
    require(maximum <= min(RESERVATION, HARD_CAP), "cost_limit")
    return dict(
        calls=calls,
        by_cohort={role: dict(c) for role, c in counts.items()},
        extra_luna=extra,
        ambiguous_missing_luna=ambiguous,
        original_r1=dict(
            expanded_estimate_usd=str(R1_ESTIMATE),
            working_usd=str(R1_WORKING),
            base_usd="0.61",
            luna=7542,
            sol=18,
            astra=0,
        ),
        portfolio_working_usd=str(WORKING),
        portfolio_absolute_usd=str(ABSOLUTE),
        retries=0,
        worst_case_usd=usd(maximum),
        preapproved_reservation_usd=str(RESERVATION),
        hard_limit_usd=str(HARD_CAP),
    )


def _carry_forward(prior, plan):
    """Prior attempts include reservations even if an outcome has not yet arrived."""
    keys(prior, "spent_usd pending_usd retries_usd luna sol ambiguous_missing_luna")
    committed = sum(money(prior[k]) for k in ("spent_usd", "pending_usd", "retries_usd"))
    counts = {}
    for role in TIERS:
        keys(prior[role], "stable changed missing")
        for value in prior[role].values():
            integer(value, 0, 8042)
        counts[role] = Counter(prior[role]) + Counter(plan["by_cohort"][role])
    ambiguous = integer(prior["ambiguous_missing_luna"], 0, prior["luna"]["missing"])
    extra = _check_counts(counts["luna"], counts["sol"], ambiguous + plan["ambiguous_missing_luna"])
    return committed, extra


def check_plan(manifest, approval, at):
    """Check external, owner-supplied facts. Never infer authorization from the estimate."""
    plan = capacity(manifest)
    if not manifest["cases"]:
        return dict(plan, status="stop", reason="no_verified_cases")
    if manifest["mode"] != "independent":
        return dict(plan, status="stop", reason="test_only")
    if not plan["calls"]["luna"]:
        return dict(plan, status="stop", reason="no_provider_subset")
    if not manifest["quality"]:
        return dict(plan, status="stop", reason="no_independent_floor")
    if approval is None:
        return dict(plan, status="stop", reason="missing_owner_evidence")
    keys(
        approval,
        CHECKS + " set_id run approved_at expires_at deadline rpm tpm max_seconds "
        "available_usd allocated_usd other_portfolio_usd sol_question expansion prior",
    )
    require(approval["set_id"] == manifest["set_id"], "unbound_approval")
    require(all(approval[k] is True for k in CHECKS.split()), "unconfirmed_gate")
    require(
        isinstance(approval["run"], str) and re.fullmatch("[a-z0-9-]{1,48}", approval["run"]),
        "invalid_run",
    )
    require(type(approval["expansion"]) is bool, "invalid_expansion")
    if approval["sol_question"] is not None:
        name(approval["sol_question"], "invalid_premium_question")
    if plan["calls"]["sol"]:
        name(approval["sol_question"], "no_premium_question")
    prior, extra = _carry_forward(approval["prior"], plan)
    if extra:
        require(approval["expansion"] is True, "expansion_not_approved")
    reserved = money(plan["worst_case_usd"])
    authorized = money(approval["allocated_usd"])
    cumulative = prior + reserved
    require(cumulative <= authorized <= min(RESERVATION, HARD_CAP), "allocation")
    require(reserved <= money(approval["available_usd"]), "insufficient_funds")
    require(
        money(approval["other_portfolio_usd"]) + cumulative <= min(WORKING, ABSOLUTE),
        "portfolio_cap",
    )
    start = utc(at)
    end = min(utc(approval["expires_at"]), utc(approval["deadline"]))
    require(utc(approval["approved_at"]) <= start < end, "outside_window")
    rpm, tpm = (integer(approval[k], 1, 10**9) for k in ("rpm", "tpm"))
    seconds = integer(approval["max_seconds"], 1, 3600)
    peak = max(i + o for role, (i, o, _, _) in TIERS.items() if plan["calls"][role])
    per_minute = min(rpm, tpm // peak)
    require(per_minute, "rate_limit")
    n = sum(plan["calls"].values())
    # Conservative serial batches, with a full minute between batches.
    duration = n * seconds + 60 * ((n - 1) // per_minute)
    require((end - start).total_seconds() > duration, "elapsed_bound")
    return dict(
        plan,
        status="prerequisites_recorded",
        serial_bound_seconds=duration,
        prior_committed_usd=usd(prior),
        after_reservation_usd=usd(cumulative),
        remaining_after_reservation_usd=usd(authorized - cumulative),
        cumulative_extra_luna=extra,
    )


def _trace(row, arm, run):
    obj = row["meter"]
    keys(obj, "receipt session trace observation environment usage langfuse_usd synthetic")
    require(
        obj["environment"] == "aniagents-evaluation" and obj["synthetic"] is False,
        "wrong_environment",
    )
    require(obj["session"] == "AG07-20261228-" + run, "wrong_worker")
    receipt = obj["receipt"]
    require(type(receipt) is str and SHA.fullmatch(receipt), "invalid_receipt")
    tid = sha((obj["environment"] + receipt).encode())[:32]
    require(obj["trace"] == tid and obj["observation"] == sha(tid.encode())[:16], "trace_mismatch")
    usage = obj["usage"]
    require(
        type(usage) is dict
        and set(usage) in ({"input", "output"}, {"input", "output", "input_cached_tokens"}),
        "invalid_usage",
    )
    imax, omax, _, _ = TIERS[arm["role"]]
    cached = integer(usage.get("input_cached_tokens", 0), 0, imax)
    total = integer(usage["input"], 0, imax - cached) + cached
    output = integer(usage["output"], 0, omax)
    require(total > 0, "missing_input_usage")
    value = obj["langfuse_usd"]
    if type(value) in (float, int):
        value = format(D(str(value)), "f")
    cost = money(value)
    require(0 < cost <= price(arm["role"]), "unpriced_or_overrun")
    return receipt, total, cached, output, cost


def reconcile(manifest, rows, approval, settlement):
    """Validate ordered external receipts. A failed attempt ends the paid sequence."""
    arms = provider_arms(manifest)
    paid = {a["id"]: a for a in arms.values()}
    planned = capacity(manifest)
    entries = [r for r in rows if r["comparator"] in paid]
    cost, estimate = D(0), D(0)
    seen, usage, failed = set(), Counter(), False
    charged, billing = None, None
    by_role = {
        k: dict(requested=0, successful=0, failed=0, input=0, cached=0, output=0, trace_usd=None)
        for k in TIERS
    }
    stop_reason = None
    if entries:
        plan = check_plan(manifest, approval, entries[0]["started"])
        require(plan["status"] == "prerequisites_recorded", "missing_prerequisites")
        end = min(utc(approval["expires_at"]), utc(approval["deadline"]))
        previous = None
        recent = []
        luna_tasks = set()
        for row in entries:
            require(not failed, "attempt_after_stop")
            arm = paid[row["comparator"]]
            when = utc(row["started"])
            require(row["latency_ms"] is not None, "provider_latency_required")
            finished = when + timedelta(milliseconds=row["latency_ms"])
            require(
                row["latency_ms"] <= approval["max_seconds"] * 1000 and finished < end,
                "elapsed_bound",
            )
            require(previous is None or when >= previous, "out_of_order")
            previous = finished
            recent = [(t, w) for t, w in recent if when - t < timedelta(seconds=60)]
            recent.append((when, sum(TIERS[arm["role"]][:2])))
            require(
                len(recent) <= approval["rpm"] and sum(w for _, w in recent) <= approval["tpm"],
                "rate_limit",
            )
            if arm["role"] == "sol":
                require(row["task"] in luna_tasks, "missing_luna_pair")
            totals = by_role[arm["role"]]
            totals["requested"] += 1
            if row["outcome"] != "ok":
                stop_reason = row["outcome"]
                totals["failed"] += 1
                failed = True
                continue
            receipt, i, c, o, modeled = _trace(row, arm, approval["run"])
            require(receipt not in seen, "duplicate_receipt")
            seen.add(receipt)
            if arm["role"] == "luna":
                luna_tasks.add(row["task"])
            totals["successful"] += 1
            totals["input"] += i
            totals["cached"] += c
            totals["output"] += o
            totals["trace_usd"] = usd(D(totals["trace_usd"] or 0) + modeled)
            usage.update(input=i, cached=c, output=o)
            estimate += price(arm["role"], i, o)
            cost += modeled
        if settlement is not None:
            keys(settlement, "set_id run evidence usd")
            require(
                settlement["set_id"] == manifest["set_id"] and settlement["run"] == approval["run"],
                "billing_mismatch",
            )
            billing = name(settlement["evidence"])
            charged = money(settlement["usd"])
            require(charged <= money(planned["worst_case_usd"]), "settled_overrun")
    else:
        require(settlement is None, "unmatched_settlement")
    prior = money(plan["prior_committed_usd"]) if entries else D(0)
    limit = money(approval["allocated_usd"]) if entries else RESERVATION
    held = (
        money(planned["worst_case_usd"])
        if entries and (failed or charged is None)
        else (charged or D(0))
    )
    return dict(
        planned=planned,
        prior_committed_usd=usd(prior),
        remaining_authorized_usd=usd(limit - prior - held),
        by_role=by_role,
        stop_reason=stop_reason,
        requested=len(entries),
        successful=len(seen),
        failed=int(failed),
        unrequested=sum(planned["calls"].values()) - len(entries),
        input_tokens=usage["input"],
        cached_input_tokens=usage["cached"],
        output_including_reasoning=usage["output"],
        usage_complete=not failed,
        standard_estimate_usd=usd(estimate),
        trace_modeled_usd=usd(cost) if seen else None,
        settled_usd=usd(charged),
        settlement_record=billing,
        reserved_pending_usd=usd(held - (charged or D(0))),
        accounting_status=(
            "no_calls"
            if not entries
            else ("stop_reconcile" if failed else ("unsettled" if charged is None else "settled"))
        ),
    )
