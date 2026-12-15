import argparse
import json
import sys

from . import approval, importer, store


def main(argv=None):
    p = argparse.ArgumentParser(prog="keepsafe", description="KeepSafe-Chat: verbatim, local, private chat memory")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("save", help="save text from stdin into a named chat")
    s.add_argument("name")
    s.add_argument("--role", default="user")
    q = sub.add_parser("search", help="search verbatim memory")
    q.add_argument("query")
    q.add_argument("--budget", type=int, default=2000, help="max tokens of snippets")
    sub.add_parser("list", help="list chats")
    sh = sub.add_parser("show", help="print a full chat")
    sh.add_argument("name")
    im = sub.add_parser("import", help="import a ChatGPT/Claude export (.json or .zip)")
    im.add_argument("path")
    sub.add_parser("reindex", help="rebuild the search index from the .md files")
    sub.add_parser("pending", help="list web-access requests waiting for you")
    a = sub.add_parser("approve", help="approve a web-access request")
    a.add_argument("id")
    d = sub.add_parser("deny", help="deny a web-access request")
    d.add_argument("id")
    al = sub.add_parser("allow", help="pre-approve a domain")
    al.add_argument("domain")
    sub.add_parser("allowed", help="list approved domains")
    sub.add_parser("serve", help="run the MCP server (stdio)")

    args = p.parse_args(argv)

    if args.cmd == "save":
        slug, red = store.save_chat(args.name, [{"role": args.role, "content": sys.stdin.read()}])
        print(f"Saved to chats/{slug}.md  redacted={red or 'nothing'}")
    elif args.cmd == "search":
        hits = store.search(args.query, args.budget)
        if not hits:
            print("No matches.")
        for h in hits:
            print(f"--- [{h['chat']}]\n{h['text']}\n")
    elif args.cmd == "list":
        print("\n".join(store.list_chats()) or "(no chats yet)")
    elif args.cmd == "show":
        print(store.read_chat(args.name))
    elif args.cmd == "import":
        r = importer.import_export(args.path)
        print(f"Imported {r['chats']} chats, {r['messages']} messages. Redacted: {r['redacted'] or 'nothing'}")
    elif args.cmd == "reindex":
        print(f"Reindexed {store.reindex()} chats")
    elif args.cmd == "pending":
        pend = approval.pending()
        if not pend:
            print("(nothing waiting)")
        for rid, r in pend.items():
            print(f"{rid}  {r['domain']}  reason: {r['reason'] or 'n/a'}")
    elif args.cmd == "approve":
        print(f"Approved: {approval.approve(args.id)}")
    elif args.cmd == "deny":
        approval.deny(args.id)
        print("Denied.")
    elif args.cmd == "allow":
        approval.allow_domain(args.domain)
        print(f"Allowed: {args.domain}")
    elif args.cmd == "allowed":
        print("\n".join(approval.allowed()) or "(none)")
    elif args.cmd == "serve":
        from .server import main as serve
        serve()


if __name__ == "__main__":
    main()
