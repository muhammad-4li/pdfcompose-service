# pdfcompose-service

An HTTP service around pdfcompose for callers that are not written in Python: unlock and clean
PDFs, merge PDFs and images, render pages to images, and compose documents (text, tables, images, signatures)
with an optional PAdES digital signature. Requests are authenticated with short-lived HMAC tokens; examples for
curl, Python, Node, PHP and Go are in [docs/clients](docs/clients).

**It is meant for a private network.** Put it behind your own services, not on the public internet, and terminate
TLS in front of it if traffic crosses machines you do not control.

## Run it

```bash
cp .env.example .env              # set SERVICE_SECRET (openssl rand -hex 32)
docker compose up --build
curl localhost:8000/health        # {"status":"ok","version":"0.1.0"}
```

Or without Docker (Python 3.10+):

```bash
pip install .                     # installs pdfcompose[sign] too
SERVICE_SECRET=... python -m pdfcompose_service --port 8000
# or: uvicorn pdfcompose_service.app:create_app --factory
```

The image installs the library from the version named in the `PDFCOMPOSE_SPEC` build argument (a version range from
the package index by default, or `pdfcompose[sign] @ git+https://github.com/<owner>/pdfcompose@v0.1.0`). Form-field
detection is a separate, much larger image: `docker compose --profile ml up --build pdfcompose-service-ml`.

## Authentication

Every endpoint except `GET /health` needs the header

```
X-Internal-Token: <unix seconds>.<nonce>.<signature>
signature = hex( HMAC-SHA256( SERVICE_SECRET, "<unix seconds>.<nonce>" ) )
```

Make a new token for each request. The service rejects a token whose timestamp is more than
`TOKEN_MAX_SKEW_SECONDS` (60) away from its clock, so a captured header can be replayed only inside that window;
keep clocks in sync (NTP). Tokens are checked before the request body is read, so an unauthenticated caller learns
nothing about the request format.

| Status | Meaning |
|---|---|
| 401 | missing, malformed, wrong or expired token |
| 503 | `SERVICE_SECRET` is not set; the service refuses everything rather than run open |

Snippets: [curl](docs/clients/curl.sh), [Python](docs/clients/client.py), [Node](docs/clients/client.mjs),
[PHP](docs/clients/client.php), [Go](docs/clients/client.go). `pdfcompose_service.sign_token(secret)` makes a token in
Python.

## Endpoints

Uploads are `multipart/form-data`; `/compose` takes JSON.

| Endpoint | Fields | Returns |
|---|---|---|
| `GET /health` | | `{"status","version"}` (no token) |
| `POST /rasterize` | `file`, `page_no`=1, `dpi` or `width_px`, `format`=png\|jpeg, `quality`=90, `password` | the image; `X-Image-Width`, `X-Image-Height` |
| `POST /page-dimensions` | `file`, `dpi`=96, `password` | `{"page_count","dpi","pages":[{"page_no","width","height","width_pt","height_pt","rotation"}]}` |
| `POST /normalize` | `file`, `password`, `strip_javascript`=true, `strip_embedded_files`=true, `flatten_rotation`=true, `strip_metadata`=false | a clean PDF; `X-Page-Count`, `X-Was-Encrypted`, `X-Was-Repaired`, `X-Javascript-Removed`, `X-Embedded-Files-Removed`, `X-Pages-Unrotated` |
| `POST /merge` | `files` (repeat), `pages` (repeat, one per file, `""` for all, else `1-3,7`), `password`, `page_size`=fit\|a3\|a4\|a5\|letter\|legal\|`WxH` (points), `margin_pt`, `auto_orient` | one PDF; `X-Page-Count` |
| `POST /compose` | a manifest (below) | the PDF, or 202 |
| `POST /detect` | `image`, optional `pdf` + `page_no`, `confidence`=0.4 | `{"fields":[{"class","bbox_px","confidence","label_text"}]}`; only in the `ml` image, else 503 |

`/merge` decides per file whether it is a PDF or an image from its content, so any mix works, in the order sent.
`password` is tried on every encrypted PDF; `pages` is ignored for images.

### `/compose`

The body is the library's manifest (see its `docs/guides/composing.md`) plus two optional fields,
`callback_url` and `callback_token`:

```json
{
  "document_id": "doc-1",
  "files": {"base": {"type": "pdf", "url": "https://files.example.com/contract.pdf"}},
  "pages": [{
    "source_file_id": "base", "source_page_no": 1, "width_px": 794, "height_px": 1123,
    "elements": [{"type": "text", "value": "Approved",
                  "position": {"x": 10, "y": 10, "width": 40, "height": 5, "unit": "pct"}}]
  }],
  "want_hash": true,
  "apply_digital_signature": false
}
```

