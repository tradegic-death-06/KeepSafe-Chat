import pytest

from keepsafe_chat import providers, store


def test_gpt_request_disables_response_storage(monkeypatch):
    seen = {}

    def request(url, headers, body):
        seen.update(url=url, headers=headers, body=body)
        return {"output_text": "Hello from GPT"}

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(providers, "_request", request)

    answer = providers.reply("gpt", [{"role": "user", "content": "Hi"}])

    assert answer == "Hello from GPT"
    assert seen["url"] == "https://api.openai.com/v1/responses"
    assert seen["headers"]["Authorization"] == "Bearer test-key"
    assert seen["body"]["store"] is False
    assert seen["body"]["input"][-1] == {"role": "user", "content": "Hi"}


def test_claude_request_uses_messages_api_without_storage(monkeypatch):
    seen = {}

    def request(url, headers, body):
        seen.update(url=url, headers=headers, body=body)
        return {"content": [{"type": "text", "text": "Hello from Claude"}]}

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(providers, "_request", request)

    answer = providers.reply("claude", [{"role": "user", "content": "Hi"}])

    assert answer == "Hello from Claude"
    assert seen["url"] == "https://api.anthropic.com/v1/messages"
    assert seen["headers"]["x-api-key"] == "test-key"
    assert seen["body"]["messages"] == [{"role": "user", "content": "Hi"}]
    assert "store" not in seen["body"]


def test_interactive_chat_keeps_history_in_memory_only(tmp_home, monkeypatch):
    prompts = iter(["Hi", "How are you?", "/exit"])
    histories = []

    def reply(_provider, messages):
        histories.append([dict(message) for message in messages])
        return "Hello"

    monkeypatch.setattr(providers, "reply", reply)
    providers.run_chat("gpt", input_fn=lambda _prompt: next(prompts), output=lambda _text: None)

    assert histories[0] == [{"role": "user", "content": "Hi"}]
    assert histories[1] == [
        {"role": "user", "content": "Hi"},
        {"role": "assistant", "content": "Hello"},
        {"role": "user", "content": "How are you?"},
    ]
    assert store.list_threads() == []
    assert not list((tmp_home / "chats").glob("*.md"))


def test_missing_api_key_is_reported(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        providers.reply("gpt", [])


def test_cli_accepts_provider_choice(monkeypatch):
    from keepsafe_chat import cli

    called = []
    monkeypatch.setattr(providers, "run_chat", lambda provider: called.append(provider))

    cli.main(["chat", "claude"])

    assert called == ["claude"]
