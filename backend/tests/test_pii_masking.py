"""PII detection & masking.

The spec's hardest requirement: sensitive values must never survive into
anything that could be logged or returned. These tests assert both that PII is
*detected* and that masked output never contains the raw value.
"""
from app.security.masking import (
    mask_account,
    mask_email,
    mask_last_four,
    mask_name,
    mask_field,
    redact_text,
)
from app.security.pii import detect_pii, summarize_pii


# ------------------------------ detection ---------------------------------- #
def test_detect_email():
    f = detect_pii("contact me at john.doe@example.com please")
    assert any(x["type"] == "EMAIL" and x["value"] == "john.doe@example.com" for x in f)


def test_detect_indian_phone():
    f = detect_pii("call 9876543210 today")
    assert any(x["type"] == "PHONE" for x in f)


def test_detect_aadhaar():
    f = detect_pii("Aadhaar 1234 5678 9012 on file")
    assert any(x["type"] == "AADHAAR" for x in f)


def test_detect_pan():
    f = detect_pii("PAN ABCDE1234F verified")
    assert any(x["type"] == "PAN" for x in f)


def test_detect_ifsc():
    f = detect_pii("branch code HDFC0001234")
    assert any(x["type"] == "IFSC" for x in f)


def test_no_pii_returns_empty():
    assert detect_pii("the quick brown fox") == []
    assert detect_pii("") == []


def test_summarize_returns_types_not_values():
    types = summarize_pii(detect_pii("a@b.com and 9876543210"))
    assert "EMAIL" in types and "PHONE" in types
    # summary must carry no raw values
    assert all("@" not in t and not any(ch.isdigit() for ch in t) for t in types)


# ------------------------------ masking ------------------------------------ #
def test_mask_name():
    assert mask_name("Rishi Kumar") == "R**** K****"
    assert mask_name("") == ""


def test_mask_last_four():
    assert mask_last_four("ABCDE1234F") == "XXXXXX234F"
    assert mask_last_four("12") == "XX"


def test_mask_account_groups():
    masked = mask_account("123456789012")
    assert masked.endswith("9012")
    assert masked.replace(" ", "").startswith("XXXX")


def test_mask_email_keeps_domain():
    assert mask_email("john@example.com") == "j***@example.com"
    assert mask_email("notanemail") == "***"


def test_mask_field_by_name():
    assert mask_field("full_name", "Rishi Kumar") == "R**** K****"
    assert "@" in mask_field("email", "a@b.com")
    assert mask_field("account_number", "123456789012").endswith("9012")


# ------------------------- the critical safety net ------------------------- #
def test_redact_text_removes_all_raw_pii():
    text = (
        "My PAN is ABCDE1234F, Aadhaar 1234 5678 9012, "
        "email john@example.com and phone 9876543210."
    )
    masked = redact_text(text)
    for raw in ["ABCDE1234F", "1234 5678 9012", "123456789012",
                "john@example.com", "9876543210"]:
        assert raw not in masked, f"raw PII leaked: {raw}"


def test_redact_text_is_noop_on_clean_text():
    clean = "quarterly savings summary for the demo user"
    assert redact_text(clean) == clean
