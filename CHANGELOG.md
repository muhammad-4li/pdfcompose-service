# Changelog

## [0.1.1] - 2026-12-26

- Install the pdfcompose library from PyPI instead of its GitHub tag.
- Issue forms and a pull request template.

## [0.1.0] - 2026-12-26

First release.

- Endpoints: `/health`, `/rasterize`, `/page-dimensions`, `/normalize`, `/merge`, `/compose`, `/detect` (experimental).
- HMAC request tokens, checked before the body is read; fails closed (503) when no secret is set.
- URL allowlists for manifest assets and callbacks, empty (deny all) by default.
- Request-size limit that also covers chunked uploads.
- `/compose` answers synchronously or with 202 and a callback, with retried delivery.
- Coded 422 errors; interactive docs off by default.
- Docker image (`runtime` and `ml` targets) and compose file; client examples in five languages.
