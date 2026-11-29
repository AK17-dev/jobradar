"""GmailSource against a fake Gmail API client: no network, no Google account."""

import base64
from pathlib import Path

from jobradar.sources.gmail import DEFAULT_QUERY, GmailSource

FIXTURE = (Path(__file__).parent / "fixtures" / "linkedin_alert_digest.eml").read_bytes()


class _Call:
    def __init__(self, fn):
        self.fn = fn

    def execute(self):
        return self.fn()


class _Batch:
    def __init__(self, gmail, callback):
        self.gmail, self.callback, self.items = gmail, callback, []

    def add(self, call, request_id):
        self.items.append((call, request_id))

    def execute(self):
        self.gmail.batches += 1
        for call, request_id in self.items:
            try:
                self.callback(request_id, call.execute(), None)
            except Exception as err:
                self.callback(request_id, None, err)


class FakeGmail:
    """Mimics service.users().messages().list/get(...).execute() and batch requests."""

    def __init__(self, pages, bodies, fail_in_batch=(), fail_always=()):
        self.pages, self.bodies = pages, bodies
        self.fail_in_batch, self.fail_always = set(fail_in_batch), set(fail_always)
        self.queries, self.batches, self.in_batch = [], 0, False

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
        return _Call(lambda: resp)

    def get(self, userId, id, format):  # noqa: A002, N803
        def run():
            if id in self.fail_always or (self.in_batch and id in self.fail_in_batch):
                raise ConnectionError("rate limited")
            return {"raw": base64.urlsafe_b64encode(self.bodies[id]).decode()}

        return _Call(run)

    def new_batch_http_request(self, callback):
        gmail = self

        class Batch(_Batch):
            def execute(self):
                gmail.in_batch = True
                try:
                    super().execute()
                finally:
                    gmail.in_batch = False

        return Batch(self, callback)


def test_fetches_and_parses_alerts():
    gmail = FakeGmail([["m1"]], {"m1": FIXTURE})
    source = GmailSource(gmail)
    assert len(source.fetch()) == 6
    assert gmail.queries == [DEFAULT_QUERY]
    assert source.processed_ids == {"m1": 6}


def test_follows_pages_and_respects_the_limit():
    bodies = {k: FIXTURE for k in "abc"}
    assert len(GmailSource(FakeGmail([["a", "b"], ["c"]], bodies)).fetch()) == 18
    assert len(GmailSource(FakeGmail([["a", "b"], ["c"]], bodies), max_messages=1).fetch()) == 6


def test_downloads_in_batches():
    ids = [f"m{i}" for i in range(60)]
    gmail = FakeGmail([ids], {i: FIXTURE for i in ids})
    GmailSource(gmail, max_messages=60).fetch()
    assert gmail.batches == 3  # 25 + 25 + 10


def test_skips_emails_already_processed():
    gmail = FakeGmail([["old", "new"]], {"old": FIXTURE, "new": FIXTURE})
    source = GmailSource(gmail, is_seen=lambda i: i == "old")
    assert len(source.fetch()) == 6
    assert source.skipped == 1
    assert list(source.processed_ids) == ["new"]


def test_batch_failure_is_retried_once():
    gmail = FakeGmail([["a", "b"]], {"a": FIXTURE, "b": FIXTURE}, fail_in_batch={"b"})
    source = GmailSource(gmail)
    assert len(source.fetch()) == 12
    assert source.failed == []


def test_download_failure_is_not_marked_so_it_retries_next_run():
    gmail = FakeGmail([["a", "b"]], {"a": FIXTURE, "b": FIXTURE}, fail_always={"b"})
    source = GmailSource(gmail)
    assert len(source.fetch()) == 6
    assert source.failed == ["b"]
    assert "b" not in source.processed_ids


def test_unparseable_email_is_marked_with_zero_jobs():
    gmail = FakeGmail([["good", "bad"]], {"good": FIXTURE, "bad": b"not an email"})
    source = GmailSource(gmail)
    assert len(source.fetch()) == 6
    assert source.failed == ["bad"]
    assert source.processed_ids == {"good": 6, "bad": 0}


def test_parser_crash_is_contained():
    def boom(_raw):
        raise ValueError("broken")

    source = GmailSource(FakeGmail([["x"]], {"x": FIXTURE}), parser=boom)
    assert source.fetch() == []
    assert source.failed == ["x"]
