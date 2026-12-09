package main

import (
	"context"
	"net"
	"net/url"
	"strings"
	"sync"
	"time"
)

// throttle keeps at least `interval` between requests to the same registrable host.
// Slots are reserved under a lock, so concurrent callers queue up in order.
type throttle struct {
	interval time.Duration
	mu       sync.Mutex
	next     map[string]time.Time
}

func newThrottle(interval time.Duration) *throttle {
	return &throttle{interval: interval, next: make(map[string]time.Time)}
}

// wait reserves the next slot for the URL's host and blocks until it arrives or ctx ends.
func (t *throttle) wait(ctx context.Context, rawURL string) error {
	if t.interval <= 0 {
		return nil
	}
	key := registrableHost(rawURL)
	now := time.Now()

	t.mu.Lock()
	start := now
	if n, ok := t.next[key]; ok && n.After(now) {
		start = n
	}
	t.next[key] = start.Add(t.interval)
	t.mu.Unlock()

	delay := start.Sub(now)
	if delay <= 0 {
		return nil
	}
	timer := time.NewTimer(delay)
	defer timer.Stop()
	select {
	case <-timer.C:
		return nil
	case <-ctx.Done():
		return ctx.Err()
	}
}

// secondLevel lists second-level labels under .in, so "wb.gov.in" is treated as a registrable domain.
var secondLevel = map[string]bool{
	"gov": true, "nic": true, "ac": true, "edu": true, "res": true, "org": true, "co": true,
	"net": true, "firm": true, "gen": true, "ind": true,
}

// registrableHost approximates the eTLD+1 the way tools/_util.py does: "health.wb.gov.in" -> "wb.gov.in".
func registrableHost(rawURL string) string {
	u, err := url.Parse(rawURL)
	host := ""
	if err == nil {
		host = strings.ToLower(u.Hostname())
	}
	if host == "" {
		return rawURL
	}
	host = strings.TrimPrefix(host, "www.")
	if net.ParseIP(host) != nil {
		return host
	}
	parts := strings.Split(host, ".")
	if len(parts) >= 3 && parts[len(parts)-1] == "in" && secondLevel[parts[len(parts)-2]] {
		return strings.Join(parts[len(parts)-3:], ".")
	}
	if len(parts) >= 2 {
		return strings.Join(parts[len(parts)-2:], ".")
	}
	return host
}
