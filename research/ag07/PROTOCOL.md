# AG07 protocol 1.0

The unit is one reviewed fictional scenario. A case owns its views and scheduled
slots. A model receives only the frozen payload, never the case key, ordering
metadata, repeat ID, other response, reference or reviewer decision. Nothing
here performs a real fixture operation.

## 1. Evidence boundary and storage

An independent steward supplies the release, evidence of evaluation rights,
screened English descriptions, independent targets and duplicate review.
Checksums bind records to one edition. They cannot establish authorship,
rights, consent, blinding or the truth of attestations. Treat an uncertain
source as pending. Never ingest original correspondence, instructions for
operating a device, private data or training rows. API responses, prompts,
grades, error tags and rankings stay on the evaluation side.

Before intake measure the approved volume, allocation units, index and
checkpoint costs, and other retained artifacts. Keep at least 25% headroom.
The CLI checks free bytes before parsing the intake, estimates 16 MiB plus
12 times input bytes for working files, and checks again after writing. These
are local safeguards in addition to the volume-level campaign check. Stop
if space is unknown or insufficient. `resources.json` records measured payload
bytes, allocated blocks, an allowance for its own file and the seal, elapsed
time, architecture, OS and Python version. Latencies are distinct from these
bundle creation times.

Use UTF-8 JSON with no duplicate keys or non-finite constants. Identifiers
are opaque, 1–80 ASCII letters, digits, dots, hyphens or underscores, starting
with a letter or digit. Retain underlying rights records separately. Hash
canonical JSON with SHA-256 using sorted object keys, ASCII escaping and
compact separators. Array order is significant. Each bundle has a checksum
index. Preserve a trusted copy independently of the bundle.

## 2. Freeze

The released [empty intake](evidence/intake.json) illustrates the top-level
object. The [instrumentation builder](tests/fixtures.py) shows complete
test-mode shapes. Test records stay in their own namespace.

| Field | Meaning |
|---|---|
| `protocol`, `edition`, `mode` | Exactly `ag07/1.0`, immutable edition ID, and `independent` or `test`. Only tests use the `test-` prefix on editions and case IDs. |
| `expected_cases` | Expected unique count or null if unknown. Request capacity does not supply this number. |
| `training_registry` | Two arrays of disjointness metadata, `sources` and `families`. Never include training examples. |
| `source_exclusions` | Array of `source`, `reason` and `owner_decision` records. Use `exclude` or `pending`. Source counts are separate from candidate counts. |
| `quality` | Null when absent. Otherwise a frozen `rubric` ID, two distinct `reviewers`, `floor_bps`, `margin_bps` in basis points and `min_families` of at least two. Only an independent reviewer can establish these criteria. |
| `comparators` | Additional preregistered arms. Both built-in rules always use every eligible case. |
| `cases` | Evaluation records. A release can contain zero rows. |

A pending or rejected row needs only `case_id`, `decision` (`pending` or
`reject`) and a reason code. Excluded descriptions and references do not
enter the frozen set. Each accepted candidate needs exactly these fields.

| Case fields | Rule |
|---|---|
| `case_id`, `family`, `cluster` | Stable unique scenario, family and independently assigned near-duplicate cluster IDs. Group all revisions of one scenario into its views. |
| `specialist`, `split`, `cohort` | AG01 through AG06, `validation` or `holdout`, and one cohort from the table below. |
| `source`, `rights`, `reference_source`, `reviewer` | IDs for provenance, permission, reference and human review. A source ID tracks lineage across revisions. |
| `decision`, `origin` | `accept` and either `human` or `licensed` for independent material. Test mode requires `test` origin. |
| `attestations` | Independent records require `fictional_english`, `non_sensitive`, `non_operational`, `rights_verified`, `reference_complete`, `independent_reference`, `duplicate_reviewed`, `evaluation_only`. Include `provider_export` only for separately cleared provider scope. |
| `views` | Each view has `input`, `gold` and `reason`. The reference must already exist before comparison. |

