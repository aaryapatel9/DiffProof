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
    # Indented JSON keeps all untrusted strings inside literal Markdown blocks.
    def literal(value):
        return "\n".join(
            "    " + line for line in json.dumps(value, indent=2).split("\n")
        )

    parts = ["# DiffProof analysis", report["disclaimer"]]
    if report["synthetic"]:
        parts.append("**Synthetic sample**")
    parts.extend(
        [
            "## Snapshot and coverage",
            literal(
                {k: v for k, v in report.items() if k not in {"claims", "evidence"}}
            ),
        ]
    )
    for claim in report["claims"]:
        parts.extend(
            [f"## {claim['id']} — {claim['verdict'] or 'ERROR'}", literal(claim)]
        )
    parts.extend(["## Evidence", literal(report["evidence"])])
    return "\n\n".join(parts) + "\n"


def analyses(settings: Settings):
    router = APIRouter(prefix="/api/v1/analyses")
    jobs = Jobs(settings)

    def queue(url):
        key = jobs.submit(url)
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
