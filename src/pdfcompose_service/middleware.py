"""Request-size limit as raw ASGI middleware (Starlette's BaseHTTPMiddleware
buffers the whole body, which defeats the point of checking first)."""
import logging

from starlette.responses import JSONResponse

logger = logging.getLogger(__name__)


class _BodyTooLarge(Exception):
    pass


class MaxBodySizeMiddleware:
    """Answers 413 when a request body is larger than `max_bytes`.

    Two checks: the declared Content-Length is rejected before any body is read,
    and the bytes actually received are counted, so chunked uploads without a
    Content-Length are stopped too.
    """

    def __init__(self, app, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None:
            try:
                if int(declared) > self.max_bytes:
                    await self._reject(scope, receive, send, f"declared {declared.decode()} bytes")
                    return
            except ValueError:
                pass  # malformed header: fall through to counting

        received = 0
        exceeded = False
        responded = False

        async def counting_receive():
            nonlocal received, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    exceeded = True
                    raise _BodyTooLarge
            return message

        async def guarded_send(message):
            # If the body was too large, whatever the app answers (it may turn
            # the interrupted read into a 400) is replaced by one 413.
            nonlocal responded
            if exceeded:
                if not responded:
                    responded = True
                    await self._reject(scope, receive, send, f"more than {self.max_bytes} bytes received")
                return
            if message["type"] == "http.response.start":
                responded = True
            await send(message)

        try:
            await self.app(scope, counting_receive, guarded_send)
        except _BodyTooLarge:
            if not responded:
                await self._reject(scope, receive, send, f"more than {self.max_bytes} bytes received")

    async def _reject(self, scope, receive, send, why: str) -> None:
        logger.warning(
            "rejecting request: body too large (%s, limit %s, path=%s)", why, self.max_bytes, scope.get("path")
        )
        response = JSONResponse({"detail": f"request body exceeds {self.max_bytes} bytes"}, status_code=413)
        await response(scope, receive, send)
