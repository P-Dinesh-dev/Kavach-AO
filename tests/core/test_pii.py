"""PII guard (agents/core/pii.py). Offline. All values are fake; the Aadhaar numbers come from the Verhoeff helper."""

from __future__ import annotations

from agents.core.pii import (
    Redaction,
    StreamRestorer,
    redact,
    redact_all,
    redact_messages,
    restore,
    verhoeff_check_digit,
    verhoeff_valid,
)


def _aadhaar(payload11: str) -> str:
    """A 12-digit number that passes Verhoeff: 11 digits + the check digit."""
    return payload11 + verhoeff_check_digit(payload11)


VALID_AADHAAR = _aadhaar("23456789012")  # starts with 2, passes Verhoeff
BAD_AADHAAR = VALID_AADHAAR[:-1] + str((int(VALID_AADHAAR[-1]) + 1) % 10)  # one digit off: fails Verhoeff


def test_verhoeff_helper_matches_the_published_example() -> None:
    assert verhoeff_check_digit("236") == "3"
    assert verhoeff_valid("2363")
    assert not verhoeff_valid("2364")
    assert verhoeff_valid(VALID_AADHAAR)
    assert not verhoeff_valid(BAD_AADHAAR)


def test_valid_aadhaar_is_redacted_and_failing_12_digits_are_not() -> None:
    assert "[AADHAAR_1]" in redact(f"ID {VALID_AADHAAR} on file").text
    spaced = f"{VALID_AADHAAR[:4]} {VALID_AADHAAR[4:8]} {VALID_AADHAAR[8:]}"
    assert redact(f"Aadhaar: {spaced}").counts == {"AADHAAR": 1}
    untouched = redact(f"Ref {BAD_AADHAAR} and 1234 5678 9013")
    assert untouched.text == f"Ref {BAD_AADHAAR} and 1234 5678 9013"
    assert untouched.counts == {}


def test_luhn_valid_card_is_redacted_and_invalid_card_is_not() -> None:
    red = redact("Card 4111 1111 1111 1111 charged")
    assert red.text == "Card [CARD_1] charged"
    assert red.counts == {"CARD": 1}
    bad = redact("Card 4111 1111 1111 1112 charged")
    assert bad.counts == {}
    assert "4111 1111 1111 1112" in bad.text


def test_indian_mobile_forms_are_redacted() -> None:
    assert redact("call +91 98765 43210 now").text == "call [PHONE_1] now"
    assert redact("call 9876543210 now").text == "call [PHONE_1] now"
    assert redact("call 0 98765-43210 now").counts == {"PHONE": 1}


def test_phone_like_order_numbers_and_timestamps_are_not_masked() -> None:
    assert redact("Order 1702550400 placed").counts == {}
    assert redact("Ticket 12345678901234 open").counts == {}


def test_pan_and_ifsc_are_redacted() -> None:
    red = redact("PAN ABCDE1234F, bank IFSC SBIN0001234")
    assert red.text == "PAN [PAN_1], bank IFSC [IFSC_1]"
    assert red.mapping == {"[PAN_1]": "ABCDE1234F", "[IFSC_1]": "SBIN0001234"}


def test_upi_handle_is_upi_and_gmail_is_email() -> None:
    upi = redact("pay rahul@oksbi please")
    assert upi.text == "pay [UPI_1] please"
    assert upi.counts == {"UPI": 1}
    mail = redact("mail rahul@gmail.com please")
    assert mail.text == "mail [EMAIL_1] please"
    assert mail.counts == {"EMAIL": 1}


def test_email_on_a_bank_domain_is_email_not_upi() -> None:
    assert redact("write to rahul@ybl.co.in").counts == {"EMAIL": 1}


def test_mailto_email_is_masked_but_urls_are_never_altered() -> None:
    assert redact("mailto:rahul@gmail.com").text == "mailto:[EMAIL_1]"
    url = "https://www.example.ac.in/page?id=9876543210"
    red = redact(f"Evidence at {url} and call 9876543210")
    assert red.text == f"Evidence at {url} and call [PHONE_1]"
    http = "http://example.edu.in/x?u=rahul@gmail.com&p=ABCDE1234F"
    assert redact(http).counts == {}
    assert redact("see www.example.gov.in/a?b=9876543210").counts == {}


