"""GmailSource against a fake Gmail API client: no network, no Google account."""

import base64
from pathlib import Path

from jobradar.sources.gmail import DEFAULT_QUERY, GmailSource

FIXTURE = (Path(__file__).parent / "fixtures" / "linkedin_alert_digest.eml").read_bytes()


class _Call:
    def __init__(self, result):
        self.result = result

    def execute(self):
        return self.result


class FakeGmail:
    """Mimics service.users().messages().list/get(...).execute()."""

    def __init__(self, pages: list[list[str]], bodies: dict[str, bytes]):
        self.pages, self.bodies = pages, bodies
        self.queries: list[str] = []

    def users(self):
        return self

    def messages(self):
        return self

    def list(self, userId, q, pageToken=None, maxResults=50):  # noqa: N803 (Gmail API names)
        self.queries.append(q)
        i = int(pageToken or 0)
        resp = {"messages": [{"id": m} for m in self.pages[i]]}
        if i + 1 < len(self.pages):
            resp["nextPageToken"] = str(i + 1)
        return _Call(resp)

    def get(self, userId, id, format):  # noqa: A002, N803
        return _Call({"raw": base64.urlsafe_b64encode(self.bodies[id]).decode()})


def test_fetches_and_parses_alerts():
    gmail = FakeGmail([["m1"]], {"m1": FIXTURE})
    leads = GmailSource(gmail).fetch()
    assert len(leads) == 6
    assert gmail.queries == [DEFAULT_QUERY]


def test_follows_pages_and_respects_the_limit():
    gmail = FakeGmail([["a", "b"], ["c"]], {k: FIXTURE for k in "abc"})
    assert len(GmailSource(gmail).fetch()) == 18
    assert (
        len(
            GmailSource(
                FakeGmail([["a", "b"], ["c"]], {k: FIXTURE for k in "abc"}), max_messages=1
            ).fetch()
        )
        == 6
    )


def test_a_bad_email_does_not_stop_the_run():
    gmail = FakeGmail([["good", "bad"]], {"good": FIXTURE, "bad": b"not an email"})
    source = GmailSource(gmail)
    leads = source.fetch()
    assert len(leads) == 6
    assert source.failed == ["bad"]


def test_parser_crash_is_contained():
    def boom(_raw):
        raise ValueError("broken")

    source = GmailSource(FakeGmail([["x"]], {"x": FIXTURE}), parser=boom)
    assert source.fetch() == []
    assert source.failed == ["x"]
