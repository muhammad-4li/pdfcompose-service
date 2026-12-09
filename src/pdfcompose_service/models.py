from pdfcompose import ComposeManifest


class ComposeRequest(ComposeManifest):
    """The library's manifest plus the two fields only an HTTP service needs.

    callback_url: where to POST the finished PDF if composing takes longer than
        the sync budget; the host must be in ALLOWED_CALLBACK_HOSTS.
    callback_token: sent back as `X-Callback-Token` so the receiver can tell the
        delivery is genuine.
    """

    callback_url: str | None = None
    callback_token: str | None = None
