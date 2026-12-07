"""
Issue #21 regression tests: transient search failures are retried.

`ConnectionResetError(104, 'Connection reset by peer')` is wrapped by requests
as ConnectionError; before the fix, `search_stories()` failed immediately.
"""
import pytest
import requests

from wattpdl import api


class FakeResp:
    status_code = 200

    def raise_for_status(self):
        return None

    def json(self):
        return {"stories": [{"id": "1", "title": "A", "user": {"name": "u"}}]}


def test_search_retries_connection_reset(monkeypatch):
    calls = []

    class FakeSession:
        def get(self, *a, **kw):
            calls.append(1)
            if len(calls) == 1:
                raise requests.ConnectionError("Connection aborted.", ConnectionResetError(104, "Connection reset by peer"))
            return FakeResp()

    monkeypatch.setattr(api, "_http_session", lambda: FakeSession())
    monkeypatch.setattr(api.time, "sleep", lambda seconds: None)
    stories = api.search_stories("King Arthur and the Olympians")
    assert len(stories) == 1
    assert len(calls) == 2


def test_search_retries_503(monkeypatch):
    calls = []

    class Resp503:
        status_code = 503

        def raise_for_status(self):
            raise requests.HTTPError("503", response=self)

    class FakeSession:
        def get(self, *a, **kw):
            calls.append(1)
            return Resp503() if len(calls) == 1 else FakeResp()

    monkeypatch.setattr(api, "_http_session", lambda: FakeSession())
    monkeypatch.setattr(api.time, "sleep", lambda seconds: None)
    assert len(api.search_stories("x")) == 1
    assert len(calls) == 2


def test_search_does_not_retry_404(monkeypatch):
    calls = []

    class Resp404:
        status_code = 404

        def raise_for_status(self):
            raise requests.HTTPError("404", response=self)

    class FakeSession:
        def get(self, *a, **kw):
            calls.append(1)
            return Resp404()

    monkeypatch.setattr(api, "_http_session", lambda: FakeSession())
    monkeypatch.setattr(api.time, "sleep", lambda seconds: None)
    try:
        api.search_stories("x")
    except requests.HTTPError:
        pass
    else:
        raise AssertionError("expected HTTPError")
    assert len(calls) == 1


def test_search_all_attempts_fail_raises_last(monkeypatch):
    calls = []

    class FakeSession:
        def get(self, *a, **kw):
            calls.append(1)
            raise requests.ConnectionError("reset", ConnectionResetError(104, "reset"))

    monkeypatch.setattr(api, "_http_session", lambda: FakeSession())
    monkeypatch.setattr(api.time, "sleep", lambda seconds: None)
    try:
        api.search_stories("x")
    except requests.ConnectionError:
        pass
    else:
        raise AssertionError("expected ConnectionError")
    # every attempt on the main host, then every attempt on the mirror host
    assert len(calls) == api.SEARCH_RETRIES * 2


def test_search_falls_back_to_mirror_host(monkeypatch):
    urls = []

    class FakeSession:
        def get(self, url, *a, **kw):
            urls.append(url)
            if url == api.SEARCH_URL:
                raise requests.ConnectionError("reset", ConnectionResetError(104, "reset"))
            return FakeResp()

    monkeypatch.setattr(api, "_http_session", lambda: FakeSession())
    monkeypatch.setattr(api.time, "sleep", lambda seconds: None)
    stories = api.search_stories("x")
    assert len(stories) == 1
    assert urls[-1] == api.SEARCH_FALLBACK_URL
    assert urls.count(api.SEARCH_URL) == api.SEARCH_RETRIES


def test_search_does_not_fall_back_on_404(monkeypatch):
    urls = []

    class Resp404:
        status_code = 404

        def raise_for_status(self):
            raise requests.HTTPError("404", response=self)

    class FakeSession:
        def get(self, url, *a, **kw):
            urls.append(url)
            return Resp404()

    monkeypatch.setattr(api, "_http_session", lambda: FakeSession())
    monkeypatch.setattr(api.time, "sleep", lambda seconds: None)
    with pytest.raises(requests.HTTPError):
        api.search_stories("x")
    assert urls == [api.SEARCH_URL]
