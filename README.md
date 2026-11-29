# JobRadar

An AI agent that reads job postings every morning, blocks the scams, and sends you only the
jobs that fit your CV, each with the reasons it fits.

> **Status: Phase 1b of 8.** Reads LinkedIn job-alert emails from Gmail, dedupes them, runs the
> rule-based scam check and remembers every job, so each one is processed once. The LLM stages
> and the dashboard come next (see the roadmap).

## How it works

```
sources ─► collect ─► dedupe ─► skip known ─► scam check ─► extract ─► fit score ─► save ─► digest
(Gmail alerts,                  (database)     (rules,       (LLM ->    (vs. your CV,
 company APIs)                                  then LLM)     schema)    with evidence)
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

## Connect Gmail (Phase 1)

JobRadar reads your LinkedIn job-alert emails with **read-only** access. Setup takes about
10 minutes, once.

1. Go to [Google Cloud Console](https://console.cloud.google.com/) and create a project
   (any name, e.g. `jobradar`).
2. **APIs & Services → Library →** search **Gmail API → Enable**.
3. **OAuth consent screen** (may be called *Google Auth Platform*): choose **External**, fill in
   the app name and your email, then under **Audience / Test users** add your own Gmail address.
4. **Credentials / Clients → Create client → Desktop app.** Download the JSON and save it in
   the project folder as `credentials.json`.
5. Log in once:
   ```bash
   uv run jobradar auth
   ```
   A browser opens. Google warns that the app isn't verified: that's expected for your own
   app, so click **Continue** and allow read access. This saves `token.json`.
6. Run it on your real inbox:
   ```bash
   uv run jobradar run
   ```

`credentials.json` and `token.json` are secrets and are git-ignored. **Never commit them.**

While the consent screen is in *Testing* mode, Google expires the login after 7 days; run
`jobradar auth` again when that happens. Before relying on the daily schedule, set the app's
publishing status to *In production* (fine for personal use).

**Test the parser without Gmail:** in Gmail open an alert → ⋮ → *Download message*, then
`uv run jobradar parse-eml path/to/email.eml`.

**What the read-only scope means:** Google can't limit access to one sender, so the scope
allows reading the whole mailbox. The code only ever requests messages matching
`from:jobalerts-noreply@linkedin.com newer_than:2d` (change it with `JOBRADAR_GMAIL_QUERY`).

## Saved jobs

Every run saves its jobs to `jobradar.db` (a local SQLite file, git-ignored). The next run skips
jobs and emails it has already processed, so you only see what's new.

```bash
uv run jobradar jobs                    # latest 30 saved jobs
uv run jobradar jobs --status low_info  # only jobs still missing a description
```

Delete `jobradar.db` to start fresh. The dry run never touches it.

## Design decisions

- **Each job is processed once.** A job is recognised across runs by its source id, by any id it
  was merged with, or by a fuzzy same-company match. Re-sightings only update `last_seen`. The
  one exception: if a job we only knew by title comes back *with* a description, it goes through
  the pipeline again, because now it can actually be scored.
- **Emails are marked as read only after their jobs are saved.** A crash mid-run means those
  emails are retried, never lost. A download failure is retried next run; an email that
  downloads but contains no jobs is not, since re-reading it won't help.
- **Gmail downloads are batched** (25 emails per HTTP request) instead of one request per email.
- **One schema, two databases.** SQLite locally, Postgres in the cloud; nothing in the code
  changes except the connection URL.

- **Parse HTML first, plain text as a fallback.** The HTML has the workplace type ("Remote");
  the plain text doesn't. If LinkedIn changes the HTML, the plain-text parser still works, and
  if both find nothing the run logs a warning rather than guessing. Tests cover both paths
  against a real alert email with tracking tokens and personal details removed.
- **Tracking tokens are stripped from job links.** Alert links carry one-click login tokens.
  Only `https://www.linkedin.com/jobs/view/<id>/` is stored.
- **One bad email never stops the run.** Failures are logged and counted, not raised.
- **No browser login during a scheduled run.** A missing or revoked token fails fast with
  "run `jobradar auth`" instead of hanging.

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
| 1 | Gmail source: parse LinkedIn alert emails into leads | ✅ |
| 1b | Save jobs between runs (SQLite, Postgres-ready); skip read emails; batched Gmail | ✅ |
| 2 | LLM extraction to a schema (observed/inferred); enrich low-info leads from company APIs | |
| 3 | LLM scam layer for subtle cases | |
| 4 | Fit scoring against your CV, every reason backed by a CV line | |
| 5 | Telegram digest + daily schedule | |
| 6 | Labelled eval set, precision/recall in CI, Langfuse tracing, cost per run | |
| 7 | PWA dashboard (Next.js) | |
| 8 | Demo with sample data, write-up | |
