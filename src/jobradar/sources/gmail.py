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

    def __init__(
        self,
        service: Any,
        query: str = DEFAULT_QUERY,
        max_messages: int = 50,
        parser: Callable[[bytes], list[Lead]] = parse_alert_email,
    ) -> None:
        self.service = service
        self.query = query
        self.max_messages = max_messages
        self.parser = parser
        self.failed: list[str] = []  # message ids we could not parse

    def _message_ids(self) -> list[str]:
        ids: list[str] = []
        page_token = None
        while len(ids) < self.max_messages:
            resp = (
                self.service.users()
                .messages()
                .list(userId="me", q=self.query, pageToken=page_token, maxResults=50)
                .execute()
            )
            ids.extend(m["id"] for m in resp.get("messages", []))
            page_token = resp.get("nextPageToken")
            if not page_token:
                break
        return ids[: self.max_messages]

    def fetch(self) -> list[Lead]:
        leads: list[Lead] = []
        for msg_id in self._message_ids():
            msg = (
                self.service.users().messages().get(userId="me", id=msg_id, format="raw").execute()
            )
            try:
                raw = base64.urlsafe_b64decode(msg["raw"])
                found = self.parser(raw)
            except Exception:  # one bad email must not stop the run
                log.exception("Could not parse Gmail message %s", msg_id)
                self.failed.append(msg_id)
                continue
            if not found:
                self.failed.append(msg_id)
            leads.extend(found)
        log.info(
            "Gmail: %d leads from query %r (%d failed)", len(leads), self.query, len(self.failed)
        )
        return leads
