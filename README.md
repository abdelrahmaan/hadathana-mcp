# hadathna-mcp

An MCP server over Sahih al-Bukhari: its hadiths, their chains of narrators, and the
narrators' biographies. Any MCP client (Claude, Codex, Cursor, VS Code, your own agent)
can ask it questions, and the model answers with hadith numbers it can cite.

It reads the public Hadathna API (`https://api.hadathana.app`). No key, no account.

<!-- mcp-name: io.github.abdelrahmaan/hadathna-mcp -->

## Tools

| Tool | What it does |
|---|---|
| `search_hadiths` | Search by words in the text, narrator, book or topic |
| `get_hadith` | The whole entry for a hadith number: sanad, matn, tawabi, chains |
| `search_narrators` | Find a narrator's `narrator_id` by name |
| `get_narrator` | Name, rank, hadith count, top teachers and students |
| `get_narrator_biography` | What the classical tarajim books say, source by source |
| `list_topics` | The topics hadiths are tagged with |

All tools are read-only. Inputs are Arabic; diacritics and hamza forms do not matter.

The evals in `evals/` score 20 Arabic questions end to end — the answer, the tools called and
the bytes those tools returned — without an LLM judge; `evals/README.md` shows how to run them.

## Install

It needs [uv](https://docs.astral.sh/uv/). `uvx` downloads and runs the one version you pin.

**Claude Code**

```bash
claude mcp add hadathna -- uvx hadathna-mcp@0.1.0
```

**Claude Desktop, Cursor, VS Code** (the `mcpServers` block of the client's config)

```json
{
  "mcpServers": {
    "hadathna": { "command": "uvx", "args": ["hadathna-mcp@0.1.0"] }
  }
}
```

**Codex** (`~/.codex/config.toml`)

```toml
[mcp_servers.hadathna]
command = "uvx"
args = ["hadathna-mcp@0.1.0"]
```

Then ask, for example: «ما هو حديث بدء الوحي؟» or «من هو أبو هريرة؟».

## Settings

| Variable | Default | Use |
|---|---|---|
| `HADATHNA_API_URL` | `https://api.hadathana.app` | Point at another copy of the API, such as a local one |

## What it sends

Each call to the API carries two headers, `User-Agent: hadathna-mcp/<version>` and
`X-MCP-Tool: <tool name>`, so the API can count calls per tool and version. Nothing
else is sent: not your question, not the model's text, no identifier.

## Source

[github.com/abdelrahmaan/hadathna-mcp](https://github.com/abdelrahmaan/hadathna-mcp).

## License

MIT. See [LICENSE](LICENSE).
