package main

// Result shapes mirror tools/models.py (FetchResult, Hop). Keep the JSON keys in sync.

// Profile names accepted by /fetch-batch.
var profileHeaders = map[string]map[string]string{
	"googlebot": {
		"User-Agent":      "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
		"Accept":          acceptHeader,
		"Accept-Language": acceptLanguage,
	},
	"mobile_google": {
		"User-Agent": "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) " +
			"Chrome/140.0.0.0 Mobile Safari/537.36",
		"Referer":         "https://www.google.com/",
		"Accept":          acceptHeader,
		"Accept-Language": acceptLanguage,
	},
	"desktop": {
		"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) " +
			"Chrome/140.0.0.0 Safari/537.36",
		"Accept":          acceptHeader,
		"Accept-Language": acceptLanguage,
	},
}

const (
	acceptHeader   = "text/html,application/xhtml+xml,application/xml;q=0.9,text/plain;q=0.8,*/*;q=0.5"
	acceptLanguage = "en-IN,en;q=0.9"
)

// Hop is one step in a redirect chain: an HTTP 3xx, or a meta/JS target that is recorded but not followed.
type Hop struct {
	URL      string  `json:"url"`
	Status   *int    `json:"status"`
	Location *string `json:"location"`
	Via      string  `json:"via"`
}

// FetchResult is one fetched URL, as returned by /fetch-batch.
type FetchResult struct {
	URL             string            `json:"url"`
	Profile         string            `json:"profile"`
	FinalURL        string            `json:"final_url"`
	Status          *int              `json:"status"`
	Headers         map[string]string `json:"headers"`
	ContentType     string            `json:"content_type"`
	HTML            string            `json:"html"`
	Title           string            `json:"title"`
	RedirectChain   []Hop             `json:"redirect_chain"`
	ElapsedMS       int64             `json:"elapsed_ms"`
	Error           *string           `json:"error"`
	TimedOut        bool              `json:"timed_out"`
	BlockedDownload bool              `json:"blocked_download"`
}
