"""Local evidence bundles. Always check storage before parsing case or response content."""

import json
import os
import platform
import shutil
import stat
import time
from contextlib import contextmanager

from .collection import COLLECTION_FILES, receipts
from .common import canonical, decode, digest, keys, now, require, sha
from .grant import capacity, check_plan
from .intake import blind_inputs, freeze, inventory, schedule, verify_manifest
from .report import report, table
from .review import make_codes, packet, read_ratings
from .score import compare, run_rules, validate_responses

MIB = 1024**2
MAX_FILE = 512 * MIB
FREEZE_FILES = {"manifest.json", "intake.json", "schedule.jsonl", "inputs.jsonl", "gate.json"}
RUN_FILES = FREEZE_FILES | {
    "responses.jsonl",
    "approval.json",
    "settlement.json",
    "review_key.json",
    "blind.jsonl",
    "ratings.json",
    "summary.json",
    "report.md",
    "tables.csv",
}


def _size(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_size <= MAX_FILE, "not_bounded_regular_file")
    return info.st_size


def _read(path):
    _size(path)
    return decode(path.read_bytes())


def _lines(path):
    _size(path)
    with path.open("rb") as stream:
        return [decode(line) for line in stream]


def _encode(filename, value):
    if filename.endswith(".jsonl"):
        return "".join(canonical(row) + "\n" for row in value).encode()
    if filename.endswith(".json"):
        return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    return value.encode()


def _write(path, data):
    require(len(data) <= MAX_FILE, "artifact_too_large")
    with path.open("xb") as stream:
        os.chmod(path, 0o600)
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def _usage(directory):
    entries = [p.lstat() for p in directory.iterdir()]
    return dict(
        logical_bytes=sum(s.st_size for s in entries),
        allocated_bytes=sum(getattr(s, "st_blocks", 0) * 512 for s in entries),
    )


