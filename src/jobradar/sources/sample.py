"""Reads leads from a JSON file. Used for the dry run and in tests: no network, no keys."""

import json
from pathlib import Path

from jobradar.models import Lead

DEFAULT_SAMPLE = Path(__file__).resolve().parents[3] / "data" / "sample_leads.json"


class SampleSource:
    name = "sample"

    def __init__(self, path: Path = DEFAULT_SAMPLE) -> None:
        self.path = path

    def fetch(self) -> list[Lead]:
        rows = json.loads(self.path.read_text(encoding="utf-8"))
        return [Lead.model_validate(row) for row in rows]
