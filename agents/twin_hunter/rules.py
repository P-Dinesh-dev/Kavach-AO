"""Rule-based fallback for the Twin Hunter judge (used when the LLM is unavailable)."""

from __future__ import annotations

from agents.twin_hunter.schemas import TwinVerdict

YOUNG_DOMAIN_DAYS = 180
SIMILARITY_THRESHOLD = 0.6
CREDENTIAL_WORDS: tuple[str, ...] = ("login", "refund", "kyc", "verify", "apply", "gds", "signin", "otp", "password")


def rule_verdict(
    *,
    domain: str,
    brand: str,
    age_days: int | None,
    similarity: float,
    text: str = "",
) -> TwinVerdict:
    """Two rules, either one is enough:

    1. a young domain (< 180 days) whose page closely copies the official page (similarity > 0.6);
    2. the brand token in the domain plus a credential word (login, refund, KYC, ...) in the domain or page.
    """
    lowered_domain = domain.lower()
    lowered_text = text.lower()
    if age_days is not None and age_days < YOUNG_DOMAIN_DAYS and similarity > SIMILARITY_THRESHOLD:
        return TwinVerdict(
            is_impersonation=True,
            confidence=0.75,
            reason=(
                f"Registered {age_days} days ago and the page is {similarity:.0%} similar to the official site "
                "(rule fallback)."
            ),
        )
    credential = next(
        (w for w in CREDENTIAL_WORDS if w in lowered_domain or w in lowered_text), None
    )
    if brand.lower() in lowered_domain and credential:
        return TwinVerdict(
            is_impersonation=True,
            confidence=0.7,
            reason=f"Domain uses the brand '{brand}' with the credential word '{credential}' (rule fallback).",
        )
    return TwinVerdict(
        is_impersonation=False,
        confidence=0.1,
        reason="No impersonation rule matched (rule fallback).",
    )


def severity_for(confidence: float) -> int:
    """Map a judge confidence onto the lookalike_domain severity band 60-95."""
    return max(60, min(95, round(60 + 35 * confidence)))
