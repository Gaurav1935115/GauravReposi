import pytest

from mos import secrets


def test_gsm_values_are_cached_for_a_while_then_refetched(monkeypatch: pytest.MonkeyPatch) -> None:
    values = iter(["old", "new"])
    clock = iter([0.0, 10.0, 400.0])
    monkeypatch.setattr(secrets, "_gsm_fetch", lambda name: next(values))
    monkeypatch.setattr(secrets.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(secrets, "_cache", {})
    assert secrets._gsm_access("projects/p/secrets/s/versions/latest") == "old"
    assert secrets._gsm_access("projects/p/secrets/s/versions/latest") == "old"  # 10 s later: cached
    assert secrets._gsm_access("projects/p/secrets/s/versions/latest") == "new"  # after 5 min: refetched
