import httpx
import pytest

from pdfcompose_service import callback


class _FakeClient:
    calls: list = []
    fail_times = 0

    def __init__(self, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def post(self, url, headers=None, files=None, data=None):
        type(self).calls.append({"url": url, "headers": headers, "files": files, "data": data})
        if len(type(self).calls) <= type(self).fail_times:
            raise httpx.ConnectError("down")
        request = httpx.Request("POST", url)
        return httpx.Response(200, request=request)


@pytest.fixture(autouse=True)
def fake(monkeypatch):
    _FakeClient.calls = []
    _FakeClient.fail_times = 0
    monkeypatch.setattr(callback.httpx, "Client", _FakeClient)
    sleeps = []
    monkeypatch.setattr(callback.time, "sleep", sleeps.append)
    return sleeps


def test_deliver_sends_the_pdf_and_every_optional_header():
    assert callback.deliver("https://hooks.example/x", "tok", "job1", b"%PDF", "abc", ["image", "text:note"])
    call = _FakeClient.calls[0]
    assert call["headers"] == {
        "X-Callback-Token": "tok",
        "X-Result-Sha256": "abc",
        "X-Compose-Warnings": "element_skipped:image; element_skipped:text:note",
    }
    assert call["data"] == {"job_id": "job1"} and call["files"]["file"][1] == b"%PDF"


def test_deliver_omits_headers_that_were_not_given():
    callback.deliver("https://hooks.example/x", None, "job1", b"%PDF", None)
    assert _FakeClient.calls[0]["headers"] == {}


def test_deliver_retries_with_backoff_and_then_gives_up(fake):
    _FakeClient.fail_times = 99
    assert callback.deliver("https://hooks.example/x", None, "j", b"x", None) is False
    assert len(_FakeClient.calls) == callback.MAX_ATTEMPTS
    assert fake == [2, 4]  # waits between attempts, not after the last


def test_deliver_stops_once_a_call_succeeds(fake):
    _FakeClient.fail_times = 1
    assert callback.deliver("https://hooks.example/x", None, "j", b"x", None) is True
    assert len(_FakeClient.calls) == 2 and fake == [2]


def test_deliver_failure_posts_the_error_and_swallows_http_errors():
    callback.deliver_failure("https://hooks.example/x", "tok", "job1", "boom")
    assert _FakeClient.calls[0]["data"] == {"job_id": "job1", "error": "boom"}
    _FakeClient.fail_times = 99
    callback.deliver_failure("https://hooks.example/x", None, "job2", "boom")  # does not raise
