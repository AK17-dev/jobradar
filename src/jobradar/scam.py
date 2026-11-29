"""Scam check, first layer: fast deterministic rules.

Rules catch the obvious signs at zero cost. Phase 3 adds an LLM pass for the subtle
ones, and the eval set measures whether that second layer is worth its price.

Each flag has a weight. Flags combine like independent evidence:
    probability = 1 - Π(1 - weight)
so one weak flag never blocks a job on its own, but several together do.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from jobradar.models import Lead, RedFlag, ScamVerdict

_FREE_EMAIL = re.compile(
    r"[\w.+-]+@(gmail|yahoo|hotmail|outlook|aol|proton(mail)?|icloud)\.[a-z.]+", re.I
)
_PAY_TO_START = re.compile(
    r"\b(training|registration|application|processing|onboarding|starter|equipment)\s+(fee|kit)"
    r"|\bpay\b[^.]{0,40}\b(fee|deposit|to start|upfront)\b"
    r"|\brefundable deposit\b",
    re.I,
)
_OFF_PLATFORM = re.compile(
    r"\b(only|exclusively)\b[^.]{0,30}\b(telegram|whatsapp|signal)\b"
    r"|\b(telegram|whatsapp)\b[^.]{0,20}\bonly\b",
    re.I,
)
_NO_EXPERIENCE = re.compile(r"\bno (prior )?experience\b", re.I)
_MONTHLY_PAY = re.compile(r"\$\s?(\d{1,3}(?:,\d{3})+|\d{4,6})\s*(?:/|per|a)\s*(?:month|mo)\b", re.I)
_URGENCY = re.compile(
    r"\b(limited (spots|slots|positions)|reply within \d+ ?(hours|hrs)|act now|"
    r"no interview( needed| required)?)\b",
    re.I,
)

Rule = Callable[[str], RedFlag | None]


def _rule(pattern: re.Pattern[str], code: str, message: str, weight: float) -> Rule:
    def check(text: str) -> RedFlag | None:
        return RedFlag(code=code, message=message, weight=weight) if pattern.search(text) else None

    return check


def _unrealistic_pay(text: str) -> RedFlag | None:
    if not _NO_EXPERIENCE.search(text):
        return None
    for m in _MONTHLY_PAY.finditer(text):
        if int(m.group(1).replace(",", "")) >= 5000:
            return RedFlag(
                code="unrealistic_pay",
                message="High monthly pay for a role that needs no experience",
                weight=0.4,
            )
    return None


RULES: list[Rule] = [
    _rule(_PAY_TO_START, "asks_for_payment", "Asks you to pay a fee or deposit", 0.7),
    _rule(_OFF_PLATFORM, "off_platform_contact", "Contact only through Telegram/WhatsApp", 0.4),
    _rule(_FREE_EMAIL, "free_email_domain", "Recruiter uses a free email address", 0.3),
    _unrealistic_pay,
    _rule(_URGENCY, "pressure_tactics", "Pressure tactics (urgency, no interview)", 0.15),
]


def check_rules(lead: Lead) -> ScamVerdict:
    text = " ".join(filter(None, [lead.title, lead.company, lead.description]))
    flags = [flag for rule in RULES if (flag := rule(text)) is not None]
    p_clean = 1.0
    for flag in flags:
        p_clean *= 1 - flag.weight
    return ScamVerdict(probability=round(1 - p_clean, 4), flags=flags, method="rules")
