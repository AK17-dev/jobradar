"""Merge the same job seen on several sources into one lead.

Two leads are the same job when the company matches after normalising and the titles
are near-identical. "Full Stack Engineer" and "Senior Software Engineer" at the same
company stay separate.
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

from jobradar.models import Lead

_COMPANY_SUFFIXES = {
    "inc",
    "llc",
    "ltd",
    "limited",
    "sal",
    "sarl",
    "gmbh",
    "ug",
    "co",
    "corp",
    "corporation",
    "company",
    "plc",
    "bv",
    "sa",
    "ag",
    "fzco",
    "fze",
    "fz",
    "llp",
}

_TITLE_ALIASES = {
    "sr": "senior",
    "jr": "junior",
    "eng": "engineer",
    "engr": "engineer",
    "dev": "developer",
    "swe": "software engineer",
    "fullstack": "full stack",
    "frontend": "front end",
    "backend": "back end",
    "ml": "machine learning",
}

# Words that change what the job is: if one title has it and the other doesn't, they differ.
_DISTINGUISHING = {"senior", "junior", "lead", "principal", "staff", "intern", "head", "manager"}


def _ascii_words(text: str) -> list[str]:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = text.lower().replace("-", " ").replace("/", " ")
    return re.findall(r"[a-z0-9+#]+", text)


def normalize_company(name: str) -> str:
    words = [w for w in _ascii_words(name.replace(".", "")) if w not in _COMPANY_SUFFIXES]
    return " ".join(words)


def normalize_title(title: str) -> str:
    title = re.sub(r"\(.*?\)", " ", title)  # drop "(m/f/d)", "(Remote)" etc.
    words: list[str] = []
    for w in _ascii_words(title):
        words.extend(_TITLE_ALIASES.get(w, w).split())
    return " ".join(words)


def normalize_location(location: str) -> str:
    return " ".join(_ascii_words(location.split(",")[0])) if location else ""


def same_job(a: Lead, b: Lead, threshold: float = 0.88) -> bool:
    if normalize_company(a.company) != normalize_company(b.company):
        return False

    loc_a, loc_b = normalize_location(a.location), normalize_location(b.location)
    if loc_a and loc_b and loc_a != loc_b:
        return False

    ta, tb = normalize_title(a.title), normalize_title(b.title)
    if (set(ta.split()) & _DISTINGUISHING) != (set(tb.split()) & _DISTINGUISHING):
        return False
    return SequenceMatcher(None, ta, tb).ratio() >= threshold


def _richer(a: Lead, b: Lead) -> tuple[Lead, Lead]:
    """Return (keep, drop): keep the lead with a description, else the earlier one."""
    if b.has_description and not a.has_description:
        return b, a
    return a, b


def dedupe(leads: list[Lead], threshold: float = 0.88) -> list[Lead]:
    kept: list[Lead] = []
    for lead in leads:
        for i, existing in enumerate(kept):
            if same_job(existing, lead, threshold):
                keep, drop = _richer(existing, lead)
                keep = keep.model_copy(deep=True)
                seen = {*keep.also_seen_at, drop.key, *drop.also_seen_at}
                seen.discard(keep.key)
                keep.also_seen_at = sorted(seen)
                kept[i] = keep
                break
        else:
            kept.append(lead)
    return kept
