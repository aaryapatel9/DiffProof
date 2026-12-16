from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .urls import parse_pr_url


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class AnalysisRequest(Contract):
    pr_url: str

    @field_validator("pr_url")
    @classmethod
    def normalize(cls, value: str) -> str:
        return parse_pr_url(value).url


class PullRequestMetadata(AnalysisRequest):
    title: str
    body: str | None
    head_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    base_sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    changed_files: int = Field(ge=0)


class Sample(Contract):
    synthetic: Literal[True]
    pr: PullRequestMetadata


class Claim(Contract):
    source_field: Literal["title", "body"]
    source_quote: str = Field(min_length=1)
    statement: str = Field(min_length=1)
    category: Literal[
        "FUNCTIONALITY",
        "BUG_FIX",
        "TESTING",
        "CI",
        "PERFORMANCE",
        "SECURITY",
        "DOCUMENTATION",
        "COMPATIBILITY",
        "METRICS",
        "OTHER",
    ]


class Extraction(Contract):
    claims: list[Claim] = Field(max_length=12)
    limit_reached: bool


class Verdict(StrEnum):
    SUPPORTED = "SUPPORTED"
    CONTRADICTED = "CONTRADICTED"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    NOT_VERIFIABLE = "NOT_VERIFIABLE"


class Verification(Contract):
    verdict: Verdict
    reason: str = Field(min_length=1, max_length=500)
    evidence_ids: list[str]
    limitations: list[str] = Field(max_length=4)
    recommended_action: str | None

    @model_validator(mode="after")
    def require_citations(self) -> Self:
        if (
            self.verdict in (Verdict.SUPPORTED, Verdict.CONTRADICTED)
            and not self.evidence_ids
        ):
            raise ValueError("Direct evidence required")
        return self

    def validate_selection(self, selected_ids: set[str]) -> None:
        if not set(self.evidence_ids).issubset(selected_ids):
            raise ValueError("Citation outside selected evidence")
