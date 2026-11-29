"""Command line entry point.

jobradar run --dry-run          # sample data, no keys, no network
jobradar run --dry-run --json   # same, machine-readable
"""

from __future__ import annotations

import argparse
import sys

from jobradar.config import get_settings
from jobradar.models import JobStatus, RunReport
from jobradar.pipeline import run
from jobradar.sources import SampleSource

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
        print(f"  [{_LABEL[job.status]:<8}] {lead.title} | {lead.company}  {scam}{merged}")
        if job.status == JobStatus.BLOCKED and job.scam:
            for flag in job.scam.flags:
                print(f"               x {flag.message}")

    print(
        f"\n{len(report.jobs)} unique jobs · {report.count(JobStatus.BLOCKED)} blocked · "
        f"{report.count(JobStatus.LOW_INFO)} need a manual check\n"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jobradar")
    sub = parser.add_subparsers(dest="command", required=True)
    run_p = sub.add_parser("run", help="Run the pipeline once")
    run_p.add_argument("--dry-run", action="store_true", help="Use sample data (Phase 0 default)")
    run_p.add_argument("--json", action="store_true", help="Print the full report as JSON")
    args = parser.parse_args(argv)

    if args.command == "run":
        if not args.dry_run:
            print("Live sources arrive in Phase 1. Use --dry-run for now.", file=sys.stderr)
            return 2
        report = run([SampleSource()], get_settings())
        if args.json:
            print(report.model_dump_json(indent=2))
        else:
            _print_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
