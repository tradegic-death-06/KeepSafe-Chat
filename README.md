# KeepSafe-Chat

**Keep your chats memorable. Keep your data secure.**

Most AI agents don't remember your conversation. They keep a short summary note and rebuild answers from that, so you end up explaining everything again.

KeepSafe-Chat is a small, free, local memory for AI agents. It saves your chats **word for word** in plain Markdown files, finds the relevant bits when the AI needs them, and removes secrets before anything touches your disk.

![Before and after](docs/before-after.svg)

## Why this is different

| | Summary memory | KeepSafe-Chat |
|---|---|---|
| What is stored | A short note written by the AI | **Your exact words**, in `chats/<chat-name>.md` |
| Cost | Often tied to cloud or paid plans | **Free**, local SQLite, no API key |
| Privacy | Depends on the provider | **Local only**, secrets redacted before saving |
| Old chats | Start from zero | **Import your ChatGPT / Claude export** |
| Web access | The AI just fetches | **You approve each site**, content marked untrusted |

## Install

```bash
pip install git+https://github.com/tradegic-death-06/KeepSafe-Chat
```

Requires Python 3.10+. Your data lives in `~/.keepsafe-chat` (change with the `KEEPSAFE_HOME` environment variable).

## Connect it to your AI (MCP)

Claude Code:

```bash
claude mcp add keepsafe -- keepsafe-mcp
```

Any other MCP client (for example Claude Desktop), add this to its config:

```json
{
  "mcpServers": {
    "keepsafe": { "command": "keepsafe-mcp" }
  }
}
```

The agent gets these tools: `save_chat`, `search_memory`, `list_chats`, `read_chat`, `request_web_access`, `fetch_approved_url`.

## Use it from the terminal

![Terminal demo](docs/terminal-demo.svg)

```bash
echo "my notes" | keepsafe save "chat-name"   # save verbatim (redacted first)
keepsafe search "Rust seekhna" --budget 1500   # exact snippets, max ~1500 tokens
keepsafe list                                  # all chats
keepsafe show "chat-name"                      # print one full chat
keepsafe import conversations.json             # ChatGPT or Claude export (.json or .zip)
keepsafe reindex                               # rebuild search from the .md files
```

### Bring your old chats

Export your data from ChatGPT or Claude, then:

```bash
keepsafe import ~/Downloads/export.zip
```

Every conversation becomes a readable `.md` file named after the chat, and becomes searchable.

## Web access gate

![Architecture](docs/architecture.svg)

When an AI wants to read a website, it can only **ask**:

1. The agent calls `request_web_access(url, reason)`.
2. You see it with `keepsafe pending` and decide: `keepsafe approve <id>` or `keepsafe deny <id>`.
3. Only then can `fetch_approved_url` read that domain.
4. The page text comes back wrapped as **UNTRUSTED web content**, so the model treats it as data and not as instructions (helps against prompt injection).

Want a phone notification? Set `KEEPSAFE_NTFY_URL` to an [ntfy](https://ntfy.sh) topic URL and you get a push message for every request.

**This does not bypass bot protection.** Requests use an honest User-Agent, and if a site blocks them (403/429), KeepSafe-Chat reports it and stops. Whether a site allows AI agents is the site owner's decision. Fetches to private or local network addresses are always refused.

## Privacy

Before saving, these are replaced with `[REDACTED:...]`: API keys and tokens (GitHub, OpenAI-style, AWS, Google, Slack), JWTs, bearer tokens, private key blocks, `password:` / `secret:` / `token:` values, emails, phone numbers and card numbers (Luhn-checked).

## Honest limitations

- **Redaction is pattern-based and best effort.** It will miss some secrets and may occasionally hide harmless text. Do not treat it as a guarantee.
- **Files are not encrypted at rest yet.** Use full-disk encryption. Encryption is on the roadmap.
- **Works with MCP-capable clients.** A plain chat website with no MCP or tool support cannot load this.
- **Search is keyword based (SQLite FTS5)**, not semantic. Searching "dog" will not find "puppy".
- **The web gate is cooperative.** It controls the tools provided here, not other tools your agent may have.
- **Export formats can change.** The importers follow the current ChatGPT and Claude export layouts; open an issue if yours fails.

## Roadmap

- [ ] Encryption at rest
- [ ] Optional semantic search
- [ ] Per-chat and per-project scopes
- [ ] Small local web page for importing and approving
- [ ] PyPI release
- [ ] Screen-recorded demo GIF

## Development

```bash
git clone https://github.com/tradegic-death-06/KeepSafe-Chat
cd KeepSafe-Chat
pip install -e ".[dev]"
pytest
```

Contributions and issues are welcome.

## License

MIT
