import json

from keepsafe_chat import hook, store


def _line(t, content, **extra):
    return json.dumps({"type": t, "message": {"role": t, "content": content}, **extra})


def _write(path, lines):
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _run(sid, path, cwd="/home/me/myproj"):
    hook.run(json.dumps({"session_id": sid, "transcript_path": str(path), "cwd": cwd, "hook_event_name": "Stop"}))


def test_hook_saves_only_text_redacts_and_names_thread(tmp_path):
    tp = tmp_path / "s.jsonl"
    _write(tp, [
        _line("user", "Mera wifi password: Tiger@2024 aur plan hai Rust seekhna"),
        _line("assistant", [{"type": "thinking", "thinking": "secret thoughts"},
                            {"type": "text", "text": "Zaroor, shuru karte hain."},
                            {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}]),
        _line("user", [{"type": "tool_result", "content": "FILE LISTING"}]),
        _line("user", "meta stuff", isMeta=True),
        _line("assistant", [{"type": "text", "text": "subagent text"}], isSidechain=True),
        _line("user", "<command-name>/clear</command-name>"),
    ])
    _run("sess1", tp)
    t = store.list_threads()[0]
    assert t["project"] == "myproj"
    md = store.read_chat(t["thread"])
    assert "Zaroor, shuru karte hain." in md and "Rust seekhna" in md
    for leak in ["Tiger@2024", "secret thoughts", "FILE LISTING", "meta stuff", "subagent text", "/clear"]:
        assert leak not in md
    assert "Tiger@2024" not in (store.home() / "hook_state.json").read_text()


def test_hook_is_incremental_and_never_duplicates(tmp_path):
    tp = tmp_path / "s.jsonl"
    _write(tp, [_line("user", "hello there"), _line("assistant", [{"type": "text", "text": "hi"}])])
    _run("s", tp)
    _run("s", tp)  # nothing new
    with open(tp, "a") as f:
        f.write(_line("user", "second question") + "\n")
    _run("s", tp)
    md = store.read_chat(store.list_threads()[0]["thread"])
    assert md.count("**user:**\n\nhello there") == 1 and md.count("second question") == 1
    assert len(store.list_threads()) == 1


def test_hook_waits_for_partially_written_last_line(tmp_path):
    tp = tmp_path / "s.jsonl"
    tp.write_text(_line("user", "complete line") + "\n" + '{"type": "assistant", "mess', encoding="utf-8")
    _run("s", tp)
    assert "complete line" in store.read_chat(store.list_threads()[0]["thread"])
    with open(tp, "w") as f:
        f.write(_line("user", "complete line") + "\n" + _line("assistant", [{"type": "text", "text": "finished reply"}]) + "\n")
    _run("s", tp)
    md = store.read_chat(store.list_threads()[0]["thread"])
    assert md.count("**user:**\n\ncomplete line") == 1 and "finished reply" in md


def test_hook_never_crashes_the_host(tmp_home):
    hook.safe_run("not json at all")
    hook.safe_run(json.dumps({"session_id": "x", "transcript_path": "/does/not/exist"}))
    assert (tmp_home / "hook_errors.log").exists()


def test_two_sessions_with_same_first_message_stay_separate(tmp_path):
    for sid in ("s1", "s2"):
        tp = tmp_path / f"{sid}.jsonl"
        _write(tp, [_line("user", "hi")])
        _run(sid, tp)
    assert len(store.list_threads()) == 2
