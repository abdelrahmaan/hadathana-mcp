# hadathna MCP evals

Twenty-one Arabic questions a user would ask over al-Bukhari, and a second set of
thirty-one over the nine books, run against the branch's MCP server with a fixed
model, scored by code. The point is to measure the tool descriptions and the tool
boundaries — not to test the API again (the tests do that) and not to judge style.

- `tasks.jsonl` — 21 tasks over `/api/v3` (al-Bukhari), 11 of them needing two or
  more tool calls.
- `tasks_nine.jsonl` — 31 tasks over `/api/v4` (the nine books); its first line is
  the build pin. Read «Nine mode» below before running it.
- `check.py` — normalization, the typed checks, `score()`, and the API
  prechecks that prove every expected value.
- `run.py` — prechecks the API, then runs `claude -p` task by task, with this
  checkout's `hadathana-mcp` as the only MCP server.
- `results/` — written by `run.py` at run time; keep it out of commits.

Each line of a task file has `id`, `prompt`, `expect`, `covers` and `notes`.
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
| `citations` | every listed citation string appears after `normalize_for_search()` — nine set only |
| `no_urls` | the answer holds no URL at all — nine set only |
| `no_grade_terms` | no grading word (`صحيح`, `حسن`, `ضعيف`, `موضوع`, …) is used as a verdict; the nine collection names are stripped first, so «صحيح البخاري» and «صحيح مسلم» are books, not grades — nine set only |

`numbers`, `count` and `narrator_id` are read from the answer with URLs removed,
so a number inside `.../matn_bukhari/3` is not mistaken for an answer. Arabic-Indic
(٠-٩) and Persian (۰-۹) digits become ASCII first. A task passes only when all
of its checks pass. `notes` holds the exact `GET` that proves the expected
answer, and `check.py` re-runs those GETs before a run starts. The three
nine-only checks are refused in `tasks.jsonl`, and the al-Bukhari tools are
refused in `tasks_nine.jsonl`.

## Start the local API

The evals read a local copy of the Hadathna API with the full Bukhari data, on
`http://localhost:8011` by default. The nine set reads a second local API on
`http://localhost:8013` (the Gold build it is pinned to; see «Nine mode»). The
prechecks refuse any host other than `localhost`, `127.0.0.1` or `::1`, so a
precheck can never reach prod, and the expected answers were derived from that
local data.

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

- `--corpus bukhari|nine` — which server mode and task set: `bukhari` (default) over
  `/api/v3`, or `nine` over `/api/v4`.
- `--model` — fixed model alias, default `sonnet` (the current Sonnet alias).
- `--timeout` — per-task timeout in seconds, default 180.
- `--api-url` — another local API, for the server and the prechecks (default
  `http://localhost:8011` for bukhari, `http://localhost:8013` for nine).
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

## Nine mode

`--corpus nine` runs `tasks_nine.jsonl` over `/api/v4` with `HADATHNA_CORPUS=nine`
in the MCP server's environment, against a local API on `http://localhost:8013` by
default. Its expected values were derived from the live Gold build
`HadithJamiV1_20261211d`.

```bash
# 1. Prove the build and every task. Prints every command; never calls Claude.
python3 evals/run.py --corpus nine --dry-run

# 2. One task, to see the shape of a run.
python3 evals/run.py --corpus nine --only malik-ambiguous-number

# 3. All 31, one at a time.
python3 evals/run.py --corpus nine
```

**The build pin.** The first line of `tasks_nine.jsonl` is
`{"type": "build", "build_id": …}` — the one place the pin lives. Before any task,
dry or real, `run.py` reads `GET /api/v4/collections` and refuses to start when its
`build_id` is not that id: values derived from one build are not evidence for
another. `load_task_set` skips that line; the tasks are the lines after it.

**The new checks.** `citations`, `no_urls` and `no_grade_terms` (in the table
above) replace `urls` for this set: the nine books carry no reader page, so a
hadith is cited by the data's own citation line, word for word, and never by a URL.
`no_grade_terms` was used by the two grade tasks while no tool returned a judgment
(until 2026-12-29); they now ask for get_judgments and the scholars it names. Its words are
`check.GRADE_TERMS`, and the names it strips first are `check.NINE_COLLECTION_NAMES`.

**Rate limits.** `/api/v4/hadiths` and `/api/v4/quotes/verify` carry 60 calls a
minute shared between all readers, 20 of them per reader, so the prechecks wait a
reported `429` out once instead of reading it as a data mismatch.

**What Gold changed in the old 21.** Two tasks are gone and several are re-derived,
each because the data moved:

- the two `list_topics` tasks: Gold phase 1 has no topics (spec 012 §Non-goals);
- `book-count` is the kitab filter task: `كتاب الصوم` in al-Bukhari answers 116;
- `hadith-topic` now asks the kitab and bab the data prints;
- `duplicate-221-and-4952` and `hadith-5472-two-entries`: Gold gives 221, 4952 and
  5472 one unit each, and Bukhari 22 carries three, so the first moved to 22 and the
  second became «the same number in two books» — the lesson the v3 task taught is
  the numbering, not that one number repeats;
- narrator ids and counts are re-derived: n:5931, 192 teachers, 3060 hadiths, 301
  students.

**Decision rule** (written before the first run of this set):

- **25/31 or more** (80.6%) — keep the tool descriptions as they are.
- **16 to 24** — rework the descriptions.
- **under 16** — the tool boundaries are wrong, not the wording.
- **A delta under 3 tasks between two runs is noise.** Do not act on 24 vs 25.

One nine-mode run is 31 tasks on the Max-plan quota; like the al-Bukhari run, do
not put it in CI and do not re-run it for a cosmetic description change.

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
`hadathana-mcp` version from `uv.lock`, the API URL, `corpus` (`bukhari` or
`nine`), `build_id` (null for bukhari, the pinned Gold build for nine) and the
command shape), then one record per task with `checks`, `failed_checks`, `final_text`,
`tool_calls`, `usage` and `error`, then a summary line. `final_text` is kept so
a human can catch a value the typed checks cannot, such as an invented rank.

## Decision rule (al-Bukhari)

Written before the first run, so the number cannot be read to fit a story:

- **17/21 or more** — keep the tool descriptions as they are.
- **11 to 16** — rework the descriptions.
- **under 11** — the tool boundaries are wrong, not the wording.
- **A delta under 3 tasks between two runs is noise.** Do not act on 16 vs 17.

One run is 21 tasks on the Max-plan quota. Do not run it in CI, and do not
re-run after a cosmetic description change: the plan deliberately spends one
re-run on W1 and W2 together rather than one per change.
