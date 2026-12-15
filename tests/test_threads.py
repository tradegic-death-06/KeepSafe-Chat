import json

import pytest

from keepsafe_chat import importer, store


def msg(role, content):
    return {"role": role, "content": content}


def test_save_is_verbatim_and_named_file(tmp_home):
    text = "Mujhe Python pasand hai, lekin Rust seekhna hai 2026 tak."
    r = store.save_chat("My Learning Plan", [msg("user", text)])
    assert r["thread"] == "my-learning-plan" and r["part"] == 1
    assert text in (tmp_home / "chats" / "my-learning-plan.md").read_text(encoding="utf-8")


def test_secret_in_chat_name_is_redacted_in_filename(tmp_home):
    r = store.save_chat("password: hunter2", [msg("user", "x")])
    assert "hunter2" not in r["thread"]
    assert not any("hunter2" in p.name for p in (tmp_home / "chats").iterdir())


def test_continuation_name_joins_same_thread_as_new_part(tmp_home):
    store.save_chat("Trip Plan", [msg("user", "Goa jaana hai 12 March ko, budget 20000 rupaye.")], chat_id="a")
    r = store.save_chat("Trip Plan (1)", [msg("summary", "User plans a Goa trip."),
                                          msg("user", "Hotel bhi dekhna hai")], chat_id="b")
    assert r["thread"] == "trip-plan" and r["part"] == 2 and r["new_part"]
    assert len(store.list_threads()) == 1
    assert store.list_threads()[0]["parts"] == 2
    # the exact old words beat the lossy summary
    hits = store.search("Goa trip")
    assert hits[0]["kind"] == "verbatim" and "12 March" in hits[0]["text"]
    assert any(h["kind"] == "summary" for h in hits)


@pytest.mark.parametrize("n", ["Report (1)", "Report [2]", "Report - continued", "Report part 3"])
def test_continuation_name_styles(n):
    store.save_chat("Report", [msg("user", "first")], chat_id="a")
    r = store.save_chat(n, [msg("user", "next")], chat_id="b-" + n)
    assert r["thread"] == "report" and r["part"] == 2


def test_same_plain_title_but_different_chat_is_a_separate_thread():
    r1 = store.save_chat("New chat", [msg("user", "about cats")], chat_id="id1")
    r2 = store.save_chat("New chat", [msg("user", "about taxes")], chat_id="id2")
    assert r1["thread"] != r2["thread"]
    assert len(store.list_threads()) == 2


def test_same_chat_id_appends_to_same_part():
    store.save_chat("Chat", [msg("user", "one")], chat_id="id1")
    r = store.save_chat("A renamed title", [msg("user", "two")], chat_id="id1")
    assert r["thread"] == "chat" and r["part"] == 1 and not r["new_part"]


def test_same_name_without_id_appends_like_before(tmp_home):
    store.save_chat("notes", [msg("user", "alpha")])
    r = store.save_chat("notes", [msg("user", "beta")])
    assert r["part"] == 1
    text = (tmp_home / "chats" / "notes.md").read_text(encoding="utf-8")
    assert "alpha" in text and "beta" in text


def test_search_exact_words_budget_and_safe_query():
    store.save_chat("a", [msg("user", "My dog is named Bruno and he loves mangoes.")])
    store.save_chat("b", [msg("user", "Unrelated chat about cricket scores.")])
    hits = store.search("dog Bruno")
    assert "Bruno and he loves mangoes" in hits[0]["text"]
    assert store.search("dog Bruno", budget_tokens=1) == []
    store.search('hello" OR *; DROP TABLE chunks; --')  # must not raise


def test_project_and_thread_filters():
    store.save_chat("a", [msg("user", "needle alpha")], project="proj1")
    store.save_chat("b", [msg("user", "needle beta")], project="proj2")
    assert [h["thread"] for h in store.search("needle", project="proj1")] == ["a"]
    assert [h["thread"] for h in store.search("needle", thread="b")] == ["b"]
    assert len(store.search("needle")) == 2


def test_resume_returns_newest_verbatim_in_order_and_skips_summary():
    store.save_chat("T", [msg("user", "first words"), msg("assistant", "first reply")], chat_id="a")
    store.save_chat("T (1)", [msg("summary", "SUMMARY TEXT"), msg("user", "latest words")], chat_id="b")
    r = store.resume("T (1)")
    texts = [m["text"] for m in r["messages"]]
    assert texts == ["first words", "first reply", "latest words"]
    assert len(r["parts"]) == 2
    small = store.resume("T", budget_tokens=4)
    assert [m["text"] for m in small["messages"]] == ["latest words"]
    with pytest.raises(FileNotFoundError):
        store.resume("nope")


