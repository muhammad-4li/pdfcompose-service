"""Delivers a finished /compose result to the caller's callback URL (the async
path): a plain HTTP POST with bounded, backed-off retries. The service keeps no
queue, so a delivery that runs out of retries is only logged; the caller should
time out an orphaned job itself."""
import logging
import time

import httpx

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 30
MAX_ATTEMPTS = 3


def _headers(token: str | None, result_hash: str | None = None, skipped: list[str] | None = None) -> dict[str, str]:
    headers: dict[str, str] = {}
    if token:
        headers["X-Callback-Token"] = token
    if result_hash:
        headers["X-Result-Sha256"] = result_hash
    if skipped:
        headers["X-Compose-Warnings"] = "; ".join(f"element_skipped:{s}" for s in skipped)
    return headers


def deliver(
    url: str,
    token: str | None,
    job_id: str,
    pdf_bytes: bytes,
    result_hash: str | None,
    skipped: list[str] | None = None,
) -> bool:
    """POSTs the PDF as multipart (`file`, `job_id`). True once a call succeeds.
    `url` must already have passed the callback host allowlist."""
    headers = _headers(token, result_hash, skipped)
    files = {"file": ("document.pdf", pdf_bytes, "application/pdf")}
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            with httpx.Client(timeout=TIMEOUT_SECONDS) as client:
                client.post(url, headers=headers, files=files, data={"job_id": job_id}).raise_for_status()
            return True
        except httpx.HTTPError as exc:
            logger.warning(
                "callback delivery failed (attempt %s/%s), job_id=%s: %s", attempt, MAX_ATTEMPTS, job_id, exc
            )
            if attempt < MAX_ATTEMPTS:
                time.sleep(2**attempt)  # no wait after the last attempt
    logger.error("callback delivery gave up, job_id=%s", job_id)
    return False


def deliver_failure(url: str, token: str | None, job_id: str, error: str) -> None:
    """Tells the caller the job failed (`job_id` and `error` form fields)."""
    try:
        with httpx.Client(timeout=TIMEOUT_SECONDS) as client:
            client.post(url, headers=_headers(token), data={"job_id": job_id, "error": error})
    except httpx.HTTPError as exc:
        logger.warning("failure callback could not be delivered, job_id=%s: %s", job_id, exc)
