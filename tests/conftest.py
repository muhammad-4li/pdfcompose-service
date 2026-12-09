import io

import httpx
import pymupdf
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from pdfcompose_service import Settings, create_app, sign_token

SECRET = "test-secret"
ASSET_URL = "https://assets.example/source.pdf"


def make_pdf(label: str = "A", pages: int = 1, size=(300, 200)) -> bytes:
    doc = pymupdf.open()
    for i in range(pages):
        doc.new_page(width=size[0], height=size[1]).insert_text((10, 50), f"{label}{i + 1}", fontsize=20)
    data = doc.tobytes()
    doc.close()
    return data


def make_locked_pdf(password: str = "pw") -> bytes:
    doc = pymupdf.open()
    doc.new_page().insert_text((10, 50), "SECRET")
    data = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=password, owner_pw="owner")
    doc.close()
    return data


def make_png(size=(120, 80), color="teal") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


def page_texts(pdf: bytes) -> list[str]:
    return [p.get_text().strip() for p in pymupdf.open(stream=pdf, filetype="pdf")]


def auth(secret: str = SECRET) -> dict[str, str]:
    return {"X-Internal-Token": sign_token(secret)}


def asset_client(body: bytes | None = None) -> httpx.Client:
    """An HTTP client that serves one PDF at ASSET_URL and nothing else."""
    pdf = body if body is not None else make_pdf("SRC")

    def handler(request: httpx.Request) -> httpx.Response:
        if str(request.url) == ASSET_URL:
            return httpx.Response(200, content=pdf, headers={"content-type": "application/pdf"})
        return httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(handler))


def settings(**overrides) -> Settings:
    base = dict(secret=SECRET, allowed_asset_hosts=frozenset({"assets.example"}),
                allowed_callback_hosts=frozenset({"hooks.example"}))
    base.update(overrides)
    return Settings(**base)


@pytest.fixture
def client():
    return TestClient(create_app(settings(), http_client=asset_client()))


def manifest(**overrides) -> dict:
    body = {
        "document_id": "doc1",
        "files": {"f1": {"type": "pdf", "url": ASSET_URL}},
        "pages": [{
            "source_file_id": "f1", "width_px": 400, "height_px": 267,
            "elements": [{"type": "text", "position": {"x": 10, "y": 10, "width": 50, "height": 10, "unit": "pct"},
                          "value": "Hello"}],
        }],
        "want_hash": True,
    }
    body.update(overrides)
    return body
