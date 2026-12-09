# Kavach – official site guard (Chrome)

A Manifest V3 extension that warns you when you open an Indian official website that Kavach still lists as compromised, or a look-alike of one. A red `!` badge marks a compromised official site. An orange `!` marks a look-alike. The popup says what Kavach knows and names the real site a look-alike imitates.

## Load it (unpacked)

1. Start the Kavach API (default `http://localhost:8001`).
2. Open `chrome://extensions` and turn on **Developer mode**.
3. Click **Load unpacked** and choose this `extensions/chrome` folder.
4. Open the extension's **Details → Extension options** if you use a different API address. Enter the origin only, for example `http://127.0.0.1:8001`, then click **Save**. Chrome asks you to allow access to that address.

## How it works

- Every 30 minutes, and once on install, the service worker downloads `GET /api/watchlist` and `GET /api/lookalikes` and caches them in `chrome.storage.local`.
- On each navigation, the hostname is matched against the cached lists on your machine. Exact and subdomain matches count, so `a.b.gov.in` matches a `b.gov.in` entry. The most specific entry wins.
- Nothing is shown as a system notification. The badge and the popup are the only warnings.

## Privacy

- The extension downloads the two lists from your Kavach API. It makes no other requests on its own.
- Browsing URLs and hostnames are never sent to the API. Matching happens locally against the cached lists.
- The only time a URL leaves the browser is when you click **Check this link** in the popup. That sends the current tab's full URL to `POST {api}/api/check`.
- The extension asks for the `tabs` permission to read the current tab's address. It does not store browsing history.

## Files

- `manifest.json`: MV3 manifest. Host access is limited to the default API origin. Other API origins are granted only when you save them in options.
- `background.js`: service worker. Refreshes the lists, sets badges.
- `lib/match.js`: pure matching logic. No `chrome.*` APIs.
- `lib/api.js`: API address helpers.
- `popup.html` / `popup.js`: current-tab status and **Check this link**.
- `options.html` / `options.js`: API address setting.

## Tests

From the repository root:

```bash
node --test extensions/chrome/test/*.mjs
# or, from extensions/chrome:  npm test
```

Node 24 does not accept a bare directory argument to `node --test`, so use the glob form.

The tests cover matching, the look-alike rules, and API address validation. They run offline.

## Notes

- Saving a new API address keeps the permission for any earlier address. To remove an old one, use `chrome://extensions` → Details → Site access.
- No icons are included. Chrome shows a default icon.
- This extension is for local development and is not published to any web store.
