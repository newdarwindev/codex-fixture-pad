"""Allowlisted offline collection exports. No input text, output text or raw request IDs."""

from .common import digest, require, sha
from .grant import TIERS

COLLECTION_FILES = {
    "traces.jsonl",
    "responses.jsonl",
    "receipt-index.jsonl",
    "exclusions.jsonl",
    "progress.json",
    "provenance.json",
}


def receipts(files):
    """Derive a per-run snapshot only after bundle verification."""
    manifest = files["manifest.json"]
    require(manifest["mode"] == "independent", "test_collection_forbidden")
    records = files["responses.jsonl"]
    summary = files["summary.json"]
    arms = {a["id"]: a for a in manifest["comparators"] if a["role"] in TIERS}
    failures = {(e["comparator"], e["task"]): e["error"] for e in summary["errors"]}
    traces, evidence, index = _provider_rows(arms, records, failures)
    exclusions = []
    for item in manifest["source_exclusions"]:
        exclusions.append(
            {
                "unit": "source_group",
                "id_sha256": digest(item["source"]),
                "reason": item["reason"],
                "decision": item["owner_decision"],
            }
        )
    for item in manifest["exclusions"]:
        exclusions.append(
            {
                "unit": "case",
                "id_sha256": digest(item["case_id"]),
                "reason": item["reason"],
                "status": item["status"],
                "decision": item["decision"],
            }
        )
    require(
        len(index) == summary["ledger"]["successful"]
        and len(evidence) == summary["ledger"]["requested"],
        "receipt_count_mismatch",
    )
    return {
        "traces.jsonl": traces,
        "responses.jsonl": evidence,
        "receipt-index.jsonl": index,
        "exclusions.jsonl": exclusions,
        "progress.json": {
            "worker": 7,
            "gate": files["gate.json"]["reason"] if not evidence else None,
            "intake": summary["intake"],
            "ledger": summary["ledger"],
        },
        "provenance.json": {
            "protocol": manifest["protocol"],
            "set_id": manifest["set_id"],
            "response_records_sha256": digest(records),
            "summary_sha256": digest(summary),
        },
    }


def _provider_rows(arms, records, failures):
    traces, evidence, index = [], [], []
    for record in records:
        cid = record["comparator"]
        if cid not in arms:
            continue
        text = record["text"]
        response = {
            "task": record["task"],
            "role": arms[cid]["role"],
            "input_sha256": record["input_sha256"],
            "response_sha256": None if text is None else sha(text.encode()),
            "outcome": record["outcome"],
            "started": record["started"],
            "latency_ms": record["latency_ms"],
            "model": record["model"],
            "effort": record["effort"],
            "score": failures.get((cid, record["task"]), "correct"),
        }
        evidence.append(response)
        if record["outcome"] == "ok":
            meter = record["meter"]
            traces.append(
                {
                    k: meter[k]
                    for k in (
                        "trace",
                        "observation",
                        "session",
                        "usage",
                        "langfuse_usd",
                        "environment",
                    )
                }
            )
            index.append(
                {
                    "receipt": meter["receipt"],
                    "response_line": len(evidence),
                    "trace_line": len(traces),
                }
            )
    return traces, evidence, index
