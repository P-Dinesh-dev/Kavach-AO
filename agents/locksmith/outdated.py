"""Minimum safe versions for CMS software. Passive: only the version the homepage reveals."""

from __future__ import annotations

import re
from dataclasses import dataclass

MIN_SAFE: dict[str, str] = {"wordpress": "6.4", "joomla": "4.4", "drupal": "10.1"}


@dataclass(frozen=True)
class OutdatedHit:
    cms: str
    version: str
    min_safe: str
    severity: int


def _parts(version: str) -> tuple[int, int, int] | None:
    nums = [int(x) for x in re.findall(r"\d+", version)][:3]
    if not nums:
        return None
    nums += [0] * (3 - len(nums))
    return (nums[0], nums[1], nums[2])


def assess(cms: str | None, version: str | None) -> OutdatedHit | None:
    """Severity 70 when the major version is behind, 50 when only the minor/patch line is behind."""
    if not cms or not version:
        return None
    key = cms.lower()
    if key not in MIN_SAFE:
        return None
    have, need = _parts(version), _parts(MIN_SAFE[key])
    if have is None or need is None or have >= need:
        return None
    severity = 70 if have[0] < need[0] else 50
    return OutdatedHit(cms=key, version=version, min_safe=MIN_SAFE[key], severity=severity)
