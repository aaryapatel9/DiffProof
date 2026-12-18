import json

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

from .config import Settings
from .jobs import Jobs
from .schemas import AnalysisRequest


def error(status, code, message):
    return JSONResponse(
        {
            "error": {
                "code": code,
                "message": message,
                "retryable": status in {409, 429},
            }
        },
        status_code=status,
    )


def markdown(report):
    def literal(value):
        # Indent every line, including injected Markdown and HTML.
        text = (
            value
            if isinstance(value, str)
            else json.dumps(value, indent=2, ensure_ascii=False)
        )
        return "\n".join("    " + line for line in text.splitlines())

    parts = ["# DiffProof analysis", report["disclaimer"]]
    if report["synthetic"]:
        parts.append("**Synthetic sample**")
    parts.extend(
        [literal(report["pr"]["title"]), "## Summary", literal(report["summary"])]
    )
    for claim in report["claims"]:
        parts.extend(
            [
                f"## {claim['id']} — {claim['verdict'] or 'ERROR'}",
                literal(claim["statement"]),
                "**Source quote**",
                literal(claim["source_quote"]),
                "**Reason**",
                literal(claim["reason"]),
                literal(
                    {
                        k: v
                        for k, v in claim.items()
                        if k not in {"statement", "source_quote", "reason"}
                    }
                ),
            ]
        )
    parts.append("## Evidence")
    for row in report["evidence"]:
        parts.extend(
            [
                f"### {row['id']}",
                literal({k: v for k, v in row.items() if k != "excerpt"}),
            ]
        )
        if row.get("excerpt"):
            parts.append(literal(row["excerpt"]))
    parts.extend(
        [
            "## Snapshot and coverage",
            literal(
                {
                    k: v
                    for k, v in report.items()
                    if k not in {"claims", "evidence", "summary"}
                }
            ),
        ]
    )
    return "\n\n".join(parts) + "\n"


def analyses(settings: Settings):
    router = APIRouter(prefix="/api/v1/analyses")
    jobs = Jobs(settings)

    def queue(url, retry=None):
        key = jobs.submit(url, retry)
        if key is None:
            return error(429, "QUEUE_FULL", "Try again after a job completes.")
        return {"id": key, "status": "queued"}

    @router.post("", status_code=202)
    async def submit(request: AnalysisRequest):
        if not settings.llm_api_key or settings.llm_provider.lower() != "groq":
            return error(
                503, "LLM_NOT_CONFIGURED", "Configure Groq or use the offline sample."
            )
        return queue(request.pr_url)

    @router.post("/sample", status_code=202)
    async def sample():
        return queue(None)

    @router.post("/{key}/retry", status_code=202)
    async def retry_failed(key: str):
        jobs.prune()
        if key not in jobs.records:
            return error(404, "NOT_FOUND", "Unknown or expired analysis.")
        state = jobs.retries.get(key)
        if not state:
            return error(409, "NO_FAILED_CLAIMS", "No failed claims to retry.")
        return queue(state.snapshot["pr"]["pr_url"], state)

    @router.get("/{key}")
    async def status(key: str):
        jobs.prune()
        return jobs.records.get(key) or error(
            404, "NOT_FOUND", "Unknown or expired analysis."
        )

    @router.get("/{key}/report.json")
    @router.get("/{key}/report.md")
    async def download(key: str, request: Request):
        job = await status(key)
        if not isinstance(job, dict):
            return job
        if "report" not in job:
            return error(409, "REPORT_NOT_READY", "No report is available.")
        report = job["report"]
        md = request.url.path.endswith(".md")
        ext = "md" if md else "json"
        return Response(
            markdown(report) if md else json.dumps(report, indent=2),
            media_type="text/markdown" if md else "application/json",
            headers={
                "Content-Disposition": f'attachment; filename="diffproof-{key}.{ext}"'
            },
        )

    return router
