"""Small strict contracts shared by the offline commands."""

import hashlib
import json
import math
import os
import re
import shutil
import stat
from pathlib import Path

MAX_CASES = 111_100
MAX_RECORD = 32 * 1024
INDEX_RESERVE = 16 * 1024
FIXED_RESERVE = 256 * 1024**2
MAX_FILE = 256 * 1024**2


def require(condition, message):
    if not condition:
        raise ValueError(message)


def slug(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", value))


def integer(value, minimum=0, maximum=1_000_000):
    return type(value) is int and minimum <= value <= maximum


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def unit(value):
    return number(value) and 0 <= value <= 1


def keys(obj, fields):
    return isinstance(obj, dict) and obj.keys() == set(fields.split())


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def unique_keys(pairs):
    data = dict(pairs)
    require(len(data) == len(pairs), "duplicate JSON key")
    return data


def invalid_constant(_):
    raise ValueError("non-finite JSON number")


def parse(raw):
    return json.loads(raw, object_pairs_hook=unique_keys, parse_constant=invalid_constant)


def read_json(path):
    require(stat.S_ISREG(path.stat().st_mode) and path.stat().st_size <= MAX_FILE, "invalid file or size")
    with path.open("rb") as stream:
        raw = stream.read(MAX_FILE + 1)
    require(len(raw) <= MAX_FILE, "file exceeds bound")
    return parse(raw.decode("utf-8"))


def read_rows(path):
    require(stat.S_ISREG(path.stat().st_mode), "expected JSONL file")
    with path.open("rb") as stream:
        while True:
            line = stream.readline(MAX_RECORD + 1)
            if not line:
                return
            require(len(line) <= MAX_RECORD, "row exceeds storage bound")
            yield parse(line.decode("utf-8"))


def write_json(path, obj):
    with path.open("x", encoding="utf-8") as output:
        output.write(canonical(obj) + "\n")
        sync(output)


def output_dir(path):
    # Keep case-level output out of the checkout, including through symlinks.
    path = path.resolve()
    require(
        not any((p / ".git").exists() for p in (path, *path.parents)),
        "output must be outside version control",
    )
    path.mkdir(mode=0o700)
    return path


def disk_gate(parent, max_cases, input_bytes=0):
    require(integer(max_cases, 0, MAX_CASES), "invalid case limit")
    free = shutil.disk_usage(parent).free
    projected = FIXED_RESERVE + input_bytes + (MAX_RECORD + INDEX_RESERVE) * max_cases
    required = (projected * 5 + 3) // 4
    require(free >= required, "insufficient storage with reserve")
    return dict(
        free_bytes=free,
        required_bytes=required,
        case_limit=max_cases,
        record_bytes=MAX_RECORD,
        index_and_artifacts_bytes=INDEX_RESERVE,
        contingency_percent=25,
        retained_input_bytes=input_bytes,
    )


def footprint(path):
    entries = [path, *path.rglob("*")]
    return {
        "logical_bytes": sum(p.lstat().st_size for p in entries),
        "allocated_bytes": sum(p.lstat().st_blocks * 512 for p in entries),
        "entries": len(entries),
        "free_bytes": shutil.disk_usage(path).free,
    }


def fingerprint():
    files = sorted(Path(__file__).parent.glob("*.py"))
    return digest({p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files})


def append_row(stream, row):
    line = canonical(row).encode() + b"\n"
    require(len(line) <= MAX_RECORD, "row exceeds storage bound")
    stream.write(line)


def sync(stream):
    stream.flush()
    os.fsync(stream.fileno())
