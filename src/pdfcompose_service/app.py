"""The HTTP application.

    from pdfcompose_service import create_app
    app = create_app()              # settings come from the environment
    # or: uvicorn pdfcompose_service.app:create_app --factory

Every route except /health needs a valid HMAC token (see auth.py). Auth is a
route-level dependency, so it runs before the request body is parsed and a bad
request cannot be used to probe validation rules without a token.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
import uuid
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Literal

import httpx
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pdfcompose import (
    ComposeError,
    ComposeOptions,
    ComposeTimeoutError,
    PdfCorruptError,
    PdfLimitError,
    PdfMerger,
    PdfNormalizer,
    PdfPageSelectionError,
    PdfPasswordRequired,
    PdfRasterizer,
    PdfWrongPassword,
    SigningConfig,
    compose_document,
)
from pdfcompose.schema import validate_outbound_url

from . import __version__, callback
from .auth import AuthError, verify_token
from .middleware import MaxBodySizeMiddleware
from .models import ComposeRequest
from .settings import Settings

logger = logging.getLogger(__name__)


class _HealthLogFilter(logging.Filter):
    """Keeps frequent liveness polling out of the access log."""

    def filter(self, record: logging.LogRecord) -> bool:
        return "/health" not in record.getMessage()


logging.getLogger("uvicorn.access").addFilter(_HealthLogFilter())


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


@contextlib.contextmanager
def _pdf_errors() -> Iterator[None]:
    """Turns the library's input errors into 422 responses with a stable `code`."""
    try:
        yield
    except PdfPasswordRequired as exc:
        raise _error(422, "password_required", str(exc)) from exc
    except PdfWrongPassword as exc:
        raise _error(422, "wrong_password", str(exc)) from exc
    except PdfCorruptError as exc:
        raise _error(422, "corrupt_pdf", str(exc)) from exc
    except PdfPageSelectionError as exc:
        raise _error(422, "bad_page_selection", str(exc)) from exc
    except PdfLimitError as exc:
        raise _error(422, "limit_exceeded", str(exc)) from exc
    except ValueError as exc:
        raise _error(422, "bad_request", str(exc)) from exc


def _looks_like_pdf(data: bytes) -> bool:
    return b"%PDF-" in data[:1024]


def _page_size(value: str) -> str | tuple[float, float]:
    """'fit', a name such as 'a4', or 'WIDTHxHEIGHT' in points."""
    if "x" in value.lower():
        try:
            width, height = (float(part) for part in value.lower().split("x", 1))
        except ValueError:
            raise ValueError(f"page_size {value!r} must be a name or WIDTHxHEIGHT in points") from None
        return width, height
    return value


