"""Which scan the current code is working for, so model calls can be costed per scan.

The orchestrator wraps each run in `scan_scope(scan_id)`. asyncio tasks copy context variables when they are
created, so every agent and model call started inside the run sees the same scan id.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

current_scan: ContextVar[str | None] = ContextVar("kavach_current_scan", default=None)


@contextmanager
def scan_scope(scan_id: str | None) -> Iterator[None]:
    """Mark everything run inside this block as work for `scan_id`."""
    token = current_scan.set(scan_id)
    try:
        yield
    finally:
        current_scan.reset(token)


def scan_id_now() -> str | None:
    return current_scan.get()
