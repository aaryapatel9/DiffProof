# DiffProof

Verify pull request claims against code changes, tests and CI evidence.

DiffProof is a local developer tool in development for public GitHub pull requests.
The goal is to show the original quote, relevant evidence and limitations for each claim.

| Verdict | Interpretation |
| --- | --- |
| Supported | The evidence directly supports the claim within its stated scope. |
| Contradicted | The evidence directly conflicts with the claim. |
| Insufficient evidence | The available data cannot settle the question. |
| Not verifiable | The statement is subjective or outside the tool's scope. |

For example, adding a regression test can support a claim that a test was added.
Whether that test passed requires separate evidence.

## Roadmap

1. Local FastAPI service, URL validation and offline sample
2. Read-only GitHub snapshots and line-numbered diff parsing
3. Claim extraction, rule checks and evidence retrieval
4. Semantic verification, citation validation and analysis jobs
5. React report and Markdown/JSON exports
6. Evaluation against labeled examples and a live smoke test

Reports will assist human review. They cannot establish full correctness or approve a merge.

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

[Sample metadata](http://127.0.0.1:8000/api/v1/sample) returns a fixed synthetic
pull request. Its URL and commit hashes are illustrative. Phase 1 includes
input validation and provider contracts. Phase 2 adds live collection through
the CLI. Model calls and verification reports are still planned.

Run lint with `uv run --locked --extra dev ruff check app tests` inside `backend`.

## Inspect a public pull request

From `backend`, run the following command with a public GitHub PR URL.

```sh
uv run --locked --extra dev python -m app.inspect_pr https://github.com/psf/requests/pull/7660
```

Append `--full` to include the description, patch lines, file metadata and individual
check runs. The output can contain untrusted source text. Review it before sharing.
The collector only reads GitHub data. It never clones the repository or runs PR code.
An optional read-only `GITHUB_TOKEN` in `backend/.env` can increase the request limit.

Check the head SHA and coverage before interpreting a snapshot. File list completeness
and patch availability are separate. Empty or unavailable checks leave CI success
unknown. A fresh run may observe different check results even for the same SHA.
GitHub links open the current PR, which may have changed since collection.
