# API reference

Every endpoint except `GET /health` needs an `X-Internal-Token` header; see
[authentication](getting-started.md#3-make-a-token).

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
| `POST /detect` (experimental) | `image`, optional `pdf` + `page_no`, `confidence`=0.4 | `{"fields":[{"class","bbox_px","confidence","label_text"}]}`; only in the `ml` image, else 503 |

`/merge` decides per file whether it is a PDF or an image from its content, so any mix works, in the order sent.
`password` is tried on every encrypted PDF; `pages` is ignored for images.

### `/compose`

The body is the library's manifest (see its
[composing guide](https://github.com/muhammad-4li/pdfcompose/blob/main/docs/guides/composing.md) and the
[list of elements](https://github.com/muhammad-4li/pdfcompose/blob/main/docs/elements-and-fonts.md)) plus two optional fields,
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
  a certificate the request is a 422. See
  [digital signatures](https://github.com/muhammad-4li/pdfcompose/blob/main/docs/guides/signing.md) for what a
  signature does and does not prove.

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
