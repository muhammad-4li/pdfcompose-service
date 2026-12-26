# Configuration

Read from the environment once, when the app starts. See [.env.example](../.env.example).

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

## Running it in production

- **Keep it on a private network.** Put it behind your own application, and terminate TLS in front of it if traffic
  crosses machines you do not control.
- **One process per container.** PDF work runs in thread pools and never on the event loop, so `/health` stays
  responsive. Scale out with more containers rather than more uvicorn workers.
- **Rotating the secret.** Tokens are not versioned: change `SERVICE_SECRET` on the service and its callers together.
- **Logs** never contain the secret, tokens or document contents. Rejected requests are logged with the reason.
- **Signing certificate.** Mount it read-only and set `SIGNING_CERT_PFX_PATH`; `docker-compose.yaml` has a commented
  example.

## Field detection image (experimental)

`/detect` needs PyTorch, so it lives in a separate, much larger image:

```bash
docker compose --profile ml up --build pdfcompose-service-ml       # http://localhost:8001
```

## Choosing the library version

The image installs [pdfcompose](https://github.com/muhammad-4li/pdfcompose) from its `v0.1.0` tag. Set the
`PDFCOMPOSE_SPEC` build argument (or the same variable in `.env`) to use another version.
