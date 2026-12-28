"""Offline runs, immutable receipts and blinded, separately supplied human decisions."""

import os
import platform
import resource
import secrets
import sys
import time
from datetime import datetime, timezone
from hashlib import sha256

from .budget import policy_summary, preflight
from .classifiers import Lexical, MiniLM, Rules, valid
from .common import (
    append_row,
    digest,
    disk_gate,
    fingerprint,
    footprint,
    keys,
    number,
    output_dir,
    read_json,
    read_rows,
    require,
    slug,
    sync,
    write_json,
)
from .intake import FIXTURES, freeze
from .metrics import evaluate
from .receipts import reconcile

NO_CALLS = {
    "status": "not_run",
    "requests": 0,
    "retries": 0,
    "successes": 0,
    "failures": 0,
    "input_including_cached": 0,
    "cached": 0,
    "output_including_reasoning": 0,
    "token_estimate_usd": 0,
    "langfuse_usd": None,
    "missing_traces": 0,
    "settled_usd": None,
    "unsettled_requests": 0,
    **policy_summary(),
    "request_commitment_usd": 0,
    "models": {},
    "provider_spend_in_this_process_usd": 0,
}


def checksum(path):
    hasher = sha256()
    with path.open("rb") as data:
        for chunk in iter(lambda: data.read(1 << 20), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def seal(folder, storage):
    """Last file is a completion marker. Measure again after writing the index."""
    write_json(folder / "storage.json", storage)
    index = {p.name: checksum(p) for p in sorted(folder.iterdir())}
    pending = folder / ".pending"
    write_json(pending, index)
    actual = footprint(folder)
    require(
        actual["allocated_bytes"] <= storage["required_bytes"]
        and actual["free_bytes"] >= storage["required_bytes"] // 5,
        "storage allowance exhausted",
    )
    pending.rename(folder / "checksums.json")
    return footprint(folder)


def verify(folder):
    require(not (folder / "checksums.json").is_symlink(), "invalid completion marker")
    index = read_json(folder / "checksums.json")
    require(
        isinstance(index, dict)
        and "storage.json" in index
        and set(index) == {p.name for p in folder.iterdir()} - {"checksums.json"},
        "incomplete evidence index",
    )
    for name, expected in index.items():
        path = folder / name
        require(
            not path.is_symlink() and path.is_file() and checksum(path) == expected,
            "evidence checksum mismatch",
        )
    return {"verified_files": len(index), "footprint": footprint(folder)}


def frozen(path):
    verify(path)
    manifest = read_json(path / "manifest.json")
    require(
        manifest["snapshot"] == digest({k: v for k, v in manifest.items() if k != "snapshot"})
        and manifest["code_sha256"] == fingerprint(),
        "snapshot or software changed",
    )
    return manifest


def intake_file(path, out, limit):
    storage = disk_gate(out.parent, limit, path.stat().st_size)
    manifest, _ = freeze(read_json(path), limit)
    folder = output_dir(out)
    write_json(folder / "manifest.json", manifest)
    gate = preflight(manifest)
    write_json(folder / "preflight.json", gate)
    return {"intake": manifest["summary"], "preflight": gate, "footprint": seal(folder, storage)}


def make_plan(freeze_dir, approval_path, out):
    manifest = frozen(freeze_dir)
    limit = read_json(freeze_dir / "storage.json")["case_limit"]
    storage = disk_gate(out.parent, limit)
    plan = preflight(manifest, read_json(approval_path) if approval_path else None)
    require(plan.get("max_attempts", 0) <= limit, "plan exceeds frozen capacity")
    folder = output_dir(out)
    write_json(folder / "preflight.json", plan)
    return {"preflight": plan, "footprint": seal(folder, storage)}


def cpu_runs(cases, lexical, minilm, folder):
    constructors = {"rules": Rules}
    if lexical:
        constructors["lexical"] = Lexical
    if minilm:
        constructors["minilm"] = lambda: MiniLM(minilm)
    by_model, models = {}, {}
    with (folder / "journal.jsonl").open("xb") as journal:
        for name, create in constructors.items():
            start = time.perf_counter()
            classifier = create()
            init = time.perf_counter() - start
            rows = {}
            start = time.perf_counter()
            for case in cases:
                for rid in ("primary", *case["repeats"]):
                    before = time.perf_counter_ns()
                    pred = classifier(case["text"], case["context"])
                    latency = (time.perf_counter_ns() - before) / 1e6
                    require(valid(pred), "invalid local prediction")
                    # This is only the external API component. Local energy and labor remain unknown.
                    result = {"status": "ok", "prediction": pred, "latency_ms": latency, "settled_usd": 0}
                    rows[case["id"], rid] = result
                    append_row(journal, dict(model=name, id=case["id"], repeat=rid, **result))
                    if len(rows) % 250 == 0:
                        sync(journal)
                        disk_gate(folder, 0)
            sync(journal)
            elapsed = time.perf_counter() - start
            models[name] = {
                **classifier.identity,
                "init_seconds": init,
                "loop_seconds": elapsed,
                "predictions": len(rows),
                "examples_per_second": len(rows) / elapsed if rows and elapsed else None,
            }
            by_model[name] = rows
    return by_model, models


def write_responses(folder, by_model):
    blinded = []
    with (folder / "responses.jsonl").open("xb") as output:
        for model, results in by_model.items():
            for (case_id, rid), result in results.items():
                ticket = None
                if rid == "primary" and result["status"] == "ok":
                    ticket = secrets.token_hex(16)
                    blinded.append(dict(ticket=ticket, id=case_id, prediction=result["prediction"]))
                append_row(output, dict(model=model, id=case_id, repeat=rid, ticket=ticket, **result))
        sync(output)
    secrets.SystemRandom().shuffle(blinded)
    with (folder / "blind.jsonl").open("xb") as output:
        for record in blinded:
            append_row(output, record)
        sync(output)


def execute(source, freeze_dir, out, lexical=False, minilm=None, replay=None):
    start = datetime.now(timezone.utc)
    cpu = time.process_time()
    manifest = frozen(freeze_dir)
    limit = read_json(freeze_dir / "storage.json")["case_limit"]
    storage = disk_gate(out.parent, limit, source.stat().st_size)
    check, cases = freeze(read_json(source), limit)
    require(check == manifest, "register differs from frozen evidence")
    require(
        not cases or manifest["purpose"] == FIXTURES or manifest["floor"] is not None,
        "preregister independent floor before exposing held-out cases",
    )
    provider, ledger, cost = {}, [], NO_CALLS
    if replay:
        approval, plan_dir, events = replay
        verify(plan_dir)
        plan = read_json(plan_dir / "preflight.json")
        require(plan.get("max_attempts", 0) <= limit, "replay exceeds frozen capacity")
        provider, ledger, cost = reconcile(manifest, read_json(approval), plan, read_rows(events))
    folder = output_dir(out)
    write_json(folder / "manifest.json", manifest)
    by_model, models = cpu_runs(cases, lexical, minilm, folder)
    by_model.update(provider)
    models.update(cost["models"])
    with (folder / "evaluation-only.jsonl").open("xb") as stream:
        for row in ledger:
            append_row(stream, row)
        sync(stream)
    write_json(folder / "cost.json", cost)
    write_responses(folder, by_model)
    metrics = evaluate(manifest, cases, by_model)
    write_json(folder / "metrics.json", metrics)
    stop = datetime.now(timezone.utc)
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    details = {
        "snapshot": manifest["snapshot"],
        "purpose": manifest["purpose"],
        "evaluation_only": True,
        "started_utc": start.isoformat(),
        "finished_utc": stop.isoformat(),
        "wall_seconds": (stop - start).total_seconds(),
        "process_cpu_seconds": time.process_time() - cpu,
        "peak_process_rss_bytes": peak if sys.platform == "darwin" else peak * 1024,
        "host": {
            "architecture": platform.machine(),
            "os": platform.system(),
            "python": platform.python_version(),
            "logical_cpus": os.cpu_count(),
            "energy_kwh": None,
        },
        "models": models,
        "independent_review": "pending" if cases else "no_cases",
        "decisions": {k: v["decision"] for k, v in metrics.items()},
    }
    write_json(folder / "run.json", details)
    return {
        "snapshot": manifest["snapshot"],
        "purpose": manifest["purpose"],
        "decisions": details["decisions"],
        "requests": cost["requests"],
        "footprint": seal(folder, storage),
    }


def with_reviews(folder, reviews, out):
    manifest = frozen(folder)
    storage = disk_gate(out.parent, read_json(folder / "storage.json")["case_limit"])
    models = {name: {} for name in read_json(folder / "run.json")["models"]}
    tickets = {}
    for row in read_rows(folder / "responses.jsonl"):
        target = models[row["model"]]
        key = row["id"], row["repeat"]
        require(key not in target, "duplicate response record")
        target[key] = row
        if row["ticket"]:
            require(row["ticket"] not in tickets, "duplicate review ticket")
            tickets[row["ticket"]] = row
    n = 0
    for record in read_rows(reviews):
        require(
            keys(
                record,
                "ticket reviewer_a reviewer_b accept_a accept_b accepted adjudicator correction_minutes",
            )
            and slug(record["ticket"])
            and record["ticket"] in tickets,
            "unknown or repeated review ticket",
        )
        reviewers = record["reviewer_a"], record["reviewer_b"]
        require(
            all(map(slug, reviewers))
            and reviewers[0] != reviewers[1]
            and all(type(record[k]) is bool for k in ("accept_a", "accept_b", "accepted"))
            and number(record["correction_minutes"])
            and record["correction_minutes"] >= 0,
            "invalid blind review",
        )
        if record["accept_a"] == record["accept_b"]:
            require(
                record["accepted"] == record["accept_a"] and record["adjudicator"] is None,
                "consensus mismatch",
            )
        else:
            require(
                slug(record["adjudicator"]) and record["adjudicator"] not in reviewers,
                "disagreement requires separate adjudication",
            )
        tickets.pop(record["ticket"])["review"] = record
        n += 1
    metrics = evaluate(manifest, manifest["accepted"], models)
    review = {
        "snapshot": manifest["snapshot"],
        "responses_sha256": checksum(folder / "responses.jsonl"),
        "review_sha256": checksum(reviews),
        "reviewed": n,
        "pending": len(tickets),
        "decisions": {k: v["decision"] for k, v in metrics.items()},
    }
    target = output_dir(out)
    write_json(target / "review.json", review)
    write_json(target / "metrics.json", metrics)
    return {"review": review, "footprint": seal(target, storage)}
