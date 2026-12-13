#!/usr/bin/env python3
"""Run the hadathna MCP eval tasks with `claude -p`, one at a time.

Every task starts in a fresh empty temporary directory with only the branch's
MCP server loaded (`--strict-mcp-config`). Only ``mcp__hadathna__*`` tools are
allowed; WebSearch, WebFetch, Bash, Read (and the other file tools) are denied.
The local API is pre-checked before any quota is spent.

Two corpora: ``--corpus bukhari`` (the default, 21 tasks over /api/v3) and
``--corpus nine`` (tasks_nine.jsonl over /api/v4, HADATHNA_CORPUS=nine, pinned to
the Gold build its first line names).

Usage:
    python evals/run.py --dry-run
    python evals/run.py --corpus nine --dry-run
    python evals/run.py --only duplicate-221-and-4952
    python evals/run.py --corpus nine --model sonnet --timeout 180

This script never calls `claude -p` in --dry-run mode.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
MCP_DIR = HERE.parent
DEFAULT_API_URL = "http://localhost:8011"
RESULTS_DIR = HERE / "results"
UV_LOCK = MCP_DIR / "uv.lock"

# One task file and one default API per corpus. The nine set is pinned to a Gold
# build; check.precheck_build refuses a run whose /api/v4/collections disagrees.
TASK_FILES = {
    "bukhari": HERE / "tasks.jsonl",
    "nine": HERE / "tasks_nine.jsonl",
}
API_URLS = {
    "bukhari": DEFAULT_API_URL,
    "nine": "http://localhost:8013",
}
CORPORA = tuple(TASK_FILES)

TOOL_PREFIX = "mcp__hadathna__"
DENIED_TOOLS = (
    "WebSearch",
    "WebFetch",
    "Bash",
    "Read",
    "Write",
    "Edit",
    "Glob",
    "Grep",
    "NotebookEdit",
    "Task",
)
REQUIRED_FLAGS = (
    ("-p / --print", "--print"),
    ("--output-format", "--output-format"),
    ("--verbose", "--verbose"),
    ("--mcp-config", "--mcp-config"),
    ("--strict-mcp-config", "--strict-mcp-config"),
    ("--model", "--model"),
    ("--allowedTools", "--allowedTools"),
    ("--disallowedTools", "--disallowedTools"),
    ("--permission-mode", "--permission-mode"),
)
USAGE_KEYS = (
    "input_tokens",
    "output_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
)


def _load_check_module() -> Any:
    """Load check.py by path, so this file works as a script and in tests."""
    path = HERE / "check.py"
    spec = importlib.util.spec_from_file_location("evals_check", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


check = _load_check_module()


# --- versions and the CLI contract -----------------------------------------


def _git_sha() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=str(MCP_DIR),
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _claude_version(claude: str) -> str:
    try:
        return subprocess.check_output(
            [claude, "--version"],
            text=True,
            stderr=subprocess.STDOUT,
            timeout=30,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _mcp_version() -> str:
    """hadathana-mcp's version from uv.lock, without a TOML dependency."""
    try:
        text = UV_LOCK.read_text(encoding="utf-8")
    except OSError:
        return "unknown"
    try:
        import tomllib  # Python 3.11+
    except ImportError:
        pattern = re.compile(
            r'\[\[package\]\]\s*\nname = "hadathana-mcp"\s*\nversion = "([^"]+)"'
        )
        match = pattern.search(text)
        return match.group(1) if match else "unknown"
    data = tomllib.loads(text)
    for package in data.get("package", []):
        if package.get("name") == "hadathana-mcp":
            return str(package.get("version", "unknown"))
    return "unknown"


