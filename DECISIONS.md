# DiffProof design decisions

## Read the PR at one revision

[Snapshot collection](backend/app/snapshot.py) compares the head SHA, base SHA,
title and description before and after fetching files and checks. A change
discards the first attempt. A second change stops analysis. Checks may still
finish after retrieval, so the report records retrieval time. Missing patches,
truncated excerpts and incomplete check lists constrain what can be verified.
The collector never checks out or runs PR code.

## Separate the statement from its source

[Extraction](backend/app/claim_extractor.py) can split a sentence into multiple
claims. Each carries a contiguous source quote and character offset. If text
appears more than once, prefer the first eligible occurrence outside upstream
quotations, redacted spans and unchecked tasks. Exact matching preserves a
review trail but can discard useful paraphrases with inaccurate quotes.

## Let the evidence determine the verdict

[Rules](backend/app/rules.py) handle facts such as file counts, renames and
observed CI failures. Other claims use bounded retrieval and semantic review.
The [validator](backend/app/verifier.py) rejects unknown evidence IDs and limits
conclusions from incomplete sources. Missing proof leaves a claim unresolved.
A contradiction requires opposing evidence. A provider failure stays an error.

Python truth tests can accept many values. For claims about exact boolean
returns, a plain truthiness assertion alone cannot justify support. This
conservative check uses patterns in added assertion lines. It can miss custom
assertion helpers, multiline expressions and unrelated assertions in a hunk.
Review the excerpt before relying on a verdict.

## Keep work local and bounded

[Jobs](backend/app/jobs.py) run in one backend process with a configurable
concurrency limit, a 50-record ceiling and one-hour retention after completion.
Restarts clear reports, retry state and cooldowns. Download reports before
restarting. A failed-claim retry reuses captured evidence. A new analysis
fetches a fresh snapshot. External calls are limited to GitHub and the
configured Groq integration for live analysis. Review public content before
submission because automatic redaction is incomplete.

## Measure separate sources of error

[Evaluation](docs/EVALUATION.md) reports extraction misses, verdicts on matched
claims, end-to-end outcomes and citation quality separately. The direct baseline
shares extraction. The sample and CI use no live provider calls. A successful
demo alone cannot establish general accuracy.

## Deferred work

Persistent history would need a retention policy. Hosting would need access
controls, credential isolation and spending limits. A second provider and a
benchmark dashboard remain optional. The current app is designed for local use.
