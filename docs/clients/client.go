// Calls the service from Go (standard library only).
package main

import (
	"bytes"
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"io"
	"mime/multipart"
	"net/http"
	"os"
	"strconv"
	"time"
)

// token returns a fresh "<unix seconds>.<nonce>.<hex HMAC-SHA256>" for every request.
func token(secret string) string {
	timestamp := strconv.FormatInt(time.Now().Unix(), 10)
	nonceBytes := make([]byte, 8)
	if _, err := rand.Read(nonceBytes); err != nil {
		panic(err)
	}
	nonce := hex.EncodeToString(nonceBytes)
	mac := hmac.New(sha256.New, []byte(secret))
	mac.Write([]byte(timestamp + "." + nonce))
	return timestamp + "." + nonce + "." + hex.EncodeToString(mac.Sum(nil))
}

func main() {
	baseURL := os.Getenv("BASE_URL")
	if baseURL == "" {
		baseURL = "http://localhost:8000"
	}
	secret := os.Getenv("SERVICE_SECRET")

	pdf, err := os.ReadFile("input.pdf")
	if err != nil {
		panic(err)
	}

	var body bytes.Buffer
	form := multipart.NewWriter(&body)
	part, _ := form.CreateFormFile("file", "input.pdf")
	part.Write(pdf)
	form.WriteField("page_no", "1")
	form.WriteField("dpi", "150")
	form.Close()

	request, _ := http.NewRequest("POST", baseURL+"/rasterize", &body)
	request.Header.Set("Content-Type", form.FormDataContentType())
	request.Header.Set("X-Internal-Token", token(secret))

	response, err := http.DefaultClient.Do(request)
	if err != nil {
		panic(err)
	}
	defer response.Body.Close()
	png, _ := io.ReadAll(response.Body)
	if response.StatusCode != 200 {
		fmt.Fprintf(os.Stderr, "rasterize failed: %d %s\n", response.StatusCode, png)
		os.Exit(1)
	}
	os.WriteFile("page1.png", png, 0o644)
	fmt.Printf("wrote page1.png (%d bytes)\n", len(png))
}
