import io

import pymupdf
import pytest
from PIL import Image

from conftest import auth, make_locked_pdf, make_pdf, make_png, page_texts


def post(client, path, **kwargs):
    return client.post(path, headers=auth(), **kwargs)


def test_health_needs_no_token(client):
    body = client.get("/health").json()
    assert body["status"] == "ok" and body["version"]


# ---------- /rasterize ----------

def test_rasterize_returns_a_png_with_its_size(client):
    response = post(client, "/rasterize", files={"file": ("a.pdf", make_pdf())}, data={"dpi": "72"})
    assert response.status_code == 200 and response.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(response.content)).size == (300, 200)
    assert (response.headers["x-image-width"], response.headers["x-image-height"]) == ("300", "200")


def test_rasterize_width_jpeg_and_page_choice(client):
    pdf = make_pdf(pages=3)
    response = post(client, "/rasterize", files={"file": ("a.pdf", pdf)},
                    data={"page_no": "2", "width_px": "150", "format": "jpeg", "quality": "50"})
    assert response.status_code == 200 and response.headers["content-type"] == "image/jpeg"
    assert Image.open(io.BytesIO(response.content)).width == 150


def test_rasterize_opens_a_locked_pdf_with_the_password(client):
    locked = make_locked_pdf("pw")
    refused = post(client, "/rasterize", files={"file": ("a.pdf", locked)})
    wrong = post(client, "/rasterize", files={"file": ("a.pdf", locked)}, data={"password": "bad"})
    opened = post(client, "/rasterize", files={"file": ("a.pdf", locked)}, data={"password": "pw"})
    assert refused.status_code == 422 and refused.json()["detail"]["code"] == "password_required"
    assert wrong.status_code == 422 and wrong.json()["detail"]["code"] == "wrong_password"
    assert opened.status_code == 200


@pytest.mark.parametrize("data,code", [
    ({"page_no": "9"}, "bad_page_selection"),
    ({"page_no": "0"}, "bad_page_selection"),
    ({"dpi": "72", "width_px": "100"}, "bad_request"),
    ({"dpi": "1000000"}, "limit_exceeded"),
])
def test_rasterize_rejects_bad_options_with_a_code(client, data, code):
    response = post(client, "/rasterize", files={"file": ("a.pdf", make_pdf())}, data=data)
    assert response.status_code == 422 and response.json()["detail"]["code"] == code


def test_rasterize_corrupt_file(client):
    response = post(client, "/rasterize", files={"file": ("a.pdf", b"not a pdf")})
    assert response.status_code == 422 and response.json()["detail"]["code"] == "corrupt_pdf"


# ---------- /page-dimensions ----------

def test_page_dimensions_without_rendering(client):
    pdf = make_pdf(pages=2, size=(300, 200))
    body = post(client, "/page-dimensions", files={"file": ("a.pdf", pdf)}, data={"dpi": "144"}).json()
    assert body["page_count"] == 2
    assert body["pages"][0] == {
        "page_no": 1, "width": 600, "height": 400, "width_pt": 300, "height_pt": 200, "rotation": 0,
    }


def test_page_dimensions_default_is_96_dpi_and_bad_dpi_is_rejected(client):
    page = post(client, "/page-dimensions", files={"file": ("a.pdf", make_pdf())}).json()["pages"][0]
    assert (page["width"], page["height"]) == (400, 267)
    assert post(client, "/page-dimensions", files={"file": ("a.pdf", make_pdf())}, data={"dpi": "0"}).status_code == 422


# ---------- /normalize ----------

def test_normalize_unlocks_and_reports_what_it_did(client):
    response = post(client, "/normalize", files={"file": ("a.pdf", make_locked_pdf("pw"))}, data={"password": "pw"})
    assert response.status_code == 200 and response.headers["content-type"] == "application/pdf"
    assert response.headers["x-was-encrypted"] == "true" and response.headers["x-page-count"] == "1"
    out = pymupdf.open(stream=response.content, filetype="pdf")
    assert not out.is_encrypted and "SECRET" in out[0].get_text()


