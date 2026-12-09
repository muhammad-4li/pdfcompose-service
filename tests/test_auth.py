import pytest
from fastapi.testclient import TestClient

from conftest import SECRET, auth, make_pdf, settings
from pdfcompose_service import create_app, sign_token, verify_token
from pdfcompose_service.auth import AuthError


def _status(token, **kwargs):
    try:
        verify_token(token, **{"secret": SECRET, **kwargs})
    except AuthError as exc:
        return exc.status_code, exc.detail
    return 200, None


def test_valid_token_is_accepted():
    assert _status(sign_token(SECRET)) == (200, None)


def test_missing_wrong_malformed_and_expired_tokens_are_rejected():
    assert _status(None) == (401, "missing token")
    assert _status("") == (401, "missing token")
    assert _status("only.two") == (401, "malformed token")
    assert _status("notanumber.nonce.sig") == (401, "malformed token")
    assert _status(sign_token("other-secret")) == (401, "invalid token")
    assert _status(sign_token(SECRET, timestamp=1_000), now=2_000) == (401, "token expired")


def test_skew_window_is_configurable():
    token = sign_token(SECRET, timestamp=1_000)
    assert _status(token, now=1_030, max_skew=60)[0] == 200
    assert _status(token, now=1_030, max_skew=10)[0] == 401
    assert _status(sign_token(SECRET, timestamp=1_100), now=1_000, max_skew=60)[0] == 401  # from the future


def test_token_signature_is_bound_to_timestamp_and_nonce():
    timestamp, nonce, signature = sign_token(SECRET, timestamp=5, nonce="abc").split(".")
    assert _status(f"6.{nonce}.{signature}", now=6)[0] == 401
    assert _status(f"{timestamp}.other.{signature}", now=5)[0] == 401


def test_no_secret_fails_closed_unless_explicitly_opted_out():
    assert _status("anything", secret="") == (503, "service misconfigured: no secret set")
    assert _status(None, secret="", allow_insecure_no_token=True)[0] == 200


PROTECTED = ["/rasterize", "/page-dimensions", "/normalize", "/merge", "/detect", "/compose"]


@pytest.mark.parametrize("path", PROTECTED)
def test_every_route_but_health_needs_a_token(client, path):
    assert client.get("/health").status_code == 200
    assert client.post(path).status_code == 401
    assert client.post(path, headers={"X-Internal-Token": "1.2.3"}).status_code == 401


def test_auth_runs_before_body_validation(client):
    """An invalid body without a token is a 401, never a 422 that explains the schema."""
    response = client.post("/compose", json={"not": "a manifest"})
    assert response.status_code == 401
    assert "document_id" not in response.text


def test_service_without_a_secret_answers_503():
    client = TestClient(create_app(settings(secret="")))
    assert client.post("/rasterize").status_code == 503
    assert client.get("/health").status_code == 200


def test_insecure_opt_out_allows_requests_without_a_token():
    client = TestClient(create_app(settings(secret="", allow_insecure_no_token=True)))
    response = client.post("/rasterize", files={"file": ("a.pdf", make_pdf())})
    assert response.status_code == 200


def test_docs_are_off_by_default_and_on_when_enabled(client):
    assert client.get("/docs").status_code == 404 and client.get("/openapi.json").status_code == 404
    enabled = TestClient(create_app(settings(enable_docs=True)))
    assert enabled.get("/openapi.json").status_code == 200


def test_valid_token_reaches_the_route(client):
    assert client.post("/rasterize", headers=auth(), files={"file": ("a.pdf", make_pdf())}).status_code == 200
