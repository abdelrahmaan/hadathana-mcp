# hadathna MCP evals

Twenty-one Arabic questions a user would ask, run against the branch's MCP server
with a fixed model, scored by code. The point is to measure the tool
descriptions and the tool boundaries — not to test the API again (the tests do
that) and not to judge style.

- `tasks.jsonl` — 21 tasks, 11 of them needing two or more tool calls.
- `check.py` — normalization, the typed checks, `score()`, and the API
  prechecks that prove every expected value.
- `run.py` — prechecks the API, then runs `claude -p` task by task, with this
  checkout's `hadathana-mcp` as the only MCP server.
- `results/` — written by `run.py` at run time; keep it out of commits.

Each line of `tasks.jsonl` has `id`, `prompt`, `expect`, `covers` and `notes`.
`expect` uses only these checks:

| check | what must be true |
|---|---|
| `numbers` | every listed hadith number appears as a whole token |
| `urls` | every listed URL appears (scheme, `www.` and a trailing `/` are ignored); the tasks check the site's `page_url` |
| `narrator_id` | that id appears as a whole token |
| `count` | that integer appears as a whole token |
| `says_none` | the answer says nothing was found / no rank was recorded |
| `terms` | every Arabic string appears after `normalize_for_search()` |
| `called` | every listed tool was called |
| `not_called` | none of the listed tools was called |

`numbers`, `count` and `narrator_id` are read from the answer with URLs removed,
so a number inside `.../matn_bukhari/3` is not mistaken for an answer. Arabic-Indic
(٠-٩) and Persian (۰-۹) digits become ASCII first. A task passes only when all
of its checks pass. `notes` holds the exact `GET` that proves the expected
answer, and `check.py` re-runs those GETs before a run starts.

## Start the local API

The evals read a local copy of the Hadathna API with the full Bukhari data, on
`http://localhost:8011` by default. The prechecks refuse any host other than
`localhost`, `127.0.0.1` or `::1`, so a precheck can never reach prod, and the
expected answers were derived from that local data.

Check it:

```bash
curl -s http://localhost:8011/api/v3/topics | head -c 200
```

The local biographies have no `summary`, so `scholarly_opinion` is null there.
No task asks for it.

## Run

```bash
# 1. Prove the API still matches every task. Prints every command; never calls Claude.
python3 evals/run.py --dry-run

# 2. One task, to see the shape of a run.
python3 evals/run.py --only matn-without-number

# 3. All 21, one at a time.
python3 evals/run.py
```

Options:

- `--model` — fixed model alias, default `sonnet` (the current Sonnet alias).
- `--timeout` — per-task timeout in seconds, default 180.
- `--api-url` — another local API, for the server and the prechecks (default `http://localhost:8011`).
- `--claude` — the Claude Code binary, default `claude`.
- `--only <id>` — one task by id.
- `--dry-run` — all prechecks and the exact commands, no `claude -p`.

Every task starts in a fresh empty temporary directory. `--mcp-config` loads only
this checkout's server (`uv run --directory <checkout> hadathana-mcp`), and
`--strict-mcp-config` hides every other MCP server. Only `mcp__hadathna__*` is
allowed; `WebSearch`, `WebFetch`, `Bash`, `Read`, `Write`, `Edit`, `Glob`,
`Grep`, `NotebookEdit` and `Task` are denied, and `--permission-mode dontAsk`
turns anything else into a denial instead of a prompt.

The flags in `run.py` were checked against `claude --help` (Claude Code
2.1.323): `--max-turns` does **not** exist, so the per-task timeout is the only
turn limit. `--no-session-persistence` does exist and is used. `run.py` re-runs
`claude --help` and refuses to build a command if a required flag is missing.

## Read the result

`run.py` prints one row per task and appends to
`evals/results/<date>-<git-sha>.jsonl` (one header, the task records and a summary
per run):

```text
id                         pass  failed checks            tool calls                          tool bytes  input tokens
matn-without-number        PASS  -                        search_hadiths                            1234          5678
```

- **pass** — every check in the task passed and the `claude` process finished
  cleanly (a timeout or a non-zero exit is a fail, even with a right answer).
- **failed checks** — the check names that failed, `-` when none.
- **tool calls** — tool names in call order, with the `mcp__hadathna__` prefix
  removed; the JSONL keeps the full names and every call's input.
- **tool bytes** — the UTF-8 bytes of every `tool_result` payload, summed.
- **input tokens** — `input_tokens + cache_creation_input_tokens +
  cache_read_input_tokens` from the final `result` event.

The JSONL starts with a header (git SHA, `claude --version`, model, the
`hadathana-mcp` version from `uv.lock`, the API URL and the command
shape), then one record per task with `checks`, `failed_checks`, `final_text`,
`tool_calls`, `usage` and `error`, then a summary line. `final_text` is kept so
a human can catch a value the typed checks cannot, such as an invented rank.

## Decision rule

Written before the first run, so the number cannot be read to fit a story:

- **17/21 or more** — keep the tool descriptions as they are.
- **11 to 16** — rework the descriptions.
- **under 11** — the tool boundaries are wrong, not the wording.
- **A delta under 3 tasks between two runs is noise.** Do not act on 16 vs 17.

One run is 21 tasks on the Max-plan quota. Do not run it in CI, and do not
re-run after a cosmetic description change: the plan deliberately spends one
re-run on W1 and W2 together rather than one per change.
