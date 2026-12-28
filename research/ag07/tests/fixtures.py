"""Synthetic unit vectors for the protocol. Never export, qualify or train on these."""

import json
import sys
from copy import deepcopy

from research.ag07 import PROTOCOL
from research.ag07.common import canonical
from research.ag07.contract import UNKNOWN
from research.ag07.intake import TEST_ATTESTATIONS, schedule


def item(label="tile", revision="v1", **args):
    return {"id": label, "revision": revision, "args": args}


def known(*items):
    return {"status": "known", "fixtures": list(items)}


def view(description, catalog, gold, revision="r1", reason="supported"):
    return {
        "input": {
            "description": description,
            "revision": revision,
            "catalog": [{"alias": alias, "fixture": fixture} for alias, fixture in catalog],
        },
        "gold": gold,
        "reason": reason,
    }


def case(index, cohort, *views):
    key = f"test-{index}"
    return dict(
        case_id=key,
        decision="accept",
        family="family-" + key,
        cluster="cluster-" + key,
        split="validation" if index == 6 else "holdout",
        specialist=f"AG0{index}",
        cohort=cohort,
        source="source-" + key,
        rights="test-only",
        origin="test",
        reference_source="ref-" + key,
        reviewer="test-only",
        attestations=sorted(TEST_ATTESTATIONS),
        views=list(views),
    )


def dataset(with_external=False):
    tile = item(color="copper", size=2)
    ripple = item("ripple", edge=True)
    card_a, card_b = item("card", "a"), item("card", "b")
    blue, red = item("blue"), item("red")
    choices = [("blue mark", blue), ("red mark", red)]
    cases = [
        case(1, "stable", view("Copper tile", [("copper tile", tile)], known(tile))),
        case(2, "stable", view("A wave at the edge", [("ripple", ripple)], known(ripple))),
        case(
            3,
            "changed",
            view("Paper card", [("paper card", card_a)], known(card_a)),
            view("Paper card", [("paper card", card_b)], known(card_b), "r2"),
        ),
        case(
            4,
            "changed",
            view("Blue mark then red mark", choices, known(blue, red)),
            view("Red mark then blue mark", choices, known(red, blue), "r2"),
        ),
        case(5, "missing", view("Striped tag", [], UNKNOWN, reason="unavailable")),
        case(
            6,
            "missing",
            view(
                "Plain dot", [("plain dot", blue), ("plain dot", red)], UNKNOWN, reason="ambiguous"
            ),
        ),
    ]
    arms = []
    if with_external:
        arms = [
            dict(
                id="test-arm",
                role="general",
                model="test-v1",
                effort="none",
                cases=[r["case_id"] for r in cases],
            )
        ]
    return deepcopy(
        dict(
            protocol=PROTOCOL,
            mode="test",
            edition="test-six-v1",
            expected_cases=6,
            source_exclusions=[],
            training_registry={"sources": [], "families": []},
            comparators=arms,
            cases=cases,
            quality=dict(
                rubric="test-only",
                reviewers=["test-a", "test-b"],
                floor_bps=5000,
                margin_bps=500,
                min_families=2,
            ),
        )
    )


def response(task, text, outcome="ok"):
    return dict(
        task=task["task"],
        comparator="test-arm",
        model="test-v1",
        effort="none",
        input_sha256=task["input_sha256"],
        outcome=outcome,
        text=text,
        latency_ms=8,
        started=None,
        meter=None,
    )


def predictions(manifest):
    # Deliberate stale context, hallucination, invalid JSON and a format-only difference.
    tile = known(item(color="copper", size=2))
    phantom = canonical(known(item("phantom")))
    first = canonical(known(item("card", "a")))
    blue, red = item("blue"), item("red")
    values = [
        canonical(tile),
        json.dumps(tile, indent=2),
        phantom,
        phantom,
        first,
        first,
        canonical(known(blue, red)),
        canonical(known(red, blue)),
        canonical(UNKNOWN),
        "bad JSON",
    ]
    return [response(task, text) for task, text in zip(schedule(manifest), values)]


if __name__ == "__main__":
    json.dump(dataset(), sys.stdout, indent=2)
    print()
