import argparse
import json
import sys

from . import __version__, approval, hook, importer, providers, store


def main(argv=None):
    p = argparse.ArgumentParser(prog="keepsafe", description="KeepSafe-Chat: verbatim, local, private chat memory")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("save", help="save text from stdin into a named chat")
    s.add_argument("name")
    s.add_argument("--role", default="user")
    s.add_argument("--chat-id")
    s.add_argument("--project")
    s.add_argument("--tag", action="append")
    s.add_argument("--thread", help="force this chat into an existing/new thread")
    q = sub.add_parser("search", help="search verbatim memory")
    q.add_argument("query")
    q.add_argument("--budget", type=int, default=2000, help="max tokens of snippets")
    q.add_argument("--project")
    q.add_argument("--thread")
    r = sub.add_parser("resume", help="newest exact words of a thread")
    r.add_argument("name")
    r.add_argument("--budget", type=int, default=3000)
    sub.add_parser("list", help="list threads")
    sh = sub.add_parser("show", help="print a full thread")
    sh.add_argument("name")
    im = sub.add_parser("import", help="import a ChatGPT/Claude export (.json or .zip)")
    im.add_argument("path")
    sub.add_parser("reindex", help="rebuild the search index from the .md files")
    lk = sub.add_parser("link", help="merge chat/thread SRC into thread DST")
    lk.add_argument("src")
    lk.add_argument("--to", required=True)
    ar = sub.add_parser("archive", help="move a thread out of search into archive/")
    ar.add_argument("name")
    ua = sub.add_parser("unarchive", help="bring an archived thread back")
    ua.add_argument("name")
    sub.add_parser("usage", help="how much space your memory uses")

    sub.add_parser("pending", help="list web-access requests waiting for you")
    a = sub.add_parser("approve", help="approve a web-access request (default: 24 hours)")
    a.add_argument("id")
    a.add_argument("--hours", type=float)
    a.add_argument("--forever", action="store_true")
    d = sub.add_parser("deny", help="deny a web-access request")
    d.add_argument("id")
    al = sub.add_parser("allow", help="pre-approve a domain")
    al.add_argument("domain")
    al.add_argument("--hours", type=float)
    al.add_argument("--forever", action="store_true")
    rv = sub.add_parser("revoke", help="remove an approved domain right now")
    rv.add_argument("domain")
    sub.add_parser("allowed", help="list approved domains")
    lg = sub.add_parser("log", help="what the AI asked for and read")
    lg.add_argument("-n", type=int, default=30)

    sub.add_parser("hook", help="Claude Code Stop-hook entry point (reads JSON on stdin)")
    sub.add_parser("hook-config", help="print the Claude Code settings snippet for automatic saving")
    sub.add_parser("serve", help="run the MCP server (stdio)")
    ch = sub.add_parser("chat", help="chat with GPT or Claude using their APIs")
    ch.add_argument("provider", choices=("gpt", "claude"))

    args = p.parse_args(argv)
    hours = lambda: 0 if getattr(args, "forever", False) else getattr(args, "hours", None)  # noqa: E731

    try:
        if args.cmd == "save":
            res = store.save_chat(args.name, [{"role": args.role, "content": sys.stdin.read()}],
                                  chat_id=args.chat_id, project=args.project, tags=args.tag, thread=args.thread)
            print(f"Saved to thread '{res['thread']}' part {res['part']}  redacted={res['redacted'] or 'nothing'}")
            if res.get("warning"):
                print("WARNING:", res["warning"])
        elif args.cmd == "search":
            hits = store.search(args.query, args.budget, project=args.project, thread=args.thread)
            if not hits:
                print("No matches.")
            for h in hits:
                tag = " (summary)" if h["kind"] == "summary" else ""
                print(f"--- [{h['thread']} / part {h['part']}{tag}]\n**{h['role']}:** {h['text']}\n")
        elif args.cmd == "resume":
            res = store.resume(args.name, args.budget)
            print("Parts:", ", ".join(f"{x['part']}={x['chat']}" for x in res["parts"]))
            for m in res["messages"]:
                print(f"\n[part {m['part']}] **{m['role']}:** {m['text']}")
        elif args.cmd == "list":
            ts = store.list_threads()
            for t in ts:
                extra = f"  project={t['project']}" if t["project"] else ""
                print(f"{t['thread']}  parts={t['parts']}  {t['kb']} KB{extra}")
            if not ts:
                print("(no chats yet)")
        elif args.cmd == "show":
            print(store.read_chat(args.name))
        elif args.cmd == "import":
            res = importer.import_export(args.path)
            print(f"Imported {res['chats']} chats ({res['messages']} messages), skipped {res['skipped']} already imported. "
                  f"Redacted: {res['redacted'] or 'nothing'}")
        elif args.cmd == "reindex":
            print(f"Reindexed {store.reindex()} threads")
        elif args.cmd == "link":
            print(f"Merged into thread '{store.merge_threads(args.src, args.to)}'")
        elif args.cmd == "archive":
            print(f"Archived '{store.archive(args.name)}' (kept on disk in archive/, removed from search)")
        elif args.cmd == "unarchive":
            print(f"Restored '{store.unarchive(args.name)}'")
        elif args.cmd == "usage":
            u = store.usage()
            for t in u["threads"][:20]:
                print(f"{t['kb']:>9} KB  {t['thread']}  (parts={t['parts']})")
            print(f"\nTotal chats: {u['total_kb']} KB, search index: {u['index_kb']} KB"
                  + (f", cap: {u['cap_mb']} MB" if u["cap_mb"] else ""))
        elif args.cmd == "pending":
            pend = approval.pending()
            for rid, x in pend.items():
                print(f"{rid}  {x['domain']}  reason: {x['reason'] or 'n/a'}")
            if not pend:
                print("(nothing waiting)")
        elif args.cmd == "approve":
            print(f"Approved: {approval.approve(args.id, hours())}")
        elif args.cmd == "deny":
            approval.deny(args.id)
            print("Denied.")
        elif args.cmd == "allow":
            approval.allow_domain(args.domain, hours())
            print(f"Allowed: {args.domain}")
        elif args.cmd == "revoke":
            approval.revoke(args.domain)
            print(f"Revoked: {args.domain}")
        elif args.cmd == "allowed":
            rows = approval.allowed()
            print("\n".join(f"{d}  ({e})" for d, e in rows) or "(none)")
        elif args.cmd == "log":
            for e in approval.read_log(args.n):
                print(json.dumps(e, ensure_ascii=False))
        elif args.cmd == "hook":
            hook.safe_run(sys.stdin.read())
        elif args.cmd == "hook-config":
            print(json.dumps(hook.SETTINGS_SNIPPET, indent=2))
            print("\nMerge this into ~/.claude/settings.json (user-wide) or .claude/settings.json (one project).",
                  file=sys.stderr)
        elif args.cmd == "serve":
            from .server import main as serve
            serve()
        elif args.cmd == "chat":
            providers.run_chat(args.provider)
    except (FileNotFoundError, KeyError, FileExistsError, RuntimeError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
