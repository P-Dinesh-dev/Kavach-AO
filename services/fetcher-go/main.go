// Command fastfetch is the batch HTTP fetcher for Kavach. It serves POST /fetch-batch and GET /health.
// Configuration is by environment variable:
//
//	FASTFETCH_ADDR          listen address (default :8090)
//	FASTFETCH_CONCURRENCY   global concurrent requests (default 32)
//	FASTFETCH_MIN_INTERVAL  min gap per registrable host, e.g. 2s (default 2s)
//	FASTFETCH_TIMEOUT       per-request timeout, e.g. 20s (default 20s)
package main

import (
	"context"
	"encoding/json"
	"errors"
	"log"
	"net/http"
	"os"
	"os/signal"
	"strconv"
	"sync"
	"syscall"
	"time"
)

const (
	maxBatchURLs     = 200
	maxBatchBodySize = 1 << 20 // 1 MB of request JSON
)

type batchRequest struct {
	URLs    []string `json:"urls"`
	Profile string   `json:"profile"`
	MaxBody int64    `json:"max_body"`
}

type batchResponse struct {
	Results []FetchResult `json:"results"`
}

func newMux(f *fetcher) *http.ServeMux {
	mux := http.NewServeMux()
	mux.HandleFunc("/health", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodGet && r.Method != http.MethodHead {
			writeError(w, http.StatusMethodNotAllowed, "use GET")
			return
		}
		writeJSON(w, http.StatusOK, map[string]string{"status": "ok"})
	})
	mux.HandleFunc("/fetch-batch", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost {
			writeError(w, http.StatusMethodNotAllowed, "use POST")
			return
		}
		handleBatch(f, w, r)
	})
	return mux
}

func handleBatch(f *fetcher, w http.ResponseWriter, r *http.Request) {
	r.Body = http.MaxBytesReader(w, r.Body, maxBatchBodySize)
	var req batchRequest
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		writeError(w, http.StatusBadRequest, "invalid JSON body: "+err.Error())
		return
	}
	profile := req.Profile
	if profile == "" {
		profile = "googlebot"
	}
	if _, ok := profileHeaders[profile]; !ok {
		writeError(w, http.StatusBadRequest, "unknown profile (use googlebot, mobile_google or desktop)")
		return
	}
	if len(req.URLs) == 0 {
		writeError(w, http.StatusBadRequest, "urls must not be empty")
		return
	}
	if len(req.URLs) > maxBatchURLs {
		writeError(w, http.StatusBadRequest, "too many urls (max "+strconv.Itoa(maxBatchURLs)+" per batch)")
		return
	}
	maxBody := req.MaxBody
	if maxBody <= 0 || maxBody > defaultMaxBody {
		maxBody = defaultMaxBody
	}

	started := time.Now()
	results := make([]FetchResult, len(req.URLs))
	var wg sync.WaitGroup
	for i, u := range req.URLs {
		wg.Add(1)
		go func(i int, u string) {
			defer wg.Done()
			results[i] = f.fetchOne(r.Context(), u, profile, maxBody)
		}(i, u)
	}
	wg.Wait()

	log.Printf("fetch-batch: %d urls, profile=%s, %dms", len(req.URLs), profile, time.Since(started).Milliseconds())
	writeJSON(w, http.StatusOK, batchResponse{Results: results})
}

func writeJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(v)
}

func writeError(w http.ResponseWriter, status int, msg string) {
	writeJSON(w, status, map[string]string{"detail": msg})
}

func envString(key, def string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return def
}

func envDuration(key string, def time.Duration) time.Duration {
	if v := os.Getenv(key); v != "" {
		if d, err := time.ParseDuration(v); err == nil {
			return d
		}
		log.Printf("ignoring invalid %s=%q", key, v)
	}
	return def
}

func envInt(key string, def int) int {
	if v := os.Getenv(key); v != "" {
		if n, err := strconv.Atoi(v); err == nil {
			return n
		}
		log.Printf("ignoring invalid %s=%q", key, v)
	}
	return def
}

func main() {
	cfg := fetcherConfig{
		Concurrency:  envInt("FASTFETCH_CONCURRENCY", 32),
		MinInterval:  envDuration("FASTFETCH_MIN_INTERVAL", 2*time.Second),
		Timeout:      envDuration("FASTFETCH_TIMEOUT", 20*time.Second),
		RetryBackoff: time.Second,
	}
	srv := &http.Server{
		Addr:              envString("FASTFETCH_ADDR", ":8090"),
		Handler:           newMux(newFetcher(cfg)),
		ReadHeaderTimeout: 10 * time.Second,
	}

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	go func() {
		<-ctx.Done()
		shutdownCtx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
		defer cancel()
		_ = srv.Shutdown(shutdownCtx)
	}()

	log.Printf("fastfetch listening on %s (concurrency=%d, min_interval=%s, timeout=%s)",
		srv.Addr, cfg.Concurrency, cfg.MinInterval, cfg.Timeout)
	if err := srv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
		log.Fatal(err)
	}
}
