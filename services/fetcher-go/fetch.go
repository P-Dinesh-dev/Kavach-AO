package main

import (
	"context"
	"crypto/tls"
	"crypto/x509"
	"errors"
	"html"
	"io"
	"net"
	"net/http"
	"net/url"
	"regexp"
	"strings"
	"time"
)

// Mirrors tools/http.py: manual redirect tracking, binary refusal before the body is read,
// meta/JS redirects recorded as hops but never followed, one insecure retry on TLS errors,
// retries on 5xx and connection errors, per-host throttle and a global concurrency limit.

const (
	maxRedirects   = 10
	maxRetries     = 2
	maxJSHops      = 3
	defaultMaxBody = 3 << 20 // 3 MB, also the hard ceiling for a request's max_body
)

var binarySuffixes = []string{
	".apk", ".apks", ".xapk", ".aab", ".exe", ".msi", ".zip", ".rar", ".7z", ".gz", ".tgz", ".tar",
	".dmg", ".iso", ".bin", ".pdf", ".jar", ".deb", ".rpm",
}

var binaryCtypeMarkers = []string{
	"android.package-archive", "vnd.android", "octet-stream", "zip", "x-rar", "x-7z", "gzip", "x-tar",
	"x-msdownload", "x-msi", "x-dosexec", "x-executable", "x-apple-diskimage", "pdf", "java-archive",
}

var (
	reMetaTag     = regexp.MustCompile(`(?is)<meta\b[^>]*>`)
	reHTTPEquiv   = regexp.MustCompile(`(?i)(?:^|\s)http-equiv\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))`)
	reContentAttr = regexp.MustCompile(`(?i)(?:^|\s)content\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))`)
	reMetaURL     = regexp.MustCompile(`(?i)url\s*=\s*['"]?([^'"\s>]+)`)
	reJSAssign    = regexp.MustCompile(`\b(?:window\.|document\.)?location(?:\.href)?\s*=\s*['"]([^'"\s]+)['"]`)
	reJSReplace   = regexp.MustCompile(`\blocation\.replace\(\s*['"]([^'"\s]+)['"]\s*\)`)
	reTitle       = regexp.MustCompile(`(?is)<title[^>]*>(.*?)</title>`)
)

type fetcherConfig struct {
	Concurrency  int
	MinInterval  time.Duration
	Timeout      time.Duration
	RetryBackoff time.Duration
}

type fetcher struct {
	secure   *http.Client
	insecure *http.Client
	throttle *throttle
	sem      chan struct{}
	backoff  time.Duration
}

func newFetcher(cfg fetcherConfig) *fetcher {
	conc := cfg.Concurrency
	if conc < 1 {
		conc = 1
	}
	return &fetcher{
		secure:   newClient(false, cfg.Timeout),
		insecure: newClient(true, cfg.Timeout),
		throttle: newThrottle(cfg.MinInterval),
		sem:      make(chan struct{}, conc),
		backoff:  cfg.RetryBackoff,
	}
}

func newClient(insecure bool, timeout time.Duration) *http.Client {
	tr := &http.Transport{
		DialContext:         (&net.Dialer{Timeout: 10 * time.Second, KeepAlive: 30 * time.Second}).DialContext,
		TLSHandshakeTimeout: 10 * time.Second,
		TLSClientConfig:     &tls.Config{InsecureSkipVerify: insecure}, //nolint:gosec // deliberate fallback, mirrors tools/http.py
		MaxIdleConnsPerHost: 4,
		IdleConnTimeout:     60 * time.Second,
		ForceAttemptHTTP2:   true,
	}
	return &http.Client{
		Transport: tr,
		Timeout:   timeout,
		// Redirects are followed by fetchOne so every hop is recorded.
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}
}

// response is one HTTP exchange (no redirect following).
type response struct {
	status   int
	headers  map[string]string
	ctype    string
	location string
	body     []byte
	blocked  bool
	err      string
	timedOut bool
	tlsErr   bool
	connErr  bool
}

