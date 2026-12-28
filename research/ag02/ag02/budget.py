"""Pure R1 preflight. No provider, credentials, transport or billing access."""

from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal

from .common import digest, integer, keys, number, require, slug
from .intake import PURPOSE

# Integer nanodollars per token at the proposal's standard short-context rates.
NANO = 10**9
R1_ESTIMATE = 6_730_000_000
R1_WORKING = 80 * NANO
LIMIT = 7_160_000_000
LANE = 10 * NANO
WORKING = 85 * NANO
ABSOLUTE = 100 * NANO
RATES = {"luna": (100, 500), "sol": (2000, 10000), "astra": (8000, 40000)}
MODELS = {"luna": "gpt-6-luna", "sol": "gpt-6.2-sol", "astra": "gpt-6.3-astra"}
EFFORT = {"luna": ("none", "low"), "sol": ("low", "medium"), "astra": ("low", "medium")}
# The revision increases Luna capacity only. A larger premium token allowance
# must not absorb it even if the number of premium pairs remains unchanged.
PREMIUM_TOKENS = {"sol": (4800, 960), "astra": (3000, 600)}
BASE = {
    "luna": {"single": 4432, "mixed": 3878, "unknown": 2772},
    "sol": {"single": 4, "mixed": 4, "unknown": 4},
    "astra": {"single": 2, "mixed": 2, "unknown": 2},
}
EVIDENCE = (
    "authorization terms eligibility exact_expiry reconciled_funds capacity "
    "model_and_price_check signed_coverage acceptance elapsed_limit"
)


def policy_summary():
    return {
        "r1_expanded_estimate_usd": R1_ESTIMATE / NANO,
        "r1_portfolio_working_usd": R1_WORKING / NANO,
        "owner_allocation_usd": LIMIT / NANO,
        "hard_lane_ceiling_usd": LANE / NANO,
        "portfolio_working_usd": WORKING / NANO,
        "portfolio_absolute_usd": ABSOLUTE / NANO,
        "expansion_model": "luna",
    }


def nanodollars(value):
    require(number(value) and 0 <= value <= 1_000_000, "invalid money amount")
    scaled = Decimal(str(value)) * NANO
    require(scaled == scaled.to_integral_value(), "money precision exceeds nanodollars")
    return int(scaled)


def price(model, input_tokens, output_tokens):
    i, o = RATES[model]
    return input_tokens * i + output_tokens * o


def timestamp(value):
    require(isinstance(value, str), "timestamp missing")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(parsed.tzinfo is not None, "timezone required")
    return parsed


def funding_check(funding, reservation):
    require(
        keys(funding, "approved_usd eligible_remaining_usd prior_lane_usd portfolio_used_or_held_usd"),
        "funding fields missing",
    )
    prior = nanodollars(funding["prior_lane_usd"])
    portfolio = nanodollars(funding["portfolio_used_or_held_usd"])
    require(prior <= portfolio, "unreconciled prior lane cost")
    require(
        reservation <= nanodollars(funding["approved_usd"])
        and reservation <= nanodollars(funding["eligible_remaining_usd"]),
        "insufficient approved or eligible balance",
    )
    require(
        prior + reservation <= min(LIMIT, LANE), "cumulative lane limit including commitments and retries"
    )
    require(portfolio + reservation <= min(WORKING, ABSOLUTE), "portfolio limit including reservations")