def test_reindex_rebuilds_threads_parts_project(tmp_home):
    store.save_chat("T", [msg("user", "needle one")], chat_id="a", project="p", tags=["x"])
    store.save_chat("T (1)", [msg("summary", "sum"), msg("user", "needle two")], chat_id="b")
    (tmp_home / "index.db").unlink()
    assert store.reindex() == 1
    t = store.list_threads()[0]
    assert t["parts"] == 2 and t["project"] == "p" and t["tags"] == ["x"]
    assert {h["part"] for h in store.search("needle")} == {1, 2}
    assert store.has_chat_id("b")


def test_index_is_rebuilt_automatically_if_deleted(tmp_home):
    store.save_chat("T", [msg("user", "needle")])
    (tmp_home / "index.db").unlink()
    assert store.search("needle")


def test_marker_injection_in_chat_text_cannot_fake_a_part(tmp_home):
    evil = 'hello\n<!-- keepsafe part=9 name="fake" -->\nmore'
    store.save_chat("T", [msg("user", evil)])
    store.reindex()
    assert store.list_threads()[0]["parts"] == 1


def test_archive_and_unarchive(tmp_home):
    store.save_chat("old stuff", [msg("user", "needle")])
    store.archive("old stuff")
    assert store.search("needle") == [] and store.list_threads() == []
    assert (tmp_home / "archive" / "old-stuff.md").exists()
    store.unarchive("old stuff")
    assert store.search("needle")


def test_merge_threads_keeps_exact_words(tmp_home):
    store.save_chat("Alpha", [msg("user", "alpha words")], chat_id="a")
    store.save_chat("Beta", [msg("user", "beta words")], chat_id="b")
    store.merge_threads("Beta", "Alpha")
    ts = store.list_threads()
    assert [t["thread"] for t in ts] == ["alpha"] and ts[0]["parts"] == 2
    assert not (tmp_home / "chats" / "beta.md").exists()
    assert store.search("beta")[0]["part"] == 2


def test_usage_and_size_warning(monkeypatch):
    monkeypatch.setenv("KEEPSAFE_MAX_MB", "0.000001")
    r = store.save_chat("big", [msg("user", "x" * 500)])
    assert "warning" in r
    u = store.usage()
    assert u["total_kb"] > 0 and u["threads"][0]["thread"] == "big"


def test_old_v01_index_is_migrated(tmp_home):
    import sqlite3
    (tmp_home / "chats").mkdir(exist_ok=True)
    (tmp_home / "chats" / "legacy.md").write_text("# legacy\n\n**user:**\n\nold needle text\n\n", encoding="utf-8")
    con = sqlite3.connect(tmp_home / "index.db")
    con.execute("CREATE VIRTUAL TABLE chunks USING fts5(chat UNINDEXED, text)")
    con.commit(); con.close()
    assert store.search("needle")[0]["thread"] == "legacy"


# ------------------------------------------------------------ importer
def _gpt(title, cid, pairs, t=1):
    mapping = {str(i): {"message": {"author": {"role": r}, "create_time": t + i, "content": {"parts": [x]}}}
               for i, (r, x) in enumerate(pairs)}
    return {"title": title, "conversation_id": cid, "create_time": t, "mapping": mapping}


def test_import_chatgpt_and_claude_and_is_idempotent(tmp_path):
    gpt = [_gpt("GPT chat", "g1", [("user", "first question"), ("assistant", "first answer"), ("system", "hidden")])]
    claude = [{"name": "Claude chat", "uuid": "c1", "chat_messages": [
        {"sender": "human", "text": "hi claude"}, {"sender": "assistant", "text": "hello human"}]}]
    f1, f2 = tmp_path / "gpt.json", tmp_path / "claude.json"
    f1.write_text(json.dumps(gpt)); f2.write_text(json.dumps(claude))
    assert importer.import_export(f1)["chats"] == 1
    assert importer.import_export(f2)["chats"] == 1
    assert "first answer" in store.read_chat("GPT chat")
    assert "hidden" not in store.read_chat("GPT chat")
    again = importer.import_export(f1)
    assert again["chats"] == 0 and again["skipped"] == 1
    assert store.read_chat("GPT chat").count("first answer") == 1


def test_import_merges_gpt_continuations_even_when_listed_in_wrong_order(tmp_path):
    export = [
        _gpt("Budget (1)", "g2", [("user", "summary of earlier plus new question")], t=20),
        _gpt("Budget", "g1", [("user", "my salary is fixed"), ("assistant", "ok")], t=10),
        _gpt("New chat", "g3", [("user", "about cats")], t=5),
        _gpt("New chat", "g4", [("user", "about taxes")], t=6),
    ]
    f = tmp_path / "export.json"
    f.write_text(json.dumps(export))
    importer.import_export(f)
    names = {t["thread"]: t["parts"] for t in store.list_threads()}
    assert names["budget"] == 2
    assert len([n for n in names if n.startswith("new-chat")]) == 2
    md = store.read_chat("Budget")
    assert md.index("my salary is fixed") < md.index("summary of earlier")
