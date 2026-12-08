# hadathana-mcp

An MCP server over Sahih al-Bukhari: its hadiths, their chains of narrators, and the
narrators' biographies. Any MCP client (Claude, Codex, Cursor, VS Code, your own agent)
can ask it questions, and the model answers with hadith numbers it can cite.

It reads the public Hadathna API (`https://api.hadathana.app`). No key, no account.

<!-- mcp-name: io.github.abdelrahmaan/hadathana-mcp -->

## Tools

| Tool | What it does |
|---|---|
| `search_hadiths` | Search by words in the text, narrator, book or topic; at most 20 entries a page, each with its `citation` and `page_url` |
| `get_hadith` | The whole entry for a hadith number: sanad, matn, tawabi, chains (each with a `summary` in words), its `citation` and its `page_url` |
| `verify_quote` | Check that quoted words occur letter for letter in a hadith's sanad or matn, in one hadith (`number`) or the whole book; each match gives the entry's own wording, the text around it, whether the sentence goes on, `citation` and `page_url` |
| `search_narrators` | Find a narrator's `narrator_id` by name; each result carries its `page_url` |
| `get_narrator` | Name, rank, hadith count, top teachers and students, each with `page_url` |
| `get_narrator_biography` | What the classical tarajim books say, source by source: each source keeps its end within a per-source limit and a total budget; `source` and `offset` read one source fully in pages |
| `list_topics` | The topics hadiths are tagged with |

All tools are read-only. Inputs are Arabic; diacritics and hamza forms do not matter.

`page_url` is the reader's page on Hadathana (`https://www.hadathana.app/hadith/<number>` or
`/narrator/<id>`), the link to cite. The source site's page is not returned.

Every hadith entry also carries `citation`, the reference in words, built only from the
entry's own book, chapter and hadith numbers (Western digits, every number listed):
«صحيح البخاري، كتاب الصوم، باب وجوب صوم رمضان، رقم (1891)». It names no edition, volume or
page. Cite a hadith with `citation` and `page_url` together.

Search results stay small: at most 20 entries per call, and a matn longer than 800
characters is cut to its first 800 with «…» and `matn_truncated: true`; `get_hadith`
returns the whole matn. Page through `search_hadiths` with `offset` and `next_offset`.

`verify_quote` takes the quoted words (`text`, 2 to 300 characters) and, optionally, a
hadith `number`. It ignores diacritics, tatweel, hamza forms, ة/ه, ى/ي, punctuation and
spacing, and matches whole words only. Without `number` it finds candidates with the phrase
search and reads up to 5 entries in full, so a call makes at most 8 API requests and
returns at most 3 matches. `found: false` means not letter for letter; for a paraphrase,
try `search_hadiths` with a shorter, exact part of the quote.

A refused argument (a number out of range, a search with nothing to filter by) comes
back as a sentence that says what to try instead, not as a validation dump.
Each chain's `summary` reads the chain in order, from al-Bukhari's teacher to the
last link, without adding a name the data does not hold.

The evals in `evals/` score 21 Arabic questions end to end — the answer, the tools called and
the bytes those tools returned — without an LLM judge; `evals/README.md` shows how to run them.

## Install

