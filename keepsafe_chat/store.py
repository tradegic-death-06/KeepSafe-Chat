"""Verbatim chat storage, organised in *threads*.

A thread is one logical conversation. It may span several chat windows ("parts"),
e.g. when an AI hits a limit and continues in a new chat called "Title (1)".

Source of truth = one plain Markdown file per thread: chats/<thread>.md
SQLite FTS5 is only a search index over those files and can be rebuilt any time.
"""
import hashlib
import json
import os
import re
import shutil
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

from .redact import redact

CHUNK_CHARS = 900
MARK = "<!-- keepsafe"
_ROLE_RE = re.compile(r"^\*\*([A-Za-z][\w \-]{0,30}):\*\*\s*$")
_ATTR_RE = re.compile(r'(\w+)=("(?:[^"\\]|\\.)*"|\d+)')
_CONT_RE = re.compile(
    r"^(?P<base>.*?)\s*(?:[\(\[]\s*(?P<n>\d+)\s*[\)\]]"
    r"|[-\u2013\u2014:]\s*(?:continued|continuation|cont\.?)"
    r"|[-\u2013\u2014:]?\s*part\s*(?P<p>\d+))\s*$",
    re.I,
)


# ---------------------------------------------------------------- basics
def home() -> Path:
    p = Path(os.environ.get("KEEPSAFE_HOME", Path.home() / ".keepsafe-chat"))
    (p / "chats").mkdir(parents=True, exist_ok=True)
    return p


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def slugify(name: str) -> str:
    s = re.sub(r"[^\w\-]+", "-", name.strip().lower(), flags=re.UNICODE).strip("-")
    return s[:80] or "untitled"


def split_continuation(name: str):
    """'Trip (1)' -> ('Trip', 1);  'Trip' -> ('Trip', None)."""
    m = _CONT_RE.match(name.strip())
    if m and m.group("base").strip():
        n = m.group("n") or m.group("p")
        return m.group("base").strip(), (int(n) if n else 1)
    return name.strip(), None


def _q(value) -> str:
    """JSON string that is safe to embed inside an HTML comment."""
    return json.dumps(value, ensure_ascii=False).replace("--", "-\\u002d").replace(">", "\\u003e")


def _part_marker(part, name, chat_id, started) -> str:
    s = f"{MARK} part={part} name={_q(name)}"
    if chat_id:
        s += f" chat_id={_q(chat_id)}"
    return s + f" started={_q(started)} -->"


def _meta_marker(project, tags) -> str:
    return f"{MARK} project={_q(project or '')} tags={_q(','.join(tags or []))} -->"


def _attrs(line: str) -> dict:
    out = {}
    for k, v in _ATTR_RE.findall(line):
        out[k] = json.loads(v) if v.startswith('"') else int(v)
    return out


