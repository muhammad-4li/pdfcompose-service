#!/usr/bin/env bash
# Calls the service with curl and openssl. Usage: SERVICE_SECRET=... ./curl.sh input.pdf
set -euo pipefail
BASE_URL="${BASE_URL:-http://localhost:8000}"
SECRET="${SERVICE_SECRET:?set SERVICE_SECRET}"

# One token per request: "<unix seconds>.<nonce>.<hex HMAC-SHA256 of "<seconds>.<nonce>">"
token() {
  local ts nonce sig
  ts=$(date +%s)
  nonce=$(openssl rand -hex 8)
  sig=$(printf '%s.%s' "$ts" "$nonce" | openssl dgst -sha256 -hmac "$SECRET" -hex | awk '{print $NF}')
  printf '%s.%s.%s' "$ts" "$nonce" "$sig"
}

# Render page 1 to a PNG
curl -fsS -H "X-Internal-Token: $(token)" -F "file=@$1" -F page_no=1 -F dpi=150 \
  "$BASE_URL/rasterize" -o page1.png

# Unlock a password-protected PDF
curl -fsS -H "X-Internal-Token: $(token)" -F "file=@$1" -F password=secret \
  "$BASE_URL/normalize" -o normalized.pdf || echo "normalize failed (wrong or missing password?)"

# Merge two files (PDFs and images mix freely), taking pages 1-2 of the first
curl -fsS -H "X-Internal-Token: $(token)" -F "files=@$1" -F "files=@$1" \
  -F "pages=1-2" -F "pages=" -F page_size=a4 "$BASE_URL/merge" -o merged.pdf
