# KeepSafe-Chat

**Keep your chats memorable. Keep your data secure.**

[![tests](https://github.com/tradegic-death-06/KeepSafe-Chat/actions/workflows/tests.yml/badge.svg)](https://github.com/tradegic-death-06/KeepSafe-Chat/actions/workflows/tests.yml)

Most AI agents don't remember your conversation. They keep a short summary note and rebuild answers from that, so you end up explaining everything again.

KeepSafe-Chat is a small, free, local memory for AI agents. It saves your chats **word for word** in plain Markdown files, finds the relevant bits when the AI needs them, and removes secrets before anything touches your disk.

![Before and after](docs/before-after.svg)

## Why this is different

| | Summary memory | KeepSafe-Chat |
|---|---|---|
| What is stored | A short note written by the AI | **Your exact words**, in `chats/<thread>.md` |
| Cost | Often tied to cloud or paid plans | **Free**, local SQLite, no API key, no server |
| Privacy | Depends on the provider | **Local only**, secrets redacted before saving |
| Limit reached, new chat | Starts from a lossy summary | **Whole conversation stays one thread**, exact words recoverable |
| Old chats | Start from zero | **Import your ChatGPT / Claude export** |
| Saving | Manual | **Automatic** (Claude Code hook, MCP instructions) |
| Web access | The AI just fetches | **You approve each site**, it expires, it is logged |

## Install

```bash
pip install git+https://github.com/tradegic-death-06/KeepSafe-Chat
```

Requires Python 3.10+. Your data lives in `~/.keepsafe-chat` (change with the `KEEPSAFE_HOME` environment variable). Nothing is ever uploaded anywhere, so a million users cost the project zero storage.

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

Tools the agent gets: `save_chat`, `search_memory`, `resume_thread`, `list_threads`, `read_chat`, `request_web_access`, `fetch_approved_url`. The server also sends the model short instructions on when to use them.

## Automatic saving

| Where you chat | How saving works |
|---|---|
| **Claude Code** | Install the hook once: run `keepsafe hook-config`, merge the printed JSON into `~/.claude/settings.json`. After every reply, only the *new* text is saved (no tool output, no hidden reasoning), redacted first. |
| **Any MCP client** | The server instructs the model to call `save_chat` after each exchange and `resume_thread` at the start. This depends on the model following instructions, so it is not 100% reliable. |
| **ChatGPT / Claude.ai websites** | These sites cannot run local hooks. Use `keepsafe import` on your data export (see below). |

## Limit reached? New chat "Title (1)"?

Some AIs, when a chat gets too long, open a new chat called `Title (1)` that continues from a *summary*. KeepSafe-Chat treats that as **one conversation**:

![Threads](docs/threads.svg)

- Chats named `Title`, `Title (1)`, `Title [2]`, `Title - continued` or `Title part 3` become **parts of one thread** (one `.md` file).
- Carried-over summaries are saved with role `summary`. They are kept, but **ranked below your real words**.
- `resume_thread` gives the AI the newest exact words of the whole thread, oldest first, within a token budget.
- Two different chats that merely share a title (like many "New chat") stay **separate** when they have different chat IDs.
- Wrong guess? `keepsafe link "Other chat" --to "Trip Plan"` merges two threads, keeping every word.

![Terminal demo](docs/terminal-demo.svg)

## Many chats

```bash
keepsafe save "chat name" --project myapp --tag work   # stdin -> verbatim, redacted
keepsafe search "Rust seekhna" --budget 1500           # exact snippets, max ~1500 tokens
keepsafe search "login" --project myapp                # only one project
keepsafe resume "Trip Plan"                            # newest exact words of the thread
keepsafe list                                          # threads, parts, size
keepsafe usage                                         # what uses your disk
keepsafe archive "old chat"                            # out of search, still on disk
keepsafe unarchive "old chat"
keepsafe reindex                                       # rebuild search from the .md files
```

Search ranks by relevance with a small boost for recent threads. Set `KEEPSAFE_MAX_MB` to get a warning when your memory grows past a size.

### Chat with GPT or Claude

KeepSafe-Chat can also send prompts to the OpenAI and Anthropic APIs. Set the
API key for the provider you want, then start a chat:

```bash
export OPENAI_API_KEY="your-openai-api-key"
keepsafe chat gpt

export ANTHROPIC_API_KEY="your-anthropic-api-key"
keepsafe chat claude
```

Type `/exit` to end the chat. The conversation stays in process memory and is
not written to KeepSafe-Chat's local memory. GPT requests set `store: false`;
OpenAI API data and Anthropic API data are not used to train models by default
under their API data policies. Prompts are still sent to the chosen provider
for inference and may be retained under that provider's abuse-monitoring
policies; this is not a zero-retention or offline mode. Set
`KEEPSAFE_OPENAI_MODEL` or `KEEPSAFE_ANTHROPIC_MODEL` to override the default
models.

### Bring your old chats

Export your data from ChatGPT or Claude, then:

```bash
keepsafe import ~/Downloads/export.zip
```

Every conversation becomes readable Markdown, `Title` and `Title (1)` are joined in the right order, and importing the same file twice does not create duplicates.

## Web access gate

![Architecture](docs/architecture.svg)

When an AI wants to read a website, it can only **ask**. There is no approve tool for the AI, only for you:

1. The agent calls `request_web_access(url, reason)`.
2. You run `keepsafe pending`, then `keepsafe approve <id>` (24 hours by default, `--hours N` or `--forever` to change) or `keepsafe deny <id>`.
3. `fetch_approved_url` can now read that domain until the approval expires. `keepsafe revoke <domain>` stops it immediately.
4. `keepsafe log` shows what the AI asked for and read.
5. Page text is returned wrapped as **UNTRUSTED web content** with a random marker, so the model treats it as data, not instructions.

![Web gate demo](docs/terminal-web.svg)

Extra guards:

- **No data smuggling in URLs.** Query strings, fragments, embedded credentials, odd ports, very long URLs and URLs containing secrets or emails are refused (`KEEPSAFE_ALLOW_QUERY=1` relaxes only the query rule).
- **No local network access.** Private, loopback and link-local addresses are refused. DNS is resolved once and that exact IP is used (no DNS rebinding).
- **Redirects are not followed**, size is capped at 200 KB, only text-like content is returned.
- Want a phone push for each request? Set `KEEPSAFE_NTFY_URL` to an [ntfy](https://ntfy.sh) topic URL.

**This does not bypass bot protection.** Requests use an honest User-Agent, and if a site blocks them (403/429), KeepSafe-Chat reports it and stops. Whether a site allows AI agents is the site owner's decision.

## Privacy

Before saving (including chat titles), these become `[REDACTED:...]`: API keys and tokens (GitHub, OpenAI-style, AWS, Google, Slack), JWTs, bearer tokens, private key blocks, `password:` / `secret:` / `token:` values, emails, phone numbers and card numbers (Luhn-checked).

## Honest limitations

- **Redaction is pattern-based and best effort.** It will miss some secrets and may hide harmless text. Not a guarantee.
- **Files are not encrypted at rest yet.** Use full-disk encryption, and do not put your memory folder inside a public git repo. Encryption is on the roadmap.
- **What the AI sees leaves your device.** Snippets you give a cloud AI go to that provider. KeepSafe-Chat cannot change that.
- **A wrongly approved website is still your decision.** The gate limits damage (expiry, log, URL rules, untrusted marking) but cannot make a bad site safe, and prompt injection cannot be fully prevented by anyone.
- **The web gate is cooperative.** It controls the tools provided here, not other tools your agent may have.
- **Automatic saving of websites like ChatGPT or Claude.ai is not possible** (no hooks there). Use export import.
- **The Claude Code hook** follows the documented hook and transcript format and is tested on simulated transcripts. Claude Code may change its format; open an issue if saving stops.
- **Title matching is a heuristic.** `Title (1)` is assumed to continue `Title`. A real chat literally named like that would be merged; use `keepsafe link` / `--thread` to correct.
- **Search is keyword based (SQLite FTS5)**, not semantic. "dog" will not find "puppy".
- **Export formats can change.** The importers follow the current ChatGPT and Claude export layouts.

## Roadmap

- [ ] Encryption at rest
- [ ] Optional semantic search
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
