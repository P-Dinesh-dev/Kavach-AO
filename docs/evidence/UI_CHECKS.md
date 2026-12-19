# Automated UI checks (R5)

Run 2026-12-19 14:37 UTC against `http://localhost:3000` with `scripts/ui_checks.py`.

| Check | Result | Detail |
|---|---|---|
| RESULT 360PX | PASS | 14 of 14 screens without horizontal scroll |
|   360px / | PASS | /: scrollWidth 360 |
|   360px /check | PASS | /check: scrollWidth 360 |
|   360px /scan | PASS | /scan: scrollWidth 360 |
|   360px /evidence | PASS | /evidence: scrollWidth 360 |
|   360px /rootcauses | PASS | /rootcauses: scrollWidth 360 |
|   360px /watchlist | PASS | /watchlist: scrollWidth 360 |
|   360px /campaigns | PASS | /campaigns: scrollWidth 360 |
|   360px /twins | PASS | /twins: scrollWidth 360 |
|   360px /memory | PASS | /memory: scrollWidth 360 |
|   360px /health | PASS | /health: scrollWidth 360 |
|   360px /usage | PASS | /usage: scrollWidth 360 |
|   360px /guide | PASS | /guide: scrollWidth 360 |
|   360px /admin | PASS | /admin: scrollWidth 360 |
|   360px /scan/bb5ce7cd-f304-4be8-95d5-82bb7a19c061/verdict | PASS | /scan/bb5ce7cd-f304-4be8-95d5-82bb7a19c061/verdict: scrollWidth 360 |
| RESULT LANGUAGE | PASS | <html lang> after each button: {'te': 'te', 'hi': 'hi', 'en': 'en'} |
| RESULT ALERTS | PASS | role=alert True, icon True, colour class True, speaker button True, voice tags spoken ['en-IN', 'te-IN'] |
| RESULT ONBOARDING | PASS | opened on first visit True, steps 5, replay button True |
