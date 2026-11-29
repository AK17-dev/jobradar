"""Turn a LinkedIn job-alert email into leads.

Built from a real alert email (template `email_job_alert_digest_01`, Nov 2026). The email
has two versions of the same content:

- HTML: one `data-test-id="job-card"` block per job, with "Company · City (Remote)".
- Plain text: the same jobs separated by dashed lines, but without the workplace type.

We read the HTML first because it has more detail, and fall back to plain text if LinkedIn
changes the HTML. If both give nothing, we return an empty list and log a warning instead
of guessing.

What these emails do NOT contain: the job description. Leads from here are
title + company + location only; Phase 2 finds the full description elsewhere.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import parsedate_to_datetime

from bs4 import BeautifulSoup, Tag

from jobradar.models import Lead

log = logging.getLogger(__name__)

SOURCE = "linkedin_email"
SENDER = "jobalerts-noreply@linkedin.com"

_JOB_ID = re.compile(r"/jobs/view/(\d+)")
_WORKPLACE = re.compile(r"\s*\((remote|hybrid|on-site|onsite)\)\s*$", re.I)
_DASHES = re.compile(r"^-{10,}\s*$", re.M)
_NOISE_LINES = {
    "apply with resume & profile",
    "this company is actively hiring",
    "easy apply",
    "actively recruiting",
}


def canonical_url(job_id: str) -> str:
    """Job link without tracking tokens. Safe to store and share."""
    return f"https://www.linkedin.com/jobs/view/{job_id}/"


def _split_location(text: str) -> tuple[str, str | None]:
    match = _WORKPLACE.search(text)
    if not match:
        return text.strip(), None
    workplace = match.group(1).lower().replace("onsite", "on-site")
    return text[: match.start()].strip(), workplace


def _received_at(msg: EmailMessage) -> datetime:
    try:
        return parsedate_to_datetime(msg["Date"]).astimezone(UTC)
    except (TypeError, ValueError):
        return datetime.now(UTC)


def _job_id_in(card: Tag) -> str | None:
    for a in card.find_all("a", href=True):
        if match := _JOB_ID.search(a["href"]):
            return match.group(1)
    return None


def _parse_html(html: str, received_at: datetime) -> list[Lead]:
    soup = BeautifulSoup(html, "html.parser")
    leads: list[Lead] = []
    for card in soup.select('[data-test-id="job-card"]'):
        job_id = _job_id_in(card)
        title_el = card.select_one("a.font-bold")
        meta_el = card.select_one("p.text-xs")
        if not (job_id and title_el and meta_el):
            log.warning("Skipping a LinkedIn job card with missing fields")
            continue

        meta = meta_el.get_text(" ", strip=True)
        company, _, place = meta.rpartition(" · ")
        if not company:  # no separator: treat the whole line as the company
            company, place = meta, ""
        location, workplace = _split_location(place)
        tags = [
            t.get_text(strip=True)
            for t in card.select("p.job-card-flavor__detail")
            if t.get_text(strip=True)
        ]
        leads.append(
            Lead(
                source=SOURCE,
                source_id=job_id,
                title=title_el.get_text(" ", strip=True),
                company=company.strip(),
                location=location,
                workplace=workplace,
                tags=tags,
                url=canonical_url(job_id),
                received_at=received_at,
            )
        )
    return leads


def _parse_plain(text: str, received_at: datetime) -> list[Lead]:
    leads: list[Lead] = []
    for block in _DASHES.split(text):
        if "View job:" not in block:
            continue
        lines = [line.strip() for line in block.splitlines()]
        lines = [
            line
            for line in lines
            if line
            and line.lower() not in _NOISE_LINES
            and not line.lower().startswith("your job alert for")
        ]
        url_line = next((line for line in lines if line.startswith("View job:")), "")
        match = _JOB_ID.search(url_line)
        fields = [line for line in lines if not line.startswith("View job:")]
        if not match or len(fields) < 2:
            continue
        location, workplace = _split_location(fields[2] if len(fields) > 2 else "")
        leads.append(
            Lead(
                source=SOURCE,
                source_id=match.group(1),
                title=fields[0],
                company=fields[1],
                location=location,
                workplace=workplace,
                url=canonical_url(match.group(1)),
                received_at=received_at,
            )
        )
    return leads


def parse_alert_email(raw: bytes) -> list[Lead]:
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    received_at = _received_at(msg)

    html_part = msg.get_body(preferencelist=("html",))
    if html_part is not None:
        leads = _parse_html(html_part.get_content(), received_at)
        if leads:
            return leads
        log.warning("LinkedIn HTML had no job cards; trying the plain-text version")

    text_part = msg.get_body(preferencelist=("plain",))
    if text_part is not None:
        leads = _parse_plain(text_part.get_content(), received_at)
        if leads:
            return leads

    log.warning("No jobs found in email %r; the template may have changed", msg["Subject"])
    return []
