"""Read job-alert emails from Gmail (read-only) and turn them into leads.

Setup is in the README ("Connect Gmail"). In short: a Google Cloud OAuth client saved as
credentials.json, then `jobradar auth` once, which opens a browser and saves token.json.
Both files hold secrets and are git-ignored.

Scope note: Gmail's read-only scope can read the whole mailbox, not just alert emails.
The code only ever asks for messages matching `query`, and only fetches those.
"""

from __future__ import annotations

import base64
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from jobradar.models import Lead
from jobradar.sources.linkedin_email import SENDER, parse_alert_email

log = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
DEFAULT_QUERY = f"from:{SENDER} newer_than:2d"


def build_service(credentials_path: Path, token_path: Path, interactive: bool = False) -> Any:
    """Return an authorised Gmail API client.

    With interactive=False (the daily run) a missing or revoked token is an error, so a
    scheduled job never hangs waiting for a browser login.
    """
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    creds = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        elif interactive:
            if not credentials_path.exists():
                raise FileNotFoundError(
                    f"{credentials_path} not found. See 'Connect Gmail' in the README."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(credentials_path), SCOPES)
            creds = flow.run_local_server(port=0)
        else:
            raise RuntimeError("No valid Gmail token. Run `jobradar auth` first.")
        token_path.write_text(creds.to_json(), encoding="utf-8")

    return build("gmail", "v1", credentials=creds, cache_discovery=False)


class GmailSource:
    name = "gmail"
    batch_size = 25  # Gmail recommends small batches to avoid rate-limit errors

    def __init__(
        self,
        service: Any,
        query: str = DEFAULT_QUERY,
        max_messages: int = 50,
        parser: Callable[[bytes], list[Lead]] = parse_alert_email,
        is_seen: Callable[[str], bool] = lambda _id: False,
    ) -> None:
        self.service = service
        self.query = query
        self.max_messages = max_messages
        self.parser = parser
        self.is_seen = is_seen
        self.failed: list[str] = []  # message ids we could not parse
        self.skipped = 0  # messages already processed by an earlier run
        # message id -> number of leads found; the pipeline marks these as read after saving
        self.processed_ids: dict[str, int] = {}

    def _message_ids(self) -> list[str]:
        """New message ids matching the query, newest first, up to max_messages."""
        ids: list[str] = []
        page_token = None
        while len(ids) < self.max_messages:
            resp = (
                self.service.users()
                .messages()
                .list(userId="me", q=self.query, pageToken=page_token, maxResults=50)
                .execute()
            )
            for m in resp.get("messages", []):
                if self.is_seen(m["id"]):
                    self.skipped += 1
                else:
                    ids.append(m["id"])
            page_token = resp.get("nextPageToken")
            if not page_token:
                break
        return ids[: self.max_messages]

    def _get_one(self, msg_id: str) -> str:
        return (
            self.service.users()
            .messages()
            .get(userId="me", id=msg_id, format="raw")
            .execute()["raw"]
        )

    def _get_raw(self, ids: list[str]) -> dict[str, str | Exception]:
        """Download messages in batches (one HTTP request per batch, not per email).

        Anything that fails inside a batch (usually rate limiting) is retried once on its own.
        """
        results: dict[str, str | Exception] = {}

        def on_result(request_id: str, response: Any, exception: Exception | None) -> None:
            results[request_id] = exception if exception else response["raw"]

        for i in range(0, len(ids), self.batch_size):
            batch = self.service.new_batch_http_request(callback=on_result)
            for msg_id in ids[i : i + self.batch_size]:
                batch.add(
                    self.service.users().messages().get(userId="me", id=msg_id, format="raw"),
                    request_id=msg_id,
                )
            batch.execute()

        for msg_id in ids:
            if isinstance(results.get(msg_id), Exception) or msg_id not in results:
                try:
                    results[msg_id] = self._get_one(msg_id)
                except Exception as err:
                    results[msg_id] = err
        return results

    def fetch(self) -> list[Lead]:
        ids = self._message_ids()
        raws = self._get_raw(ids) if ids else {}
        leads: list[Lead] = []
        for msg_id in ids:
            raw = raws[msg_id]
            if isinstance(raw, Exception):
                # Download failed (network, rate limit): not marked, so the next run retries it.
                log.warning("Could not download Gmail message %s: %s", msg_id, raw)
                self.failed.append(msg_id)
                continue
            found: list[Lead] = []
            try:
                found = self.parser(base64.urlsafe_b64decode(raw))
            except Exception:  # one bad email must not stop the run
                log.exception("Could not parse Gmail message %s", msg_id)
            if not found:
                self.failed.append(msg_id)
            # Downloaded = marked, even with 0 jobs: re-reading an unparseable email won't help.
            self.processed_ids[msg_id] = len(found)
            leads.extend(found)
        log.info(
            "Gmail: %d leads from %d new emails (%d already processed, %d failed)",
            len(leads),
            len(ids),
            self.skipped,
            len(self.failed),
        )
        return leads
