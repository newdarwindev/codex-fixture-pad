"""Reconcile an already-metered, ordered provider log. Never contact a service."""

import hashlib
import re
from collections import Counter, deque
from datetime import timedelta
from decimal import Decimal

from .budget import (
    MODELS,
    NANO,
    nanodollars,
    policy_summary,
    preflight,
    price,
    timestamp,
)
from .classifiers import valid
from .common import digest, integer, keys, number, require, slug

ENVIRONMENT = "aniagents-evaluation"
EVENT_FIELDS = (
    "id repeat model effort attempt started finished status receipt input cached output prediction "
    "meter settled_usd settlement_record"
)


def meter_input(run, event):
    """The complete content-free stdin payload expected by the owner meter."""
    return {
        "worker": 2,
        "run": run,
        "receipt": event["receipt"],
        "model": event["model"],
        "input": event["input"],
        "cached": event["cached"],
        "output": event["output"],
    }


def sha(text):
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def verify_meter(run, event):
    data = meter_input(run, event)
    trace = sha(ENVIRONMENT + data["receipt"])[:32]
    usage = {"input": data["input"] - data["cached"], "output": data["output"]}
    if data["cached"]:
        usage["input_cached_tokens"] = data["cached"]
    meter = event["meter"]
    require(
        keys(meter, "trace observation session environment usage langfuse_usd synthetic")
        and meter["synthetic"] is False
        and meter["environment"] == ENVIRONMENT
        and meter["trace"] == trace
        and meter["observation"] == sha(trace)[:16]
        and meter["session"] == "AG02-20261228-" + run
        and digest(meter["usage"]) == digest(usage),
        "worker 2 usage mismatch",
    )
    # A trace service may serialize a binary float with a sub-picodollar tail.
    # Keep the original readback and tolerate only this representation error.
    raw = meter["langfuse_usd"]
    require(number(raw) and 0 < raw <= 10, "missing modeled cost")
    scaled = Decimal(str(raw)) * NANO
    cost = round(scaled)
    require(cost > 0 and abs(scaled - cost) < Decimal("0.001"), "unpriced trace precision")
    return cost


def audit_attempt(event, job, run, receipts):
    """Record a success, an explicitly unbilled failure or a terminal uncertainty."""
    model = job["model"]
    require(
        keys(event, EVENT_FIELDS)
        and event["id"] == job["id"]
        and event["repeat"] == job["repeat"]
        and event["effort"] == job["effort"]
        and isinstance(event["model"], str)
        and re.fullmatch(re.escape(MODELS[model]) + r"(?:-\d{4}-\d{2}-\d{2})?", event["model"]),
        "attempt identity mismatch",
    )
    status = event["status"]
    require(
        status in ("success", "unbilled_failure", "failure", "rate_limit", "meter_error"),
        "unknown request status",
    )
    require(
        all(integer(event[k]) for k in ("input", "cached", "output"))
        and event["cached"] <= event["input"] <= job["max_input"]
        and event["output"] <= job["max_output"],
        "token counts exceed reserved bounds",
    )
    paid = status in ("success", "meter_error")
    if paid:
        receipt = event["receipt"]
        require(
            event["input"] + event["output"] > 0
            and isinstance(receipt, str)
            and re.fullmatch("[0-9a-f]{64}", receipt)
            and receipt not in receipts,
            "missing, duplicate or raw provider ID",
        )
        receipts.add(receipt)
    else:
        require(
            event["input"] + event["output"] == 0
            and event["receipt"] is None
            and event["prediction"] is None,
            "unexpected failed response data",
        )
    estimate = price(model, event["input"], event["output"])
    if status == "success":
        trace = verify_meter(run, event)
        require(trace <= estimate, "unexpected price above standard rate")
    else:
        require(event["meter"] is None, "unexpected meter record")
        trace = None if status != "unbilled_failure" else 0
    if event["settled_usd"] is not None:
        settled = nanodollars(event["settled_usd"])
        require(slug(event["settlement_record"]) and settled <= estimate, "invalid settlement")
    else:
        settled = None
        require(event["settlement_record"] is None, "settlement record without amount")
    require(status != "unbilled_failure" or settled == 0, "retry requires documented unbilled failure")
    require(status in ("success", "unbilled_failure") or settled is None, "uncertain charge must remain open")
    return estimate, trace, settled


