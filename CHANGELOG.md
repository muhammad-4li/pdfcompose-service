# Changelog

## [0.1.0] - Unreleased

First release.

- Endpoints: `/health`, `/rasterize`, `/page-dimensions`, `/normalize`, `/merge`, `/compose`, `/detect`.
- HMAC request tokens, checked before the body is read; fails closed (503) when no secret is set.
- URL allowlists for manifest assets and callbacks, empty (deny all) by default.
- Request-size limit that also covers chunked uploads.
- `/compose` answers synchronously or with 202 and a callback, with retried delivery.
- Coded 422 errors; interactive docs off by default.
- Docker image (`runtime` and `ml` targets) and compose file; client examples in five languages.
