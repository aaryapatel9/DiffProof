"""Single-event-loop, process-local job registry."""

import asyncio
from time import monotonic, time
from uuid import uuid4

from .config import Settings
from .github_client import GitHubError
from .groq import ProviderError
from .orchestrator import analyze


class Jobs:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.slots = asyncio.Semaphore(settings.max_concurrent_analyses)
        self.records = {}
        self.expires = {}
        self.tasks = set()
        self.retries = {}
        self.github_retry_at = 0

    def prune(self):
        now = monotonic()
        for key in list(self.expires):
            if self.expires[key] <= now:
                del self.records[key], self.expires[key]
                self.retries.pop(key, None)

    def submit(self, url: str | None, retry=None):
        self.prune()
        if len(self.records) >= 50:
            if not self.expires:
                return None
            oldest = min(self.expires, key=self.expires.get)
            del self.records[oldest], self.expires[oldest]
            self.retries.pop(oldest, None)
        key = str(uuid4())
        self.records[key] = {
            "id": key,
            "status": "queued",
            "stage": "queued",
            "processed": 0,
            "total": None,
        }
        task = asyncio.create_task(self.execute(key, url, retry))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return key

    async def execute(self, key, url, retry):
        job = self.records[key]

        def progress(stage, processed=0, total=None):
            job.update(status="running", stage=stage, processed=processed, total=total)

        try:
            async with self.slots:
                if url and not retry and time() < self.github_retry_at:
                    raise GitHubError("GITHUB_RATE_LIMITED", self.github_retry_at)

                def save(state):
                    self.retries[key] = state

                report = await analyze(key, url, self.settings, progress, retry, save)
                job.update(status=report["status"], stage="done", report=report)
        except Exception as exc:  # noqa: BLE001 - every background failure needs a terminal state
            code = "ANALYSIS_FAILED"
            if isinstance(exc, GitHubError):
                code = str(exc)
            elif isinstance(exc, ProviderError):
                code = (
                    "LLM_RATE_LIMITED"
                    if str(exc) == "LLM_RATE_LIMITED"
                    else "LLM_ERROR"
                )
            elif isinstance(exc, TimeoutError):
                code = "DEADLINE_EXCEEDED"
            job.update(
                status="failed",
                stage="failed",
                error={
                    "code": code,
                    "message": "Analysis could not finish. Check the source and provider configuration.",
                    "retryable": code
                    not in {"PR_NOT_FOUND_OR_PRIVATE", "SOURCE_TOO_LARGE"},
                },
            )
            if code == "GITHUB_RATE_LIMITED" and exc.retry_at:
                self.github_retry_at = max(self.github_retry_at, exc.retry_at)
                job["error"].update(
                    retry_at=self.github_retry_at,
                    authenticated=bool(self.settings.github_token),
                )
        finally:
            self.expires[key] = monotonic() + 3600
