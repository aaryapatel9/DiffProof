# Evaluating DiffProof

## One held-out smoke test

On 2026-12-24 UTC, DiffProof and the direct prompt agreed on all three claims
they received from the shared extractor. The extractor missed the fourth.
This single synthetic example cannot establish an advantage for either method.

| Claim in the session fixture | Provisional reference | Both methods |
| --- | --- | --- |
| Expiry check returns true at expiry | Supported | Supported by E003, which uses `>=` |
| All CI checks passed | Contradicted | Contradicted by the failed check in E004 |
| Reduced latency by 40% | Insufficient evidence | Insufficient evidence, no benchmark |
| The implementation is beautiful | Not verifiable | Missed during extraction |

| Metric | DiffProof | Direct prompt |
| --- | ---: | ---: |
| Extraction precision / recall / F1 | 3/3 · 3/4 · 0.8571 | shared |
| Correct verdicts on matched claims | 3/3 | 3/3 |
| End-to-end accuracy | 3/4 | 3/4 |
| Macro F1, matched / end-to-end | 0.75 / 0.75 | 0.75 / 0.75 |
| Unsupported confidence, matched / end-to-end | 0/1 · 0/2 | 0/1 · 0/2 |
| Valid IDs / citation precision / evidence recall | 2/2 · 2/2 · 2/2 | 2/2 · 2/2 · 2/2 |

All three raw and accepted quotes were exact. Each method abstained once.
The missed opinion adds to the end-to-end denominator for unsupported
confidence even though neither verifier saw it.

The [saved run](../backend/evals/heldout-smoke.json) includes both confusion
matrices and individual predictions. Groq served `openai/gpt-oss-20b` at
temperature 0 with prompts extract_v4, verify_v4 and direct_v1. Three of six
allowed requests used 1,767 input and 522 output tokens with no errors or rate
limits. Pricing was unconfigured. The pipeline took 1.422 s including extraction.
The direct prompt added 0.500 s using that extraction. Paired p50 and p95 both
equal 1.922 s because there was only one observation.

## Reproduce the checks

From `backend`, run the following without a model key.

```sh
uv run --locked --extra dev python -m pytest -q
uv run --locked --extra dev python -m evals.run --mode offline
```

The tests recompute the saved scores and check the snapshot ID. Offline replay
uses scripted answers to exercise the application. It reports no model metrics.
CI runs both commands on pushes and pull requests.

For a **new, potentially billable** comparison, configure Groq locally as
described in the README. This sends the first held-out synthetic case to Groq.

```sh
uv run --locked --extra dev python -m evals.run --mode live --split heldout --max-cases 1 --max-requests 6 --output smoke-local.json
```

The request limit covers both methods, retries and repairs. It does not cap
currency spend. Use `--split dev` for prompt development. Provider responses
can vary even at zero temperature.

## Reference data and scoring

[Version 1](../backend/evals/fixtures/v1) has four development and four held-out
synthetic PRs, 32 provisional claim labels and two extraction-only cases.
The production snapshot builder reads simulated GitHub responses. Both methods
use the same snapshot, provider, model and accepted claims. The direct prompt
gets evidence previews and coverage without the pipeline's decisions, rules
or citation enforcement. The runner joins reference labels after inference.

* Match each reference to the first unused statement with identical case and
  wording after collapsing whitespace and removing terminal periods. Report
  extras and misses separately. A paraphrase can produce both. Review unmatched
  text before treating it as a hallucination.
* Matched accuracy uses extracted matches. End-to-end accuracy includes every
  reference. Missing claims and verification errors occupy separate columns.
  Macro F1 averages four classes, assigning zero to an absent class.
* Unsupported confidence counts supported or contradicted predictions among
  references marked insufficient evidence or not verifiable.
* ID validity checks all citations against snapshot IDs. Precision counts
  distinct relevant hits among citations on matched claims with reference
  evidence. Recall counts hits across required IDs using the best-covered
  acceptable set per reference, including missed claims. With no citations,
  citation metrics are unavailable. Valid IDs alone cannot prove relevance.

The labels are drafts awaiting independent human review. Before reporting a
benchmark, review each statement, quote, verdict, rationale and acceptable
evidence set against the frozen inputs. Record human matches for paraphrases
and duplicate claims. Preserve v1 and version any revisions separately.
Keep the other three held-out cases out of prompt tuning.

## Public PR checks

Two FastAPI jobs used the GitHub and Groq integrations on December 25, 2026.
The runner capped requests across retries. Two extraction calls were lost to
a test adapter error. The corrected runs used two requests per PR, for six
requests overall. Both returned complete reports. Downloaded JSON matched the
job reports, and Markdown claim IDs and verdicts matched in order. No additional
live synthetic benchmark was run.

| Public PR and head | Live report | Review of the cited changes |
| --- | --- | --- |
| [Requests #7660](https://github.com/psf/requests/pull/7660) · `4b650316eeb7c1943dfc327a606d0ab38db360fb` | 1 supported | The action pin changed and the adjacent comments changed from v0.8.0 to v0.9.2. The mapping from hashes to release tags was not independently checked. |
| [Flask #6136](https://github.com/pallets/flask/pull/6136) · `b8ad0eeeca19c20541533e29ee1d332b5955fd4d` | 2 supported | The added test checks a falsy return with silent mode enabled and expects an OSError with silent mode disabled. The first assertion allows other falsy values. |

Replaying the three captured decisions through the updated validator offline
changed the exact False claim to insufficient evidence. The two other decisions
remained supported. This replay checks the validator only. It does not measure
how a new model run would respond. Neither project’s code was executed.

### Reference review

The v1 review compared 32 draft labels with file metadata, patch lines and
check states. There are nine supported, eight contradicted, eight insufficient
and seven subjective claims. The [rule regression test](../backend/tests/test_dataset.py)
uses the reference statements directly. All 11 applicable rule decisions and
their evidence IDs agreed with the drafts. The other 21 require separate
review. Independent human adjudication is pending for the full set.
