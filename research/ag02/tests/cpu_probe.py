"""Repeatable MiniLM CPU timing for test fixtures only, never independent evidence."""

import argparse
import hashlib
import platform
import statistics
import time
from pathlib import Path

from fixtures import register

from ag02.classifiers import MiniLM, valid
from ag02.common import canonical, digest, require
from ag02.intake import FIXTURES

START = time.perf_counter()


def probe(directory, rounds):
    tests = register()
    require(tests["purpose"] == FIXTURES, "only built-in synthetic tests allowed")
    inputs = [(row["text"], row["context"]) for row in tests["cases"]]
    init = time.perf_counter()
    model = MiniLM(directory)
    loaded = time.perf_counter()
    require(model.identity["backend"] == ["CPUExecutionProvider"], "CPU-only test")
    inputs_hash = digest(inputs)

    def run():
        return [model(text, context) for text, context in inputs]

    first = run()
    first_done = time.perf_counter()
    require(all(valid(p) for p in first), "invalid test contract")
    times = []
    for _ in range(rounds):
        t0 = time.perf_counter()
        repeated = run()
        times.append(time.perf_counter() - t0)
        require(first == repeated, "unstable CPU inference")
    return {
        "purpose": FIXTURES,
        "input_sha256": inputs_hash,
        "model": model.identity,
        "probe_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "runtime": [platform.system(), platform.machine(), platform.python_version()],
        "batch": 1,
        "threads": 1,
        "quantization": "none (FP32)",
        "decoding": "none",
        "cases": len(inputs),
        "warm_rounds": rounds,
        "valid_repeats": len(inputs) * rounds,
        "init_seconds": loaded - init,
        "first_pass_seconds": first_done - loaded,
        "startup_through_first_seconds": first_done - START,
        "warm_total_seconds": sum(times),
        "median_warm_pass_seconds": statistics.median(times),
        "warm_cases_per_second": len(inputs) * rounds / sum(times),
        "categories": [row["category"] for row in first],
        "states": [row["state"] for row in first],
        "confidence": [row["confidence"] for row in first],
        "fixture_contract_matches": sum(
            row["reference"]["category"] == pred["category"] for pred, row in zip(first, tests["cases"])
        ),
        "independent_cases": 0,
        "provider_calls": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("model_dir", type=Path)
    parser.add_argument("--rounds", type=int, default=20)
    options = parser.parse_args()
    require(options.rounds > 0, "rounds must be positive")
    print(canonical(probe(options.model_dir, options.rounds)))
