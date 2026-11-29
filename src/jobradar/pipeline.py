"""The daily run: collect -> dedupe -> skip known -> scam check -> extract -> fit -> decide -> save.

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
from jobradar.store import Store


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


def _skip_known(leads: list[Lead], store: Store) -> list[Lead]:
    """Drop jobs an earlier run already processed.

    One exception: if we only had title + company before and this source brings the full
    description, the job goes through again so it can be scored properly.
    """
    fresh: list[Lead] = []
    for lead in leads:
        existing = store.find_existing(lead)
        if existing is None:
            fresh.append(lead)
        elif lead.has_description and not existing.lead.has_description:
            seen = {*existing.lead.also_seen_at, lead.key, *lead.also_seen_at}
            seen.discard(existing.lead.key)
            fresh.append(
                existing.lead.model_copy(
                    update={"description": lead.description, "also_seen_at": sorted(seen)}
                )
            )
        else:
            store.touch(existing.lead.key, [lead.key, *lead.also_seen_at])
    return fresh


def run(sources: Iterable[Source], settings: Settings, store: Store | None = None) -> RunReport:
    """Run once. Without a store (dry run) an in-memory database is used and thrown away."""
    started = datetime.now(UTC)
    timings: list[StageTiming] = []
    sources = list(sources)
    store = store or Store("sqlite://")

    def collect(_: list[None]) -> list[Lead]:
        leads: list[Lead] = []
        for source in sources:
            leads.extend(source.fetch())
        return leads

    leads = _timed("collect", collect, [], timings)
    leads = _timed("dedupe", lambda xs: dedupe(xs, settings.dedupe_similarity), leads, timings)
    unique = len(leads)
    leads = _timed("skip_known", lambda xs: _skip_known(xs, store), leads, timings)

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

    def save(xs: list[ProcessedJob]) -> list[ProcessedJob]:
        store.save(xs)
        # Mark emails as read only after their jobs are safely saved.
        for source in sources:
            if processed := getattr(source, "processed_ids", None):
                store.mark_messages(source.name, processed)
        return xs

    jobs = _timed("save", save, jobs, timings)
    report = RunReport(
        started_at=started,
        finished_at=datetime.now(UTC),
        timings=timings,
        jobs=jobs,
        known_jobs=unique - len(leads),
    )
    store.record_run(report)
    return report
