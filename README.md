<div align="center">

# pdfcompose-service

**A self-hosted PDF API for any language: unlock, merge, fill in, sign and render documents over HTTP.**

An open-source alternative to the PDF and signing core of DocuSign-style products.

[![CI](https://github.com/muhammad-4li/pdfcompose-service/actions/workflows/ci.yml/badge.svg)](https://github.com/muhammad-4li/pdfcompose-service/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab)](pyproject.toml)
[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-blue)](LICENSE)

[Getting started](docs/getting-started.md) ·
[API reference](docs/api.md) ·
[Configuration](docs/configuration.md) ·
[Help](docs/help.md) ·
[Python library](https://github.com/muhammad-4li/pdfcompose)

</div>

Run one container on your private network, and call it from PHP, Node, Go, Python or anything that can send an HTTP
request. It is built on the [pdfcompose](https://github.com/muhammad-4li/pdfcompose) library.

```mermaid
flowchart LR
    A["Your app<br/>PHP, Node, Go, Python"] -- "HTTP + HMAC token" --> B["pdfcompose-service"]
    B -- "PDF, image or JSON" --> A
    B -. "fetches files from allowed hosts" .-> C["Your file storage"]
```

> **Using Python?** You can skip the service and use the
> [pdfcompose library](https://github.com/muhammad-4li/pdfcompose) directly.

## Endpoints

| Endpoint | What it does |
|---|---|
| `POST /normalize` | Unlock a password-protected PDF, repair it, remove scripts and attachments |
| `POST /merge` | Combine PDFs and images into one PDF |
| `POST /compose` | Place text, tables, checkboxes, images and signatures, with an optional digital signature |
| `POST /rasterize` | Turn a page into a PNG or JPEG |
| `POST /page-dimensions` | Read page sizes |
| `POST /detect` | Find form fields on a page *(experimental, needs the larger `ml` image)* |
| `GET /health` | Check that the service is up (no token needed) |

Fields, responses and error codes are in the [API reference](docs/api.md).

## Quickstart

You need Docker with Compose.

```bash
git clone https://github.com/muhammad-4li/pdfcompose-service.git
cd pdfcompose-service
cp .env.example .env
openssl rand -hex 32          # paste the result into .env as SERVICE_SECRET=...
docker compose up --build
```

In another terminal, check that it is running:

```bash
curl localhost:8000/health    # {"status":"ok","version":"0.1.0"}
```

Then turn page 1 of a PDF into an image:

```bash
export SERVICE_SECRET=...     # the same value as in .env
TS=$(date +%s); NONCE=$(openssl rand -hex 8)
SIG=$(printf '%s.%s' "$TS" "$NONCE" | openssl dgst -sha256 -hmac "$SERVICE_SECRET" -hex | awk '{print $NF}')

curl -f -H "X-Internal-Token: $TS.$NONCE.$SIG" \
  -F file=@contract.pdf -F page_no=1 -F dpi=150 \
  localhost:8000/rasterize -o page-1.png
```

[Getting started](docs/getting-started.md) continues from here, including how to fill in and sign a PDF.

## Call it from your language

Each request carries a short-lived token made from a secret that only your app and the service know. These files are
complete and ready to copy:

| Language | Example |
|---|---|
| PHP | [client.php](docs/clients/client.php) |
| Node | [client.mjs](docs/clients/client.mjs) |
| Python | [client.py](docs/clients/client.py) |
| Go | [client.go](docs/clients/client.go) |
| Shell | [curl.sh](docs/clients/curl.sh) |

## Safe by default

- **No secret, no service.** Without `SERVICE_SECRET`, every endpoint except `/health` answers 503.
- **Tokens expire** after 60 seconds and are checked before the request body is read.
- **No surprise requests.** It fetches files and sends results only to hosts you list.
- **Limits** on request size, file size and running time, all adjustable.
- **Locked-down container.** It runs as a non-root user, and the Compose file makes its filesystem read-only.

It is meant for a **private network**: keep it behind your own application, not on the public internet.

## What it does not do

It does not invite signers, send email, check anyone's identity or keep an audit trail; your application does that.
A signature made with a self-signed certificate shows as *not verified* in PDF viewers.

## Documentation

| | |
|---|---|
| [Getting started](docs/getting-started.md) | From zero to a composed PDF |
| [API reference](docs/api.md) | Every endpoint, field and error code |
| [Configuration](docs/configuration.md) | Settings and running in production |
| [Help](docs/help.md) | Common errors and questions |

## Development

```bash
pip install "pdfcompose[sign] @ git+https://github.com/muhammad-4li/pdfcompose@v0.1.0"
pip install -e '.[dev]'
pytest && ruff check src tests
```

Contributions are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). Report security problems as described in
[SECURITY.md](SECURITY.md). Changes are listed in the [changelog](CHANGELOG.md).

## License

[AGPL-3.0-only](LICENSE), like the library it is built on. A program that only calls this service over HTTP is not
covered by the AGPL. If you modify the service and let others use it over a network, you have to offer them your
modified source. This is a summary, not legal advice.

*Not affiliated with DocuSign or any other e-signature vendor. Product names only describe what this service is an
alternative to.*
