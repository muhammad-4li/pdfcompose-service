import threading
import time

import pymupdf
import pytest
from fastapi.testclient import TestClient
from pdfcompose import ComposeError, ComposeTimeoutError, generate_self_signed_cert

import pdfcompose_service.app as app_module
from conftest import asset_client, auth, manifest, page_texts, settings
from pdfcompose_service import callback, create_app


def compose(client, body):
    return client.post("/compose", headers=auth(), json=body)


def test_valid_manifest_returns_the_pdf_with_headers(client):
    response = compose(client, manifest())
    assert response.status_code == 200 and response.headers["content-type"] == "application/pdf"
    assert response.headers["x-page-count"] == "1" and len(response.headers["x-result-sha256"]) == 64
    assert "Hello" in page_texts(response.content)[0] and "SRC1" in page_texts(response.content)[0]


def test_want_hash_false_omits_the_hash_header(client):
    assert "x-result-sha256" not in compose(client, manifest(want_hash=False)).headers


# ---------- validation ----------

def test_malformed_manifests_are_422(client):
    unknown_file = manifest()
    unknown_file["pages"][0]["source_file_id"] = "nope"
    assert compose(client, unknown_file).status_code == 422
    assert compose(client, {"document_id": "x"}).status_code == 422
    bad_type = manifest()
    bad_type["pages"][0]["elements"][0]["type"] = "no-such-element"
    assert compose(client, bad_type).status_code == 422


# ---------- URL policy ----------

def test_a_host_outside_the_allowlist_is_rejected_before_any_fetch():
    fetched = []
    client = asset_client()
    original = client.send
    client.send = lambda *a, **k: (fetched.append(1), original(*a, **k))[1]
    body = manifest(files={"f1": {"type": "pdf", "url": "https://evil.example/x.pdf"}})
    response = compose(TestClient(create_app(settings(), http_client=client)), body)
    assert response.status_code == 422 and response.json()["detail"]["code"] == "compose_rejected"
    assert "allowlist" in response.json()["detail"]["message"] and not fetched


def test_urls_are_refused_when_no_allowlist_is_configured():
    client = TestClient(create_app(settings(allowed_asset_hosts=frozenset()), http_client=asset_client()))
    assert compose(client, manifest()).status_code == 422


def test_unrestricted_urls_must_be_enabled_explicitly():
    client = TestClient(create_app(
        settings(allowed_asset_hosts=frozenset(), allow_unrestricted_urls=True), http_client=asset_client()))
    assert compose(client, manifest()).status_code == 200


# ---------- error mapping ----------

@pytest.mark.parametrize("error,status,code", [
    (ComposeError("bad"), 422, "compose_rejected"),
    (ComposeTimeoutError("too slow"), 504, "compose_timeout"),
    (RuntimeError("boom"), 500, "compose_failed"),
])
def test_compose_failures_map_to_status_codes(client, monkeypatch, error, status, code):
    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(app_module, "compose_document", fail)
    response = compose(client, manifest())
    assert response.status_code == status and response.json()["detail"]["code"] == code
    assert "boom" not in response.text  # internal errors are not echoed


def test_skipped_elements_are_reported(client, monkeypatch):
    monkeypatch.setattr(app_module, "compose_document", lambda *a, **k: (b"%PDF-1.4", None, ["image", "text"]))
    response = compose(client, manifest())
    assert response.headers["x-compose-warnings"] == "element_skipped:image; element_skipped:text"


# ---------- sync or async ----------

def _slow(monkeypatch, seconds=0.4):
    def slow(*args, **kwargs):
        time.sleep(seconds)
        return b"%PDF-1.4 slow", "abc", []

    monkeypatch.setattr(app_module, "compose_document", slow)


def test_slow_compose_with_a_callback_answers_202_then_delivers(monkeypatch):
    _slow(monkeypatch)
    delivered = threading.Event()
    calls = []
    monkeypatch.setattr(callback, "deliver", lambda *a: (calls.append(a), delivered.set()))
    with TestClient(create_app(settings(sync_compose_budget_seconds=0.05))) as client:
        response = compose(client, manifest(callback_url="https://hooks.example/done", callback_token="tok"))
        assert response.status_code == 202 and response.json()["status"] == "processing"
        assert delivered.wait(5)
    url, token, job_id, pdf, sha256, skipped = calls[0]
    assert (url, token, pdf, sha256) == ("https://hooks.example/done", "tok", b"%PDF-1.4 slow", "abc")
    assert job_id == response.json()["job_id"]


def test_failed_async_job_reports_failure_to_the_callback(monkeypatch):
    def fail(*args, **kwargs):
        time.sleep(0.2)
        raise RuntimeError("late failure")

    monkeypatch.setattr(app_module, "compose_document", fail)
    seen = threading.Event()
    failures = []
    monkeypatch.setattr(callback, "deliver_failure", lambda *a: (failures.append(a), seen.set()))
    with TestClient(create_app(settings(sync_compose_budget_seconds=0.05))) as client:
        assert compose(client, manifest(callback_url="https://hooks.example/done")).status_code == 202
        assert seen.wait(5)
    assert failures[0][3] == "late failure"


def test_slow_compose_without_a_callback_keeps_waiting(monkeypatch):
    _slow(monkeypatch, 0.3)
    client = TestClient(create_app(settings(sync_compose_budget_seconds=0.05)))
    response = compose(client, manifest())
    assert response.status_code == 200 and response.content == b"%PDF-1.4 slow"


def test_a_callback_host_outside_the_allowlist_is_rejected(client):
    response = compose(client, manifest(callback_url="https://evil.example/hook"))
    assert response.status_code == 422 and response.json()["detail"]["code"] == "callback_not_allowed"


def test_callbacks_are_refused_when_no_allowlist_is_configured():
    client = TestClient(create_app(settings(allowed_callback_hosts=frozenset()), http_client=asset_client()))
    assert compose(client, manifest(callback_url="https://hooks.example/x")).status_code == 422


def test_callback_delivery_uses_its_own_executor(monkeypatch):
    """A blocked callback must not occupy compose workers."""
    _slow(monkeypatch, 0.1)
    release = threading.Event()
    started = threading.Event()
    names = []

    def block(*args):
        names.append(threading.current_thread().name)
        started.set()
        release.wait(5)

    monkeypatch.setattr(callback, "deliver", block)
    client = TestClient(create_app(settings(sync_compose_budget_seconds=0.02, compose_workers=1)))
    try:
        assert compose(client, manifest(callback_url="https://hooks.example/x")).status_code == 202
        assert started.wait(5) and names[0].startswith("callback")
        assert compose(client, manifest()).status_code == 200  # the single compose worker is free
    finally:
        release.set()


# ---------- signing ----------

def test_signature_requested_without_a_certificate_is_a_clear_422(client):
    response = compose(client, manifest(apply_digital_signature=True))
    assert response.status_code == 422 and "SigningConfig" in response.json()["detail"]["message"]


def test_signed_compose_with_a_configured_certificate(tmp_path):
    pfx = tmp_path / "signer.pfx"
    generate_self_signed_cert("Test signer", passphrase="pw", path=pfx)
    client = TestClient(create_app(
        settings(signing_pfx_path=str(pfx), signing_passphrase="pw"), http_client=asset_client()))
    response = compose(client, manifest(apply_digital_signature=True))
    assert response.status_code == 200
    doc = pymupdf.open(stream=response.content, filetype="pdf")
    assert any(w.field_type_string == "Signature" for w in doc[0].widgets() or [])