def _seal(directory, resources):
    usage = _usage(directory)
    overhead_allowance = 64 * 1024
    resources.update(
        usage,
        seal_and_resource_allowance=overhead_allowance,
        free_after_payload=shutil.disk_usage(directory).free,
    )
    require(
        resources["free_after_payload"]
        >= max(resources["reserve_bytes"], usage["allocated_bytes"] // 4) + overhead_allowance,
        "lost_headroom",
    )
    _write(directory / "resources.json", _encode("resources.json", resources))
    files = {p.name: sha(p.read_bytes()) for p in directory.iterdir()}
    _write(directory / "checksums.json", _encode("checksums.json", files))


@contextmanager
def staging(target, inputs, stage):
    """Fail closed on unknown free space. Do not overwrite an earlier checkpoint."""
    start = time.perf_counter()
    size = sum(_size(p) for p in inputs if p is not None)
    free = shutil.disk_usage(target.parent).free
    # Account for the manifest, schedules, duplicate review packets, indexes and reports.
    # The original owner gate separately reserves the full expanded campaign.
    projection = 16 * MIB + 12 * size
    reserve = (projection + 3) // 4
    require(free >= projection + reserve, "insufficient_storage")
    target.mkdir(mode=0o700)
    try:
        metadata = dict(
            stage=stage,
            started=now(),
            storage_ready=True,
            input_file_bytes=size,
            free_before=free,
            projected_bytes=projection,
            reserve_bytes=reserve,
            hardware=platform.machine() or None,
            os=platform.system() or None,
            python=platform.python_version(),
            external_hardware=None,
        )
        yield
        metadata["elapsed_ms"] = round(1000 * (time.perf_counter() - start), 3)
        _seal(target, metadata)
    except BaseException:
        shutil.rmtree(target)
        raise


def _check_seal(directory, snapshot=False):
    require(directory.is_dir() and not directory.is_symlink(), "invalid_bundle")
    hashes = _read(directory / "checksums.json")
    expected = (RUN_FILES if "summary.json" in hashes else FREEZE_FILES) | {"resources.json"}
    if snapshot:
        expected = COLLECTION_FILES | {"resources.json"}
    require(
        set(hashes) == expected
        and {p.name for p in directory.iterdir()} == expected | {"checksums.json"},
        "unexpected_bundle_members",
    )
    for key in expected:
        path = directory / key
        _size(path)
        require(hashes[key] == sha(path.read_bytes()), "checksum_mismatch")
    receipt = _read(directory / "resources.json")
    require(
        receipt["storage_ready"] is True
        and receipt["free_before"] >= receipt["projected_bytes"] + receipt["reserve_bytes"],
        "storage_receipt_mismatch",
    )
    return "summary.json" in hashes


def _frozen_files(manifest):
    plan = schedule(manifest)
    return {
        "manifest.json": manifest,
        "intake.json": inventory(manifest),
        "schedule.jsonl": plan,
        "inputs.jsonl": blind_inputs(plan),
        "gate.json": check_plan(manifest, None, None),
    }


def _run_files(manifest, responses, codes, approval, settlement, ratings):
    votes = read_ratings(manifest, responses, codes, ratings)
    summary = compare(manifest, responses, approval, settlement, votes)
    entries = packet(manifest, responses, codes)
    summary["packet_sha256"] = digest(entries)
    return {
        "responses.jsonl": responses,
        "approval.json": approval,
        "settlement.json": settlement,
        "review_key.json": codes,
        "blind.jsonl": entries,
        "ratings.json": ratings,
        "summary.json": summary,
        "report.md": report(summary),
        "tables.csv": table(summary),
    }


def verify(directory, want_run=None):
    """Recompute from raw records. Checksums detect damage, not author identity."""
    is_run = _check_seal(directory)
    require(want_run is None or want_run == is_run, "wrong_bundle_type")
    manifest = _read(directory / "manifest.json")
    verify_manifest(manifest)
    expected = _frozen_files(manifest)
    if is_run:
        expected.update(
            _run_files(
                manifest,
                _lines(directory / "responses.jsonl"),
                _read(directory / "review_key.json"),
                _read(directory / "approval.json"),
                _read(directory / "settlement.json"),
                _read(directory / "ratings.json"),
            )
        )
    for filename, value in expected.items():
        require(
            (directory / filename).read_bytes() == _encode(filename, value),
            "derived_record_mismatch",
        )
    return expected


def _save(directory, files):
    for filename, value in files.items():
        _write(directory / filename, _encode(filename, value))


def intake(source, target):
    with staging(target, [source], "freeze"):
        data = _read(source)
        manifest = freeze(data)
        capacity(manifest)
        _save(target, _frozen_files(manifest))
    return inventory(manifest)


def preflight(directory, approval):
    manifest = verify(directory, False)["manifest.json"]
    return check_plan(manifest, _read(approval) if approval else None, now())


def run(directory, target, submission=None):
    sources = list(directory.iterdir()) + [submission]
    with staging(target, sources, "run"):
        files = verify(directory, False)
        manifest, plan = files["manifest.json"], files["schedule.jsonl"]
        extra, approval, settlement = [], None, None
        if submission:
            data = _read(submission)
            keys(data, "set_id responses approval settlement")
            require(data["set_id"] == manifest["set_id"], "submission_set_mismatch")
            extra, approval, settlement = data["responses"], data["approval"], data["settlement"]
            validate_responses(manifest, extra, plan, False)
            require(
                approval is None or any(r["started"] is not None for r in extra), "unused_approval"
            )
        responses = run_rules(plan) + extra
        files.update(
            _run_files(manifest, responses, make_codes(responses), approval, settlement, None)
        )
        _save(target, files)
    return files["summary.json"]["intake"]


def review(directory, source, target):
    with staging(target, [*directory.iterdir(), source], "review"):
        files = verify(directory, True)
        require(files["ratings.json"] is None, "already_reviewed")
        ratings = _read(source)
        require(ratings is not None, "missing_ratings")
        files.update(
            _run_files(
                files["manifest.json"],
                files["responses.jsonl"],
                files["review_key.json"],
                files["approval.json"],
                files["settlement.json"],
                ratings,
            )
        )
        _save(target, files)
    return files["summary.json"]["intake"]


def collect(directory, target):
    """Export to a fresh private directory and verify the persisted bytes."""
    with staging(target, list(directory.iterdir()), "collect"):
        records = receipts(verify(directory, True))
        _save(target, records)
        require(_usage(target)["allocated_bytes"] + 64 * 1024 <= 7560 * 32768, "collection_limit")
    _check_seal(target, snapshot=True)
    for filename, value in records.items():
        require((target / filename).read_bytes() == _encode(filename, value), "collection_readback")
    return records["progress.json"]
