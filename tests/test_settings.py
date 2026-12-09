from pdfcompose_service import Settings


def test_defaults_are_safe():
    s = Settings()
    assert s.secret == "" and not s.allow_insecure_no_token and not s.allow_unrestricted_urls
    assert s.effective_asset_hosts == frozenset({"-"})  # no URL may be fetched
    assert s.effective_callback_hosts == frozenset({"-"})


def test_from_env_parses_every_field():
    s = Settings.from_env({
        "SERVICE_SECRET": "s3", "ALLOW_INSECURE_NO_TOKEN": "1", "TOKEN_MAX_SKEW_SECONDS": "30",
        "ALLOWED_ASSET_HOSTS": "Files.Example, cdn.example ,", "ALLOWED_CALLBACK_HOSTS": "hooks.example",
        "MAX_REQUEST_BODY_BYTES": "5", "MAX_ASSET_BYTES": "6", "COMPOSE_HARD_TIMEOUT_SECONDS": "7",
        "SYNC_COMPOSE_BUDGET_SECONDS": "1.5", "COMPOSE_WORKERS": "2", "CALLBACK_WORKERS": "3",
        "SIGNING_CERT_PFX_PATH": "/c.pfx", "SIGNING_CERT_PASSPHRASE": "pw", "ENABLE_DOCS": "true",
    })
    assert s.secret == "s3" and s.allow_insecure_no_token and s.enable_docs
    assert s.token_max_skew_seconds == 30
    assert s.allowed_asset_hosts == frozenset({"files.example", "cdn.example"})
    assert s.allowed_callback_hosts == frozenset({"hooks.example"})
    assert (s.max_request_body_bytes, s.max_asset_bytes, s.compose_hard_timeout_seconds) == (5, 6, 7)
    assert s.sync_compose_budget_seconds == 1.5 and (s.compose_workers, s.callback_workers) == (2, 3)
    assert (s.signing_pfx_path, s.signing_passphrase) == ("/c.pfx", "pw")


def test_unrestricted_urls_must_be_asked_for():
    s = Settings.from_env({"ALLOW_UNRESTRICTED_URLS": "1"})
    assert s.effective_asset_hosts == frozenset() and s.effective_callback_hosts == frozenset()


def test_secrets_do_not_appear_in_repr():
    assert "hunter2" not in repr(Settings(secret="hunter2", signing_passphrase="hunter2"))
