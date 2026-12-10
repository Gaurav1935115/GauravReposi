from mos.security.redaction import REDACTED, redact


def test_sensitive_keys_redacted() -> None:
    out = redact({"access_token": "abc", "nested": {"client_secret": "x"}, "Authorization": "Bearer y"})
    assert out == {"access_token": REDACTED, "nested": {"client_secret": REDACTED}, "Authorization": REDACTED}


def test_patterns_in_free_text() -> None:
    s = redact("user jane@example.com called +91 98765 43210 with shpat_" + "a" * 32 + " and sk-" + "b" * 20)
    assert "jane@" not in s and "98765" not in s and "shpat_" not in s and "sk-b" not in s


def test_non_sensitive_untouched() -> None:
    assert redact({"campaign": "Japan eSIM", "spend": 12.5}) == {"campaign": "Japan eSIM", "spend": 12.5}