| Cohort | Required views | Slots and target |
|---|---:|---|
| `stable` | 1 | Two identical payloads, distinct task keys, one repeat group and a known target. |
| `changed` | 2 | Before and after. Both revision and substantive context must change. The correct targets must differ. |
| `missing` | 1 | One explicit unknown. The reason is `missing`, `unavailable` or `ambiguous`. |

Each input has a `revision` ID, a plain `description` up to 2,048 characters
and a `catalog` of at most 32 entries. An entry has a short `alias` and
`fixture`. Each inert fixture has `id`, `revision` and an `args` object with
up to 12 typed values (bounded text, booleans or signed 32-bit integers).
The entire input is capped at 8 KiB in its canonical representation. The
payload adds the specialist and protocol. Known targets use the reason
`supported`. The output contract has exactly two forms.

```json
{"status":"unknown"}
```

```json
{"status":"known","fixtures":[{"id":"test-shape","revision":"r1","args":{"count":2}}]}
```

The second form illustrates syntax only. Every listed fixture, including all
typed arguments and its revision, must occur in the current catalog. Order
matters. A change may require abstention. Reordered object keys and whitespace
do not change a structured answer. Booleans and integers remain distinct.

Duplicate IDs, independently flagged near duplicates and identical normalized
contexts quarantine all implicated rows. Context matching folds Unicode case
and compatibility, tokenizes words and ignores catalog order. Shared families,
source lineages, reference lineages or normalized descriptions cannot cross
validation and holdout. Registered training sources and families are excluded.
The machine checks complement steward review of paraphrases, identities,
temporal leakage and acquisition history. The machine cannot discover all
semantic duplicates or prove that prose is safe.

A changed record, reference, split, review threshold or comparator plan requires
a new freeze. `set_id` commits to the accepted records, exclusions, registered
arms, quality plan and edition. `schedule.jsonl` retains slot identity and input
hashes. `inputs.jsonl` omits reference data and uses opaque task keys. Only its
`payload` field belongs in a comparison.

## 3. Comparators, limits and evidence

The `abstain-v1` control always returns unknown. The `literal-v1` rule
matches whole alias phrases in normalized text, preserves mention order and
abstains on overlapping or conflicting candidates, absent matches or explicit
uncertainty cues. It does not consult gold or the previous slot. Evaluate its
failures on paraphrases separately from failures of the catalog itself.

An additional arm has `id`, `role`, exact `model` revision, `effort` and
a nonempty `cases` array of approved case IDs. Use `general`, `specialist`
or `ablation` for externally captured offline comparisons. Compare a
specialist with and without the vocabulary on the same cases. For free-form
text use raw repeat agreement and independent ratings. A response outside the
structured contract still counts as invalid on the structured endpoint.
Predeclare any smaller subset before seeing outputs. A rule or candidate
must never see the other arm's responses.

The only permitted paid roles in this protocol are `luna` and `sol`. Use
one arm per tier, with its exact identifier or a dated snapshot. The prices
below are fixed R1 assumptions for planning. Confirm their applicability
before any paid comparison. The harness never transmits a request.

| Role | Model | Effort | Input / output limit | USD per million in / out | Maximum per attempt |
|---|---|---|---:|---:|---:|
| Luna | gpt-6-luna | none or low | 1,000 / 400 | 0.10 / 0.50 | 0.0003 |
| Sol | gpt-6.2-sol | low or medium | 1,500 / 500 | 2 / 10 | 0.008 |

R1 allowed 616/539/387 base Luna attempts for stable/changed/missing and
7/6/5 conditional Sol attempts. The original 1,542 Luna and 18 Sol
ceiling gives $0.6066. R1's 6,000 extra Luna attempts raised this to
$2.4066, reported as **$2.41** within the original $80 working budget.