def test_repeated_values_share_one_placeholder_and_types_number_separately() -> None:
    text = "a@x.com, 9876543210, a@x.com, b@y.org, +91 98765 43210"
    red = redact(text)
    assert red.text == "[EMAIL_1], [PHONE_1], [EMAIL_1], [EMAIL_2], [PHONE_1]"
    assert red.counts == {"EMAIL": 2, "PHONE": 1}
    assert red.mapping == {"[EMAIL_1]": "a@x.com", "[PHONE_1]": "9876543210", "[EMAIL_2]": "b@y.org"}


def test_restore_round_trips_the_original_text() -> None:
    text = f"Contact rahul@gmail.com or 9876543210 about PAN ABCDE1234F; Aadhaar {VALID_AADHAAR}."
    red = redact(text)
    assert "rahul@gmail.com" not in red.text and "9876543210" not in red.text
    assert restore(red.text, red.mapping) == text
    assert restore("no placeholders here", red.mapping) == "no placeholders here"
    assert restore("[EMAIL_9] stays", red.mapping) == "[EMAIL_9] stays"


def test_redact_messages_shares_one_mapping_and_keeps_roles() -> None:
    messages = [
        {"role": "system", "content": "Reply as JSON."},
        {"role": "user", "content": "Mail rahul@gmail.com"},
        {"role": "assistant", "content": "Noted rahul@gmail.com"},
        {"role": "user", "content": [{"type": "text", "text": "left alone"}]},
    ]
    out, red = redact_messages(messages)
    assert out[1] == {"role": "user", "content": "Mail [EMAIL_1]"}
    assert out[2]["content"] == "Noted [EMAIL_1]"
    assert out[3] == messages[3]
    assert red.mapping == {"[EMAIL_1]": "rahul@gmail.com"}
    assert red.counts == {"EMAIL": 1}
    assert messages[1]["content"] == "Mail rahul@gmail.com"  # input not mutated


def test_redact_all_uses_one_mapping_across_texts() -> None:
    masked, red = redact_all(["x@gmail.com", "again x@gmail.com and 9876543210"])
    assert masked == ["[EMAIL_1]", "again [EMAIL_1] and [PHONE_1]"]
    assert red.counts == {"EMAIL": 1, "PHONE": 1}


def test_clean_text_is_returned_unchanged() -> None:
    text = "Slot gacor Rs 500 bonus at https://spam.example.in/a with 3 links."
    red = redact(text)
    assert red.text == text and red.counts == {} and red.mapping == {}
    assert isinstance(red, Redaction)


def test_stream_restorer_handles_a_placeholder_split_across_chunks() -> None:
    mapping = {"[EMAIL_1]": "rahul@gmail.com", "[PHONE_1]": "9876543210"}
    restorer = StreamRestorer(mapping)
    chunks = ["Write to [EM", "AIL_", "1] or [", "PHONE_1]. Done"]
    out = "".join(restorer.feed(c) for c in chunks) + restorer.flush()
    assert out == "Write to rahul@gmail.com or 9876543210. Done"


def test_stream_restorer_releases_a_partial_that_is_not_a_placeholder() -> None:
    restorer = StreamRestorer({"[EMAIL_1]": "x@gmail.com"})
    assert restorer.feed("Array [lo") == "Array [lo"  # lowercase cannot start a placeholder: no hold
    assert restorer.feed("wercase] ok") == "wercase] ok"
    assert restorer.flush() == ""


def test_stream_restorer_flush_returns_a_held_tail() -> None:
    restorer = StreamRestorer({})
    assert restorer.feed("end with [EMA") == "end with "
    assert restorer.flush() == "[EMA"


def test_upi_id_at_the_end_of_a_sentence_is_masked_but_bank_emails_are_emails() -> None:
    from agents.core.pii import redact

    assert redact("UPI fees@oksbi. Page").text == "UPI [UPI_1]. Page"
    assert redact("mail me@sbi.co.in").text == "mail [EMAIL_1]"
