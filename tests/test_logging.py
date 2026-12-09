import logging

from conftest import auth, manifest


def test_validation_failures_are_logged_without_request_content(client, caplog):
    body = manifest()
    body["pages"][0]["width_px"] = "CONFIDENTIAL-VALUE"
    with caplog.at_level(logging.WARNING):
        response = client.post("/compose", headers=auth(), json=body)
    assert response.status_code == 422
    assert "pages.0.width_px" in caplog.text and "doc1" in caplog.text
    assert "CONFIDENTIAL-VALUE" not in caplog.text


def test_rejected_tokens_are_logged_without_the_token(client, caplog):
    with caplog.at_level(logging.WARNING):
        client.post("/rasterize", headers={"X-Internal-Token": "1.abc.deadbeef"})
    assert "invalid token" in caplog.text and "deadbeef" not in caplog.text
