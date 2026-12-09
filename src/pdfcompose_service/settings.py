"""Service configuration. Read once, from the environment, when the app is
created (`Settings.from_env()`); nothing is read at import time, and tests build
`Settings(...)` directly."""
from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field

# A hostname that can never match, used to say "no URL is allowed".
_NO_HOSTS = frozenset({"-"})


def _hosts(value: str | None) -> frozenset[str]:
    return frozenset(h.strip().lower() for h in (value or "").split(",") if h.strip())


def _flag(value: str | None) -> bool:
    return (value or "").strip().lower() in ("1", "true", "yes")


@dataclass(frozen=True)
class Settings:
    # Shared secret for HMAC request tokens. Empty means the service refuses
    # every request (503) unless allow_insecure_no_token is set.
    secret: str = field(default="", repr=False)
    allow_insecure_no_token: bool = False
    token_max_skew_seconds: float = 60.0

    # Hosts the service may fetch source files and images from, and may deliver
    # async results to. Empty means "none", unless allow_unrestricted_urls is set.
    allowed_asset_hosts: frozenset[str] = frozenset()
    allowed_callback_hosts: frozenset[str] = frozenset()
    allow_unrestricted_urls: bool = False

    max_request_body_bytes: int = 100 * 1024 * 1024
    max_asset_bytes: int = 100 * 1024 * 1024
    compose_hard_timeout_seconds: float = 300.0
    # How long /compose waits before answering 202 and delivering by callback.
    sync_compose_budget_seconds: float = 8.0
    compose_workers: int = 4
    callback_workers: int = 2
    # Interactive API docs (/docs, /openapi.json) are open to anyone who can reach the port.
    enable_docs: bool = False

    signing_pfx_path: str | None = None
    signing_passphrase: str | None = field(default=None, repr=False)

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env
        defaults = cls()
        return cls(
            secret=env.get("SERVICE_SECRET", ""),
            allow_insecure_no_token=_flag(env.get("ALLOW_INSECURE_NO_TOKEN")),
            token_max_skew_seconds=float(env.get("TOKEN_MAX_SKEW_SECONDS", defaults.token_max_skew_seconds)),
            allowed_asset_hosts=_hosts(env.get("ALLOWED_ASSET_HOSTS")),
            allowed_callback_hosts=_hosts(env.get("ALLOWED_CALLBACK_HOSTS")),
            allow_unrestricted_urls=_flag(env.get("ALLOW_UNRESTRICTED_URLS")),
            max_request_body_bytes=int(env.get("MAX_REQUEST_BODY_BYTES", defaults.max_request_body_bytes)),
            max_asset_bytes=int(env.get("MAX_ASSET_BYTES", defaults.max_asset_bytes)),
            compose_hard_timeout_seconds=float(
                env.get("COMPOSE_HARD_TIMEOUT_SECONDS", defaults.compose_hard_timeout_seconds)
            ),
            sync_compose_budget_seconds=float(
                env.get("SYNC_COMPOSE_BUDGET_SECONDS", defaults.sync_compose_budget_seconds)
            ),
            compose_workers=int(env.get("COMPOSE_WORKERS", defaults.compose_workers)),
            callback_workers=int(env.get("CALLBACK_WORKERS", defaults.callback_workers)),
            enable_docs=_flag(env.get("ENABLE_DOCS")),
            signing_pfx_path=env.get("SIGNING_CERT_PFX_PATH") or None,
            signing_passphrase=env.get("SIGNING_CERT_PASSPHRASE") or None,
        )

    @property
    def effective_asset_hosts(self) -> frozenset[str]:
        """What to hand the library: its empty set means unrestricted, which this
        service only allows when asked explicitly."""
        if self.allowed_asset_hosts or self.allow_unrestricted_urls:
            return self.allowed_asset_hosts
        return _NO_HOSTS

    @property
    def effective_callback_hosts(self) -> frozenset[str]:
        if self.allowed_callback_hosts or self.allow_unrestricted_urls:
            return self.allowed_callback_hosts
        return _NO_HOSTS
