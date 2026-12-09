"""Calls the service from Python. Needs: pip install httpx"""
import hashlib
import hmac
import os
import secrets
import time

import httpx

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8000")
SECRET = os.environ["SERVICE_SECRET"]


def token() -> str:
    """A fresh token per request: "<unix seconds>.<nonce>.<hex HMAC-SHA256>"."""
    timestamp, nonce = str(int(time.time())), secrets.token_hex(8)
    signature = hmac.new(SECRET.encode(), f"{timestamp}.{nonce}".encode(), hashlib.sha256).hexdigest()
    return f"{timestamp}.{nonce}.{signature}"


def call(path: str, **kwargs) -> httpx.Response:
    return httpx.post(f"{BASE_URL}{path}", headers={"X-Internal-Token": token()}, timeout=120, **kwargs)


if __name__ == "__main__":
    pdf = open("input.pdf", "rb").read()

    png = call("/rasterize", files={"file": pdf}, data={"page_no": 1, "dpi": 150})
    png.raise_for_status()
    open("page1.png", "wb").write(png.content)

    sizes = call("/page-dimensions", files={"file": pdf}).json()
    print(sizes["page_count"], sizes["pages"][0])

    merged = call("/merge", files=[("files", pdf), ("files", pdf)], data={"pages": ["1", ""]})
    open("merged.pdf", "wb").write(merged.content)

    # Errors carry a stable code: {"detail": {"code": "password_required", "message": "..."}}
    locked = call("/normalize", files={"file": pdf}, data={"password": "wrong"})
    if locked.status_code == 422:
        print(locked.json()["detail"]["code"])
