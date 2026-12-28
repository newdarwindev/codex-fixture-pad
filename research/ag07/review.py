"""Blinded review packets and independent, version-bound ratings."""

import secrets

from .common import digest, integer, keys, require
from .intake import schedule


def make_codes(responses):
    # Random order and opaque tokens keep evaluator identity out of the review packet.
    return {
        secrets.token_hex(16): [r["comparator"], r["task"]]
        for r in responses
        if r["outcome"] == "ok"
    }


def packet(manifest, responses, codes):
    tasks = {t["task"]: t for t in schedule(manifest)}
    cases = {c["case_id"]: c for c in manifest["cases"]}
    outputs = {(r["comparator"], r["task"]): r["text"] for r in responses if r["outcome"] == "ok"}
    require(
        len(codes) == len(outputs) and {tuple(key) for key in codes.values()} == outputs.keys(),
        "review_key_mismatch",
    )
    entries = []
    for review_id, pair in sorted(codes.items()):
        task = tasks[pair[1]]
        case = cases[task["case_id"]]
        slot = 0 if case["cohort"] == "stable" else task["slot"]
        entries.append(
            dict(
                review_id=review_id,
                input=task["payload"],
                reference=case["views"][slot]["gold"],
                response=outputs[tuple(pair)],
            )
        )
    return entries


def read_ratings(manifest, responses, codes, document):
    if document is None:
        return {}
    keys(document, "packet_sha256 rubric ratings")
    quality = manifest["quality"]
    require(quality and document["rubric"] == quality["rubric"], "no_matching_rubric")
    require(document["packet_sha256"] == digest(packet(manifest, responses, codes)), "wrong_packet")
    ratings = {}
    require(type(document["ratings"]) is list, "invalid_ratings")
    for vote in document["ratings"]:
        keys(vote, "review_id reviewer accept correction_seconds")
        require(
            vote["review_id"] in codes and vote["reviewer"] in quality["reviewers"],
            "unknown_reviewer_or_id",
        )
        require(type(vote["accept"]) is bool, "invalid_decision")
        integer(vote["correction_seconds"], 0, 86400)
        pair = tuple(codes[vote["review_id"]])
        per_task = ratings.setdefault(pair, {})
        require(vote["reviewer"] not in per_task, "duplicate_vote")
        per_task[vote["reviewer"]] = vote
    return {
        key: [votes[r] for r in quality["reviewers"] if r in votes]
        for key, votes in ratings.items()
    }
