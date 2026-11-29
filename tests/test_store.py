"""Persistence: each job is processed once across runs."""

import pytest

from jobradar.config import Settings
from jobradar.models import JobStatus, Lead
from jobradar.pipeline import run
from jobradar.store import Store


class ListSource:
    name = "test"

    def __init__(self, leads):
        self.leads = leads

    def fetch(self):
        return list(self.leads)


def lead(sid, title="Full Stack Engineer", company="Electric Power Engineers", **kw):
    return Lead(
        source=kw.pop("source", "linkedin_email"),
        source_id=sid,
        title=title,
        company=company,
        location="Beirut",
        **kw,
    )


@pytest.fixture
def store(tmp_path):
    return Store(f"sqlite:///{tmp_path / 'test.db'}")


def test_second_run_skips_known_jobs(store):
    leads = [lead("1"), lead("2", title="Senior Software Engineer")]
    first = run([ListSource(leads)], Settings(), store)
    second = run([ListSource(leads)], Settings(), store)
    assert len(first.jobs) == 2 and first.known_jobs == 0
    assert second.jobs == [] and second.known_jobs == 2


def test_same_job_with_a_new_id_is_recognised(store):
    run([ListSource([lead("1")])], Settings(), store)
    report = run(
        [
            ListSource(
                [lead("99", title="Full-Stack Engineer", company="Electric Power Engineers SAL")]
            )
        ],
        Settings(),
        store,
    )
    assert report.jobs == [] and report.known_jobs == 1


def test_a_description_upgrades_a_low_info_job(store):
    run([ListSource([lead("1")])], Settings(), store)
    richer = lead("p1", source="careers_page", description="Build internal tools. " * 10)
    report = run([ListSource([richer])], Settings(), store)
    assert len(report.jobs) == 1
    job = report.jobs[0]
    assert job.lead.key == "linkedin_email:1"  # same job, not a new row
    assert job.status == JobStatus.UNSCORED  # no longer LOW_INFO
    assert job.lead.also_seen_at == ["careers_page:p1"]
    assert store.count_jobs() == {"unscored": 1}


def test_jobs_survive_a_new_store_on_the_same_file(tmp_path):
    url = f"sqlite:///{tmp_path / 'test.db'}"
    run([ListSource([lead("1")])], Settings(), Store(url))
    saved = Store(url).list_jobs()
    assert [j.lead.title for j in saved] == ["Full Stack Engineer"]


def test_repeat_sightings_are_counted(store):
    for _ in range(3):
        run([ListSource([lead("1")])], Settings(), store)
    with store.engine.connect() as conn:
        assert conn.exec_driver_sql("select times_seen from jobs").scalar() == 3
        assert conn.exec_driver_sql("select count(*) from runs").scalar() == 3


def test_messages_are_marked_only_after_saving(store):
    class Source(ListSource):
        name = "gmail"
        processed_ids = {"msg-1": 1}

    assert not store.message_seen("msg-1")
    run([Source([lead("1")])], Settings(), store)
    assert store.message_seen("msg-1")


def test_filter_by_status(store):
    run([ListSource([lead("1")])], Settings(), store)
    assert len(store.list_jobs(JobStatus.LOW_INFO)) == 1
    assert store.list_jobs(JobStatus.BLOCKED) == []
