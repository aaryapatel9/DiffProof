"""Shared pipeline for live and offline analysis jobs."""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from time import monotonic

from . import claim_extractor, verifier
from .config import Settings
from .demo import DemoProvider, demo_snapshot
from .groq import Groq, ProviderError
from .provider import StructuredProvider
from .reconsider import reconsider
from .retrieval import preview, retrieve
from .rules import check_claim
from .schemas import Verdict
from .snapshot import fetch_snapshot

DISCLAIMER = "Analysis covers only the collected evidence. It does not approve merging or guarantee security."


@dataclass
class RetryState:
    snapshot: dict
    batch: claim_extractor.ClaimBatch
    finished: dict
    methods: dict
    remaining: list


def incomplete(coverage: dict) -> bool:
    return (
        not coverage.get("files_complete", True)
        or coverage.get("checks_retrieval") not in {"complete", "empty"}
        or coverage.get("legacy_retrieval", "complete") not in {"complete", "empty"}
        or any(
            coverage.get(k)
            for k in ("patches_missing", "patches_truncated", "patches_incomplete")
        )
    )


async def build_report(
    job_id: str,
    snapshot: dict,
    provider: StructuredProvider,
    limit: int,
    progress: Callable,
    retry: RetryState | None = None,
    save_retry: Callable | None = None,
):
    if retry:
        batch = retry.batch
    else:
        progress("extracting")
        batch = await claim_extractor.extract_claims(snapshot, provider, limit)
    total = len(batch.claims)
    progress("retrieving", 0, total)
    work = list(retry.remaining) if retry else []
    results = dict(retry.finished) if retry else {}
    methods = dict(retry.methods) if retry else {}
    for claim in [] if retry else batch.claims:
        rule = check_claim(claim, snapshot)
        selected = [] if rule else retrieve(claim, snapshot)
        direct = rule or verifier.local_check(claim, selected)
        methods[claim.id] = "rule" if rule else "semantic"
        if direct:
            results[claim.id] = direct
        else:
            work.append((claim, selected))
    coverage = {**snapshot["coverage"], "warnings": batch.warnings}
    summary = {v.value.lower(): 0 for v in Verdict}
    summary.update(total_claims=total, verification_errors=0)
    claims = []
    cited = set()
    progress("verifying", len(results), total)
    groups = (
        verifier.batches(work)
        if getattr(provider, "supports_batches", False)
        else ([pair] for pair in work)
    )
    if isinstance(provider, Groq):
        provider.on_wait = lambda seconds: progress(
            "waiting" if seconds else "verifying", len(results), total
        )
    deadline = getattr(provider, "deadline", None)
    seen = {}
    for group in groups:
        for claim, selected in group:
            seen[claim.id] = {row["id"] for row in selected}
        try:
            async with asyncio.timeout(
                max(0, deadline - monotonic() - 1) if deadline else None
            ):
                results.update(
                    await verifier.verify_group(group, snapshot["coverage"], provider)
                )
        except TimeoutError:
            results.update(
                {claim.id: ProviderError("DEADLINE_EXCEEDED") for claim, _ in group}
            )
        except ProviderError as exc:
            results.update({claim.id: exc for claim, _ in group})
        progress("verifying", len(results), total)
    reviewed = []
    if isinstance(provider, Groq) and not retry:
        reviewed = await reconsider(snapshot, work, seen, results, provider, progress)
    for claim in batch.claims:
        result = results[claim.id]
        if isinstance(result, ProviderError):
            summary["verification_errors"] += 1
            fields = {
                "verification_status": "ERROR",
                "verdict": None,
                "reason": str(result),
                "evidence_ids": [],
                "limitations": [],
                "recommended_action": None,
            }
        else:
            summary[result.verdict.value.lower()] += 1
            cited.update(result.evidence_ids)
            fields = {"verification_status": "OK", **result.model_dump(mode="json")}
        claims.append({**claim.model_dump(), "method": methods[claim.id], **fields})
    progress("finalizing", total, total)
    partial = bool(
        batch.warnings or summary["verification_errors"] or incomplete(coverage)
    )
    pr = {k: v for k, v in snapshot["pr"].items() if k != "body"}
    evidence = []
    for row in snapshot["evidence"]:
        if row["id"] in cited:
            item = preview(row)
            item["source_url"] = row.get("source_url")
            evidence.append(item)
    if summary["verification_errors"] and save_retry:
        pending = [
            (claim, rows)
            for claim, rows in work
            if isinstance(results[claim.id], ProviderError)
        ]
        keep = cited | {r["id"] for _, rows in pending for r in rows}
        compact = {
            **snapshot,
            "pr": pr,
            "evidence": [
                {**preview(r), "source_url": r.get("source_url")}
                for r in snapshot["evidence"]
                if r["id"] in keep
            ],
        }
        save_retry(
            RetryState(
                compact,
                batch,
                {k: v for k, v in results.items() if not isinstance(v, ProviderError)},
                methods,
                pending,
            )
        )
    return {
        "schema_version": "1.0",
        "id": job_id,
        "snapshot_id": snapshot["snapshot_id"],
        "status": "partial" if partial else "completed",
        "pr": pr,
        "retrieved_at": snapshot.get("retrieved_at"),
        "coverage": coverage,
        "summary": summary,
        "second_pass": reviewed,
        "claims": claims,
        "evidence": evidence,
        "disclaimer": DISCLAIMER,
    }


async def analyze(
    job_id: str,
    url: str | None,
    settings: Settings,
    progress: Callable,
    retry: RetryState | None = None,
    save_retry: Callable | None = None,
):
    start = monotonic()
    async with asyncio.timeout(settings.analysis_timeout_seconds):
        progress("retrieving" if retry else "fetching")
        if url is None:
            provider = DemoProvider()
            snapshot = demo_snapshot()
        else:
            provider = Groq(settings)
            provider.deadline = start + settings.analysis_timeout_seconds
            snapshot = retry.snapshot if retry else await fetch_snapshot(url, settings)
        report = await build_report(
            job_id, snapshot, provider, settings.max_claims, progress, retry, save_retry
        )
        report["synthetic"] = url is None
        report["telemetry"] = {
            "provider": "sample" if url is None else "groq",
            "model": getattr(provider, "model", None),
            "llm_calls": getattr(provider, "calls", 0),
            "reused_claims": len(retry.finished) if retry else 0,
            "rate_limits": getattr(provider, "rate_limits", 0),
            "wait_seconds": round(getattr(provider, "waited", 0), 2),
            "duration_ms": int((monotonic() - start) * 1000),
            "prompt_version": claim_extractor.PROMPT_VERSION,
            "verifier_version": verifier.PROMPT_VERSION,
            "input_tokens": getattr(provider, "input_tokens", None),
            "output_tokens": getattr(provider, "output_tokens", None),
            "estimated_cost_usd": None,
        }
        return report
