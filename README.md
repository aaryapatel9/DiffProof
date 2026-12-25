# DiffProof

Verify pull request claims against code changes, tests and CI evidence.

DiffProof runs locally on public GitHub pull requests. Expand a verdict to inspect
the original quote, cited evidence and limitations. Try the five-claim sample
without credentials or connect Groq for live analysis.

| Verdict | Interpretation |
| --- | --- |
| Supported | The evidence directly supports the claim within its stated scope. |
| Contradicted | The evidence directly conflicts with the claim. |
| Insufficient evidence | The available data cannot settle the question. |
| Not verifiable | The statement is subjective or outside the tool's scope. |

For example, adding a regression test can support a claim that a test was added.
Whether that test passed requires separate evidence.

## Architecture

```mermaid
flowchart TD
  UI[React and TypeScript] -->|Submit PR URL| API[FastAPI job queue]
  API --> GH[Read public GitHub metadata, patches and CI]
  GH --> S[Check snapshot identity and number evidence]
  S --> E[Groq extracts claims]
  E --> Q[Locate original quotes]
  Q --> R{Rule decides?}
  R -->|Yes| J[Assemble report]
  R -->|No| V[Retrieve evidence and verify claims]
  V --> C[Validate citations and scope]
  C --> J
  J -->|Poll by job ID| UI
  J --> D[Markdown and JSON downloads]
```