# ---------------------------------------------------------------- database
def _db() -> sqlite3.Connection:
    h = home()
    con = sqlite3.connect(h / "index.db", timeout=10)
    cols = [r[1] for r in con.execute("PRAGMA table_info(chunks)")]
    need_reindex = False
    if cols and "role" not in cols:  # index from an older version: rebuild it from the .md files
        con.execute("DROP TABLE chunks")
        need_reindex = True
    con.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5("
        "thread UNINDEXED, part UNINDEXED, kind UNINDEXED, role UNINDEXED, text, tokenize='unicode61')"
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS parts(thread TEXT, part INTEGER, name TEXT, chat_id TEXT, started TEXT, "
        "PRIMARY KEY(thread, part))"
    )
    con.execute(
        "CREATE TABLE IF NOT EXISTS threads(thread TEXT PRIMARY KEY, title TEXT, project TEXT, tags TEXT, updated REAL)"
    )
    if any((h / "chats").glob("*.md")) and (
        need_reindex or con.execute("SELECT count(*) FROM threads").fetchone()[0] == 0
    ):
        with con:
            _reindex_all(con)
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


def _index_message(con, thread, part, role, content):
    kind = "summary" if role.lower() == "summary" else "verbatim"
    for piece in _chunks(content):
        con.execute(
            "INSERT INTO chunks(thread, part, kind, role, text) VALUES (?,?,?,?,?)",
            (thread, part, kind, role, piece),
        )


# ---------------------------------------------------------------- markdown parsing
def _parse_md(text: str):
    """Return (title, project, tags, parts). Tolerates files without markers."""
    title, project, tags = None, "", []
    parts, cur_part, cur_msg = [], None, None

    def flush():
        nonlocal cur_msg
        if cur_msg is not None and cur_part is not None:
            cur_part["messages"].append((cur_msg[0], "\n".join(cur_msg[1]).strip()))
        cur_msg = None

    def ensure_part():
        nonlocal cur_part
        if cur_part is None:
            cur_part = {"part": 1, "name": title or "", "chat_id": None, "started": "", "messages": []}
            parts.append(cur_part)

    for line in text.splitlines():
        if title is None and line.startswith("# "):
            title = line[2:].strip()
            continue
        if line.startswith(MARK):
            a = _attrs(line)
            if "part" in a:
                flush()
                cur_part = {"part": a["part"], "name": a.get("name", ""), "chat_id": a.get("chat_id"),
                            "started": a.get("started", ""), "messages": []}
                parts.append(cur_part)
            elif "project" in a or "tags" in a:
                project = a.get("project", project)
                tags = [t for t in a.get("tags", "").split(",") if t]
            continue
        m = _ROLE_RE.match(line)
        if m:
            flush()
            ensure_part()
            cur_msg = (m.group(1), [])
            continue
        if cur_msg is not None:
            cur_msg[1].append(line)
    flush()
    return title or "", project, tags, parts


def _index_file(con, path: Path):
    slug = path.stem
    title, project, tags, parts = _parse_md(path.read_text(encoding="utf-8"))
    con.execute(
        "INSERT OR REPLACE INTO threads VALUES (?,?,?,?,?)",
        (slug, title or slug, project, ",".join(tags), path.stat().st_mtime),
    )
    for p in parts:
        con.execute(
            "INSERT OR REPLACE INTO parts VALUES (?,?,?,?,?)",
            (slug, p["part"], p["name"], p["chat_id"], p["started"]),
        )
        for role, content in p["messages"]:
            _index_message(con, slug, p["part"], role, content)


def _delete_rows(con, slug):
    con.execute("DELETE FROM chunks WHERE thread=?", (slug,))
    con.execute("DELETE FROM parts WHERE thread=?", (slug,))
    con.execute("DELETE FROM threads WHERE thread=?", (slug,))


def _reindex_all(con) -> int:
    con.execute("DELETE FROM chunks")
    con.execute("DELETE FROM parts")
    con.execute("DELETE FROM threads")
    n = 0
    for p in sorted((home() / "chats").glob("*.md")):
        _index_file(con, p)
        n += 1
    return n


def reindex() -> int:
    """Rebuild the search index from the .md files (the source of truth)."""
    con = _db()
    with con:
        n = _reindex_all(con)
    con.close()
    return n


# ---------------------------------------------------------------- saving
def _resolve(con, name, chat_id, thread):
    """Decide which thread/part a chat belongs to.

    Returns (thread_slug, part_number, is_new_thread, is_new_part).
    """
    base, n = split_continuation(name)
    slug = slugify(thread or base)
    if chat_id:
        row = con.execute("SELECT thread, part FROM parts WHERE chat_id=?", (chat_id,)).fetchone()
        if row:
            return row[0], row[1], False, False
    parts = con.execute("SELECT part, name, chat_id FROM parts WHERE thread=? ORDER BY part", (slug,)).fetchall()
    if not parts:
        return slug, 1, True, True
    named = [p for p in parts if p[1] == name]
    if named and not chat_id:  # no id + same name: keep appending to that chat
        return slug, named[-1][0], False, False
    if chat_id and not thread and n is None:  # same plain title but a different chat -> separate thread
        fresh = f"{slug}-{hashlib.sha1(chat_id.encode()).hexdigest()[:6]}"
        return fresh, 1, True, True
    return slug, parts[-1][0] + 1, False, True  # continuation ("Title (1)") or explicit thread


def _total_mb(h: Path) -> float:
    return sum(p.stat().st_size for p in (h / "chats").glob("*.md")) / 1_048_576


def save_chat(name, messages, chat_id=None, project=None, tags=None, thread=None):
    """Append messages [{role, content}] verbatim (after redaction) to the right thread/part.

    role "summary" marks a carried-over AI summary: it is stored, but ranked below real words.
    """
    h = home()
    name, _ = redact(str(name))
    con = _db()
    try:
        with con:
            slug, part, new_thread, new_part = _resolve(con, name, chat_id, thread)
            path = h / "chats" / f"{slug}.md"
            base, _n = split_continuation(name)
            row = con.execute("SELECT project, tags, title FROM threads WHERE thread=?", (slug,)).fetchone()
            cur_project, cur_tags, cur_title = (row or ("", "", ""))
            cur_tag_list = [t for t in cur_tags.split(",") if t]
            new_tags = sorted(set(cur_tag_list) | {str(t) for t in (tags or [])})
            out = []
            if new_thread:
                out.append(f"# {thread or base}\n\n")
            if (project and project != cur_project) or new_tags != cur_tag_list:
                out.append(_meta_marker(project or cur_project, new_tags) + "\n\n")
            started = _now()
            if new_part:
                out.append(_part_marker(part, name, chat_id, started) + "\n\n")
                con.execute("INSERT OR REPLACE INTO parts VALUES (?,?,?,?,?)", (slug, part, name, chat_id, started))
            totals = {}
            for m in messages:
                role = re.sub(r"[^\w \-]", "", str(m.get("role", "unknown")).strip())[:30] or "unknown"
                content, counts = redact(str(m.get("content", "")))
                content = content.replace(MARK, MARK.replace("<!--", "<\\!--"))
                for k, v in counts.items():
                    totals[k] = totals.get(k, 0) + v
                out.append(f"**{role}:**\n\n{content}\n\n")
                _index_message(con, slug, part, role, content)
            with open(path, "a", encoding="utf-8") as f:
                f.write("".join(out))
            con.execute(
                "INSERT OR REPLACE INTO threads VALUES (?,?,?,?,?)",
                (slug, cur_title or thread or base, project or cur_project or "", ",".join(new_tags), time.time()),
            )
    finally:
        con.close()
    result = {"thread": slug, "part": part, "new_part": new_part, "redacted": totals}
    cap = os.environ.get("KEEPSAFE_MAX_MB")
    if cap:
        try:
            if _total_mb(h) > float(cap):
                result["warning"] = f"Memory is over {cap} MB. Run `keepsafe usage` and `keepsafe archive <thread>`."
        except ValueError:
            pass
    return result


def has_chat_id(chat_id: str) -> bool:
    con = _db()
    try:
        return con.execute("SELECT 1 FROM parts WHERE chat_id=?", (chat_id,)).fetchone() is not None
    finally:
        con.close()


# ---------------------------------------------------------------- reading
def _fts_query(q: str) -> str:
    words = re.findall(r"\w+", q, flags=re.UNICODE)
    return " OR ".join(f'"{w}"' for w in words)


def search(query: str, budget_tokens: int = 2000, project=None, thread=None):
    """Top verbatim snippets within a token budget (~4 chars/token).

    Real words rank above carried-over summaries; newer threads get a small boost.
    """
    fq = _fts_query(query)
    if not fq:
        return []
    con = _db()
    try:
        rows = con.execute(
            "SELECT thread, part, kind, role, text, bm25(chunks) FROM chunks WHERE chunks MATCH ? "
            "ORDER BY bm25(chunks) LIMIT 200",
            (fq,),
        ).fetchall()
        meta = {t: (p, u) for t, p, u in con.execute("SELECT thread, project, updated FROM threads")}
    finally:
        con.close()
    want_thread = slugify(thread) if thread else None
    now = time.time()
    scored = []
    for th, part, kind, role, text, s in rows:
        proj, updated = meta.get(th, ("", 0))
        if project and (proj or "").lower() != project.lower():
            continue
        if want_thread and th != want_thread:
            continue
        age_days = max(0.0, (now - (updated or 0)) / 86400)
        scored.append(((kind == "summary", s - 0.5 ** (age_days / 30)),
                       {"thread": th, "part": part, "kind": kind, "role": role, "project": proj, "text": text}))
    scored.sort(key=lambda x: x[0])
    out, used = [], 0
    for _, item in scored:
        cost = len(item["text"]) // 4 + 1
        if used + cost > budget_tokens:
            continue
        out.append(item)
        used += cost
    return out


def _find_thread(con, name: str):
    for cand in (slugify(name), slugify(split_continuation(name)[0])):
        if con.execute("SELECT 1 FROM threads WHERE thread=?", (cand,)).fetchone():
            return cand
    return None


def resume(name: str, budget_tokens: int = 3000):
    """Newest verbatim words of a thread (chronological), to continue a chat exactly where it stopped."""
    con = _db()
    try:
        slug = _find_thread(con, name)
        if not slug:
            raise FileNotFoundError(name)
        rows = con.execute(
            "SELECT part, kind, role, text FROM chunks WHERE thread=? ORDER BY rowid DESC", (slug,)
        ).fetchall()
        names = con.execute("SELECT part, name FROM parts WHERE thread=? ORDER BY part", (slug,)).fetchall()
    finally:
        con.close()
    verbatim = [r for r in rows if r[1] != "summary"] or rows
    picked, used = [], 0
    for part, kind, role, text in verbatim:
        cost = len(text) // 4 + 1
        if used + cost > budget_tokens:
            break
        picked.append({"part": part, "role": role, "text": text})
        used += cost
    picked.reverse()
    return {"thread": slug, "parts": [{"part": p, "chat": n} for p, n in names], "messages": picked}


def list_threads():
    con = _db()
    try:
        rows = con.execute("SELECT thread, title, project, tags, updated FROM threads ORDER BY updated DESC").fetchall()
        counts = dict(con.execute("SELECT thread, count(*) FROM parts GROUP BY thread").fetchall())
    finally:
        con.close()
    h = home()
    out = []
    for th, title, project, tags, updated in rows:
        f = h / "chats" / f"{th}.md"
        out.append({"thread": th, "title": title, "parts": counts.get(th, 1), "project": project,
                    "tags": [t for t in (tags or "").split(",") if t],
                    "kb": round(f.stat().st_size / 1024, 1) if f.exists() else 0})
    return out


def list_chats():
    return [t["thread"] for t in list_threads()]


def read_chat(name: str, max_chars: int = 20000) -> str:
    con = _db()
    try:
        slug = _find_thread(con, name)
    finally:
        con.close()
    if not slug:
        raise FileNotFoundError(name)
    text = (home() / "chats" / f"{slug}.md").read_text(encoding="utf-8")
    if len(text) > max_chars:
        return "[... earlier part omitted; use search_memory for it ...]\n" + text[-max_chars:]
    return text


# ---------------------------------------------------------------- housekeeping
def usage():
    h = home()
    idx = h / "index.db"
    th = list_threads()
    return {
        "threads": sorted(th, key=lambda t: -t["kb"]),
        "total_kb": round(sum(t["kb"] for t in th), 1),
        "index_kb": round(idx.stat().st_size / 1024, 1) if idx.exists() else 0,
        "cap_mb": os.environ.get("KEEPSAFE_MAX_MB"),
    }


def archive(name: str) -> str:
    h = home()
    con = _db()
    try:
        with con:
            slug = _find_thread(con, name)
            if not slug:
                raise FileNotFoundError(name)
            (h / "archive").mkdir(exist_ok=True)
            shutil.move(str(h / "chats" / f"{slug}.md"), str(h / "archive" / f"{slug}.md"))
            _delete_rows(con, slug)
    finally:
        con.close()
    return slug


def unarchive(name: str) -> str:
    h = home()
    slug = slugify(name)
    src = h / "archive" / f"{slug}.md"
    if not src.exists():
        raise FileNotFoundError(name)
    if (h / "chats" / f"{slug}.md").exists():
        raise FileExistsError(slug)
    shutil.move(str(src), str(h / "chats" / f"{slug}.md"))
    con = _db()
    try:
        with con:
            _index_file(con, h / "chats" / f"{slug}.md")
    finally:
        con.close()
    return slug


def merge_threads(src: str, dst: str) -> str:
    """Move every part of thread `src` to the end of thread `dst` (keeps exact words)."""
    h = home()
    con = _db()
    try:
        with con:
            s, d = _find_thread(con, src), _find_thread(con, dst)
            if not s or not d or s == d:
                raise KeyError("both threads must exist and differ")
            offset = con.execute("SELECT max(part) FROM parts WHERE thread=?", (d,)).fetchone()[0] or 0
            sp, dp = h / "chats" / f"{s}.md", h / "chats" / f"{d}.md"
            title, _proj, _tags, parts = _parse_md(sp.read_text(encoding="utf-8"))
            out = []
            for p in parts:
                out.append(_part_marker(p["part"] + offset, p["name"] or title, p["chat_id"], p["started"] or _now()) + "\n\n")
                for role, content in p["messages"]:
                    out.append(f"**{role}:**\n\n{content}\n\n")
            with open(dp, "a", encoding="utf-8") as f:
                f.write("".join(out))
            sp.unlink()
            _delete_rows(con, s)
            _delete_rows(con, d)
            _index_file(con, dp)
    finally:
        con.close()
    return d
