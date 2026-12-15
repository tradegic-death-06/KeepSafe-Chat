import pytest


@pytest.fixture(autouse=True)
def tmp_home(tmp_path, monkeypatch):
    monkeypatch.setenv("KEEPSAFE_HOME", str(tmp_path))
    monkeypatch.delenv("KEEPSAFE_ALLOW_QUERY", raising=False)
    monkeypatch.delenv("KEEPSAFE_APPROVAL_TTL_HOURS", raising=False)
    monkeypatch.delenv("KEEPSAFE_MAX_MB", raising=False)
    return tmp_path