The revised owner allocation is **$2.56 cumulative** within **$85 working**
and $100 absolute. The $5 lane ceiling remains a hard outer limit. The
implementation translates the $0.15 increase conservatively into at most
500 additional Luna attempts. The revised arithmetic ceiling is 8,042 Luna
and 18 Sol attempts, $2.5566. Base cohort limits, whole pairs, provider
constraints and actual evidence can reduce these numbers. No Astra, new
premium capacity, transfers or artificial repeats. Expansion covers changed
contexts and ambiguous missing evidence only. Every Sol case must be a
preregistered Luna case with a specific quality question. Its matching Luna
slot must have succeeded first. Zero automatic inference retries are allowed.

### Local preflight

The optional `--approval` file is a private evidence snapshot for the frozen
subset. Existing owner authorization carries forward. Preserve the underlying
confirmations independently. Required fields are listed below.

- `set_id`, `run` (1–48 lowercase letters, digits or hyphens), `approved_at`,
  `expires_at`, `deadline` (UTC seconds ending in Z), confirmed `rpm`, `tpm`
  and worst-case per-attempt `max_seconds`.
- Decimal strings `allocated_usd`, `available_usd` (net funds available for
  new commitments) and `other_portfolio_usd` (other committed allocations).
  The `prior` object carries disjoint `spent_usd`, `pending_usd` and
  `retries_usd` amounts, plus `luna` and `sol` objects with integer
  `stable`, `changed` and `missing` attempted or reserved counts, and
  `ambiguous_missing_luna`. Bring the current reconciled ledger forward
  for every new subset. This offline check cannot lock a shared budget.
- Evidence flags `terms`, `eligibility`, `funds_reconciled`, `scope_signed_off`,
  `standard_text`, `price_confirmed`, `provider_capacity`, `storage_confirmed`
  and `metering_ready` must all be true. `sol_question` is an independent
  question ID or null without Sol. `expansion` is a boolean.
- Stop on missing evidence, exhausted capacity, an unknown expiry or an
  insufficient window. The time check assumes serial requests at their
  worst-case duration and inserts a minute between conservative batches.
  Start with a smaller useful subset if necessary. A stop never justifies
  switching tiers, creating new examples or ignoring a limit.

### Responses and reconciliation

A submitted JSON object contains `set_id`, `responses`, `approval`
and `settlement`. Use null for absent approval and settlement in offline
local runs. Each response has exactly these fields.

| Fields | Meaning |
|---|---|
| `comparator`, `model`, `effort` | Arm ID, returned model ID and effort must match the frozen arm. |
| `task`, `input_sha256` | Join by task and exact payload hash. At most one attempt per arm and task. |
| `outcome`, `text` | `ok` and the original sanitized response string, or `failed`, `timeout`, `rate_limit` or `meter_error` and null. A failed evidence transaction stops further paid attempts. |
| `latency_ms`, `started`, `meter` | Nonnegative elapsed milliseconds, UTC start, verified receipt. Offline models use null start and meter and may have unknown latency. |

Keep paid entries in serial order. Check the current volume and read back
each successful response's worker-7 observation before another request.
Include only the SHA-256 digest of the unique provider response ID as
`receipt`, the verified `session`, `trace`, `observation`, `environment`,
`synthetic`, `usage` and `langfuse_usd`. Usage holds uncached `input`,
optional `input_cached_tokens` and total `output` including reasoning.
The reported total input includes cached tokens once. A retry of the same
receipt submission must never repeat inference.

Reject synthetic, missing, misbound, duplicate and unpriced observations.
Retain any unresolved reservation and reconcile it before further spending.
A failed evidence transaction does not establish a zero charge or prove the
provider failed to generate an answer. An independent settlement contains
`set_id`, `run`, an opaque `evidence` ID and decimal `usd`. The standard
estimate, trace model and settlement are different measurements. Report
unknown settlement as null. Trace cost differences use complete matched
Sol and Luna case totals only. Cash cost per independently accepted outcome
is undefined without settlement, sufficient review and a positive count.