// fetchOne fetches a URL with the given profile and returns a FetchResult. It never returns an error:
// problems are reported in the result.
func (f *fetcher) fetchOne(ctx context.Context, rawURL, profile string, maxBody int64) FetchResult {
	started := time.Now()
	res := FetchResult{
		URL:           rawURL,
		Profile:       profile,
		FinalURL:      rawURL,
		Headers:       map[string]string{},
		RedirectChain: []Hop{},
	}
	chain := []Hop{}
	tlsInvalid := false
	current := rawURL
	finished := false

	setErr := func(msg string) { res.Error = &msg }

	for i := 0; i <= maxRedirects; i++ {
		res.FinalURL = current
		if _, err := parseWebURL(current); err != nil {
			setErr("invalid URL: " + err.Error())
			finished = true
			break
		}
		if isBinaryURL(current) {
			res.BlockedDownload = true
			finished = true
			break
		}

		resp, tlsBad := f.request(ctx, profile, current, maxBody)
		tlsInvalid = tlsInvalid || tlsBad
		if resp.err != "" {
			setErr(resp.err)
			res.TimedOut = resp.timedOut
			finished = true
			break
		}
		status := resp.status
		res.Status = &status
		res.Headers = resp.headers
		res.ContentType = resp.ctype
		if resp.blocked {
			res.BlockedDownload = true
			finished = true
			break
		}
		if status >= 300 && status < 400 && resp.location != "" {
			target := resolve(current, resp.location)
			loc := target
			chain = append(chain, Hop{URL: current, Status: &status, Location: &loc, Via: "http"})
			current = target
			continue
		}
		if len(resp.body) > 0 {
			res.HTML = strings.ToValidUTF8(string(resp.body), "�")
			res.Title = pageTitle(res.HTML)
			chain = append(chain, clientSideHops(current, res.HTML)...)
		}
		finished = true
		break
	}
	if !finished {
		setErr("too many redirects (over 10)")
	}
	if tlsInvalid {
		res.Headers["x-kavach-tls"] = "invalid"
	}
	res.RedirectChain = chain
	res.ElapsedMS = time.Since(started).Milliseconds()
	return res
}

// request performs one logical request: throttled, one insecure retry on TLS errors, retries on 5xx and
// connection errors with exponential backoff. The bool reports whether certificate checks were skipped.
func (f *fetcher) request(ctx context.Context, profile, target string, maxBody int64) (response, bool) {
	insecure := false
	tlsInvalid := false
	retries := 0
	for {
		if err := f.throttle.wait(ctx, target); err != nil {
			return response{err: "canceled: " + err.Error()}, tlsInvalid
		}
		if err := f.acquire(ctx); err != nil {
			return response{err: "canceled: " + err.Error()}, tlsInvalid
		}
		resp := f.once(ctx, profile, target, maxBody, insecure)
		f.release()

		if resp.tlsErr && !insecure {
			insecure = true
			tlsInvalid = true
			continue
		}
		retryable := resp.connErr || resp.status >= 500
		if retryable && retries < maxRetries {
			if err := sleepCtx(ctx, f.backoff*time.Duration(1<<retries)); err != nil {
				return response{err: "canceled: " + err.Error()}, tlsInvalid
			}
			retries++
			continue
		}
		return resp, tlsInvalid
	}
}

func (f *fetcher) once(ctx context.Context, profile, target string, maxBody int64, insecure bool) response {
	client := f.secure
	if insecure {
		client = f.insecure
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, target, nil)
	if err != nil {
		return response{err: err.Error()}
	}
	for k, v := range profileHeaders[profile] {
		req.Header.Set(k, v)
	}
	resp, err := client.Do(req)
	if err != nil {
		switch {
		case isTimeout(err):
			return response{err: "timeout", timedOut: true}
		case isTLSError(err):
			return response{err: "TLS error: " + err.Error(), tlsErr: true}
		default:
			return response{err: err.Error(), connErr: true}
		}
	}
	defer resp.Body.Close()

	headers := flattenHeaders(resp.Header)
	ctype := strings.ToLower(headers["content-type"])
	out := response{
		status:   resp.StatusCode,
		headers:  headers,
		ctype:    ctype,
		location: resp.Header.Get("Location"),
	}
	if isBinaryCtype(ctype) {
		out.blocked = true // refuse before reading the body
		return out
	}
	if (resp.StatusCode >= 300 && resp.StatusCode < 400) || !isTextCtype(ctype) {
		return out
	}
	body, err := io.ReadAll(io.LimitReader(resp.Body, maxBody))
	if err != nil {
		if isTimeout(err) {
			return response{err: "timeout", timedOut: true}
		}
		return response{err: err.Error(), connErr: true}
	}
	out.body = body
	return out
}

func (f *fetcher) acquire(ctx context.Context) error {
	select {
	case f.sem <- struct{}{}:
		return nil
	case <-ctx.Done():
		return ctx.Err()
	}
}

func (f *fetcher) release() { <-f.sem }

func sleepCtx(ctx context.Context, d time.Duration) error {
	if d <= 0 {
		return nil
	}
	t := time.NewTimer(d)
	defer t.Stop()
	select {
	case <-t.C:
		return nil
	case <-ctx.Done():
		return ctx.Err()
	}
}

