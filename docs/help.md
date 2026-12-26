# Help

Common errors and questions. If yours isn't here,
[open an issue](https://github.com/muhammad-4li/pdfcompose-service/issues).

To see what the service answered, leave out curl's `-f` and `-o`, or add `-i`.

## Errors

| Answer | Why it happens | What to do |
|---|---|---|
| `401` missing token | No `X-Internal-Token` header | Add it; see [make a token](getting-started.md#3-make-a-token) |
| `401` malformed token | It isn't `timestamp.nonce.signature` | Use seconds, not milliseconds, and no dot in the nonce |
| `401` invalid token | The secrets differ, or something else was signed | Sign exactly `<timestamp>.<nonce>`, in hex; check for spaces or line breaks in the secret |
| `401` token expired | The clocks differ, or the token was reused | Make a token per request and sync the clocks (NTP) |
| `413` | The request is too large | Raise `MAX_REQUEST_BODY_BYTES` |
| `422` with a `code` | The file or an option was refused | See the [error codes](api.md#errors) |
| `422` with a list | The JSON doesn't match the format | Each entry's `loc` and `msg` name the field |
| `503` no secret set | `SERVICE_SECRET` is empty | Set it in `.env` and restart |
| `503` field detection unavailable | The normal image doesn't include it | Use the [`ml` image](configuration.md#field-detection-image-experimental) |
| `504` | Composing took longer than the limit | Raise `COMPOSE_HARD_TIMEOUT_SECONDS`, or send fewer pages |

## Questions

### `/compose` says the host is not in the allowlist

Add the exact hostname to `ALLOWED_ASSET_HOSTS`, without `https://` or a path, and restart. Wildcards are not
supported, so list each subdomain.

### The container can't reach a file on my machine

Inside a container, `localhost` is the container itself. Use a hostname it can reach, such as `host.docker.internal`
on Docker Desktop, and add that name to `ALLOWED_ASSET_HOSTS`.

### `/compose` answered 202 instead of a PDF

The job took longer than `SYNC_COMPOSE_BUDGET_SECONDS` and you sent a `callback_url`. The PDF is sent there when it is
ready. Without a `callback_url`, the request waits.

### My callback never arrived

Check that its host is in `ALLOWED_CALLBACK_HOSTS` and that it answers with a 2xx status. After 3 failed tries the
result is dropped, so give your job a timeout and send it again.

### Can I call it from a browser?

No. That would expose the secret. Call it from your server.

### Can I put it on the public internet?

It isn't designed for that. Keep it on a private network behind your own application.

### Does it store my files?

It has no database or storage of its own. Keep the results in your application.

### Does my app become AGPL if it calls this service?

No, not by calling it over HTTP. The AGPL covers the service itself, including changes you make to it. This is a
summary, not legal advice.
