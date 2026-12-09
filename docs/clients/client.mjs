// Calls the service from Node 18+ (built-in fetch, FormData and crypto).
import { createHmac, randomBytes } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";

const BASE_URL = process.env.BASE_URL ?? "http://localhost:8000";
const SECRET = process.env.SERVICE_SECRET;

// A fresh token per request: "<unix seconds>.<nonce>.<hex HMAC-SHA256>".
function token() {
  const timestamp = Math.floor(Date.now() / 1000).toString();
  const nonce = randomBytes(8).toString("hex");
  const signature = createHmac("sha256", SECRET).update(`${timestamp}.${nonce}`).digest("hex");
  return `${timestamp}.${nonce}.${signature}`;
}

async function call(path, form) {
  return fetch(`${BASE_URL}${path}`, { method: "POST", headers: { "X-Internal-Token": token() }, body: form });
}

const pdf = new Blob([readFileSync("input.pdf")], { type: "application/pdf" });

const form = new FormData();
form.append("file", pdf, "input.pdf");
form.append("page_no", "1");
form.append("dpi", "150");
const response = await call("/rasterize", form);
if (!response.ok) throw new Error(`${response.status}: ${await response.text()}`);
writeFileSync("page1.png", Buffer.from(await response.arrayBuffer()));
console.log("page1.png", response.headers.get("x-image-width"), "x", response.headers.get("x-image-height"));
