# Getting started

This guide starts the service, then fills in a PDF through it.

## 1. Start the service

With Docker:

```bash
git clone https://github.com/muhammad-4li/pdfcompose-service.git
cd pdfcompose-service
cp .env.example .env
openssl rand -hex 32          # paste the result into .env as SERVICE_SECRET=...
docker compose up --build
```

Or with Python 3.10 or newer, from the same folder:

```bash
pip install "pdfcompose[sign] @ git+https://github.com/muhammad-4li/pdfcompose@v0.1.0"
pip install .
SERVICE_SECRET=... python -m pdfcompose_service --port 8000
```

## 2. Check that it is up

```bash
curl localhost:8000/health    # {"status":"ok","version":"0.1.0"}
```

## 3. Make a token

Every other endpoint needs this header:

```
X-Internal-Token: <timestamp>.<nonce>.<signature>
```

- `timestamp`: the current time in Unix seconds
- `nonce`: any random text without a dot
- `signature`: HMAC-SHA256 of `<timestamp>.<nonce>`, using `SERVICE_SECRET` as the key, written in hex

Make a new token for each request, on your server. Never put the secret in a browser or a mobile app. The service
accepts a token for 60 seconds, so the clocks of both machines need to be right.

In a shell:

```bash
export SERVICE_SECRET=...     # the same value as in .env
token() {
  local ts nonce sig
  ts=$(date +%s); nonce=$(openssl rand -hex 8)
  sig=$(printf '%s.%s' "$ts" "$nonce" | openssl dgst -sha256 -hmac "$SERVICE_SECRET" -hex | awk '{print $NF}')
  printf '%s.%s.%s' "$ts" "$nonce" "$sig"
}
```

For PHP, Node, Python and Go, copy the function from the [client examples](clients).

## 4. Upload a file

Unlock a PDF:

```bash
curl -f -H "X-Internal-Token: $(token)" -F file=@locked.pdf -F password=secret \
  localhost:8000/normalize -o clean.pdf
```

Merge a PDF and an image:

```bash
curl -f -H "X-Internal-Token: $(token)" -F files=@contract.pdf -F files=@scan.jpg -F page_size=a4 \
  localhost:8000/merge -o merged.pdf
```

## 5. Fill in a PDF

`/compose` takes JSON. It doesn't accept uploads: it downloads the PDF from a URL, and only from hosts you allow.

1. Add the host of your file storage to `.env`, then run `docker compose up` again:

   ```
   ALLOWED_ASSET_HOSTS=files.example.com
   ```

2. Save this as `manifest.json`, with the URL of your own PDF:

   ```json
   {
     "document_id": "doc-1",
     "files": {"base": {"type": "pdf", "url": "https://files.example.com/contract.pdf"}},
     "pages": [{
       "source_file_id": "base",
       "source_page_no": 1,
       "width_px": 794,
       "height_px": 1123,
       "elements": [
         {"type": "text", "value": "Approved",
          "position": {"x": 10, "y": 10, "width": 40, "height": 5, "unit": "pct"}},
         {"type": "checkbox", "value": true,
          "position": {"x": 10, "y": 18, "width": 3, "height": 2, "unit": "pct"}}
       ]
     }]
   }
   ```

3. Send it:

   ```bash
   curl -f -H "X-Internal-Token: $(token)" -H "Content-Type: application/json" \
     --data @manifest.json localhost:8000/compose -o filled.pdf
   ```

`pages` lists the pages of the new PDF, in order. A page you leave out is not included. Every element type is in the
[elements reference](https://github.com/muhammad-4li/pdfcompose/blob/main/docs/elements-and-fonts.md).

## 6. Sign it

Give the service a certificate (`SIGNING_CERT_PFX_PATH` and `SIGNING_CERT_PASSPHRASE`, see
[configuration](configuration.md)), then add this to the manifest:

```json
"apply_digital_signature": true
```

## Next

- [API reference](api.md): large documents, callbacks and all options
- [Configuration](configuration.md): limits and running in production
- [Help](help.md): common errors
