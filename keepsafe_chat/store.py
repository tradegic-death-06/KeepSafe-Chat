"""Verbatim chat storage.

Source of truth = plain Markdown files, one per chat (named after the chat).
SQLite FTS5 is only a *search index* over those files and can be rebuilt any time.
"""
import os
import re
import sqlite3
from pathlib import Path

from .redact import redact

CHUNK_CHARS = 900


def home() -> Path:
    p = Path(os.environ.get("KEEPSAFE_HOME", Path.home() / ".keepsafe-chat"))
    (p / "chats").mkdir(parents=True, exist_ok=True)
    return p


def slugify(name: str) -> str:
    s = re.sub(r"[^\w\-]+", "-", name.strip().lower(), flags=re.UNICODE).strip("-")
    return s[:80] or "untitled"


def _db(h: Path) -> sqlite3.Connection:
    con = sqlite3.connect(h / "index.db")
    con.execute("CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(chat UNINDEXED, text, tokenize='unicode61')")
    return con


def _chunks(text: str):
    buf = ""
    for para in re.split(r"\n{2,}", text):
        para = para.strip()
        if not para:
            continue
        if len(buf) + len(para) + 2 > CHUNK_CHARS and buf:
            yield buf
            buf = ""
        while len(para) > CHUNK_CHARS:
            yield para[:CHUNK_CHARS]
            para = para[CHUNK_CHARS:]
        buf = f"{buf}\n\n{para}" if buf else para
    if buf:
        yield buf


def _index_text(con, slug: str, text: str):
    for c in _chunks(text):
        con.execute("INSERT INTO chunks(chat, text) VALUES (?, ?)", (slug, c))


def save_chat(name: str, messages, home_dir: Path = None):
    """Append messages [{role, content}] to the named chat file. Redacts first.

    Returns (slug, redaction_counts).
    """
    h = home_dir or home()
    slug = slugify(name)
    path = h / "chats" / f"{slug}.md"
    totals = {}
    block = ""
    for m in messages:
        role = str(m.get("role", "unknown")).strip() or "unknown"
        content, counts = redact(str(m.get("content", "")))
        for k, v in counts.items():
            totals[k] = totals.get(k, 0) + v
        block += f"**{role}:**\n\n{content}\n\n"
    new_file = not path.exists()
    with open(path, "a", encoding="utf-8") as f:
        if new_file:
            f.write(f"# {name}\n\n")
        f.write(block)
    con = _db(h)
    with con:
        _index_text(con, slug, block)
    con.close()
    return slug, totals


def _fts_query(q: str) -> str:
    words = re.findall(r"\w+", q, flags=re.UNICODE)
    return " OR ".join(f'"{w}"' for w in words)


def search(query: str, budget_tokens: int = 2000, home_dir: Path = None):
    """Return top verbatim snippets that fit inside a token budget (~4 chars/token)."""
    h = home_dir or home()
    fq = _fts_query(query)
    if not fq:
        return []
    con = _db(h)
    rows = con.execute(
        "SELECT chat, text FROM chunks WHERE chunks MATCH ? ORDER BY bm25(chunks) LIMIT 50", (fq,)
    ).fetchall()
    con.close()
    out, used = [], 0
    for chat, text in rows:
        cost = len(text) // 4 + 1
        if used + cost > budget_tokens:
            continue
        out.append({"chat": chat, "text": text})
        used += cost
    return out


def list_chats(home_dir: Path = None):
    h = home_dir or home()
    return sorted(p.stem for p in (h / "chats").glob("*.md"))


def read_chat(name: str, home_dir: Path = None) -> str:
    h = home_dir or home()
    path = h / "chats" / f"{slugify(name)}.md"
    if not path.exists():
        raise FileNotFoundError(name)
    return path.read_text(encoding="utf-8")


def reindex(home_dir: Path = None) -> int:
    """Rebuild the search index from the .md files (the source of truth)."""
    h = home_dir or home()
    con = _db(h)
    with con:
        con.execute("DELETE FROM chunks")
        n = 0
        for p in (h / "chats").glob("*.md"):
            _index_text(con, p.stem, p.read_text(encoding="utf-8"))
            n += 1
    con.close()
    return n
