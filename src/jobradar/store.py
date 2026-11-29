"""Remembers jobs between runs, so each job is processed (and paid for) once.

SQLite by default: one file, no setup. The same code runs on Postgres (e.g. Supabase) by
setting JOBRADAR_DATABASE_URL, which is what the scheduled cloud run will use in Phase 5.

Tables
- jobs                one row per unique job, the full ProcessedJob as JSON
- lead_keys           every source key that points to a job ("linkedin_email:123" -> job)
- processed_messages  emails already read, so they are never fetched twice
- runs                one row per run, with stage timings (input for the Phase 6 metrics)
"""

from __future__ import annotations

from datetime import UTC, datetime

import sqlalchemy as sa

from jobradar.dedupe import normalize_company, same_job
from jobradar.models import JobStatus, Lead, ProcessedJob, RunReport

metadata = sa.MetaData()

jobs = sa.Table(
    "jobs",
    metadata,
    sa.Column("key", sa.String(200), primary_key=True),
    sa.Column("company_norm", sa.String(200), index=True, nullable=False),
    sa.Column("title", sa.String(500), nullable=False),
    sa.Column("company", sa.String(300), nullable=False),
    sa.Column("status", sa.String(30), index=True, nullable=False),
    sa.Column("scam_probability", sa.Float),
    sa.Column("first_seen", sa.DateTime(timezone=True), nullable=False),
    sa.Column("last_seen", sa.DateTime(timezone=True), nullable=False),
    sa.Column("times_seen", sa.Integer, nullable=False, default=1),
    sa.Column("data", sa.JSON, nullable=False),
)

lead_keys = sa.Table(
    "lead_keys",
    metadata,
    sa.Column("key", sa.String(200), primary_key=True),
    sa.Column("job_key", sa.String(200), sa.ForeignKey("jobs.key"), nullable=False),
)

processed_messages = sa.Table(
    "processed_messages",
    metadata,
    sa.Column("id", sa.String(200), primary_key=True),
    sa.Column("source", sa.String(50), nullable=False),
    sa.Column("leads", sa.Integer, nullable=False),
    sa.Column("processed_at", sa.DateTime(timezone=True), nullable=False),
)

runs = sa.Table(
    "runs",
    metadata,
    sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
    sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("new_jobs", sa.Integer, nullable=False),
    sa.Column("known_jobs", sa.Integer, nullable=False),
    sa.Column("data", sa.JSON, nullable=False),
)


def _now() -> datetime:
    return datetime.now(UTC)


class Store:
    def __init__(self, url: str = "sqlite:///jobradar.db") -> None:
        self.engine = sa.create_engine(url)
        metadata.create_all(self.engine)

    # ---- jobs -------------------------------------------------------------------------

    def find_existing(self, lead: Lead) -> ProcessedJob | None:
        """The stored job this lead refers to: exact key first, then fuzzy same-company match."""
        keys = [lead.key, *lead.also_seen_at]
        with self.engine.connect() as conn:
            job_key = conn.execute(
                sa.select(lead_keys.c.job_key).where(lead_keys.c.key.in_(keys)).limit(1)
            ).scalar()
            if job_key:
                row = conn.execute(sa.select(jobs.c.data).where(jobs.c.key == job_key)).scalar()
                return ProcessedJob.model_validate(row) if row else None

            rows = conn.execute(
                sa.select(jobs.c.data).where(jobs.c.company_norm == normalize_company(lead.company))
            ).scalars()
            for data in rows:
                stored = ProcessedJob.model_validate(data)
                if same_job(stored.lead, lead):
                    return stored
        return None

    def touch(self, job_key: str, seen_keys: list[str]) -> None:
        """Record that a known job showed up again."""
        with self.engine.begin() as conn:
            conn.execute(
                sa.update(jobs)
                .where(jobs.c.key == job_key)
                .values(last_seen=_now(), times_seen=jobs.c.times_seen + 1)
            )
            self._link_keys(conn, job_key, seen_keys)

    def save(self, processed: list[ProcessedJob]) -> None:
        now = _now()
        with self.engine.begin() as conn:
            for job in processed:
                lead = job.lead
                values = {
                    "company_norm": normalize_company(lead.company),
                    "title": lead.title,
                    "company": lead.company,
                    "status": job.status.value,
                    "scam_probability": job.scam.probability if job.scam else None,
                    "last_seen": now,
                    "data": job.model_dump(mode="json"),
                }
                exists = conn.execute(sa.select(jobs.c.key).where(jobs.c.key == lead.key)).scalar()
                if exists:
                    conn.execute(sa.update(jobs).where(jobs.c.key == lead.key).values(**values))
                else:
                    conn.execute(
                        sa.insert(jobs).values(key=lead.key, first_seen=now, times_seen=1, **values)
                    )
                self._link_keys(conn, lead.key, [lead.key, *lead.also_seen_at])

    @staticmethod
    def _link_keys(conn: sa.Connection, job_key: str, keys: list[str]) -> None:
        known = set(
            conn.execute(sa.select(lead_keys.c.key).where(lead_keys.c.key.in_(keys))).scalars()
        )
        for key in dict.fromkeys(keys):  # keep order, drop repeats
            if key not in known:
                conn.execute(sa.insert(lead_keys).values(key=key, job_key=job_key))

    def list_jobs(self, status: JobStatus | None = None, limit: int = 50) -> list[ProcessedJob]:
        query = sa.select(jobs.c.data).order_by(jobs.c.last_seen.desc()).limit(limit)
        if status:
            query = query.where(jobs.c.status == status.value)
        with self.engine.connect() as conn:
            return [ProcessedJob.model_validate(d) for d in conn.execute(query).scalars()]

    def count_jobs(self) -> dict[str, int]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                sa.select(jobs.c.status, sa.func.count()).group_by(jobs.c.status)
            ).all()
        return {status: n for status, n in rows}

    # ---- emails -----------------------------------------------------------------------

    def message_seen(self, message_id: str) -> bool:
        with self.engine.connect() as conn:
            return (
                conn.execute(
                    sa.select(processed_messages.c.id).where(processed_messages.c.id == message_id)
                ).scalar()
                is not None
            )

    def mark_messages(self, source: str, leads_per_message: dict[str, int]) -> None:
        now = _now()
        with self.engine.begin() as conn:
            for message_id, n in leads_per_message.items():
                if not conn.execute(
                    sa.select(processed_messages.c.id).where(processed_messages.c.id == message_id)
                ).scalar():
                    conn.execute(
                        sa.insert(processed_messages).values(
                            id=message_id, source=source, leads=n, processed_at=now
                        )
                    )

    # ---- runs -------------------------------------------------------------------------

    def record_run(self, report: RunReport) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                sa.insert(runs).values(
                    started_at=report.started_at,
                    finished_at=report.finished_at,
                    new_jobs=len(report.jobs),
                    known_jobs=report.known_jobs,
                    data={"timings": [t.model_dump() for t in report.timings]},
                )
            )