def test_normalize_flattens_rotation_and_honors_flags(client):
    doc = pymupdf.open()
    doc.new_page(width=300, height=100).set_rotation(90)
    rotated = doc.tobytes()
    flattened = post(client, "/normalize", files={"file": ("a.pdf", rotated)})
    kept = post(client, "/normalize", files={"file": ("a.pdf", rotated)}, data={"flatten_rotation": "false"})
    assert flattened.headers["x-pages-unrotated"] == "1"
    assert pymupdf.open(stream=flattened.content, filetype="pdf")[0].rotation == 0
    assert pymupdf.open(stream=kept.content, filetype="pdf")[0].rotation == 90


def test_normalize_errors_carry_codes(client):
    locked = post(client, "/normalize", files={"file": ("a.pdf", make_locked_pdf())})
    assert locked.status_code == 422 and locked.json()["detail"]["code"] == "password_required"
    assert post(client, "/normalize", files={"file": ("a.pdf", b"")}).json()["detail"]["code"] == "corrupt_pdf"


# ---------- /merge ----------

def test_merge_pdfs_and_images_in_order(client):
    files = [
        ("files", ("a.pdf", make_pdf("A", 2))),
        ("files", ("pic.png", make_png())),
        ("files", ("b.pdf", make_pdf("B"))),
    ]
    response = post(client, "/merge", files=files, data={"page_size": "a4"})
    assert response.status_code == 200 and response.headers["x-page-count"] == "4"
    texts = page_texts(response.content)
    assert texts[0] == "A1" and texts[1] == "A2" and texts[2] == "" and texts[3] == "B1"
    out = pymupdf.open(stream=response.content, filetype="pdf")
    assert len(out[2].get_images()) == 1 and round(out[2].rect.width) == 842  # landscape image turns A4


def test_merge_page_selection_per_file(client):
    files = [("files", ("a.pdf", make_pdf("A", 4))), ("files", ("b.pdf", make_pdf("B", 3)))]
    response = post(client, "/merge", files=files, data={"pages": ["3,1", ""]})
    assert page_texts(response.content) == ["A3", "A1", "B1", "B2", "B3"]


def test_merge_custom_page_size_and_password(client):
    files = [("files", ("l.pdf", make_locked_pdf("pw"))), ("files", ("pic.png", make_png((100, 100))))]
    response = post(client, "/merge", files=files, data={"password": "pw", "page_size": "200x300", "margin_pt": "10"})
    assert response.status_code == 200
    out = pymupdf.open(stream=response.content, filetype="pdf")
    assert (out[1].rect.width, out[1].rect.height) == (200, 300)


@pytest.mark.parametrize("data,code", [
    ({"pages": ["1"]}, "bad_request"),                       # 1 entry for 2 files
    ({"pages": ["9", ""]}, "bad_page_selection"),
    ({"page_size": "a9"}, "bad_request"),
    ({"page_size": "axb"}, "bad_request"),
])
def test_merge_bad_input_is_a_coded_422(client, data, code):
    files = [("files", ("a.pdf", make_pdf())), ("files", ("pic.png", make_png()))]
    response = post(client, "/merge", files=files, data=data)
    assert response.status_code == 422 and response.json()["detail"]["code"] == code


def test_merge_unreadable_file_and_no_files(client):
    assert post(client, "/merge", files=[("files", ("x.bin", b"garbage"))]).json()["detail"]["code"] == "corrupt_pdf"
    assert post(client, "/merge").status_code == 422


# ---------- /detect ----------

def test_detect_without_the_ml_extra_is_503_not_500(client):
    response = post(client, "/detect", files={"image": ("p.png", make_png())})
    assert response.status_code == 503 and "unavailable" in response.json()["detail"]
