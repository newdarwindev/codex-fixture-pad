# AG07 · Stable fixture interpretation

**Result for 28 December 2026** — No independent case rows qualified. The frozen
intake records eight excluded source groups and zero candidate submissions. All
three cohorts and all six specialist holdouts are empty. No paid or local-model
inference ran. The benchmark software and its negative controls were exercised
separately.

Read the [measurement report](evidence/report.md), [paper tables](evidence/tables.csv),
[receipt](evidence/receipt.json) and [verification record](evidence/verification.md).
The [protocol](PROTOCOL.md) defines the evidence contracts, denominators and limits.

AG07 asks three questions. Does a fixed description yield the same interpretation
twice? Does a changed description or catalog produce the *right* different answer?
Does the interpreter return an explicit unknown when evidence is insufficient?
An answer can repeat perfectly and still be wrong. This benchmark measures
descriptions across AG01–06. It cannot establish execution reliability.

## Reproduce the released intake

Run from the repository root using Python 3.9 or later. Only the standard library is
required. Use a fresh private directory on an approved volume. Every output path
must be new. Keep the generated bundles outside Git.

```sh
set -eu
umask 077
scratch="$(mktemp -d)"
python3 -B -m research.ag07 freeze research/ag07/evidence/intake.json "$scratch/frozen"
python3 -B -m research.ag07 verify "$scratch/frozen"
plan_exit=0
python3 -B -m research.ag07 plan "$scratch/frozen" || plan_exit=$?
test "$plan_exit" -eq 3
python3 -B -m research.ag07 run "$scratch/frozen" "$scratch/run"
python3 -B -m research.ag07 verify "$scratch/run"
python3 -B -m research.ag07 collect "$scratch/run" "$scratch/receipts"
cmp "$scratch/frozen/manifest.json" research/ag07/evidence/manifest.json
cmp "$scratch/run/report.md" research/ag07/evidence/report.md
cmp "$scratch/run/tables.csv" research/ag07/evidence/tables.csv
cmp "$scratch/receipts/progress.json" research/ag07/evidence/receipt.json
```

The expected stop in `plan` is `no_verified_cases` (exit 3). Exit 2 means invalid
evidence, a missing prerequisite value or a storage error. Exit 0 means the
requested offline operation completed. A successful check grants no permission
to perform a real action. The released report is deterministic. Resource receipts
include measurements of the current machine and will differ.

## Run the instrumentation

```sh
python3 -B -m unittest discover -s tests -v
python3 -B -m unittest discover -s research/ag07/tests -v
scratch="$(mktemp -d)"
python3 -B -m research.ag07.tests.fixtures > "$scratch/test.json"
python3 -B -m research.ag07 freeze "$scratch/test.json" "$scratch/test-set"
python3 -B -m research.ag07 run "$scratch/test-set" "$scratch/test-run"
python3 -B -m research.ag07 verify "$scratch/test-run"
cat "$scratch/test-run/report.md"
```

The six test-only vectors exercise ten slots. The abstention control should
match two cases, and the literal rule should match five. The test suite also
imports an intentionally faulty arm, checks incomplete submissions, applies
test votes and rejects test-to-collection export. None of these vectors or
scores contributes to the independent result.

## Use a new independent release

1. Verify volume space, overhead, rights, content review and family separation.
   Freeze the supplied manifest using `freeze INPUT OUTPUT`. Inspect
   `intake.json`, the exclusions in `manifest.json` and `schedule.jsonl`.
   An empty release stops comparison. A single useful eligible subset can be
   frozen without waiting for the rest of the portfolio.
2. For an authorized paid subset, check `plan FROZEN --approval EVIDENCE`.
   This records prerequisites only. The package has no provider client,
   credential handling, networking, controller access or tools. A separate
   approved comparison must bind its responses to the frozen tasks and
   reconcile each metered receipt before another request.
3. Use `run FROZEN RESULT --submission RESPONSES` for captured records. Without
   a submission, only the two built-in rules run. Keep all inputs, responses,
   records and review keys private. Give independent reviewers only
   `blind.jsonl` and their preregistered rubric.
4. Use `review RESULT RATINGS REVIEWED` to apply returned judgments into a new
   bundle. Use `verify REVIEWED` to validate hashes, recompute rules, rejoin
   responses and reproduce all scores, errors and tables. Use
   `collect REVIEWED SNAPSHOT` for a new sanitized, fsynced receipt directory.
5. Retain the original independent references separately. Publication requires
   manual aggregate review. All comparator responses and feedback remain
   evaluation-only. This package has no training or deployment path.

## Project boundary

The existing plug-in defines a versioned lookup vocabulary. Its live map and
command grammar are outside the evidence contract. This research package uses
a closed, revision-bound catalog of descriptive labels and typed arguments.
It never reads the device map, runs the fixture skill or forwards its strings.
The original lookup tests remain unchanged. No standalone AG07 model is trained.
