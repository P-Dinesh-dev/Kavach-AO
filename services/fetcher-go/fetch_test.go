package main

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

const htmlCT = "text/html; charset=utf-8"

// testFetcher has no per-host gap and no retry backoff so tests stay fast.
func testFetcher(timeout time.Duration) *fetcher {
	return newFetcher(fetcherConfig{Concurrency: 8, MinInterval: 0, Timeout: timeout, RetryBackoff: 0})
}

func fetchURL(t *testing.T, f *fetcher, u, profile string, maxBody int64) FetchResult {
	t.Helper()
	if maxBody <= 0 {
		maxBody = defaultMaxBody
	}
	return f.fetchOne(context.Background(), u, profile, maxBody)
}

func redirect(w http.ResponseWriter, code int, location string) {
	w.Header().Set("Location", location)
	w.WriteHeader(code)
}

func TestRedirectChainRecordsEveryHop(t *testing.T) {
	mux := http.NewServeMux()
	mux.HandleFunc("/a", func(w http.ResponseWriter, _ *http.Request) { redirect(w, 301, "/b") })
	mux.HandleFunc("/b", func(w http.ResponseWriter, _ *http.Request) { redirect(w, 302, "/final") })
	mux.HandleFunc("/final", func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", htmlCT)
		_, _ = w.Write([]byte("<html><title>Final Page</title></html>"))
	})
	srv := httptest.NewServer(mux)
	defer srv.Close()

	res := fetchURL(t, testFetcher(5*time.Second), srv.URL+"/a", "googlebot", 0)
	if res.Error != nil {
		t.Fatalf("unexpected error: %s", *res.Error)
	}
	if res.Status == nil || *res.Status != 200 {
		t.Fatalf("status = %v, want 200", res.Status)
	}
	if res.FinalURL != srv.URL+"/final" {
		t.Errorf("final_url = %s", res.FinalURL)
	}
	if res.Title != "Final Page" {
		t.Errorf("title = %q", res.Title)
	}
	if len(res.RedirectChain) != 2 {
		t.Fatalf("chain length = %d, want 2", len(res.RedirectChain))
	}
	h0, h1 := res.RedirectChain[0], res.RedirectChain[1]
	if h0.URL != srv.URL+"/a" || h0.Status == nil || *h0.Status != 301 || h0.Location == nil || *h0.Location != srv.URL+"/b" || h0.Via != "http" {
		t.Errorf("hop 0 = %+v", h0)
	}
	if h1.Status == nil || *h1.Status != 302 || h1.Location == nil || *h1.Location != srv.URL+"/final" {
		t.Errorf("hop 1 = %+v", h1)
	}
}

func TestRedirectLoopIsReported(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		redirect(w, 302, "/loop")
	}))
	defer srv.Close()

	res := fetchURL(t, testFetcher(5*time.Second), srv.URL+"/loop", "desktop", 0)
	if res.Error == nil || *res.Error != "too many redirects (over 10)" {
		t.Fatalf("error = %v", res.Error)
	}
	if len(res.RedirectChain) != maxRedirects+1 {
		t.Errorf("chain length = %d, want %d", len(res.RedirectChain), maxRedirects+1)
	}
}

func TestMetaAndJSRedirectsRecordedNotFollowed(t *testing.T) {
	page := `<html><head><meta http-equiv="refresh" content="0;url=https://spam.example.com/x">` +
		`<title>Landing</title></head>` +
		`<body><script>window.location="https://other.example.org/y"</script></body></html>`
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", htmlCT)
		_, _ = w.Write([]byte(page))
	}))
	defer srv.Close()

	res := fetchURL(t, testFetcher(5*time.Second), srv.URL+"/", "googlebot", 0)
	if res.Error != nil {
		t.Fatalf("unexpected error: %s", *res.Error)
	}
	if res.FinalURL != srv.URL+"/" {
		t.Errorf("final_url = %s, client-side redirect must not be followed", res.FinalURL)
	}
	if len(res.RedirectChain) != 2 {
		t.Fatalf("chain = %+v", res.RedirectChain)
	}
	meta, js := res.RedirectChain[0], res.RedirectChain[1]
	if meta.Via != "meta" || meta.Location == nil || *meta.Location != "https://spam.example.com/x" || meta.Status != nil {
		t.Errorf("meta hop = %+v", meta)
	}
	if js.Via != "js" || js.Location == nil || *js.Location != "https://other.example.org/y" || js.Status != nil {
		t.Errorf("js hop = %+v", js)
	}
}

func TestBinaryURLRefusedWithoutRequest(t *testing.T) {
	var hits atomic.Int32
	srv := httptest.NewServer(http.HandlerFunc(func(http.ResponseWriter, *http.Request) { hits.Add(1) }))
	defer srv.Close()

	res := fetchURL(t, testFetcher(5*time.Second), srv.URL+"/downloads/app.APK?x=1", "googlebot", 0)
	if !res.BlockedDownload {
		t.Fatalf("blocked_download = false for .apk URL")
	}
	if res.Status != nil {
		t.Errorf("status = %v, want nil", *res.Status)
	}
	if hits.Load() != 0 {
		t.Errorf("server was hit %d times, want 0", hits.Load())
	}
}

