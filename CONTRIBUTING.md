# Contributing

```bash
python -m venv .venv && . .venv/bin/activate
pip install /path/to/pdfcompose        # or the published package
pip install -e '.[dev]'
pytest
ruff check src tests
```

Tests drive the app through `TestClient`; build the app with `create_app(Settings(...))` and a mock `httpx` transport
for manifest URLs (see `tests/conftest.py`). Add a test with every change, and keep the README endpoint and error
tables in step with the code. Contributions are licensed AGPL-3.0-only. Report vulnerabilities as described in
[SECURITY.md](SECURITY.md).
