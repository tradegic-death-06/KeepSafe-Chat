"""Import exported chat history (ChatGPT / Claude exports) into verbatim memory."""
import json
import zipfile
from pathlib import Path

from .store import save_chat


def _load(path: Path):
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as z:
            name = next((n for n in z.namelist() if n.endswith("conversations.json")), None)
            if not name:
                raise ValueError("conversations.json not found inside zip")
            return json.loads(z.read(name).decode("utf-8"))
    return json.loads(path.read_text(encoding="utf-8"))


def _chatgpt_messages(conv):
    nodes = [n for n in (conv.get("mapping") or {}).values() if n.get("message")]
    nodes.sort(key=lambda n: n["message"].get("create_time") or 0)
    msgs = []
    for n in nodes:
        m = n["message"]
        role = (m.get("author") or {}).get("role", "unknown")
        if role in ("system", "tool"):
            continue
        parts = (m.get("content") or {}).get("parts") or []
        text = "\n".join(p for p in parts if isinstance(p, str)).strip()
        if text:
            msgs.append({"role": role, "content": text})
    return msgs


def _claude_messages(conv):
    msgs = []
    for m in conv.get("chat_messages") or []:
        role = "user" if m.get("sender") == "human" else "assistant"
        text = (m.get("text") or "").strip()
        if not text:
            text = "\n".join(
                c.get("text", "") for c in (m.get("content") or []) if isinstance(c, dict)
            ).strip()
        if text:
            msgs.append({"role": role, "content": text})
    return msgs


def import_export(path, home_dir=None):
    """Detect format and import. Returns dict(chats=N, messages=N, redacted={...})."""
    data = _load(Path(path))
    if isinstance(data, dict):
        data = data.get("conversations", [data])
    chats = msgs_total = 0
    red = {}
    for i, conv in enumerate(data):
        if "mapping" in conv:
            title, msgs = conv.get("title"), _chatgpt_messages(conv)
        elif "chat_messages" in conv:
            title, msgs = conv.get("name"), _claude_messages(conv)
        else:
            continue
        if not msgs:
            continue
        _, counts = save_chat(title or f"imported-chat-{i + 1}", msgs, home_dir=home_dir)
        chats += 1
        msgs_total += len(msgs)
        for k, v in counts.items():
            red[k] = red.get(k, 0) + v
    return {"chats": chats, "messages": msgs_total, "redacted": red}
