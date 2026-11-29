"""Data models shared by every pipeline stage.

The core idea carried over from the screenshot-to-bug-report capstone: every value the
AI produces says *where it came from* (read in the text, guessed, or missing), so the
dashboard never presents a guess as a fact.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field, HttpUrl


class Basis(StrEnum):
    OBSERVED = "observed"  # stated in the posting text
    INFERRED = "inferred"  # guessed by the model from context
    NOT_STATED = "not_stated"  # the posting does not say


class Sourced[T](BaseModel):
    """A value plus how it was obtained and how sure we are."""

    value: T | None = None
    basis: Basis = Basis.NOT_STATED
    confidence: float = Field(0.0, ge=0, le=1)


class Lead(BaseModel):
    """A job we have heard about. May be only a title and company (e.g. from an alert email)."""

    source: str  # e.g. "linkedin_email", "greenhouse", "sample"
    source_id: str  # id unique within that source
    title: str
    company: str
    location: str = ""
    workplace: str | None = None  # "remote", "hybrid", "on-site", or None if unknown
    tags: list[str] = Field(default_factory=list)  # e.g. "Easy Apply", "Actively recruiting"
    url: HttpUrl | None = None
    description: str | None = None  # full text, if the source gives it
    received_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    also_seen_at: list[str] = Field(default_factory=list)  # other sources merged by dedupe

    @property
    def key(self) -> str:
        return f"{self.source}:{self.source_id}"

    @property
    def has_description(self) -> bool:
        return bool(self.description and len(self.description.strip()) >= 80)


class ExtractedJob(BaseModel):
    """Clean fields pulled out of a posting. Filled by the LLM in Phase 2."""

    seniority: Sourced[str] = Field(default_factory=Sourced)
    remote: Sourced[bool] = Field(default_factory=Sourced)
    salary: Sourced[str] = Field(default_factory=Sourced)
    skills: Sourced[list[str]] = Field(default_factory=Sourced)
    years_required: Sourced[int] = Field(default_factory=Sourced)
    visa_sponsorship: Sourced[bool] = Field(default_factory=Sourced)


class RedFlag(BaseModel):
    code: str
    message: str
    weight: float = Field(ge=0, le=1)


class ScamVerdict(BaseModel):
    probability: float = Field(ge=0, le=1)
    flags: list[RedFlag] = Field(default_factory=list)
    method: str = "rules"  # "rules" now; "rules+llm" from Phase 3


class FitReason(BaseModel):
    kind: str  # "match" or "gap"
    text: str
    evidence: str | None = None  # the CV line that backs it up


class FitScore(BaseModel):
    total: int = Field(ge=0, le=100)
    breakdown: dict[str, int] = Field(default_factory=dict)
    reasons: list[FitReason] = Field(default_factory=list)


class JobStatus(StrEnum):
    BLOCKED = "blocked"  # scam
    LOW_INFO = "low_info"  # no description found; check manually
    UNSCORED = "unscored"  # fit scoring not built yet (Phase 4)
    BELOW_THRESHOLD = "below_threshold"
    DIGEST = "digest"  # good enough to send you


class ProcessedJob(BaseModel):
    lead: Lead
    extracted: ExtractedJob | None = None
    scam: ScamVerdict | None = None
    fit: FitScore | None = None
    status: JobStatus


class StageTiming(BaseModel):
    stage: str
    seconds: float
    items_in: int
    items_out: int


class RunReport(BaseModel):
    started_at: datetime
    finished_at: datetime
    timings: list[StageTiming]
    jobs: list[ProcessedJob]  # new (or upgraded) jobs processed in this run
    known_jobs: int = 0  # leads skipped because an earlier run already processed them

    def count(self, status: JobStatus) -> int:
        return sum(1 for j in self.jobs if j.status == status)
