# AG02 evidence protocol

This protocol describes an offline scorer. It can evaluate a released subset immediately and can replay separately collected, metered comparisons. It never sends a request, fetches credentials or grants permission to act. All provider material, rankings, corrections, scores, prompts and review results are evaluation-only.

## 1. Check storage and intake

Keep data, model files, responses and per-case evidence in a private approved directory. Before loading inputs, `freeze` checks free space against the register size, 32 KiB per potential record, 16 KiB per record for indexes and other artifacts, 256 MiB of fixed checkpoint space and 25% contingency. `--max-cases` bounds submitted rows, accepted rows plus explicit repeats, and imported attempts. The default is 111,100. Reduce the scope before intake when space is limited. The comparison collection alone was planned at 111,100 × 40,960 bytes including its contingency. The offline checks deliberately account for further overhead.

The input is a UTF-8 JSON object of at most 256 MiB. JSONL events and review rows are limited to 32 KiB each. Duplicate keys and non-finite JSON constants stop processing. Identifiers below are opaque handles of 1–80 ASCII letters, digits, underscores, dots and hyphens, starting with a letter or digit. Keep the actual evidence to which they point with the independent data steward.

| Register key | Value |
| --- | --- |
| `version` | Distinct release ID |
| `purpose` | `independent-evaluation` or `synthetic-test` |
| `expected_unique` | Predeclared unique count or null when unknown |
| `sources` | List of source records below |
| `training_source_ids` | Separate source IDs only. Never include training rows or references. Overlap with evaluation sources is rejected |
| `floor` | Independent review record below, or null if absent |
| `cases` | Supplied evaluation rows only. An empty list is valid |

Each source has exactly `id`, `revision`, `kind`, `rights`, `approved` and `allow_comparator`. `kind` is `human` or `licensed` for independent evaluation. `rights` identifies an existing rights record. Both approvals must be literal true for a paid comparison. Local processing also permits independently approved evaluation-only material with comparator permission false. Software fixtures use `test-only` and cannot enter a paid plan.

### One case

| Keys | Contract |
| --- | --- |
| `id`, `source`, `revision` | Unique case ID, source ID and exact case revision |
| `family`, `scenario`, `cluster` | Independently assigned family, scenario and near-duplicate group IDs |
| `context`, `text` | `direct`, `incoming` or `unspecified` and 1–512 printable characters of fictional text |
| `language`, `fictional`, `non_sensitive`, `non_operational` | `en` and three explicit true attestations |
| `split`, `variant` | `validation` or `holdout` plus `plain`, `noise`, `held_out_mixture` or `drift`. Mixtures and drift slices belong in holdout |
| `cohort` | `single`, `mixed` or `unknown`, consistent with the [reference label](TAXONOMY.md) |
| `reference` | Object containing `record` ID, `category`, `complete` true and `independent` true. The last flag must be false for tests |
| `reviewer`, `decision`, `decision_record` | Independent reviewer ID, `accept`, `reject` or `unknown` and decision record ID |
| `repeats` | List of distinct repeat IDs excluding the reserved word `primary`. Empty by default. Declare only meaningful stability checks |

Only accepted rows with explicit rights, safety and complete reference evidence proceed. The source owner establishes English language, licensing, consent, independence, near-duplicate groups, held-out mixtures and chronology. These attestations cannot be proven by string matching. The checker additionally guards against obvious contact details, links, credential markers and operational language. Never submit private data for screening.

Unresolved and rejected rows are reported separately. The checker excludes conflicting IDs, shared clusters, normalized matches and reordered word duplicates. It quarantines both sides of a family or scenario crossing the validation/holdout split. Keep distinct noisy utterances from a family together. Never put a test turn into a different split as a new case. A freeze retains input hashes and approved metadata while omitting the request text. A change in the register, criteria or implementation requires a new freeze.

### Independent criteria

`floor` has IDs `reviewer` and `record`, a positive `min_per_class` and the following predeclared values in [0,1].

- `min_macro_f1`, `min_coverage`, `min_review_acceptance` and `min_abstention_recall`
- `max_selective_risk` and `max_ece`
- `noninferiority_margin` for paired human acceptance against rules

There are no default passing values. The null floor in `empty.json` is deliberate. A populated independent holdout remains sealed until a floor exists. Fixtures can exercise software paths, but the decision always stays on hold.