The offline sample uses a local snapshot and scripted provider. Read the
[design decisions](DECISIONS.md) and [live PR checks](docs/EVALUATION.md#public-pr-checks)
for the trade-offs behind these steps.

Reports assist human review. They cannot establish full correctness or approve a merge.

## Run the backend

Install [uv](https://docs.astral.sh/uv/) and run these commands from the repository root in PowerShell or a POSIX shell.

```sh
cd backend
uv sync --locked --extra dev
uv run --locked --extra dev pytest -q
uv run --locked --extra dev uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open [API docs](http://127.0.0.1:8000/docs) or [health](http://127.0.0.1:8000/api/v1/health).
No keys are needed. Optional local overrides belong in `backend/.env` using
[`.env.example`](backend/.env.example) as a template.

`uv run` selects the environment automatically. For manual activation after
`uv sync`, use `.\.venv\Scripts\Activate.ps1` in PowerShell or
`source .venv/bin/activate` in Bash or Zsh from the backend directory.

[Sample metadata](http://127.0.0.1:8000/api/v1/sample) returns a fixed synthetic
pull request. Its URL and commit hashes are illustrative.

## Run the React interface

Keep FastAPI running on port 8000. From the repository root in a second
terminal, use Node.js 24 and npm.

```sh
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open [DiffProof](http://127.0.0.1:5173/). The initial five-claim example uses
synthetic data and runs locally. Select a verdict to filter, expand a claim to
inspect citations, or export the whole report. For a live run, configure Groq
in `backend/.env` and restart FastAPI. Keep all credentials out of the frontend.
The Vite server forwards API requests to the local backend. A live report URL
can be refreshed while its job is still in memory.

From `frontend`, run `npm test` and `npm run build`. With both servers running
and Google Chrome installed, run `node tests/browser.mjs` to check the offline
UI and downloads. Adding `--live` also submits a public PR to Groq and can incur
charges. Set `BROWSER_CHANNEL=msedge` in your environment to use Edge.

Run lint with `uv run --locked --extra dev ruff check app tests evals` inside `backend`.

## Inspect a public pull request

From `backend`, run the following command with a public GitHub PR URL.

```sh
uv run --locked --extra dev python -m app.inspect_pr https://github.com/psf/requests/pull/7660
```

Append `--full` to include the description, patch lines, file metadata and individual
check runs. The output can contain untrusted source text. Review it before sharing.
The collector only reads GitHub data. It never clones the repository or runs PR code.
An optional read-only `GITHUB_TOKEN` in `backend/.env` can increase the request limit.
Use a [fine-grained token](https://github.com/settings/personal-access-tokens/new)
with public repositories only and no write permissions. Restart the backend
after setting it. Keep credentials out of frontend files and commits.
GitHub counts several requests per PR. If throttled, DiffProof displays the
local retry time and pauses new GitHub fetches in that backend process.
The sample remains available. Run the analysis again after the indicated time.

Check the head SHA and coverage before interpreting a snapshot. File list completeness
and patch availability are separate. Empty or unavailable checks leave CI success
unknown. A fresh run may observe different check results even for the same SHA.
GitHub links open the current PR, which may have changed since collection.

## Inspect claims

From `backend`, run the synthetic example offline. It uses a fixed extractor and
the same factual checks as live mode.

```sh
uv run --locked --extra dev python -m app.inspect_claims --sample
```

The example supports the two-file count, contradicts the CI claim with a failed
lint check and leaves the performance claim pending semantic review.

For a live run, create `backend/.env` from `.env.example` if it doesn't exist.
Set `LLM_API_KEY` locally using a [Groq key](https://console.groq.com/keys).
The default model is `openai/gpt-oss-20b`. Overrides must support
[strict structured outputs](https://console.groq.com/docs/structured-outputs).
Never commit credentials.

```sh
uv run --locked --extra dev python -m app.inspect_claims --live https://github.com/psf/requests/pull/7660
```

Live extraction sends the public PR title and bounded description to Groq and
may incur charges. Redaction is best effort. Avoid sensitive PRs. Patches and
check runs stay local in the extraction CLI. Each extraction allows up to three model requests
including retries and one JSON repair. Inspect `extraction_warnings` and `coverage`
before relying on results. A successful request can yield zero claims.

Offsets are zero-based Unicode character positions in the original field, using
the first exact match. Exact quotes establish provenance only. Rules require a
close wording match and cite snapshot evidence. A null verification means the
rules abstained. This output is an intermediate result, not a merge decision.

## Analyze a PR through FastAPI

Run one backend process on localhost. The service has no authentication.
For live analysis, Groq receives the PR title, bounded description and up to three
selected evidence previews per semantic claim, including public code or check data.
Only submit public material suitable for sharing with the provider.
With default limits, a job makes one extraction request and up to three batches
of four semantic decisions. If time remains, up to four unresolved claims
can share one additional ranking request and one verification request. Each
request allows up to three attempts. Each batch
shares up to 6,500 characters of code excerpts. Citations must belong to the
specific claim's selection. The offline sample uses no keys.

1. Open [Swagger UI](http://127.0.0.1:8000/docs) and run `POST /api/v1/analyses/sample`.
   For a live run use `POST /api/v1/analyses` with
   `{"pr_url":"https://github.com/psf/requests/pull/7660"}`.
2. Copy the returned ID into `GET /api/v1/analyses/{key}`. Poll every 1–2 seconds
   while queued or running. Terminal states are completed, partial and failed.
3. Download completed or partial results at `/api/v1/analyses/{key}/report.json`
   or `/api/v1/analyses/{key}/report.md`. Jobs expire after one hour or sooner
   under capacity pressure (50 records). Restarting clears the registry.

### Handling rate limits and partial reports

DiffProof waits for Groq's token reset or retry interval within the analysis
deadline. The report records the time spent waiting, HTTP 429 count, attempts,
and number of reused claims. A long wait can still exhaust the deadline.
For a partial report with verification errors, select **Retry failed claims**
or send `POST /api/v1/analyses/{key}/retry`. This creates a new job using
the same snapshot, preserves completed decisions and retries only errors.
An insufficient-evidence verdict counts as a completed decision. Use Reanalyze
to fetch new evidence. The retry record expires with the original job.

The default per-file patch cap is 50,000 characters with a 300,000-character
aggregate cap. Existing installations can update `MAX_PATCH_CHARS` in
`backend/.env` and restart FastAPI. The model receives selected sections only.

### How evidence is selected

DiffProof ranks changed code, test files and documentation according to claim
category. For up to three modified source files it can read the GitHub head blob
(up to 200 KB each), check the patch against it and include nearby source lines.
Removed lines come from the patch. These local comparisons cannot reconstruct
every historical behavior. Coverage records the eligible and available file counts.

For unresolved claims, the model can rank short previews of previously unseen
sections. The verifier then checks the selected evidence again with the same
citation restrictions. A failed optional pass leaves the original decision intact.
The report lists reconsidered claim IDs under `second_pass`.

The static test counter parses complete, newly added JS/TS test files without
running them. It counts direct `it` and `test` calls and literal array rows in
`it.each` and `test.each`. It abstains on incomplete patches or unsupported
test files and cannot establish runtime execution, coverage or effectiveness.
Test totals and scope are separate claims. Independent preservation lists may
also split into several claims. The 12-claim default remains in effect, so check
the report for extraction limits when comparing runs.

Lexical retrieval can miss relevant evidence. The validator checks selected IDs
and evidence types, but a valid citation can still be misinterpreted. Missing
benchmarks leave numeric performance improvements unverified. Provider errors
are counted separately from verdicts. Token counts reflect reported usage only.

## Evaluation

From `backend`, run `uv run --locked --extra dev python -m evals.run --mode offline`
to replay eight synthetic PRs and two extraction cases without an API key.
See [evaluation methods and results](docs/EVALUATION.md) for the live comparison,
the missed claim and the limits of the provisional labels.