def schedule_cost(jobs, manifest):
    require(isinstance(jobs, list) and jobs, "no useful comparisons requested")
    cases = {row["id"]: row for row in manifest["accepted"]}
    rights = {s["id"]: s["allow_comparator"] for s in manifest["sources"]}
    seen, effort, totals = set(), {}, Counter()
    premium_tokens = Counter()
    reserved = 0
    for job in jobs:
        require(
            keys(job, "id repeat model effort phase max_input max_output retries question"),
            "invalid job fields",
        )
        model, case_id, repeat = job["model"], job["id"], job["repeat"]
        require(slug(model) and model in MODELS and job["effort"] in EFFORT[model], "invalid model or effort")
        require(effort.setdefault(model, job["effort"]) == job["effort"], "effort must be fixed within model")
        require(slug(case_id) and case_id in cases and slug(repeat), "unknown case")
        case = cases[case_id]
        require(rights[case["source"]] is True, "comparator rights missing")
        require(repeat == "primary" or repeat in case["repeats"], "undeclared repeat")
        require(repeat == "primary" or (model, case_id, "primary") in seen, "unpaired repeat")
        key = (model, case_id, repeat)
        require(key not in seen, "redundant comparison")
        seen.add(key)
        if model != "luna":
            require(
                ("luna", case_id, repeat) in seen and slug(job["question"]),
                "premium must follow a predeclared Luna pair with a quality question",
            )
        else:
            require(job["question"] is None, "unexpected premium rationale")
        require(
            integer(job["retries"], 0, 100_000)
            and integer(job["max_input"], 1, 8192)
            and integer(job["max_output"], 1, 8192),
            "unbounded job",
        )
        count = job["retries"] + 1
        if model in PREMIUM_TOKENS:
            for field, cap in zip(("max_input", "max_output"), PREMIUM_TOKENS[model]):
                premium_tokens[model, field] += count * job[field]
                require(premium_tokens[model, field] <= cap, "no extra premium token capacity")
        if job["phase"] == "expansion":
            require(model == "luna" and repeat == "primary", "only distinct Luna expansion")
            totals["expansion"] += count
            require(totals["expansion"] <= 100_000, "expansion limit")
        else:
            require(job["phase"] == "base", "invalid phase")
            cohort = case["cohort"]
            totals[model, cohort] += count
            require(totals[model, cohort] <= BASE[model][cohort], "base cohort limit including retries")
        reserved += count * price(model, job["max_input"], job["max_output"])
    return reserved, sum(totals.values())


def preflight(manifest, approval=None, now=None):
    """An admissible record is only an offline estimate. It cannot authorize or initiate calls."""
    reasons = []
    if manifest["purpose"] != PURPOSE:
        reasons.append("fixtures_ineligible")
    if not manifest["summary"]["qualified_unique"]:
        reasons.append("no_qualified_cases")
    if not manifest["floor"]:
        reasons.append("independent_floor_missing")
    if approval is None:
        reasons.append("remaining_gate_evidence_missing")
    if reasons:
        return {
            "status": "hold",
            "reasons": reasons,
            **policy_summary(),
            "request_commitment_usd": 0,
            "snapshot": manifest["snapshot"],
        }
    require(
        keys(approval, "snapshot approved evidence run tier funding starts expires elapsed_seconds rpm jobs")
        and approval["approved"] is True
        and approval["snapshot"] == manifest["snapshot"],
        "owner approval must bind this snapshot",
    )
    evidence = approval["evidence"]
    require(
        keys(evidence, EVIDENCE) and all(slug(v) for v in evidence.values()), "owner attestation incomplete"
    )
    require(
        approval["tier"] == "standard"
        and slug(approval["run"])
        and len(approval["run"]) <= 48
        and all(c in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in approval["run"]),
        "invalid pricing tier or run",
    )
    now = now or datetime.now(timezone.utc)
    start, expires = timestamp(approval["starts"]), timestamp(approval["expires"])
    require(
        expires.date().isoformat() == "2026-12-29" and start <= now < expires,
        "grant window unconfirmed or expired",
    )
    require(
        integer(approval["rpm"], 1) and integer(approval["elapsed_seconds"], 1),
        "provider or elapsed bound missing",
    )
    remaining = min(
        (expires - now).total_seconds(), approval["elapsed_seconds"] - (now - start).total_seconds()
    )
    reserved, attempts = schedule_cost(approval["jobs"], manifest)
    require(
        remaining > 0 and attempts * 60 <= approval["rpm"] * remaining,
        "insufficient elapsed or rate capacity",
    )
    funding_check(approval["funding"], reserved)
    return {
        "status": "preflight_only",
        "snapshot": manifest["snapshot"],
        "approval_sha256": digest(approval),
        "max_attempts": attempts,
        "worst_case_usd": reserved / NANO,
        **policy_summary(),
        "request_commitment_usd": 0,
        "checked_at": now.isoformat(),
    }
