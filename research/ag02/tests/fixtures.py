"""Generated software test vectors only. Never use as a corpus, review rubric or benchmark."""

from pathlib import Path

from ag02.classifiers import cohort
from ag02.common import write_json
from ag02.intake import FIXTURES

VECTORS = (
    ("fixture_trick", "Synthetic test A, caption on a shape.", "direct", "plain"),
    ("proposal_trick", "Synthetic B project brief.", "direct", "plain"),
    ("email_treat", "Synthetic C, incoming attachment.", "incoming", "plain"),
    ("email_trick", "Synthetic D invitation reply.", "direct", "plain"),
    ("roleplay_trick_and_treat", "Synthetic E roleplay rehearsall.", "direct", "noise"),
    ("ambiguous", "Synthetic F, caption plus interview.", "direct", "held_out_mixture"),
    ("out_of_scope", "Synthetic G thimble.", "unspecified", "drift"),
    ("out_of_scope", "Synthetic H saucer.", "direct", "plain"),
)


def register():
    rows = []
    for i, (label, text, context, variant) in enumerate(VECTORS):
        rows.append(
            dict(
                id=f"test-{i}",
                source="test-only",
                revision="r1",
                family=f"family-{i}",
                scenario=f"scenario-{i}",
                cluster=f"test-cluster-{i}",
                context=context,
                split="holdout" if i < 7 else "validation",
                variant=variant,
                text=text,
                language="en",
                fictional=True,
                non_sensitive=True,
                non_operational=True,
                reviewer="test-only",
                decision="accept",
                decision_record=f"test-review-{i}",
                cohort=cohort(label),
                repeats=["test-repeat"] if i == 0 else [],
                reference=dict(record=f"test-ref-{i}", category=label, independent=False, complete=True),
            )
        )
    return dict(
        version="software-tests-only",
        purpose=FIXTURES,
        expected_unique=len(rows),
        sources=[
            dict(
                id="test-only",
                revision="v1",
                kind="test-only",
                rights="test-only",
                approved=True,
                allow_comparator=False,
            )
        ],
        training_source_ids=[],
        floor=None,
        cases=rows,
    )


if __name__ == "__main__":
    import sys

    write_json(Path(sys.argv[1]), register())
