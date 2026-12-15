import json
import pytest

from keepsafe_chat import approval, importer, store
from keepsafe_chat.redact import redact


@pytest.fixture(autouse=True)
def tmp_home(tmp_path, monkeypatch):
    monkeypatch.setenv("KEEPSAFE_HOME", str(tmp_path))
    return tmp_path


def test_redact_secrets_and_pii():
    text = (
        "my password is hunter2 and key sk-abcdefghijklmnop1234 "
        "mail me at ravi@example.com call +91 98765 43210 "
        "card 4111 1111 1111 1111 token github_pat_11ABCDEFG0abcdefghij_klmnopqrstuvwxyz0123456789"
    )
    clean, counts = redact(text)
    for leak in ["hunter2", "sk-abcdefghijklmnop1234", "ravi@example.com", "98765 43210", "4111 1111", "github_pat_"]:
        assert leak not in clean
    assert {"PASSWORD", "API_KEY", "EMAIL", "PHONE", "CARD"} <= set(counts)


def test_redact_leaves_normal_text_alone():
    text = "In 2024 I wrote 3 scripts and 120 tests. Python is great."
    assert redact(text)[0] == text


def test_save_is_verbatim_and_named_file(tmp_home):
    msg = "Mujhe Python pasand hai, lekin Rust seekhna hai 2026 tak."
    slug, _ = store.save_chat("My Learning Plan", [{"role": "user", "content": msg}])
    assert slug == "my-learning-plan"
    assert msg in (tmp_home / "chats" / "my-learning-plan.md").read_text(encoding="utf-8")


def test_search_returns_exact_words_within_budget():
    store.save_chat("a", [{"role": "user", "content": "My dog is named Bruno and he loves mangoes."}])
    store.save_chat("b", [{"role": "user", "content": "Unrelated chat about cricket scores."}])
    hits = store.search("dog Bruno")
    assert hits and "Bruno and he loves mangoes" in hits[0]["text"]
    assert store.search("dog Bruno", budget_tokens=1) == []


def test_search_handles_punctuation_safely():
    store.save_chat("a", [{"role": "user", "content": "hello world"}])
    store.search('hello" OR *; DROP TABLE chunks; --')  # must not raise


def test_reindex_rebuilds_from_md(tmp_home):
    store.save_chat("a", [{"role": "user", "content": "needle in haystack"}])
    (tmp_home / "index.db").unlink()
    assert store.reindex() == 1
    assert store.search("needle")


def test_import_chatgpt_and_claude(tmp_path):
    gpt = [{"title": "GPT chat", "mapping": {
        "1": {"message": {"author": {"role": "user"}, "create_time": 1, "content": {"parts": ["first question"]}}},
        "2": {"message": {"author": {"role": "assistant"}, "create_time": 2, "content": {"parts": ["first answer"]}}},
        "3": {"message": {"author": {"role": "system"}, "create_time": 0, "content": {"parts": ["hidden"]}}},
    }}]
    claude = [{"name": "Claude chat", "chat_messages": [
        {"sender": "human", "text": "hi claude"}, {"sender": "assistant", "text": "hello human"}]}]
    f1, f2 = tmp_path / "gpt.json", tmp_path / "claude.json"
    f1.write_text(json.dumps(gpt)); f2.write_text(json.dumps(claude))
    assert importer.import_export(f1)["chats"] == 1
    assert importer.import_export(f2)["chats"] == 1
    assert "first answer" in store.read_chat("GPT chat")
    assert "hidden" not in store.read_chat("GPT chat")
    assert "hello human" in store.read_chat("Claude chat")


def test_web_gate_requires_human_approval():
    status, rid = approval.request_access("https://example.com/page", "need docs")
    assert status == "pending" and rid
    with pytest.raises(PermissionError):
        approval.fetch("https://example.com/page")
    assert approval.request_access("https://example.com/other")[1] == rid  # no duplicate spam
    approval.approve(rid)
    assert approval.is_allowed("https://example.com/x")
    assert approval.is_allowed("https://docs.example.com/x")


def test_ssrf_blocked_even_if_allowed():
    approval.allow_domain("localhost")
    with pytest.raises(PermissionError):
        approval.fetch("http://localhost:8000/secret")


def test_only_http_urls():
    with pytest.raises(ValueError):
        approval.request_access("file:///etc/passwd")
