from fastapi.testclient import TestClient

from conftest import auth, make_pdf, settings
from pdfcompose_service import create_app


def _client(limit):
    return TestClient(create_app(settings(max_request_body_bytes=limit)))


def test_declared_content_length_over_the_limit_is_413():
    response = _client(1_000).post("/rasterize", headers=auth(), files={"file": ("a.pdf", b"x" * 5_000)})
    assert response.status_code == 413
    assert "1000" in response.json()["detail"]


def test_chunked_upload_without_content_length_is_also_stopped():
    def chunks():
        for _ in range(10):
            yield b"x" * 500

    response = _client(1_000).post("/rasterize", headers=auth(), content=chunks())
    assert response.status_code == 413


def test_body_under_the_limit_passes():
    pdf = make_pdf()
    response = _client(len(pdf) + 2_000).post("/rasterize", headers=auth(), files={"file": ("a.pdf", pdf)})
    assert response.status_code == 200


def test_malformed_content_length_does_not_crash():
    response = _client(10_000).get("/health", headers={"Content-Length": "abc"})
    assert response.status_code in (200, 400)  # the server may reject it; the middleware must not raise
