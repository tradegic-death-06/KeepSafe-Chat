"""Automatic saving for Claude Code.

Claude Code runs this on its `Stop` event and sends JSON on stdin containing
`session_id` and `transcript_path`. We read only the NEW lines of the transcript,
keep the human/assistant text (no tool output, no thinking), redact, and save.
It must never break the host app, so errors are logged and swallowed.
"""
import json
import re
import time
from pathlib import Path

from . import store
from .redact import redact

_SKIP_PREFIXES = ("<command-name>", "<command-message>", "<local-command", "<system-reminder>",
                  "Caveat: The messages below")

SETTINGS_SNIPPET = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "keepsafe hook"}]}]}}


def _state_path() -> Path:
    return store.home() / "hook_state.json"


def _load_state():
    p = _state_path()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _extract(entry: dict):
    role = entry.get("type")
    if role not in ("user", "assistant") or entry.get("isMeta") or entry.get("isSidechain"):
        return None
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        text = "\n\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    else:
        return None
    text = text.strip()
    if not text or (role == "user" and text.startswith(_SKIP_PREFIXES)):
        return None
    return {"role": role, "content": text}


def _title(msgs) -> str:
    for m in msgs:
        if m["role"] == "user":
            first = m["content"].strip().splitlines()[0]
            return first[:60].strip() or "claude-code-session"
    return "claude-code-session"


def run(stdin_text: str):
    data = json.loads(stdin_text or "{}")
    sid, tp = data.get("session_id"), data.get("transcript_path")
    if not sid or not tp:
        return None
    path = Path(tp).expanduser()
    if not path.exists():
        return None
    state = _load_state()
    s = state.get(sid, {"offset": 0, "name": None})
    raw = path.read_text(encoding="utf-8", errors="replace").splitlines()
    msgs, i, cwd = [], s["offset"], data.get("cwd")
    while i < len(raw):
        line = raw[i]
        if not line.strip():
            i += 1
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            if i == len(raw) - 1:  # last line may still be being written: retry next time
                break
            i += 1
            continue
        cwd = cwd or entry.get("cwd")
        m = _extract(entry)
        if m:
            msgs.append(m)
        i += 1
    if msgs:
        name = s["name"] or re.sub(r"\s*\[REDACTED:[A-Z_]+\]\s*", " ", redact(_title(msgs))[0]).strip() or "claude-code-session"
        store.save_chat(name, msgs, chat_id=sid, project=Path(cwd).name if cwd else None)
        s["name"] = name
    s["offset"] = i
    state[sid] = s
    _state_path().write_text(json.dumps(state), encoding="utf-8")
    return len(msgs)


def safe_run(stdin_text: str):
    try:
        run(stdin_text)
    except Exception as e:  # never break the host app
        try:
            with open(store.home() / "hook_errors.log", "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {type(e).__name__}: {e}\n")
        except Exception:
            pass