## 2. Bound a comparison and replay a verified prefix

For ordinary local evaluation use the [README commands](README.md). The following commands are only for separately released evaluation material and an existing comparison log.

```sh
"$py" -B -m ag02 plan --frozen "$out/released" --approval "$approval" --out "$out/plan-approved"
"$py" -B -m ag02 run --input "$register" --frozen "$out/released" --approval "$approval" \
  --plan "$out/plan-approved" --events "$events" --lexical --minilm "$encoder" --out "$out/paired"
"$py" -B -m ag02 verify "$out/paired"
```

A plan is an offline cost check. The collector must separately reserve the worst case before each request and respect shared accounting. Use a globally unique run ID. Do not retry inference to fix a missing trace. An old plan can be audited against its original check time. It cannot authorize new activity after expiry.

### Approval fields

| Field | Required value |
| --- | --- |
| `snapshot`, `approved` | Frozen snapshot digest and true. Reference the existing expenditure authorization, with the case-specific evidence below |
| `run`, `tier` | Lowercase alphanumeric or hyphen run slug of at most 48 characters and `standard` |
| `starts`, `expires` | Timezone-aware ISO timestamps. The exact confirmed grant expiry must fall on 29 December 2026 in its declared zone |
| `elapsed_seconds`, `rpm` | Positive integer time and requests-per-minute limits |
| `evidence` | Nonempty evidence IDs for `authorization`, `terms`, `eligibility`, `exact_expiry`, `reconciled_funds`, `capacity`, `model_and_price_check`, `signed_coverage`, `acceptance` and `elapsed_limit` |
| `funding` | USD values for `approved_usd`, `eligible_remaining_usd`, `prior_lane_usd` and `portfolio_used_or_held_usd`. Include spent and pending commitments in prior totals. Exclude the new reservation from those totals to avoid counting it twice |
| `jobs` | Ordered frozen jobs, including bounded retry allowances |

Each job has `id`, `repeat` (primary or declared repeat), `model`, `effort`, `phase` (`base` or `expansion`), `max_input`, `max_output`, `retries` and `question`. Token bounds are positive integers through 8,192 each. Use a nonnegative retry count. `question` is null for Luna and an independently registered quality-question ID for premium pairs. Keep the prompt contract, effort and model revision fixed. The collector presents only the reviewed fictional text and declared context, never the answer, case identifiers or source documents.

| Model | Effort | Base attempt limits for single / mixed / unknown | R1 short-context input / output USD per million tokens |
| --- | --- | --- | --- |
| `luna` | none or low | 4,432 / 3,878 / 2,772 | 0.10 / 0.50 |
| `sol` | low or medium | 4 / 4 / 4 | 2 / 10 |
| `astra` | low or medium | 2 / 2 / 2 | 8 / 40 |

A premium pair must follow a valid Luna result on the same case and repeat. Premium allowances stay within the original aggregate input/output token bounds of 4,800/960 for Sol and 3,000/600 for Astra. Up to 100,000 expansion attempts apply to distinct Luna primaries only. Retry capacity counts toward attempt and monetary bounds. Reconcile cumulative prior activity across subsets before admitting any new plan.

The revised **$7.16** cumulative allocation includes prior use, outstanding reservations and worst-case retries. The lane ceiling is $10. The revised portfolio working limit is $85 inside a $100 absolute ceiling. No transfers or spending targets. The historical R1 estimate was $6.73 against an $80 working portfolio. Its unrounded full mix is $6.73212. The listed rates are planning inputs, subject to verification for each live run. Billing includes reasoning tokens. The code counts integer nanodollars and treats cached input at full price for reservation.

### Ordered event log

One JSON object per attempt. The exact fields are below.

| Fields | Meaning |
| --- | --- |
| `id`, `repeat`, `model`, `effort`, `attempt` | Match the plan. Use the exact returned model ID (a revision suffix of the form YYYY-MM-DD is supported). Attempts start at one |
| `started`, `finished` | Timezone-aware ISO timestamps. Completion includes receipt handling. Attempts must be serial and inside both elapsed and expiry bounds |
| `status` | `success`, `unbilled_failure`, `failure`, `rate_limit` or `meter_error` |
| `receipt` | SHA-256 hex of the unique provider response ID. No raw IDs |
| `input`, `cached`, `output` | Total input including cached tokens, cached subset, total output including reasoning |
| `prediction` | Exactly the closed taxonomy response. Invalid results count as errors even when billed |
| `meter` | Verified readback as described below |
| `settled_usd`, `settlement_record` | Independently settled amount and receipt ID or both null. A proved unbilled failure needs zero and a record |