def create_app(settings: Settings | None = None, *, http_client: httpx.Client | None = None) -> FastAPI:
    """Builds the app. `http_client` is the client used to fetch manifest URLs
    (tests pass one with a mock transport)."""
    settings = settings or Settings.from_env()

    # CPU-bound PDF work never runs on the event loop: sync routes run in
    # Starlette's thread pool, /compose in this executor. Callback delivery gets
    # its own small pool so slow receivers cannot starve compose workers.
    compose_executor = ThreadPoolExecutor(max_workers=settings.compose_workers, thread_name_prefix="compose")
    callback_executor = ThreadPoolExecutor(max_workers=settings.callback_workers, thread_name_prefix="callback")
    http_client = http_client or httpx.Client()
    options = ComposeOptions(
        hard_timeout_seconds=settings.compose_hard_timeout_seconds,
        max_asset_bytes=settings.max_asset_bytes,
        allowed_asset_hosts=settings.effective_asset_hosts,
    )
    signing = (
        SigningConfig(pfx_path=settings.signing_pfx_path, passphrase=settings.signing_passphrase)
        if settings.signing_pfx_path
        else None
    )
    model_holder: list = []
    model_lock = threading.Lock()

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        compose_executor.shutdown(wait=False, cancel_futures=True)
        callback_executor.shutdown(wait=False)
        http_client.close()

    docs = {} if settings.enable_docs else {"docs_url": None, "redoc_url": None, "openapi_url": None}
    app = FastAPI(title="pdfcompose-service", version=__version__, lifespan=lifespan, **docs)
    app.state.settings = settings
    app.add_middleware(MaxBodySizeMiddleware, max_bytes=settings.max_request_body_bytes)

    def require_token(x_internal_token: str | None = Header(default=None)) -> None:
        try:
            verify_token(
                x_internal_token,
                settings.secret,
                max_skew=settings.token_max_skew_seconds,
                allow_insecure_no_token=settings.allow_insecure_no_token,
            )
        except AuthError as exc:
            if exc.status_code == 401:
                logger.warning("rejecting request: %s", exc.detail)
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    auth = [Depends(require_token)]

    @app.exception_handler(RequestValidationError)
    async def _log_validation_errors(request: Request, exc: RequestValidationError):
        # A body that fails validation never reaches the route function, so log
        # it here (with the document id when there is one), then answer as usual.
        document_id = None
        try:
            body = await request.json()
            if isinstance(body, dict):
                document_id = body.get("document_id")
        except Exception:
            pass
        # Locations and messages only: the error's `input` would copy request content into the log.
        problems = [(".".join(str(part) for part in e["loc"]), e["msg"]) for e in exc.errors()]
        logger.warning("validation failed for %s (document_id=%s): %s", request.url.path, document_id, problems)
        return await request_validation_exception_handler(request, exc)

    @app.get("/health")
    def health():
        return {"status": "ok", "version": __version__}

    # ---- single-file utilities -------------------------------------------

    @app.post("/rasterize", dependencies=auth)
    def rasterize(
        file: UploadFile = File(...),
        page_no: int = Form(1),
        dpi: float | None = Form(None),
        width_px: int | None = Form(None),
        format: Literal["png", "jpeg"] = Form("png"),
        quality: int = Form(90),
        password: str | None = Form(None),
    ):
        data = file.file.read()
        with _pdf_errors(), PdfRasterizer(data, password) as rasterizer:
            page = rasterizer.render(page_no, dpi=dpi, width_px=width_px, format=format, quality=quality)
        return Response(
            content=page.data,
            media_type=page.media_type,
            headers={"X-Image-Width": str(page.width), "X-Image-Height": str(page.height)},
        )

    @app.post("/page-dimensions", dependencies=auth)
    def page_dimensions(
        file: UploadFile = File(...),
        dpi: float = Form(96),
        password: str | None = Form(None),
    ):
        """Page sizes without rendering: points as stored, and pixels at `dpi`."""
        data = file.file.read()
        if dpi <= 0:
            raise _error(422, "bad_request", "dpi must be positive")
        with _pdf_errors(), PdfRasterizer(data, password) as rasterizer:
            sizes = rasterizer.page_sizes()
        pages = [
            {
                "page_no": number,
                "width": round(size.width_px(dpi)),
                "height": round(size.height_px(dpi)),
                "width_pt": size.width_pt,
                "height_pt": size.height_pt,
                "rotation": size.rotation,
            }
            for number, size in enumerate(sizes, start=1)
        ]
        return {"page_count": len(pages), "dpi": dpi, "pages": pages}

    @app.post("/normalize", dependencies=auth)
    def normalize(
        file: UploadFile = File(...),
        password: str | None = Form(None),
        strip_javascript: bool = Form(True),
        strip_embedded_files: bool = Form(True),
        flatten_rotation: bool = Form(True),
        strip_metadata: bool = Form(False),
    ):
        data = file.file.read()
        normalizer = PdfNormalizer(
            strip_javascript=strip_javascript,
            strip_embedded_files=strip_embedded_files,
            flatten_rotation=flatten_rotation,
            strip_metadata=strip_metadata,
        )
        with _pdf_errors():
            result = normalizer.normalize(data, password)
        return Response(
            content=result.data,
            media_type="application/pdf",
            headers={
                "X-Page-Count": str(result.page_count),
                "X-Was-Encrypted": str(result.was_encrypted).lower(),
                "X-Was-Repaired": str(result.was_repaired).lower(),
                "X-Javascript-Removed": str(result.javascript_removed),
                "X-Embedded-Files-Removed": str(result.embedded_files_removed),
                "X-Pages-Unrotated": str(result.pages_unrotated),
            },
        )

    @app.post("/merge", dependencies=auth)
    def merge(
        files: list[UploadFile] = File(...),
        pages: list[str] = Form(default=[]),
        password: str | None = Form(None),
        page_size: str = Form("fit"),
        margin_pt: float = Form(0),
        auto_orient: bool = Form(True),
    ):
        """Merges PDFs and images, in the order given. `pages` is optional; when
        present it has one entry per file ("" for all pages, else e.g. "1-3,7")
        and is ignored for images. `password` is tried on every encrypted PDF."""
        if pages and len(pages) != len(files):
            raise _error(422, "bad_request", f"pages has {len(pages)} entries for {len(files)} files")
        merger = PdfMerger()
        with _pdf_errors():
            size = _page_size(page_size)
            for index, upload in enumerate(files):
                data = upload.file.read()
                if _looks_like_pdf(data):
                    merger.add_pdf(data, pages=(pages[index] or None) if pages else None, password=password)
                else:
                    merger.add_image(data, page_size=size, margin_pt=margin_pt, auto_orient=auto_orient)
            merged = merger.build()
        return Response(content=merged, media_type="application/pdf", headers={"X-Page-Count": str(merger.page_count)})

    # ---- optional ML ------------------------------------------------------

    def get_model():
        with model_lock:
            if not model_holder:
                try:
                    from pdfcompose.detect.detector import load_model  # heavy, optional

                    model_holder.append(load_model())
                except Exception as exc:
                    logger.exception("field detection model failed to load")
                    raise HTTPException(503, detail=f"field detection unavailable: {exc}") from exc
            return model_holder[0]

    @app.post("/detect", dependencies=auth)
    def detect(
        image: UploadFile = File(...),
        pdf: UploadFile | None = File(default=None),
        page_no: int | None = Form(default=None),
        confidence: float = Form(0.4),
    ):
        """Finds form fields on a rendered page image. With `pdf` and `page_no`,
        each text box also gets the nearby text-layer words as `label_text`."""
        import io

        from PIL import Image

        image_bytes = image.file.read()
        boxes = get_model().detect(image_bytes, confidence=confidence)
        labels: list[str | None] = [None] * len(boxes)
        if pdf is not None and page_no is not None:
            from pdfcompose.detect.labeler import find_labels

            with Image.open(io.BytesIO(image_bytes)) as img:
                labels = find_labels(pdf.file.read(), page_no, img.width, img.height, boxes)
        for box, label in zip(boxes, labels, strict=True):
            box["label_text"] = label
        return {"fields": boxes}

    # ---- compose ----------------------------------------------------------

    def run_compose(request: ComposeRequest) -> tuple[bytes, str | None, list[str]]:
        return compose_document(request, http_client, options, signing)

    def deliver_in_background(future: Future, request: ComposeRequest, job_id: str) -> None:
        """Runs once a compose job that outlived the sync budget finishes."""

        def deliver() -> None:
            try:
                pdf_bytes, sha256, skipped = future.result()
            except Exception as exc:
                logger.exception("compose job failed after going async, job_id=%s", job_id)
                callback.deliver_failure(request.callback_url, request.callback_token, job_id, str(exc))
                return
            callback.deliver(request.callback_url, request.callback_token, job_id, pdf_bytes, sha256, skipped)

        callback_executor.submit(deliver)

    @app.post("/compose", dependencies=auth)
    async def compose(request: ComposeRequest):
        """Builds the PDF from a manifest. Answers 200 with the PDF if it is ready
        within SYNC_COMPOSE_BUDGET_SECONDS. Otherwise, with a `callback_url`, answers
        202 + `job_id` and POSTs the result to the callback; without one, it keeps
        waiting, because that is the only way to hand the result over."""
        if request.callback_url:
            try:
                validate_outbound_url(request.callback_url, settings.effective_callback_hosts, "callback_url")
            except ValueError as exc:
                raise _error(422, "callback_not_allowed", str(exc)) from exc

        # A plain thread-pool future, not an asyncio one: its done-callbacks run on the
        # worker thread, so a late delivery never depends on the event loop.
        job = compose_executor.submit(run_compose, request)
        waiter = asyncio.wrap_future(job)
        try:
            # shield(): wait_for cancels what it awaits on timeout, and that must not
            # cancel the job (or lose its result).
            result = await asyncio.wait_for(asyncio.shield(waiter), timeout=settings.sync_compose_budget_seconds)
        except asyncio.TimeoutError:
            if request.callback_url:
                job_id = uuid.uuid4().hex
                job.add_done_callback(lambda done: deliver_in_background(done, request, job_id))
                return JSONResponse({"job_id": job_id, "status": "processing"}, status_code=202)
            result = await _finish(waiter, request)
        except Exception as exc:
            raise _compose_http_error(exc, request) from exc
        return _compose_response(result, request)

    async def _finish(future: asyncio.Future, request: ComposeRequest):
        try:
            return await future
        except Exception as exc:
            raise _compose_http_error(exc, request) from exc

    def _compose_http_error(exc: Exception, request: ComposeRequest) -> HTTPException:
        if isinstance(exc, ComposeTimeoutError):
            logger.error("compose hit its hard timeout (document_id=%s): %s", request.document_id, exc)
            return _error(504, "compose_timeout", str(exc))
        if isinstance(exc, ComposeError):
            logger.warning("compose rejected the manifest (document_id=%s): %s", request.document_id, exc)
            return _error(422, "compose_rejected", str(exc))
        if isinstance(exc, PdfCorruptError | PdfPasswordRequired | PdfWrongPassword | PdfPageSelectionError):
            logger.warning("compose input problem (document_id=%s): %s", request.document_id, exc)
            return _error(422, "bad_input_file", str(exc))
        logger.exception("compose failed unexpectedly (document_id=%s)", request.document_id, exc_info=exc)
        return _error(500, "compose_failed", "compose failed")

    def _compose_response(result, request: ComposeRequest) -> Response:
        pdf_bytes, sha256, skipped = result
        headers = {"X-Page-Count": str(len(request.pages))}
        if sha256:
            headers["X-Result-Sha256"] = sha256
        if skipped:
            headers["X-Compose-Warnings"] = "; ".join(f"element_skipped:{s}" for s in skipped)
        return Response(content=pdf_bytes, media_type="application/pdf", headers=headers)

    return app
