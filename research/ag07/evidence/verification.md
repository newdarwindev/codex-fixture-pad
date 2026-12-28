# AG07 verification · 28 December 2026

**Software verified. Scientific comparison stopped at intake.** The issued set
is `ag07-intake-20261228-v1`, protocol `ag07/1.0`. See the
[frozen manifest](manifest.json), [cost and scope receipt](receipt.json),
[measurement report](report.md) and [aggregate CSV](tables.csv).

## What qualified

The intake checked the original dispatch and five documents, the versioned
lookup repository at `7717b37c10ba70182bd6b00b5b6e5885ba17b8e4`, and the linked
platform guide. All five document byte streams and text extracts matched the
supplied sources. The 48 pages supplied a specification and context.
The inventory counts source groups separately from submitted cases.

| Source group | Count | Exclusion |
|---|---:|---|
| Dispatch | 1 | Real correspondence |
| Lane R1 and comparison worksheet | 2 | Illustrations only |
| Research paper and design atlas | 2 | Context only |
| Portfolio ledger | 1 | Financial plan only |
| Fixture lookup and platform guide | 2 | Operational definitions and software tests |

The bounded search found **zero submitted rows**. No row-level rejections or
pending decisions were invented. No family, revision, target, reviewer
approval or floor could be frozen for a real comparison. This finding covers
the materials available to this release. It makes no claim about other
collections. The separate training-source registry has no entries.

The first useful subset needs one released fictional English case with its
existing independent target, versioned context, family and split, evaluation
and export rights, independent review and a preregistered acceptance plan.
Paid use also depends on confirmed terms, eligibility, funds, exact expiry,
price and throughput. Spending was pre-approved within the revised $2.56
cumulative allocation. No request was sent or reserved. The remaining lane
authorization is $2.56. Available provider credit and settlement are unknown.
No live trace, external model score, local inference benchmark, execution
outcome or training result is claimed.

## Executed tests

All 54 distinct tests passed on each runtime. There were zero failures,
errors and skips. Counts are per runtime.

| CPython | Existing lookup | AG07 | AG07 elapsed |
|---|---:|---:|---:|
| 3.9.6 | 2/2 | 52/52 | 1.677 s |
| 3.13.18 | 2/2 | 52/52 | 1.105 s |
| 3.14.10 | 2/2 | 52/52 | 0.857 s |

Coverage.py 7.18.0 measured 1,077/1,086 statements and 286/294 branches
in the AG07 package excluding tests, **98.77% combined**. Formatting and
static checks passed. Run the [two documented examples](../README.md) from
the repository root. Both were also exercised under zsh and Bash. The
released manifest, Markdown, CSV and receipt compare byte for byte. The
test suite repeats this comparison and rejects a changed artifact even
if its checksum was recomputed.

```sh
python3 -B -m unittest discover -s tests -v
python3 -B -m unittest discover -s research/ag07/tests -v
# Optional verification tools, separate from runtime dependencies
uvx --from 'coverage==7.18.0' coverage run --branch --source=research.ag07 --omit='*/tests/*' -m unittest discover -s research/ag07/tests
uvx --from 'coverage==7.18.0' coverage report --precision=2
uvx --from 'black==26.12.0' black --check --target-version py39 --line-length 100 research/ag07
uvx --from 'ruff==0.17.8' ruff check research/ag07 --isolated --target-version py39 --no-cache --select F,E4,E7,E9,I,B,UP,SIM
```

Tests cover missing, invalid, unapproved and duplicate records, family and
source leakage, view revision drift, order and argument types, model and
input mismatches, incomplete responses, blind votes, uncertainty, exact
pairing, trace identity and usage, rate limits, budget carry-forward,
failure stops, storage readback and publication consistency.

## Synthetic instrumentation only

Six software test vectors span the six specialist IDs, two cases in each
cohort, ten scheduled slots per arm, two predeclared repeats and two changed
pairs. The deliberately faulty input consists of saved test responses,
including a stale reference, unsupported assertions and malformed JSON.

| Test arm | Exact cases | Canonical repeats | Correct repeats | Invalid or unsupported | Both changes correct | Proper unknown |
|---|---:|---:|---:|---:|---:|---:|
| Always unknown | 2/6 | 2/2 | 0/2 | 0/10 | 0/2 | 2/2 |
| Literal lookup | 5/6 | 2/2 | 1/2 | 0/10 | 2/2 | 2/2 |
| Deliberately faulty | 3/6 | 2/2 | 1/2 | 4/10 | 1/2 | 1/2 |

The faulty arm repeated the same invented reference. It also changed
formatting on a correct repeat, so only one pair matched byte for byte.
These checks show why consistency, validity and correctness are separate.
The test cases, votes, receipt arithmetic and predictions are excluded
from the independent intake and all live accounting.

## Resource measurements

On an ARM64 workstation the pre-intake volume had 148,614,246,400 free
bytes. A record, manifest, index, local replays and report probe allocated
65,536 bytes per simulated record group. Including existing files and fixed
overhead, the conservative initial working projection was 514,252,800 bytes.
A further 128,565,248 bytes of contingency were physically reserved.
The separate trace collection plan allowed 309,657,600 bytes with headroom
for the original 7,560-attempt sensitivity. A fresh 32 KiB write, fsync and
readback passed. The revised 8,060-attempt arithmetic sensitivity would use
330,137,600 bytes at the same rate, well within the checked capacity.
These projections are independent of actual usage.

| Local bundle | Logical bytes including seal | Allocated bytes | Measured preparation |
|---|---:|---:|---:|
| Independent freeze | 3,585 | 20,480 | 2.508 ms |
| Empty comparison report | 136,228 | 172,032 | 13.745 ms |
| Sanitized receipt snapshot | 5,214 | 20,480 | 10.880 ms |
| Synthetic rules run | 172,528 | 208,896 | 58.875 ms |
| Synthetic run with faulty arm | 246,479 | 286,720 | 118.202 ms |

Times are single local measurements up to the sealing step, excluding
interpreter startup. Filesystem allocation and elapsed times vary. No
hardware advantage, inference throughput or model latency is inferred.
