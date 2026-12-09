<?php
// Calls the service from PHP 8 with the curl extension.
$baseUrl = getenv('BASE_URL') ?: 'http://localhost:8000';
$secret = getenv('SERVICE_SECRET');

// A fresh token per request: "<unix seconds>.<nonce>.<hex HMAC-SHA256>".
function token(string $secret): string {
    $timestamp = (string) time();
    $nonce = bin2hex(random_bytes(8));
    $signature = hash_hmac('sha256', "$timestamp.$nonce", $secret);
    return "$timestamp.$nonce.$signature";
}

function call_service(string $url, string $secret, array $fields): array {
    $ch = curl_init($url);
    curl_setopt_array($ch, [
        CURLOPT_POST => true,
        CURLOPT_POSTFIELDS => $fields,            // an array makes curl send multipart/form-data
        CURLOPT_HTTPHEADER => ['X-Internal-Token: ' . token($secret)],
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_TIMEOUT => 120,
    ]);
    $body = curl_exec($ch);
    $status = curl_getinfo($ch, CURLINFO_RESPONSE_CODE);
    curl_close($ch);
    return [$status, $body];
}

[$status, $body] = call_service("$baseUrl/rasterize", $secret, [
    'file' => new CURLFile('input.pdf', 'application/pdf', 'input.pdf'),
    'page_no' => 1,
    'dpi' => 150,
]);
if ($status !== 200) {
    fwrite(STDERR, "rasterize failed: $status $body\n");
    exit(1);
}
file_put_contents('page1.png', $body);
echo "wrote page1.png (" . strlen($body) . " bytes)\n";
