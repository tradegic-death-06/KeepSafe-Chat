"""Provider-backed chats. Conversation state stays in process memory."""
import json
import os
import urllib.error
import urllib.request

_SYSTEM = "You are a helpful assistant."
_TIMEOUT = 60


def _request(url, headers, body):
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        details = error.read().decode("utf-8", errors="replace")
        try:
            message = json.loads(details).get("error", {}).get("message", details)
        except (json.JSONDecodeError, AttributeError):
            message = details
        raise RuntimeError(f"AI provider returned HTTP {error.code}: {message}") from error
    except urllib.error.URLError as error:
        raise RuntimeError(f"Could not reach AI provider: {error.reason}") from error


def _openai(messages):
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise ValueError("Set OPENAI_API_KEY to use GPT.")
    data = _request(
        "https://api.openai.com/v1/responses",
        {"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        {
            "model": os.environ.get("KEEPSAFE_OPENAI_MODEL", "gpt-4.1-mini"),
            "input": [{"role": "system", "content": _SYSTEM}, *messages],
            "store": False,
        },
    )
    if data.get("output_text"):
        return data["output_text"]
    text = [
        block["text"]
        for item in data.get("output", [])
        for block in item.get("content", [])
        if block.get("type") == "output_text" and block.get("text")
    ]
    if not text:
        raise RuntimeError("GPT returned no text response.")
    return "\n".join(text)


def _anthropic(messages):
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise ValueError("Set ANTHROPIC_API_KEY to use Claude.")
    data = _request(
        "https://api.anthropic.com/v1/messages",
        {
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        },
        {
            "model": os.environ.get("KEEPSAFE_ANTHROPIC_MODEL", "claude-sonnet-4-5"),
            "max_tokens": 2048,
            "system": _SYSTEM,
            "messages": messages,
        },
    )
    text = [block["text"] for block in data.get("content", []) if block.get("type") == "text"]
    if not text:
        raise RuntimeError("Claude returned no text response.")
    return "\n".join(text)


def reply(provider, messages):
    """Send an in-memory conversation to the chosen API and return its text."""
    if provider == "gpt":
        return _openai(messages)
    if provider == "claude":
        return _anthropic(messages)
    raise ValueError(f"Unknown AI provider: {provider}")


def run_chat(provider, input_fn=input, output=print):
    """Run an interactive chat without writing the conversation to local storage."""
    messages = []
    output(f"Chatting with {provider.title()}. Type /exit to end; this chat is not saved locally.")
    while True:
        try:
            prompt = input_fn("You: ")
        except (EOFError, KeyboardInterrupt):
            output("")
            return
        if prompt.strip().lower() in ("/exit", "/quit"):
            return
        if not prompt.strip():
            continue
        messages.append({"role": "user", "content": prompt})
        try:
            answer = reply(provider, messages)
        except (RuntimeError, ValueError):
            messages.pop()
            raise
        messages.append({"role": "assistant", "content": answer})
        output(f"{provider.title()}: {answer}")