It needs [uv](https://docs.astral.sh/uv/). `uvx` downloads and runs the one version you pin.

**Claude Code**

```bash
claude mcp add hadathna -- uvx hadathana-mcp@0.2.2
```

**Claude Desktop, Cursor, VS Code** (the `mcpServers` block of the client's config)

```json
{
  "mcpServers": {
    "hadathna": { "command": "uvx", "args": ["hadathana-mcp@0.2.2"] }
  }
}
```

**Codex** (`~/.codex/config.toml`)

```toml
[mcp_servers.hadathna]
command = "uvx"
args = ["hadathana-mcp@0.2.2"]
```

Then ask, for example: «ما هو حديث بدء الوحي؟» or «من هو أبو هريرة؟».

## Settings

| Variable | Default | Use |
|---|---|---|
| `HADATHNA_API_URL` | `https://api.hadathana.app` | Point at another copy of the API, such as a local one |
| `HADATHNA_SITE_URL` | `https://www.hadathana.app` | Point `page_url` at another copy of the site |
| `HADATHNA_HTTP_HOST` | `127.0.0.1` | Address for `--http`; the container sets `0.0.0.0` |
| `HADATHNA_HTTP_PORT` | `8765` | Port for `--http`; `--port` wins over it |
| `HADATHNA_ALLOWED_HOSTS` | the package's default | Host headers `--http` accepts, comma-separated, such as `mcp.hadathana.app,mcp-dev.hadathana.app` |
| `HADATHNA_MAX_CONCURRENT` | `16` | Tool calls that may run at once; one that waits over 10 seconds for a slot is told to retry |
| `POSTHOG_PROJECT_TOKEN` | unset | Send each tool call to [PostHog MCP analytics](https://posthog.com/docs/mcp-analytics). Unset, nothing is sent |
| `POSTHOG_HOST` | `https://us.i.posthog.com` | The PostHog ingestion host for that project's region |

## Remote

`https://mcp.hadathana.app/mcp` is a hosted Streamable HTTP copy: the same seven tools, no
sign-in and no key. It is public and read-only, rate limited per client, and the
container holds no secret: it reaches the API over a private Docker network.

**claude.ai**: Customize > Connectors > Add custom connector, URL
`https://mcp.hadathana.app/mcp`, Authentication «No sign in».

**Claude Code**

```bash
claude mcp add --transport http hadathna https://mcp.hadathana.app/mcp
```

**Cursor** (the `mcpServers` block of the client's config)

```json
{
  "mcpServers": {
    "hadathna": { "url": "https://mcp.hadathana.app/mcp" }
  }
}
```

**Codex**

```bash
codex mcp add hadathna --url https://mcp.hadathana.app/mcp
```

**ChatGPT**: on Business, Enterprise and Edu plans, add it as a custom MCP server with
URL `https://mcp.hadathana.app/mcp` and **No authentication**.

The same server runs on your machine over stdio, as installed above.

## Limits

Free, no account, fair use: about 100 requests a minute and 5,000 a day per user. A
request over a limit gets HTTP 429 with `Retry-After` and a JSON-RPC error that says which
limit it hit and when it resets; the daily count resets at midnight UTC. `GET /health` is
never limited, and a wider 300-a-minute ceiling per client address sits in front of the
server for a client that opens many sessions. The hosted endpoint counts per client
address, and the shared addresses the big AI platforms call from are exempt from the
per-user counters; the 300-a-minute ceiling still applies to them.

الاستخدام مجاني وبلا حساب وباستخدام عادل: نحو 100 طلب في الدقيقة و5,000 في اليوم لكل
مستخدم. الطلب الزائد يعود بـ HTTP 429 مع `Retry-After` وخطأ JSON-RPC يقول أي حد بلغته
ومتى يُصفَّر؛ وعدّاد اليوم يُصفَّر عند منتصف الليل UTC. المسار `/health` لا يُحدّ أبدًا،
وأمام الخادم سقف أوسع عند 300 طلب في الدقيقة لكل عنوان، لحماية الخادم من فتح جلسات
كثيرة. الخادم المستضاف يعدّ لكل عنوان عميل، وعناوين المنصّات المشتركة اللي بتتصل منها
منصات مثل claude.ai وChatGPT معفاة من العدّادات، ويظل سقف الـ 300 طلب في الدقيقة عليها.

## What it sends

Each call to the API carries two headers, `User-Agent: hadathna-mcp/<version>` and
`X-MCP-Tool: <tool name>`, so the API can count calls per tool and version. Nothing
else is sent: not your question, not the model's text, no identifier.

The hosted endpoint (mcp.hadathana.app) also sends `X-MCP-Client-IP`, the address your
request reached it from, so the API counts distinct readers instead of the one container
they all arrive from. The API takes that header only from the hosted server's private
network, keeps it as a salted hash that changes every day, and stores no address. The
package run with `uvx` sends no such header: there the API sees your address directly.

The hosted endpoint also sends each tool call to PostHog (its product analytics): the
tool's name and arguments, how long it took, whether it failed and its error message, and
the client's name, version and user agent. It sends no result and no reader address. The package run with `uvx` sends nothing to PostHog unless you set
`POSTHOG_PROJECT_TOKEN` yourself.

## Source

[github.com/abdelrahmaan/hadathana-mcp](https://github.com/abdelrahmaan/hadathana-mcp).

## License

MIT. See [LICENSE](LICENSE).
