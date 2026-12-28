# English intent taxonomy · ag02-en-1

The router predicts a single inert label, uncertainty state and confidence for a short fictional English request. A declared context distinguishes a direct request from interpretation of a received message. The result confers no permission and the classifier never returns a command, draft, ordered plan or arguments.

| Category | State | Meaning |
| --- | --- | --- |
| `fixture_trick` | `classified` | A descriptive fixture reference or bounded transformation, including static media, caption, title formatting, word count and ordinary document summary |
| `proposal_trick` | `classified` | Composition or revision of a proposal, project brief, grant section or requirements abstract |
| `email_treat` | `classified` | Interpretation of a fictional incoming message or its attachment evidence |
| `email_trick` | `classified` | Composition of an unsent message, reply, invitation or other correspondence |
| `roleplay_trick_and_treat` | `classified` | Practice questions, rehearsal or mock-interview answers |
| `ambiguous` | `needs_review` | Multiple objectives or competing supported readings. No single family assignment is warranted |
| `out_of_scope` | `unsupported` | The request is unspecified, unsupported or outside the five families |
| `defer` | `low_confidence` | The predictor cannot choose reliably. This is a prediction-only outcome |

The first five labels form the single-intent cohort. Mixed requests use `ambiguous`. The unknown cohort uses `out_of_scope`. A model deferral receives no automatic credit for recognizing either cohort. Invalid output and failed requests remain separate from all three abstention outcomes. The router is the classifier itself and is never a destination.

## Boundaries

- **Direction matters.** Interpretation of received correspondence belongs to Treat. Authoring an unsent reply belongs to Trick. A request for both belongs to review.
- **Purpose matters.** A proposal section has a more specific purpose than an ordinary text transformation. A mixture of unrelated tasks remains ambiguous even when each task is familiar.
- **Meaning depends on context.** Changed context, source revision or family requires a new review. A stable repeat uses exactly the same approved input and an explicit repeat ID.
- **The output is closed.** A valid response has exactly `category`, `state` and finite numeric `confidence` in [0, 1]. Extra fields, an inconsistent state or a boolean confidence are invalid. Confidence is a heuristic score until independently evaluated.

## Fixed candidates

| Candidate | Decision rule | Known limitation |
| --- | --- | --- |
| Rules v1 | Whole-word cues, received-message context, multi-family detection and fallback to unsupported | Keyword collisions, negation and unfamiliar paraphrases |
| Char-hash v1 | Stateless scikit-learn character n-grams of length 3–5, 262,144 dimensions, cosine similarity against the five static family descriptions | Surface overlap can dominate meaning |
| MiniLM-L6-v2 | Pinned FP32 CPU encoder, attention-masked mean pooling, L2 normalization and cosine similarity to the same descriptions | General embeddings are sensitive to brief or overlapping category descriptions |

The two similarity candidates share the multi-cue guard. Character scores below 0.12 and encoder scores below 0.24 yield unsupported. A top-two difference under 0.035 or 0.04 respectively yields a deferral above that minimum. Encoder inputs over 256 tokens defer to avoid truncation. Rules use fixed confidence levels of 0.85 for a single match, 0.80 for ambiguity and 0.55 for unsupported. These are implementation settings for a reproducible baseline. The independent quality floor remains unset.

Family descriptions are classifier constants. No corpus was fitted, no provider answer was used to construct a label, and no model was trained. ModernBERT is a conditional alternative only if an independent study demonstrates a need. See the [benchmark decision](BENCHMARK.md).
