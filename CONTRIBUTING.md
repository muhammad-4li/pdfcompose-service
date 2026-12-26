# Contributing

```bash
python -m venv .venv && . .venv/bin/activate
pip install "pdfcompose[sign] @ git+https://github.com/muhammad-4li/pdfcompose@v0.1.0"
pip install -e '.[dev]'
pytest
ruff check src tests
```

Tests drive the app through `TestClient`; build the app with `create_app(Settings(...))` and a mock `httpx` transport
for manifest URLs (see `tests/conftest.py`). Add a test with every change, and keep the tables in
[docs/api.md](docs/api.md) in step with the code. Contributions are licensed AGPL-3.0-only. Report vulnerabilities as described in
[SECURITY.md](SECURITY.md).
