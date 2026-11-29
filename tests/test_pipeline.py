from jobradar.cli import main
from jobradar.config import Settings
from jobradar.models import JobStatus
from jobradar.pipeline import run
from jobradar.sources import SampleSource


def test_dry_run_on_sample_data():
    report = run([SampleSource()], Settings())

    assert [t.stage for t in report.timings] == ["collect", "dedupe", "scam_check", "decide"]
    assert report.timings[0].items_out == 6
    assert len(report.jobs) == 5  # the EPE Full Stack role appears twice

    by_title = {j.lead.title: j for j in report.jobs}
    assert by_title["AI Assistant (No Experience Needed)"].status == JobStatus.BLOCKED
    assert by_title["Senior Software Engineer"].status == JobStatus.LOW_INFO
    # Merged with the careers-page copy, so it now has a description.
    assert by_title["Full-Stack Engineer"].status == JobStatus.UNSCORED
    assert by_title["Full-Stack Engineer"].lead.also_seen_at == ["linkedin_email:epe-fullstack"]
    assert by_title["Junior Frontend Developer"].status == JobStatus.UNSCORED


def test_cli_dry_run(capsys):
    assert main(["run", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "5 unique jobs · 1 blocked · 1 need a manual check" in out


def test_cli_refuses_live_run_until_phase_1():
    assert main(["run"]) == 2
