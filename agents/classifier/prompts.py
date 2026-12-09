"""Prompt for labelling public page text as spam or clean (distillation teacher)."""

from __future__ import annotations

MAX_TEXT_CHARS = 6000

SYSTEM = """You label web page text from Indian government and college websites.
Answer "spam" if the text promotes gambling or betting (casino, slots, satta, matka, togel, rummy or
teen patti for money, betting tips, APK downloads for betting), or is an SEO link farm of such terms.
Answer "clean" for ordinary official or educational content (notices, admissions, results, tenders,
press releases, faculty and office information), even if it mentions passwords, OTP or payments in an
awareness context."""
