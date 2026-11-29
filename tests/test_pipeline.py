from jobradar.cli import main
from jobradar.config import Settings
from jobradar.models import JobStatus
from jobradar.pipeline import run
from jobradar.sources import SampleSource


def test_dry_run_on_sample_data():
    report = run([SampleSource()], Settings())

    assert [t.stage for t in report.timings] == [
        "collect",
        "dedupe",
        "skip_known",
        "scam_check",
        "decide",
        "save",
    ]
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
    assert "5 new jobs · 0 already seen · 1 blocked · 1 need a manual check" in out


def test_live_run_without_gmail_login_fails_cleanly(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)  # no token.json here
    assert main(["run"]) == 2
    assert "jobradar auth" in capsys.readouterr().err


def test_cli_parse_eml(capsys):
    from pathlib import Path

    fixture = Path(__file__).parent / "fixtures" / "linkedin_alert_digest.eml"
    assert main(["parse-eml", str(fixture)]) == 0
    assert "6 jobs found" in capsys.readouterr().out


def test_parse_eml_missing_file_gives_a_clear_message(capsys):
    assert main(["parse-eml", "no-such-file.eml"]) == 2
    assert "File not found" in capsys.readouterr().err


def test_dry_run_does_not_create_a_database(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert main(["run", "--dry-run"]) == 0
    assert not (tmp_path / "jobradar.db").exists()


def test_jobs_command_on_empty_database(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["jobs"]) == 0
    assert "No jobs saved yet." in capsys.readouterr().out