def _verify_cli(claude: str) -> dict[str, bool]:
    """Refuse to build a command with a flag this `claude` does not list."""
    try:
        help_text = subprocess.check_output(
            [claude, "--help"],
            text=True,
            stderr=subprocess.STDOUT,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise SystemExit(f"cannot run `{claude} --help`: {error}") from error

    missing = [label for label, flag in REQUIRED_FLAGS if flag not in help_text]
    if missing:
        raise SystemExit(
            f"`{claude} --help` does not list: {', '.join(missing)}. "
            "Refusing to build a command with an unverified flag."
        )
    if "dontAsk" not in help_text:
        raise SystemExit(
            f"`{claude} --help` does not list the dontAsk permission mode; "
            "the eval cannot restrict the tool list."
        )
    return {
        "max_turns": "--max-turns" in help_text,
        "no_session_persistence": "--no-session-persistence" in help_text,
    }


def mcp_config(api_url: str, corpus: str = "bukhari") -> str:
    """The one MCP server Claude sees: this checkout's server, reading api_url."""
    env = {"HADATHNA_API_URL": api_url}
    if corpus == "nine":
        env["HADATHNA_CORPUS"] = "nine"
    server = {
        "command": "uv",
        "args": ["run", "--directory", str(MCP_DIR), "hadathana-mcp"],
        "env": env,
    }
    return json.dumps({"mcpServers": {"hadathna": server}})


def build_command(
    claude: str,
    prompt: str,
    model: str,
    flags: dict[str, bool],
    api_url: str,
    corpus: str = "bukhari",
) -> list[str]:
    """The one `claude -p` command shape every task uses."""
    command = [
        claude,
        "-p",
        prompt,
        "--output-format",
        "stream-json",
        "--verbose",
        "--mcp-config",
        mcp_config(api_url, corpus),
        "--strict-mcp-config",
        "--model",
        model,
        "--allowedTools",
        "mcp__hadathna__*",
        "--disallowedTools",
        *DENIED_TOOLS,
        "--permission-mode",
        "dontAsk",
    ]
    if flags.get("max_turns"):
        command.extend(["--max-turns", "15"])
    if flags.get("no_session_persistence"):
        command.append("--no-session-persistence")
    return command


# --- stream-json -----------------------------------------------------------


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def _content_bytes(content: Any) -> int:
    """The bytes of one tool_result payload, as UTF-8 JSON."""
    if content is None:
        return 0
    if isinstance(content, str):
        return len(content.encode("utf-8"))
    return len(json.dumps(content, ensure_ascii=False).encode("utf-8"))


def _add_usage(total: dict[str, int], usage: dict[str, Any]) -> None:
    for key in USAGE_KEYS:
        value = usage.get(key)
        if isinstance(value, int):
            total[key] = total.get(key, 0) + value


def _total_input_tokens(usage: dict[str, int]) -> int:
    return sum(
        usage.get(key, 0)
        for key in (
            "input_tokens",
            "cache_creation_input_tokens",
            "cache_read_input_tokens",
        )
    )


def parse_stream(lines: list[str]) -> dict[str, Any]:
    """Parse claude's stream-json: final text, tool calls, bytes and usage."""
    final_text = ""
    assistant_text: list[str] = []
    calls: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    assistant_usage: dict[str, int] = {}
    result_usage: dict[str, int] | None = None
    result_event: dict[str, Any] | None = None
    errors: list[str] = []
    unparsed = 0

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        try:
            event = json.loads(stripped)
        except json.JSONDecodeError:
            unparsed += 1
            continue

        event_type = event.get("type")
        if event_type == "assistant":
            message = event.get("message") or {}
            for block in message.get("content") or []:
                if block.get("type") == "text":
                    assistant_text.append(block.get("text", ""))
                elif block.get("type") == "tool_use":
                    call = {
                        "id": block.get("id"),
                        "name": block.get("name", ""),
                        "input": block.get("input") or {},
                        "bytes": 0,
                        "is_error": None,
                    }
                    calls.append(call)
                    if call["id"]:
                        by_id[call["id"]] = call
            if isinstance(message.get("usage"), dict):
                _add_usage(assistant_usage, message["usage"])
        elif event_type == "user":
            message = event.get("message") or {}
            for block in message.get("content") or []:
                if block.get("type") != "tool_result":
                    continue
                call = by_id.get(block.get("tool_use_id", ""))
                size = _content_bytes(block.get("content"))
                if call is not None:
                    call["bytes"] = size
                    call["is_error"] = bool(block.get("is_error"))
        elif event_type == "result":
            result_event = event
            if isinstance(event.get("result"), str):
                final_text = event["result"]
            if isinstance(event.get("usage"), dict):
                result_usage = {}
                _add_usage(result_usage, event["usage"])
            if event.get("is_error"):
                errors.append(str(event.get("subtype") or "error"))

    usage = result_usage if result_usage is not None else assistant_usage
    if not final_text:
        final_text = "\n".join(text for text in assistant_text if text).strip()
    return {
        "final_text": final_text,
        "tool_calls": calls,
        "tool_bytes": sum(call["bytes"] for call in calls),
        "usage": usage,
        "input_tokens": _total_input_tokens(usage),
        "result_subtype": (result_event or {}).get("subtype"),
        "is_error": bool((result_event or {}).get("is_error")) or bool(errors),
        "error": "; ".join(errors) or None,
        "unparsed_lines": unparsed,
    }


# --- the run ---------------------------------------------------------------


def _precheck_all(
    tasks: list[dict[str, Any]], api_url: str, corpus: str
) -> list[tuple[str, Exception]]:
    failures: list[tuple[str, Exception]] = []
    for task in tasks:
        try:
            check.precheck(task, api_url, corpus)
        except Exception as error:  # precheck is the one loud gate
            failures.append((str(task.get("id")), error))
    return failures


def _run_one(
    task: dict[str, Any],
    args: argparse.Namespace,
    flags: dict[str, bool],
) -> dict[str, Any]:
    command = build_command(
        args.claude, task["prompt"], args.model, flags, args.api_url, args.corpus
    )
    started_at = datetime.now().astimezone().isoformat(timespec="seconds")
    started = time.monotonic()
    timed_out = False
    code: int | None = None
    stdout = ""
    stderr = ""
    with tempfile.TemporaryDirectory(prefix=f"hadathna-eval-{task['id']}-") as cwd:
        try:
            completed = subprocess.run(
                command,
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=args.timeout,
                env=os.environ.copy(),
            )
            stdout = completed.stdout
            stderr = completed.stderr
            code = completed.returncode
        except subprocess.TimeoutExpired as error:
            stdout = _as_text(error.stdout)
            stderr = _as_text(error.stderr)
            timed_out = True
        except OSError as error:
            stderr = str(error)
    elapsed = time.monotonic() - started

    parsed = parse_stream(stdout.splitlines())
    checks = check.score(task, parsed["final_text"], parsed["tool_calls"])
    failed = [name for name, passed in checks.items() if not passed]
    answer_pass = all(checks.values())
    error_message = None
    if timed_out:
        error_message = f"timeout after {args.timeout}s"
    elif code not in (None, 0):
        error_message = f"claude exited {code}"
    elif parsed["error"]:
        error_message = str(parsed["error"])
    run_ok = not timed_out and code == 0 and not parsed["error"]

    return {
        "type": "task",
        "id": task["id"],
        "prompt": task["prompt"],
        "started_at": started_at,
        "duration_s": round(elapsed, 1),
        "pass": answer_pass and run_ok,
        "answer_pass": answer_pass,
        "checks": checks,
        "failed_checks": failed,
        "final_text": parsed["final_text"],
        "tool_calls": parsed["tool_calls"],
        "tool_bytes": parsed["tool_bytes"],
        "usage": parsed["usage"],
        "input_tokens": parsed["input_tokens"],
        "result_subtype": parsed["result_subtype"],
        "unparsed_lines": parsed["unparsed_lines"],
        "exit_code": code,
        "error": error_message,
        "stderr": stderr.strip()[-4000:],
    }


def _short_tool(name: str) -> str:
    return name[len(TOOL_PREFIX) :] if name.startswith(TOOL_PREFIX) else name


def _print_table_header() -> None:
    print(
        f"{'id':<26} {'pass':<5} {'failed checks':<24} "
        f"{'tool calls':<48} {'tool bytes':>10} {'input tokens':>12}"
    )


def _print_row(record: dict[str, Any]) -> None:
    tools = ",".join(_short_tool(call.get("name", "")) for call in record["tool_calls"])
    failed = ",".join(record["failed_checks"]) or "-"
    print(
        f"{record['id']:<26} {'PASS' if record['pass'] else 'FAIL':<5} "
        f"{failed:<24} {tools:<48} {record['tool_bytes']:>10} "
        f"{record['input_tokens']:>12}"
    )
    if record.get("error"):
        print(f"{'':<26} error: {record['error']}")


def run(args: argparse.Namespace) -> int:
    corpus = args.corpus
    task_file = TASK_FILES[corpus]
    build_header, tasks = check.load_task_set(task_file)
    try:
        check.validate_tasks(tasks, corpus)
    except ValueError as error:
        print(f"{task_file.name}: {error}", file=sys.stderr)
        return 2

    if args.only:
        selected = [task for task in tasks if task["id"] == args.only]
        if not selected:
            print(
                f"no task with id {args.only!r}; ids: "
                + ", ".join(task["id"] for task in tasks),
                file=sys.stderr,
            )
            return 2
    else:
        selected = tasks

    api_url = args.api_url

    flags = _verify_cli(args.claude)
    sha = _git_sha()
    claude_version = _claude_version(args.claude)
    mcp_version = _mcp_version()

    print(f"git: {sha}")
    print(f"claude: {claude_version}")
    print(f"model: {args.model}")
    print(f"hadathana-mcp: {mcp_version} (uv.lock)")
    print(f"api: {api_url}")
    if corpus == "nine":
        print(f"corpus: {corpus} (HADATHNA_CORPUS=nine; {task_file.name})")
        print(f"build pin: {build_header.get('build_id', '')}")
    print(
        "flags: verified in `claude --help`; "
        f"--max-turns {'present (15)' if flags['max_turns'] else 'absent (timeout only)'}"
    )
    print()

    def check_build() -> str:
        """The pinned build, or PrecheckError; run before any task, dry or real."""
        if corpus != "nine":
            return ""
        return check.precheck_build(api_url, str(build_header.get("build_id") or ""))

    if args.dry_run:
        failures = 0
        try:
            build_id = check_build()
            if corpus == "nine":
                print(f"build: {build_id}: precheck OK")
        except Exception as error:
            failures += 1
            build_id = ""
            print(f"build pin: precheck FAILED: {error}")
        for index, task in enumerate(selected, start=1):
            try:
                check.precheck(task, api_url, corpus)
                status = "OK"
            except Exception as error:
                failures += 1
                status = f"FAILED: {error}"
            print(f"[{index:02d}/{len(selected):02d}] {task['id']}: precheck {status}")
            command = build_command(
                args.claude, task["prompt"], args.model, flags, args.api_url, corpus
            )
            print("  cwd: <fresh empty temporary directory>")
            print(f"  {shlex.join(command)}")
        print()
        if failures:
            print(
                f"dry run: {failures} precheck(s) failed; claude was not called",
                file=sys.stderr,
            )
            return 1
        print("dry run: all prechecks passed; claude was not called")
        return 0

    try:
        build_id = check_build()
    except Exception as error:
        print(f"build pin: precheck FAILED: {error}", file=sys.stderr)
        print("aborting before any claude call: the build is not the pinned one", file=sys.stderr)
        return 1

    failures = _precheck_all(selected, api_url, corpus)
    if failures:
        for task_id, error in failures:
            print(f"{task_id}: precheck FAILED: {error}", file=sys.stderr)
        print(
            f"aborting before any claude call: the API data and {task_file.name} disagree",
            file=sys.stderr,
        )
        return 1

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = date.today().isoformat()
    short_sha = sha[:7] if sha != "unknown" else "local"
    results_path = RESULTS_DIR / f"{stamp}-{short_sha}.jsonl"
    header = {
        "type": "header",
        "date": datetime.now().astimezone().isoformat(timespec="seconds"),
        "git_sha": sha,
        "claude_version": claude_version,
        "model": args.model,
        "mcp_version": mcp_version,
        "api_url": api_url,
        "corpus": corpus,
        "build_id": build_id or None,
        "timeout_s": args.timeout,
        "only": args.only,
        "max_turns": 15 if flags["max_turns"] else None,
        "disallowed_tools": list(DENIED_TOOLS),
        "command": build_command(
            args.claude, "<prompt>", args.model, flags, api_url, corpus
        ),
    }

    records: list[dict[str, Any]] = []
    _print_table_header()
    with results_path.open("a", encoding="utf-8") as sink:
        sink.write(json.dumps(header, ensure_ascii=False) + "\n")
        for task in selected:
            record = _run_one(task, args, flags)
            records.append(record)
            _print_row(record)
            sink.write(json.dumps(record, ensure_ascii=False) + "\n")
            sink.flush()
        passed = sum(record["pass"] for record in records)
        summary = {
            "type": "summary",
            "passed": passed,
            "total": len(records),
            "results_file": str(results_path),
        }
        sink.write(json.dumps(summary, ensure_ascii=False) + "\n")

    passed = sum(record["pass"] for record in records)
    print()
    print(f"{passed}/{len(records)} passed")
    print(f"results: {results_path}")
    return 0 if passed == len(records) else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the hadathna MCP eval tasks with claude -p, one at a time."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="run the prechecks and print every command; never call claude -p",
    )
    parser.add_argument(
        "--only",
        metavar="ID",
        help="run one task by id",
    )
    parser.add_argument(
        "--model",
        default="sonnet",
        help="the fixed model alias (default: the current Sonnet alias)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=180,
        help="per-task timeout in seconds (default: 180)",
    )
    parser.add_argument(
        "--corpus",
        choices=CORPORA,
        default="bukhari",
        help=(
            "the server mode and task set: bukhari (default, /api/v3) or nine "
            "(/api/v4, tasks_nine.jsonl, pinned to a Gold build)"
        ),
    )
    parser.add_argument(
        "--api-url",
        default=None,
        help=(
            "local API the server and the prechecks read (default: "
            f"{DEFAULT_API_URL} for bukhari, {API_URLS['nine']} for nine)"
        ),
    )
    parser.add_argument(
        "--claude",
        default="claude",
        help="the claude binary (default: claude)",
    )
    args = parser.parse_args(argv)
    if args.timeout < 1:
        parser.error("--timeout must be at least 1 second")
    if args.api_url is None:
        args.api_url = API_URLS[args.corpus]
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