func TestBinaryContentTypeRefusedBeforeBody(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "application/vnd.android.package-archive")
		_, _ = w.Write([]byte("PK\x03\x04 not really an apk"))
	}))
	defer srv.Close()

	res := fetchURL(t, testFetcher(5*time.Second), srv.URL+"/get", "mobile_google", 0)
	if !res.BlockedDownload {
		t.Fatalf("blocked_download = false for android package content type")
	}
	if res.Status == nil || *res.Status != 200 {
		t.Errorf("status = %v, want 200", res.Status)
	}
	if res.HTML != "" {
		t.Errorf("html should be empty for a refused download, got %d bytes", len(res.HTML))
	}
}

func TestBodyIsCappedAtMaxBody(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", htmlCT)
		_, _ = w.Write([]byte("<title>big</title>" + strings.Repeat("a", 5<<20)))
	}))
	defer srv.Close()

	res := fetchURL(t, testFetcher(5*time.Second), srv.URL+"/", "desktop", 1<<20)
	if res.Error != nil {
		t.Fatalf("unexpected error: %s", *res.Error)
	}
	if len(res.HTML) != 1<<20 {
		t.Errorf("html length = %d, want %d", len(res.HTML), 1<<20)
	}
	if res.Title != "big" {
		t.Errorf("title = %q", res.Title)
	}
}

func TestSlowResponseTimesOut(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		select {
		case <-r.Context().Done():
		case <-time.After(3 * time.Second):
		}
	}))
	defer srv.Close()

	res := fetchURL(t, testFetcher(150*time.Millisecond), srv.URL+"/slow", "googlebot", 0)
	if !res.TimedOut {
		t.Fatalf("timed_out = false, error = %v", res.Error)
	}
	if res.Error == nil || *res.Error != "timeout" {
		t.Errorf("error = %v, want timeout", res.Error)
	}
}

func TestServerErrorsAreRetried(t *testing.T) {
	var hits atomic.Int32
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		hits.Add(1)
		w.WriteHeader(http.StatusInternalServerError)
	}))
	defer srv.Close()

	res := fetchURL(t, testFetcher(5*time.Second), srv.URL+"/", "desktop", 0)
	if res.Status == nil || *res.Status != 500 {
		t.Fatalf("status = %v, want 500", res.Status)
	}
	if hits.Load() != maxRetries+1 {
		t.Errorf("hits = %d, want %d", hits.Load(), maxRetries+1)
	}
}

func TestTLSErrorFallsBackToUnverified(t *testing.T) {
	srv := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", htmlCT)
		_, _ = w.Write([]byte("<title>tls ok</title>"))
	}))
	defer srv.Close()

	res := fetchURL(t, testFetcher(5*time.Second), srv.URL+"/", "desktop", 0)
	if res.Error != nil {
		t.Fatalf("unexpected error: %s", *res.Error)
	}
	if res.Title != "tls ok" {
		t.Errorf("title = %q", res.Title)
	}
	if res.Headers["x-kavach-tls"] != "invalid" {
		t.Errorf("x-kavach-tls header = %q, want invalid", res.Headers["x-kavach-tls"])
	}
}

func TestProfileHeadersAreSent(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", htmlCT)
		_, _ = w.Write([]byte("<title>" + r.UserAgent() + " | " + r.Referer() + "</title>"))
	}))
	defer srv.Close()
	f := testFetcher(5 * time.Second)

	g := fetchURL(t, f, srv.URL+"/", "googlebot", 0)
	if !strings.Contains(g.Title, "Googlebot/2.1") {
		t.Errorf("googlebot UA missing: %q", g.Title)
	}
	m := fetchURL(t, f, srv.URL+"/", "mobile_google", 0)
	if !strings.Contains(m.Title, "Android 14; Pixel 8") || !strings.Contains(m.Title, "https://www.google.com/") {
		t.Errorf("mobile_google headers wrong: %q", m.Title)
	}
	d := fetchURL(t, f, srv.URL+"/", "desktop", 0)
	if !strings.Contains(d.Title, "Windows NT 10.0") || strings.Contains(d.Title, "Googlebot") {
		t.Errorf("desktop headers wrong: %q", d.Title)
	}
	if g.Profile != "googlebot" || m.Profile != "mobile_google" || d.Profile != "desktop" {
		t.Errorf("profiles not echoed: %s %s %s", g.Profile, m.Profile, d.Profile)
	}
}

func TestConnectionFailureIsReported(t *testing.T) {
	res := fetchURL(t, testFetcher(2*time.Second), "http://127.0.0.1:1/", "desktop", 0)
	if res.Error == nil {
		t.Fatalf("expected a connection error")
	}
	if res.TimedOut || res.Status != nil {
		t.Errorf("unexpected flags: timed_out=%v status=%v", res.TimedOut, res.Status)
	}
}

func TestInvalidURLIsReported(t *testing.T) {
	for _, u := range []string{"ftp://example.gov.in/", "not a url", "/relative/only"} {
		res := fetchURL(t, testFetcher(time.Second), u, "desktop", 0)
		if res.Error == nil || !strings.HasPrefix(*res.Error, "invalid URL") {
			t.Errorf("%q: error = %v", u, res.Error)
		}
	}
}