def reconcile(manifest, approval, plan, events):
    """A partial prefix is valid. Retries follow only proven unbilled failures."""
    require(
        plan.get("status") == "preflight_only"
        and plan == preflight(manifest, approval, timestamp(plan["checked_at"])),
        "preflight mismatch",
    )
    start, end = timestamp(approval["starts"]), timestamp(approval["expires"])
    end = min(end, start + timedelta(seconds=approval["elapsed_seconds"]))
    last = timestamp(plan["checked_at"])
    queue = deque()
    jobs = approval["jobs"]
    receipts, results, seen_models = set(), {}, {}
    totals, idx, attempt, stopped = Counter(), 0, 1, None
    ledger = []
    for event in events:
        require(stopped is None and idx < len(jobs), "attempt after stop or outside plan")
        job = jobs[idx]
        model = job["model"]
        require(
            keys(event, EVENT_FIELDS) and integer(event["attempt"], 1) and event["attempt"] == attempt,
            "attempt index or schema mismatch",
        )
        began, finished = timestamp(event["started"]), timestamp(event["finished"])
        require(last <= began <= finished < end, "attempt outside time bound or out of order")
        last = finished
        while queue and (began - queue[0]).total_seconds() >= 60:
            queue.popleft()
        queue.append(began)
        require(len(queue) <= approval["rpm"], "rate limit exceeded")
        key = (job["id"], job["repeat"])
        if model != "luna":
            require(results["luna"][key]["status"] == "ok", "missing valid premium pair")
        estimate, trace, settled = audit_attempt(event, job, approval["run"], receipts)
        require(seen_models.setdefault(model, event["model"]) == event["model"], "model revision changed")
        status = event["status"]
        totals["requests"] += 1
        totals["retries"] += attempt > 1
        totals["successes" if status in ("success", "meter_error") else "failures"] += 1
        totals["estimated"] += estimate
        totals["trace"] += trace or 0
        totals["untraced"] += trace is None
        totals["settled"] += settled or 0
        totals["unsettled"] += settled is None
        for field in ("input", "cached", "output"):
            totals[field] += event[field]
        require(totals["estimated"] <= nanodollars(plan["worst_case_usd"]), "reservation exceeded")
        ok = status == "success" and valid(event["prediction"])
        result = {
            "status": "ok" if ok else ("invalid" if status == "success" else "failed"),
            "prediction": event["prediction"] if ok else None,
            "latency_ms": (finished - began).total_seconds() * 1000,
            "settled_usd": event["settled_usd"],
        }
        results.setdefault(model, {})[key] = result
        # Never retain arbitrary provider prose or a raw request ID.
        ledger.append(
            {
                **event,
                "prediction": result["prediction"],
                "response_sha256": digest(event["prediction"]),
                "trace_estimate_usd": None if trace is None else trace / NANO,
                "token_estimate_usd": estimate / NANO,
                "evaluation_only": True,
            }
        )
        if status in ("rate_limit", "failure", "meter_error"):
            stopped = status
        elif status == "unbilled_failure" and attempt <= job["retries"]:
            attempt += 1
        else:
            idx += 1
            attempt = 1
    scheduled = {j["model"] for j in jobs}
    for model in scheduled:
        results.setdefault(model, {})
    unique = {r["id"] for r in ledger}
    repeated = {r["id"] for r in ledger if r["repeat"] != "primary"}
    completed = idx == len(jobs) and all(
        r["status"] == "ok" for rows in results.values() for r in rows.values()
    )
    summary = {
        **policy_summary(),
        "status": stopped or ("completed" if completed else "partial"),
        "scheduled_unique": len({j["id"] for j in jobs}),
        "requested_unique": len(unique),
        "repeated_unique": len(repeated),
        "repeat_attempts": sum(r["repeat"] != "primary" for r in ledger),
        "completed_unique": len({r["id"] for r in ledger if r["prediction"] is not None}),
        "remaining_jobs": len(jobs) - idx,
        "scheduled_jobs": len(jobs),
        "requests": totals["requests"],
        "retries": totals["retries"],
        "successes": totals["successes"],
        "failures": totals["failures"],
        "input_including_cached": totals["input"],
        "cached": totals["cached"],
        "output_including_reasoning": totals["output"],
        "token_estimate_usd": totals["estimated"] / NANO,
        "langfuse_usd": None if totals["untraced"] or not receipts else totals["trace"] / NANO,
        "verified_trace_subtotal_usd": totals["trace"] / NANO,
        "missing_traces": totals["untraced"],
        "settled_usd": None if totals["unsettled"] or not ledger else totals["settled"] / NANO,
        "settled_subtotal_usd": totals["settled"] / NANO,
        "unsettled_requests": totals["unsettled"],
        "worst_case_usd": plan["worst_case_usd"],
        "retain_reservation": bool(stopped or totals["unsettled"] or idx < len(jobs)),
        "models": {
            m: dict(model=seen_models.get(m), effort=next(j["effort"] for j in jobs if j["model"] == m))
            for m in sorted(scheduled)
        },
    }
    return results, ledger, summary