## 4. Scoring, uncertainty and review

Each metric records a numerator, denominator and rate. Zero denominators give
null in JSON, a blank rate in CSV and a dash in the paper table. Never pool
repeats into the unique-case count.

| Endpoint | Numerator and denominator |
|---|---|
| Repeat agreement | Equal well-formed canonical outputs over complete stable pairs, including consistent mistakes. Raw repeat uses byte equality. Supported repeat restricts to two catalog-supported known outputs. Correct repeat requires both to match the target. |
| Invalid or unsupported | Malformed output, a claim outside the catalog or a definite claim against unknown evidence, divided by successful slots. A different available reference against a known target is a separate error. |
| Change sensitivity | Two correct answers over completed change pairs. A mere difference is recorded separately as changed output. |
| Proper unknown | Correct explicit abstentions over scheduled unknown targets, including ambiguous and unavailable cases. |
| Reference agreement and abstention | Exact matches and explicit unknowns respectively over successful slots. |
| Exact cases | All slots correct over eligible cases, counting uncompleted cases against the conservative rate. Completed-case exact uses only complete cases. |
| Reviewed acceptance | Complete cases with both independent votes positive on every slot over fully reviewed cases. Reviewed repeat uses independently accepted stable pairs. |

Report scheduled, attempted, successful, failed and unrequested slots, full
cases, repeat pairs, separate incorrect-reference and false-unknown errors,
and the validation and holdout splits. Show AG01–06 holdouts individually.
The machine-readable summary contains case-linked errors via opaque task keys,
review coverage, total correction time, nearest-rank p50/p95 latency and paired
results against the literal arm. Unreported hardware or time stays unknown.

For independent review, share only the randomized `blind.jsonl` packet and
the frozen external rubric. A public style or repeated answer can still
suggest an arm's identity. The private `review_key.json` maps random tokens
to arm and task. The ratings document has `packet_sha256` from
`summary.json`, `rubric` and `ratings`. Each vote gives `review_id`,
`reviewer`, boolean `accept` and integer `correction_seconds`. Reject
duplicate votes and unfamiliar identities. Missing votes leave review open.
Report Cohen's kappa on double-rated slots when defined. Review findings
do not modify the references.

Intervals are percentile estimates at 95% using 2,000 resamples of whole
contributing families with replacement and seed 707. Paired resamples keep
matched cases together. Below two contributing families the interval is
undefined. Tiny samples and identical family rates can yield misleadingly
narrow or degenerate bounds. Report paired wins, losses and deltas. Use
two-sided exact McNemar only when each case belongs to a different family.

Use the preregistered holdout only. With complete review and the minimum
family count, compare the lower confidence bound of reviewed acceptance
with the independent floor, and that of the matched difference from the
literal rule with the negative noninferiority margin. Report both decisions
and unfavorable results. No tuning on the holdout. Meeting statistical bounds
alone does not authorize product use.

## 5. Retention

Keep independent source and rights evidence with its steward. Store the
frozen set, raw sanitized comparison records, blind review key and votes in
private evaluation storage. Run `collect` into a fresh directory per subset.
The index links receipt digests to one-based trace and response line numbers.
The snapshot contains hashes in place of text, separate source and case
exclusions, progress, costs and provenance. Retain prior snapshots. Verify
across-run uniqueness and reconcile the portfolio ledger before adding a
subset. An empty snapshot contains zero trace, response and index records.

The fixed benchmark is English-only and non-executing. It neither trains a
standalone model nor measures actions, devices or integrations. Approved
local model comparisons, if available, require identical model revisions,
quantization, batch, decoding and inputs, end-to-end timings including startup
and transfer, warm throughput and output checks. The deterministic rules
do not require an inference host.