- **Sync or async.** If the PDF is ready within `SYNC_COMPOSE_BUDGET_SECONDS` (8), the answer is `200` with the PDF
  and `X-Page-Count`, `X-Result-Sha256` and, if any element could not be drawn, `X-Compose-Warnings`. If it takes
  longer and a `callback_url` was given, the answer is `202 {"job_id","status":"processing"}` and the PDF is POSTed
  to the callback when done (multipart: `file`, `job_id`; headers `X-Callback-Token`, `X-Result-Sha256`). Failures
  arrive as `job_id` and `error` form fields. Delivery is retried 3 times with backoff and then dropped: the service
  keeps no queue, so give the caller its own timeout. Without a `callback_url` the request just waits.
- **URLs.** Files and images are fetched only from `ALLOWED_ASSET_HOSTS`, and callbacks go only to
  `ALLOWED_CALLBACK_HOSTS`; both are exact hostnames and both are empty (nothing allowed) by default. A manifest
  that names any other host is rejected before anything is fetched.
- **Signing.** `apply_digital_signature: true` needs `SIGNING_CERT_PFX_PATH` (and `SIGNING_CERT_PASSPHRASE`); without
  a certificate the request is a 422. See the library's `docs/guides/signing.md` for
  what a signature does and does not prove.

## Errors

Input problems are `422` with a stable code you can branch on:

```json
{"detail": {"code": "password_required", "message": "the PDF is password-protected"}}
```

| Code | Cause |
|---|---|
| `password_required`, `wrong_password` | encrypted PDF without or with a wrong `password` |
| `corrupt_pdf` | not a readable PDF or image |
| `bad_page_selection` | page number or `pages` range out of range or malformed |
| `limit_exceeded` | the render would exceed the pixel cap |
| `bad_request` | other invalid option (for example both `dpi` and `width_px`) |
| `compose_rejected`, `bad_input_file` | the manifest or a file it references was refused (includes URLs outside the allowlist) |
| `callback_not_allowed` | `callback_url` host not in `ALLOWED_CALLBACK_HOSTS` |

Other statuses: `413` request body over `MAX_REQUEST_BODY_BYTES`, `504` compose hit `COMPOSE_HARD_TIMEOUT_SECONDS`
(`compose_timeout`), `500` unexpected failure (`compose_failed`; details are logged, not returned), `503` as above.
Malformed JSON bodies get FastAPI's standard `422` list under `detail`.

## Configuration

Read from the environment once, when the app starts. See [.env.example](.env.example).

| Variable | Default | Meaning |
|---|---|---|
| `SERVICE_SECRET` | none, required | HMAC secret |
| `ALLOWED_ASSET_HOSTS` | none | hosts manifests may fetch from |
| `ALLOWED_CALLBACK_HOSTS` | none | hosts results may be delivered to |
| `SIGNING_CERT_PFX_PATH`, `SIGNING_CERT_PASSPHRASE` | none | signing certificate |
| `MAX_REQUEST_BODY_BYTES` | 100 MB | request size cap, also enforced on chunked uploads |
| `MAX_ASSET_BYTES` | 100 MB | cap on any one fetched file |
| `COMPOSE_HARD_TIMEOUT_SECONDS` | 300 | stops a runaway compose |
| `SYNC_COMPOSE_BUDGET_SECONDS` | 8 | when `/compose` switches to 202 |
| `COMPOSE_WORKERS`, `CALLBACK_WORKERS` | 4, 2 | thread-pool sizes |
| `TOKEN_MAX_SKEW_SECONDS` | 60 | token clock tolerance |
| `ALLOW_INSECURE_NO_TOKEN`, `ALLOW_UNRESTRICTED_URLS`, `ENABLE_DOCS` | off | development switches; each removes a protection |

## Operating notes

- **One process per container.** PDF work runs in thread pools and never on the event loop, so `/health` stays
  responsive; scale out with more containers rather than more uvicorn workers.
- **Rotating the secret.** Tokens are not versioned: change `SERVICE_SECRET` on the service and its callers together.
- **Logs** never contain the secret, tokens or document contents; rejected requests are logged with the reason.
- **Licensing.** AGPL-3.0, like the library (PyMuPDF is AGPL). Programs that only call this service over HTTP are not
  covered by the AGPL; if you modify the service and let others use it over a network, section 13 applies.

## Development

```bash
pip install -e '.[dev]'           # needs pdfcompose installed (see above)
pytest && ruff check src tests
```
