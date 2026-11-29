"""Every place jobs come from implements this one method.

Planned sources:
- Phase 1: LinkedIn / Indeed alert emails via the Gmail API (leads: title, company, location)
- Phase 2: company hiring-system APIs (Greenhouse, Lever, Ashby) with full descriptions
"""

from typing import Protocol

from jobradar.models import Lead


class Source(Protocol):
    name: str

    def fetch(self) -> list[Lead]: ...