Use the approved worker 2 meter after every successful response and before any subsequent call. Its only submission fields are `worker`, `run`, `receipt`, `model`, `input`, `cached` and `output`. Retain the returned `trace`, `observation`, `session`, `environment`, `usage`, `langfuse_usd` and `synthetic` fields as `meter`. The checker matches trace and observation IDs, session, evaluation environment, uncached and cached input and output totals. Synthetic readback is ineligible. An independently settled amount is separate from the modeled readback.

For a failed request without response, set token counts to zero and `receipt`, `prediction` and `meter` to null. Unknown charges stay unresolved. Only a confirmed unbilled failure can be retried within its prior allowance. A meter error preserves hashed response identity and token counts, with null meter and settlement. Stop on any unresolved failure, meter anomaly, rate limit, time limit, insufficient capacity, uncertain eligibility or financial ceiling. Preserve the reservation and reconcile the identical receipt. A valid prefix can be scored with unrequested cases shown separately.

## 3. Read the evidence

- `manifest.json` records revision, code and input hashes, source inventory, partitions, exclusions and missing cohorts.
- `journal.jsonl` checkpoints CPU predictions every 250 rows and after each model. `responses.jsonl` includes the model mapping. `blind.jsonl` contains randomly ordered tickets for valid primary predictions only.
- `evaluation-only.jsonl` retains sanitized provider evidence, usage, trace records and response digests. `cost.json` separates the reservation bound, usage estimate, modeled trace cost and settlement. No paid calls yields null readback and settlement.
- `metrics.json` separates validation and holdout by model, reports cohort and variant slices, errors, paired deltas and decisions. `run.json` records model identities, hardware class, time, peak process memory and unknown energy.
- `storage.json` records preflight capacity. `checksums.json` is the completion marker. `verify` measures retained logical and allocated bytes including the index. Checksums detect accidental changes. Independent provenance still requires the trusted source and release record.

### Blind review

Each externally supplied review JSONL row contains `ticket`, distinct `reviewer_a` and `reviewer_b` IDs, booleans `accept_a`, `accept_b` and `accepted`, an `adjudicator` and nonnegative `correction_minutes`. Agreement requires the same final decision and a null adjudicator. Disagreement requires a third independent ID. Duplicate and unknown tickets fail. Keep the independent source of these judgments outside Git. Re-scoring reads saved responses without re-running inference.

### Metric definitions

Primary results count once per model and case. Accuracy and macro F1 include attempted failures and invalid replies as errors. Report unrequested rows separately. Macro F1 averages reference labels with nonzero support. The confusion matrix uses reference rows and predicted columns, including deferrals and failures. Precision, recall and F1 with undefined denominators stay null. A decision requires the independent minimum support in all seven classes.

Coverage is the share of attempted primaries assigned to one of the five families. Selective risk is the error fraction among assignments. False-confident assignments have score at least 0.80 and an incorrect family. Report their share both among high-confidence assignments and across attempted primaries. Abstention recall credits the correct ambiguity or unsupported label. A generic deferral does not satisfy that reference.

Calibration uses ten equal-width bins with 1.0 in the last bin. ECE weights each absolute accuracy–confidence difference by bin frequency. The Brier score here is the mean squared difference between top-label confidence and correctness. The diagnostic risk–coverage table never tunes thresholds. Report label repeat agreement separately for valid matched repeats.

Wilson 95% intervals describe accuracy, recall and selective risk. Paired comparisons resample whole families 1,000 times with seed 20261228 and use two-sided exact McNemar tests on discordant binary pairs. Premium subsets are paired with Luna as well as rules. A single family has no between-family interval. Cohen’s kappa is undefined for degenerate margins or changing reviewer pairs. Human acceptance over all eligible cases requires complete review. Cost per acceptance includes repeat charges and requires complete settlement. Local external API cost is zero, with hardware, energy and labor accounted for separately.

The quality decision compares the independently registered floor on the holdout. For candidates, the lower paired acceptance interval must also exceed or equal the negative noninferiority margin. A technical pass leaves the outcome for human review. It does not confer deployment authority.
