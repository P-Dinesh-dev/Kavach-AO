"""Soft-404 check: does the site return 200 for a made-up path? If so, a page's own 200 proves little."""

from __future__ import annotations

import secrets

from tools._util import host_of
from tools.http import fetch
from tools.models import Profile, Soft404Result

_WORDS = ("harbor", "quartz", "meadow", "pencil", "velvet", "lantern", "orchid", "gravel", "thimble", "marble")


async def check(domain: str, profile: Profile = "googlebot") -> Soft404Result:
    """GET https://{domain}/kavach-{random hex}-{random word} as the given profile."""
    host = host_of(domain) or domain.strip().lower()
    token = secrets.token_hex(6)
    probe = f"https://{host}/kavach-{token}-{secrets.choice(_WORDS)}"
    result = await fetch(probe, profile)
    body = f"{result.title} {result.html}".lower()
    return Soft404Result(
        domain=host,
        probe_url=probe,
        status=result.status,
        echoes_path=token in body,
        is_soft404=result.status == 200,
    )
