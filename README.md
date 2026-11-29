# JobRadar

An AI agent that reads job postings every morning, blocks the scams, and sends you only the
jobs that fit your CV, each with the reasons it fits.

> **Status: Phase 0 of 8.** The pipeline skeleton, dedupe and rule-based scam check work on
> sample data. Live sources, the LLM stages and the dashboard are built in later phases (see
> the roadmap below).

## How it works

```
sources ─► collect ─► dedupe ─► scam check ─► extract ─► fit score ─► digest
(Gmail alerts,                  (rules, then   (LLM ->     (vs. your CV,
 company APIs)                   LLM)           schema)     with evidence)
```

Every value the LLM produces records where it came from: **observed** in the text, **inferred**,
or **not stated**. The dashboard never shows a guess as a fact.

## Run it (no keys needed)

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run jobradar run --dry-run
uv run pytest
```

Or with Docker:

```bash
docker build -t jobradar .
docker run --rm jobradar
```

Example output:

```
Jobs
  [UNSCORED] Full-Stack Engineer | Electric Power Engineers SAL  scam 0%  (+1 duplicate)
  [LOW INFO] Senior Software Engineer | Electric Power Engineers  scam 0%
  [BLOCKED ] AI Assistant (No Experience Needed) | GlobalTech Solutions  scam 94%
               x Asks you to pay a fee or deposit
               x Contact only through Telegram/WhatsApp
               ...
  [UNSCORED] Junior Frontend Developer | Small Studio  scam 30%
```

## Design decisions

- **Dedupe before any LLM call.** The same job often arrives from several sources. Merging
  first means we pay for one extraction, not four. When copies merge, the one with a full
  description wins, and the others are kept in `also_seen_at`.
- **Seniority words block a merge.** "Software Engineer" and "Senior Software Engineer" at the
  same company are different jobs, even though the titles are 90% similar as strings.
- **Scam rules combine as independent evidence:** `p = 1 − Π(1 − weight)`. One weak flag (a Gmail
  address) can't block a job on its own; small companies do use Gmail. Several flags together
  can. The thresholds are guesses until Phase 6 measures them on labelled data.
- **Placeholders are explicit.** Stages not built yet produce status `unscored`, never a made-up
  score.
- **Self-hosted by design.** Everyone runs their own copy with their own keys, Gmail and bot, so
  nobody's inbox or CV passes through a shared server.

## Roadmap

| Phase | What | Status |
|---|---|---|
| 0 | Skeleton, models, dedupe, rule-based scam check, tests, Docker, CI | ✅ |
| 1 | Gmail API source: parse LinkedIn/Indeed alert emails into leads; store in Postgres | |
| 2 | LLM extraction to a schema (observed/inferred); enrich low-info leads from company APIs | |
| 3 | LLM scam layer for subtle cases | |
| 4 | Fit scoring against your CV, every reason backed by a CV line | |
| 5 | Telegram digest + daily schedule | |
| 6 | Labelled eval set, precision/recall in CI, Langfuse tracing, cost per run | |
| 7 | PWA dashboard (Next.js) | |
| 8 | Demo with sample data, write-up | |
