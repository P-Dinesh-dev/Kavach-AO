package main

import (
	"bytes"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func TestHealth(t *testing.T) {
	srv := httptest.NewServer(newMux(testFetcher(0)))
	defer srv.Close()

	resp, err := http.Get(srv.URL + "/health")
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	body, _ := io.ReadAll(resp.Body)
	if resp.StatusCode != 200 || !strings.Contains(string(body), `"ok"`) {
		t.Errorf("health = %d %s", resp.StatusCode, body)
	}
}

func TestFetchBatchRoundTrip(t *testing.T) {
	site := http.NewServeMux()
	site.HandleFunc("/ok", func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", htmlCT)
		_, _ = w.Write([]byte("<title>OK page</title>"))
	})
	site.HandleFunc("/r", func(w http.ResponseWriter, _ *http.Request) { redirect(w, 302, "/ok") })
	target := httptest.NewServer(site)
	defer target.Close()

	api := httptest.NewServer(newMux(testFetcher(5 * time.Second)))
	defer api.Close()

	payload, _ := json.Marshal(map[string]any{
		"urls":     []string{target.URL + "/ok", target.URL + "/r", "not a url"},
		"profile":  "desktop",
		"max_body": 1024,
	})
	resp, err := http.Post(api.URL+"/fetch-batch", "application/json", bytes.NewReader(payload))
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	raw, _ := io.ReadAll(resp.Body)
	if resp.StatusCode != 200 {
		t.Fatalf("status = %d body = %s", resp.StatusCode, raw)
	}

	var out batchResponse
	if err := json.Unmarshal(raw, &out); err != nil {
		t.Fatalf("decode: %v", err)
	}
	if len(out.Results) != 3 {
		t.Fatalf("results = %d, want 3", len(out.Results))
	}
	if out.Results[0].Title != "OK page" || out.Results[0].URL != target.URL+"/ok" {
		t.Errorf("result 0 = %+v", out.Results[0])
	}
	if out.Results[1].FinalURL != target.URL+"/ok" || len(out.Results[1].RedirectChain) != 1 {
		t.Errorf("result 1 = %+v", out.Results[1])
	}
	if out.Results[2].Error == nil {
		t.Errorf("result 2 should carry an error")
	}
	for _, r := range out.Results {
		if r.Profile != "desktop" {
			t.Errorf("profile = %q", r.Profile)
		}
	}
	for _, key := range []string{`"final_url":`, `"redirect_chain":`, `"blocked_download":`, `"elapsed_ms":`, `"timed_out":`} {
		if !strings.Contains(string(raw), key) {
			t.Errorf("response is missing %s", key)
		}
	}
}

func TestFetchBatchValidation(t *testing.T) {
	api := httptest.NewServer(newMux(testFetcher(0)))
	defer api.Close()

	many := make([]string, maxBatchURLs+1)
	for i := range many {
		many[i] = "https://example.gov.in/"
	}
	bigList, _ := json.Marshal(map[string]any{"urls": many})

	cases := []struct {
		name   string
		method string
		body   string
		raw    []byte
		want   int
	}{
		{"GET not allowed", http.MethodGet, "", nil, 405},
		{"bad JSON", http.MethodPost, "{not json", nil, 400},
		{"unknown profile", http.MethodPost, `{"urls":["https://a.gov.in/"],"profile":"chrome"}`, nil, 400},
		{"empty urls", http.MethodPost, `{"urls":[]}`, nil, 400},
		{"too many urls", http.MethodPost, "", bigList, 400},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			var body io.Reader
			if c.raw != nil {
				body = bytes.NewReader(c.raw)
			} else {
				body = strings.NewReader(c.body)
			}
			req, _ := http.NewRequest(c.method, api.URL+"/fetch-batch", body)
			req.Header.Set("Content-Type", "application/json")
			resp, err := http.DefaultClient.Do(req)
			if err != nil {
				t.Fatal(err)
			}
			defer resp.Body.Close()
			if resp.StatusCode != c.want {
				t.Errorf("status = %d, want %d", resp.StatusCode, c.want)
			}
		})
	}
}
