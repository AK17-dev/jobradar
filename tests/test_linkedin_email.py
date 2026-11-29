"""Parser tests against a real LinkedIn alert email (tokens and personal details removed)."""

from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from pathlib import Path

import pytest

from jobradar.sources.linkedin_email import canonical_url, parse_alert_email

FIXTURE = Path(__file__).parent / "fixtures" / "linkedin_alert_digest.eml"

EXPECTED = [
    # (job id, title, company, location)
    ("4493889747", "Junior Software Engineer (Full-Stack)", "Coretas", "Greece"),
    ("4494202303", "AI Agent Engineer", "Binaia", "Spain"),
    ("4493896508", "AGENT ENGINEER – AI NATIVE", "CAS Training", "Spain"),
    ("4494201176", "Junior Full Stack Engineer", "Code Compass 🧭", "Munich"),
    ("4471438414", "AI Engineer", "BOI", "Portugal"),
    ("4236410866", "Programista Full Stack", "nanoinflu", "Poland"),
]


@pytest.fixture
def raw() -> bytes:
    return FIXTURE.read_bytes()


def _without_html(raw: bytes) -> bytes:
    """The same email, plain-text part only."""
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    out = EmailMessage()
    out["Subject"], out["Date"] = msg["Subject"], msg["Date"]
    out.set_content(msg.get_body(preferencelist=("plain",)).get_content())
    return out.as_bytes()


def test_parses_every_job_from_html(raw):
    leads = parse_alert_email(raw)
    got = [(lead.source_id, lead.title, lead.company, lead.location) for lead in leads]
    assert got == EXPECTED


def test_html_gives_workplace_and_tags(raw):
    leads = {lead.source_id: lead for lead in parse_alert_email(raw)}
    assert all(lead.workplace == "remote" for lead in leads.values())
    assert leads["4494202303"].tags == ["Actively recruiting", "Easy Apply"]
    assert leads["4493889747"].tags == ["Easy Apply"]


def test_urls_have_no_tracking_tokens(raw):
    for lead in parse_alert_email(raw):
        assert str(lead.url) == canonical_url(lead.source_id)
        assert "?" not in str(lead.url)


def test_received_at_comes_from_the_email_date(raw):
    lead = parse_alert_email(raw)[0]
    assert lead.received_at.isoformat() == "2026-11-29T06:01:07+00:00"


def test_leads_have_no_description(raw):
    # Alert emails never contain the description; Phase 2 enriches these.
    assert not any(lead.has_description for lead in parse_alert_email(raw))


def test_falls_back_to_plain_text(raw):
    leads = parse_alert_email(_without_html(raw))
    got = [(lead.source_id, lead.title, lead.company, lead.location) for lead in leads]
    assert got == EXPECTED
    assert all(lead.workplace is None for lead in leads)  # plain text doesn't say


def test_unrelated_email_gives_no_jobs(caplog):
    msg = EmailMessage()
    msg["Subject"] = "Your invoice"
    msg.set_content("Thanks for your payment.")
    assert parse_alert_email(msg.as_bytes()) == []
    assert "template may have changed" in caplog.text
