"""Command line entry point.

jobradar run --dry-run          # sample data, no keys, no network
jobradar auth                   # one-time Gmail login (opens a browser)
jobradar run                    # live: read job alerts from Gmail
jobradar parse-eml FILE.eml     # test the parser on a downloaded email
add --json to run/parse-eml for machine-readable output
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from jobradar.config import Settings, get_settings
from jobradar.models import JobStatus, RunReport
from jobradar.pipeline import run
from jobradar.sources import SampleSource
from jobradar.sources.gmail import GmailSource, build_service
from jobradar.sources.linkedin_email import parse_alert_email
from jobradar.store import Store

_LABEL = {
    JobStatus.DIGEST: "DIGEST",
    JobStatus.UNSCORED: "UNSCORED",
    JobStatus.LOW_INFO: "LOW INFO",
    JobStatus.BLOCKED: "BLOCKED",
    JobStatus.BELOW_THRESHOLD: "BELOW",
}


def _print_report(report: RunReport) -> None:
    print("\nStages")
    for t in report.timings:
        print(f"  {t.stage:<11} {t.items_in:>4} -> {t.items_out:<4} {t.seconds * 1000:8.1f} ms")

    print("\nJobs")
    for job in report.jobs:
        lead = job.lead
        scam = f"scam {job.scam.probability:.0%}" if job.scam else ""
        merged = f"  (+{len(lead.also_seen_at)} duplicate)" if lead.also_seen_at else ""
        place = ", ".join(filter(None, [lead.location, lead.workplace]))
        place = f" ({place})" if place else ""
        print(f"  [{_LABEL[job.status]:<8}] {lead.title} | {lead.company}{place}  {scam}{merged}")
        if job.status == JobStatus.BLOCKED and job.scam:
            for flag in job.scam.flags:
                print(f"               x {flag.message}")

    print(
        f"\n{len(report.jobs)} new jobs · {report.known_jobs} already seen · "
        f"{report.count(JobStatus.BLOCKED)} blocked · "
        f"{report.count(JobStatus.LOW_INFO)} need a manual check\n"
    )


def _gmail_source(
    settings: Settings, store: Store | None = None, interactive: bool = False
) -> GmailSource:
    service = build_service(
        settings.gmail_credentials_path, settings.gmail_token_path, interactive=interactive
    )
    return GmailSource(
        service,
        settings.gmail_query,
        settings.gmail_max_messages,
        is_seen=store.message_seen if store else (lambda _id: False),
    )


def _print_jobs(store: Store, status: JobStatus | None, limit: int) -> None:
    for job in store.list_jobs(status, limit):
        lead = job.lead
        place = ", ".join(filter(None, [lead.location, lead.workplace]))
        print(
            f"  [{_LABEL[job.status]:<8}] {lead.title} | {lead.company} ({place})  {lead.url or ''}"
        )
    counts = store.count_jobs()
    total = sum(counts.values())
    summary = ", ".join(f"{n} {s}" for s, n in sorted(counts.items()))
    print(f"\n{total} jobs saved ({summary})" if total else "\nNo jobs saved yet.")


def main(argv: list[str] | None = None) -> int:
    # Windows consoles can't always print emoji in company names; never crash on that.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    parser = argparse.ArgumentParser(prog="jobradar")
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="Run the pipeline once")
    run_p.add_argument("--dry-run", action="store_true", help="Use sample data, no Gmail")
    run_p.add_argument("--json", action="store_true", help="Print the full report as JSON")

    sub.add_parser("auth", help="Log in to Gmail once and save token.json")

    jobs_p = sub.add_parser("jobs", help="List jobs saved by earlier runs")
    jobs_p.add_argument("--status", choices=[s.value for s in JobStatus])
    jobs_p.add_argument("--limit", type=int, default=30)

    eml_p = sub.add_parser("parse-eml", help="Parse a downloaded LinkedIn alert email")
    eml_p.add_argument("file", type=Path)
    eml_p.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    settings = get_settings()

    if args.command == "auth":
        _gmail_source(settings, interactive=True)
        print(f"Gmail connected. Token saved to {settings.gmail_token_path}")
        return 0

    if args.command == "jobs":
        status = JobStatus(args.status) if args.status else None
        _print_jobs(Store(settings.database_url), status, args.limit)
        return 0

    if args.command == "parse-eml":
        if not args.file.is_file():
            print(f"File not found: {args.file}", file=sys.stderr)
            print("Tip: put the path in quotes if it contains spaces.", file=sys.stderr)
            return 2
        leads = parse_alert_email(args.file.read_bytes())
        if args.json:
            print(json.dumps([lead.model_dump(mode="json") for lead in leads], indent=2))
        else:
            for lead in leads:
                place = ", ".join(filter(None, [lead.location, lead.workplace]))
                print(f"  {lead.title} | {lead.company} ({place})  {lead.url}")
            print(f"\n{len(leads)} jobs found")
        return 0 if leads else 1

    # run: the dry run uses a throwaway in-memory database and never touches jobradar.db
    store = None if args.dry_run else Store(settings.database_url)
    try:
        source = SampleSource() if args.dry_run else _gmail_source(settings, store)
    except (RuntimeError, FileNotFoundError) as err:
        print(err, file=sys.stderr)
        return 2
    report = run([source], settings, store)
    if args.json:
        print(report.model_dump_json(indent=2))
    else:
        _print_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
