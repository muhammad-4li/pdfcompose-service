# Security policy

Report vulnerabilities privately: on the repository's **Security** tab choose **Report a vulnerability**. Please do
not open a public issue, and do not send real documents; describe the problem and give a minimal request that shows
it. We aim to acknowledge a report within a week.

In scope: authentication bypass, the URL allowlists, the request-size and time limits, anything that makes the service
fetch, write or reveal what the caller did not ask for. Vulnerabilities in the underlying library belong in the
pdfcompose repository; vulnerabilities in dependencies belong upstream.

Deployment reminders: keep the service on a private network, terminate TLS in front of it, keep `SERVICE_SECRET` and
signing certificates out of source control, and never enable `ALLOW_INSECURE_NO_TOKEN` or `ALLOW_UNRESTRICTED_URLS`
outside local development.
