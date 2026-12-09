package main

import (
	"context"
	"testing"
	"time"
)

func TestThrottleSpacesRequestsToSameHost(t *testing.T) {
	const gap = 150 * time.Millisecond
	th := newThrottle(gap)
	start := time.Now()
	// Three different ports on 127.0.0.1 share one registrable host.
	for _, u := range []string{"http://127.0.0.1:1/a", "http://127.0.0.1:2/b", "http://127.0.0.1:3/c"} {
		if err := th.wait(context.Background(), u); err != nil {
			t.Fatal(err)
		}
	}
	if elapsed := time.Since(start); elapsed < 2*gap-10*time.Millisecond {
		t.Errorf("three same-host requests took %s, want at least %s", elapsed, 2*gap)
	}
}

func TestThrottleDoesNotDelayOtherHosts(t *testing.T) {
	th := newThrottle(time.Second)
	start := time.Now()
	for _, u := range []string{"https://a.gov.in/", "https://b.gov.in/", "https://c.example.com/"} {
		if err := th.wait(context.Background(), u); err != nil {
			t.Fatal(err)
		}
	}
	if elapsed := time.Since(start); elapsed > 200*time.Millisecond {
		t.Errorf("independent hosts were delayed: %s", elapsed)
	}
}

func TestThrottleHonoursContextCancel(t *testing.T) {
	th := newThrottle(time.Hour)
	_ = th.wait(context.Background(), "https://slow.gov.in/")
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Millisecond)
	defer cancel()
	if err := th.wait(ctx, "https://slow.gov.in/again"); err == nil {
		t.Fatal("expected context error while waiting for the host slot")
	}
}

func TestRegistrableHost(t *testing.T) {
	cases := []struct{ in, want string }{
		{"https://health.wb.gov.in/x", "wb.gov.in"},
		{"https://www.nic.in/", "nic.in"},
		{"https://sub.example.com/", "example.com"},
		{"http://127.0.0.1:8080/", "127.0.0.1"},
		{"https://a.b.co.in/", "b.co.in"},
		{"https://Example.COM/path?q=1", "example.com"},
	}
	for _, c := range cases {
		if got := registrableHost(c.in); got != c.want {
			t.Errorf("registrableHost(%q) = %q, want %q", c.in, got, c.want)
		}
	}
}
