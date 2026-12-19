# How Kavach compares with existing tools

The problem Kavach targets is **cloaking**: a hacked site shows spam to Googlebot (or to a phone arriving from Google)
and a clean page to everyone else, including its own owner. To see it, a tool has to fetch the same URL as more than one
visitor and compare.

The tools below are good at what they were built for. Most of them look at one view of a page and flag malware, phishing
or known-bad URLs. That is a different job. This table is written from each tool's public description. **We did not run
these tools on our 62 hosts, so we make no claim about how they would score them.**

| | Google Safe Browsing | VirusTotal URL scan | Sucuri SiteCheck | Google Search Console | **Kavach** |
|---|---|---|---|---|---|
| Main purpose | Warn users about malware, phishing and unwanted software, using Google's lists | Combine many antivirus engines and URL blocklists into one verdict for a URL | Free remote scan of a site for malware, blocklist status and injected content | Owner's view of how Google sees their own site, including security issues | Find hacked official sites that hide spam from the owner, trace the cause, draft the CERT-In report |
| Who can use it | Anyone (lookup API needs a key) | Anyone | Anyone, for any public URL | **Verified owners only** | Analysts and admins (hosted or self-hosted) |
| Fetches the page as a desktop visitor | Lookup against lists; not a fetch of the live page | Yes, from its own scanners | Yes | Google's own crawl | Yes |
| Fetches as Googlebot **and** as a phone from Google, then compares | Not what it does | Not what it does | Not documented as a multi-view comparison | Shows Google's rendering to the owner | **Yes: three views, sentence-level diff, screenshots** |
| Opens the page in a real browser and records JavaScript redirects | No | Some engines render pages | Not documented | Rendering through Google's crawler | **Yes: 3 live headed Chromium desktops, streamed** |
| Finds spam pages Google has indexed under the domain | No | No | No | Yes, for the owner | **Yes: `site:` searches for spam terms, results re-fetched live** |
| Reads sitemaps and `robots.txt` for planted spam URLs | No | No | Not documented | The owner's own sitemap report | **Yes, including attacker-added sitemaps** |
| Traces how the site was probably hacked | No | No | Reports found malware, not the way in | No | **Yes: software versions against NVD, end-of-life data, Wayback, certificate logs, DNS** |
| Drafts a CERT-In format incident report | No | No | No | No | **Yes: PDF plus evidence ZIP, e-mail drafted and never sent** |
| Re-checks until fixed | No | You rerun it | You rerun it | Owner requests review | **Watchlist re-scan; a green full scan clears the flag with a dated note** |
| Telugu and Hindi interface and spoken alerts | No | No | No | Interface languages vary | **Yes: EN, TE, HI, buzzer and voice alert** |
| Works on sites you do not own | Yes | Yes | Yes | **No** | Yes (passive only) |

## Notes

- **Google Safe Browsing** is the right tool to protect a visitor's browser. It is a list lookup. A spam page that is not yet on
  a list, or that a normal visitor never sees, is not something a lookup can find.
- **VirusTotal** is strong at "is this URL or file known to be bad". It fetches from its own infrastructure. It is not
  designed to compare what different visitors receive.
- **Sucuri SiteCheck** is a useful free check for the site's visible code. Like any remote scanner it sees what its own
  request is given. We have not tested whether it varies the user agent, so we do not say it cannot catch cloaking.
- **Google Search Console** sees the most (it is Google), but only for a verified owner. In our setting the owner often does
  not know the site is hacked, so nobody opens the report. Kavach can check a site without the owner. Planned work lets a
  verified owner link Search Console to Kavach (see [`FUTURE_SCOPE.md`](FUTURE_SCOPE.md)).

## Where Kavach is weaker

- Kavach does not scan for malware or phishing kits. Use Safe Browsing and VirusTotal for that.
- Kavach does not see inside the server. Search Console and a host's own scanner can.
- Kavach is passive: it does not request unlinked paths ([`adr/0002-passive-only.md`](adr/0002-passive-only.md)).
- Its real-page accuracy is measured on English pages only ([`LIMITATIONS.md`](LIMITATIONS.md)).
