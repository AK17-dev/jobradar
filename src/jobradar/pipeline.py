"""The daily run: collect -> dedupe -> scam check -> extract -> fit score -> decide.

Every stage is timed, so the run report already shows where the time goes. In Phase 6
these timings move into Langfuse traces.

Stages not built yet are explicit placeholders that say so in the status, rather than
fake results.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from datetime import UTC, datetime

from jobradar.config import Settings
from jobradar.dedupe import dedupe
from jobradar.models import JobStatus, Lead, ProcessedJob, RunReport, StageTiming
from jobradar.scam import check_rules
from jobradar.sources.base import Source


def _timed[T, U](
    name: str, fn: Callable[[list[T]], list[U]], items: list[T], timings: list[StageTiming]
) -> list[U]:
    start = time.perf_counter()
    out = fn(items)
    timings.append(
        StageTiming(
            stage=name,
            seconds=round(time.perf_counter() - start, 4),
            items_in=len(items),
            items_out=len(out),
        )
    )
    return out


def _decide(job: ProcessedJob, settings: Settings) -> JobStatus:
    if job.scam and job.scam.probability >= settings.scam_block_threshold:
        return JobStatus.BLOCKED
    if not job.lead.has_description:
        return JobStatus.LOW_INFO
    if job.fit is None:
        return JobStatus.UNSCORED  # Phase 4 builds fit scoring
    if job.fit.total < settings.min_fit_score:
        return JobStatus.BELOW_THRESHOLD
    return JobStatus.DIGEST


def run(sources: Iterable[Source], settings: Settings) -> RunReport:
    started = datetime.now(UTC)
    timings: list[StageTiming] = []

    def collect(_: list[None]) -> list[Lead]:
        leads: list[Lead] = []
        for source in sources:
            leads.extend(source.fetch())
        return leads

    leads = _timed("collect", collect, [], timings)
    leads = _timed("dedupe", lambda xs: dedupe(xs, settings.dedupe_similarity), leads, timings)

    def scam_check(xs: list[Lead]) -> list[ProcessedJob]:
        return [
            ProcessedJob(lead=lead, scam=check_rules(lead), status=JobStatus.UNSCORED)
            for lead in xs
        ]

    jobs = _timed("scam_check", scam_check, leads, timings)

    # Phase 2: extract (LLM -> ExtractedJob) and enrich low-info leads.
    # Phase 4: fit score against your CV.

    def decide(xs: list[ProcessedJob]) -> list[ProcessedJob]:
        return [j.model_copy(update={"status": _decide(j, settings)}) for j in xs]

    jobs = _timed("decide", decide, jobs, timings)
    return RunReport(started_at=started, finished_at=datetime.now(UTC), timings=timings, jobs=jobs)