func flattenHeaders(h http.Header) map[string]string {
	out := make(map[string]string, len(h))
	for k, vals := range h {
		out[strings.ToLower(k)] = strings.Join(vals, ", ")
	}
	return out
}

func parseWebURL(raw string) (*url.URL, error) {
	u, err := url.Parse(raw)
	if err != nil {
		return nil, err
	}
	if (u.Scheme != "http" && u.Scheme != "https") || u.Host == "" {
		return nil, errors.New("only absolute http(s) URLs are supported")
	}
	return u, nil
}

func resolve(base, ref string) string {
	b, err := url.Parse(base)
	if err != nil {
		return ref
	}
	r, err := url.Parse(ref)
	if err != nil {
		return ref
	}
	return b.ResolveReference(r).String()
}

func isBinaryURL(raw string) bool {
	u, err := url.Parse(raw)
	if err != nil {
		return false
	}
	p := strings.ToLower(u.Path)
	for _, s := range binarySuffixes {
		if strings.HasSuffix(p, s) {
			return true
		}
	}
	return false
}

func isBinaryCtype(ctype string) bool {
	for _, m := range binaryCtypeMarkers {
		if strings.Contains(ctype, m) {
			return true
		}
	}
	return false
}

func isTextCtype(ctype string) bool {
	return ctype == "" || strings.Contains(ctype, "html") || strings.Contains(ctype, "xml") || strings.Contains(ctype, "text/")
}

func isTimeout(err error) bool {
	if errors.Is(err, context.DeadlineExceeded) {
		return true
	}
	var ne net.Error
	return errors.As(err, &ne) && ne.Timeout()
}

func isTLSError(err error) bool {
	var unknownAuth x509.UnknownAuthorityError
	var hostErr x509.HostnameError
	var invalidCert x509.CertificateInvalidError
	var verifyErr *tls.CertificateVerificationError
	if errors.As(err, &unknownAuth) || errors.As(err, &hostErr) ||
		errors.As(err, &invalidCert) || errors.As(err, &verifyErr) {
		return true
	}
	msg := strings.ToLower(err.Error())
	return strings.Contains(msg, "x509:") || strings.Contains(msg, "tls:")
}

// pageTitle returns the text of the first <title>, like tools/http.py _title.
func pageTitle(page string) string {
	m := reTitle.FindStringSubmatch(page)
	if m == nil {
		return ""
	}
	return strings.TrimSpace(html.UnescapeString(m[1]))
}

func htmlAttr(tag string, re *regexp.Regexp) string {
	m := re.FindStringSubmatch(tag)
	if m == nil {
		return ""
	}
	for _, g := range m[1:] {
		if g != "" {
			return g
		}
	}
	return ""
}

// clientSideHops records the first meta-refresh and up to maxJSHops simple JS location assignments.
// They are reported as hops (via "meta" / "js") and never fetched.
func clientSideHops(base, page string) []Hop {
	if page == "" {
		return nil
	}
	baseURL, err := url.Parse(base)
	if err != nil {
		return nil
	}
	hops := []Hop{}
	for _, tag := range reMetaTag.FindAllString(page, -1) {
		if !strings.EqualFold(strings.TrimSpace(htmlAttr(tag, reHTTPEquiv)), "refresh") {
			continue
		}
		if m := reMetaURL.FindStringSubmatch(htmlAttr(tag, reContentAttr)); m != nil {
			target := resolveAgainst(baseURL, m[1])
			hops = append(hops, Hop{URL: base, Location: &target, Via: "meta"})
		}
		break // only the first refresh tag counts, as in the Python tool
	}

	seen := map[string]bool{}
	for _, re := range []*regexp.Regexp{reJSAssign, reJSReplace} {
		for _, m := range re.FindAllStringSubmatch(page, -1) {
			raw := m[1]
			if strings.HasPrefix(raw, "javascript:") || strings.HasPrefix(raw, "data:") || strings.HasPrefix(raw, "#") {
				continue
			}
			abs := resolveAgainst(baseURL, raw)
			if seen[abs] {
				continue
			}
			seen[abs] = true
			hops = append(hops, Hop{URL: base, Location: &abs, Via: "js"})
			if len(seen) >= maxJSHops {
				return hops
			}
		}
	}
	return hops
}

func resolveAgainst(base *url.URL, ref string) string {
	r, err := url.Parse(ref)
	if err != nil {
		return ref
	}
	return base.ResolveReference(r).String()
}
