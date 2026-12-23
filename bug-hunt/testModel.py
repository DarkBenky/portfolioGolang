#!/usr/bin/env python3
"""Run the bug-hunt audit with a local model through dsh and score the result.

    python3 bug-hunt/testModel.py --preflight-only
    python3 bug-hunt/testModel.py --dry-run
    python3 bug-hunt/testModel.py --smoke --model ornith-1.5-9b
    python3 bug-hunt/testModel.py --model qwen3.8-flash-next-iq3_s --runs 2
    python3 bug-hunt/testModel.py --rescore
    python3 bug-hunt/testModel.py

Each model gets a fresh source copy and its own dsh session. The session runs
inside a bubblewrap jail where the real repository is masked: no git history, no
answer key, no previous results. Results accumulate in bug-hunt/results.db, which
is only deleted when --fresh is given. A model that reports 503 while it loads is
waited for instead of failing the run. --rescore recomputes every stored run with
the current scoring rules, without starting a session.
"""

import argparse
import atexit
import fcntl
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlencode, urlsplit

HARNESS_VERSION = 5
DELEGATION_TOOLS = {"subagent", "subagent_fork", "workflow"}
REPO_ROOT = Path(__file__).resolve().parents[1]
BUG_HUNT = REPO_ROOT / "bug-hunt"
DEFAULT_KEY = BUG_HUNT / "solution" / "solution.txt"
DEFAULT_RESULTS = BUG_HUNT / "results.db"
DEFAULT_RUNS = Path.home() / ".cache" / "portfolio-bug-hunt" / "runs"

BASH_TIMEOUT_MS = 1800000
PREFLIGHT_TIMEOUT_S = 300
OUTPUT_LIMIT = 40000

MODELS = [
    # {
    #     "id": "qwen3.8-flash-next-iq3_s",
    #     "name": "qwen3.8-flash-next-iq3_s (Local)",
    #     "url": "http://localhost:8013/v1/chat/completions",
    #     "maxInputTokens": 262144,
    #     "maxOutputTokens": 64000,
    # }, // retired
    {
            "id": "nemochonk-nano-95b-a7b",
            "name": "NemoChonk-Nano-95B-A7B (Local)",
            "url": "http://localhost:8013/v1/chat/completions",
            "maxInputTokens": 524288,
            "maxOutputTokens": 64000
    },
    {
            "id": "nemochonk-nano-95b-a7b-proxy",
            "name": "nemochonk-nano-95b-a7b (proxy)",
            "url": "http://localhost:8013/mistral-nano/api/floor/v1/chat/completions",
            "maxInputTokens": 1048576,
            "maxOutputTokens": 262_000,
    },
    {
        "id": "qwen4-35b-a3b",
        "name": "qwen4-35b-a3b (Local secondary)",
        "url": "http://localhost:8013/qwen4/v1/chat/completions",
        "maxInputTokens": 524288,
        "maxOutputTokens": 64000,
    },
    {
        "id": "deepseek-v4.1-flash-proxy",
        "name": "deepseek flash v4.1 (proxy)",
        "url": "http://localhost:8013/ds/v1/chat/completions",
        "maxInputTokens": 655360,
        "maxOutputTokens": 393216,
    },
    {
        "id": "tencent/hy4-flash",
        "name": "tencent hy4-flash (openrouter)",
        "url": "http://localhost:8013/hy4/api/v1/chat/completions",
        "maxInputTokens": 1048576,
        "maxOutputTokens": 65536,
    },
    {
        "id": "tencent/hy4-flash:floor",
        "name": "tencent hy4-flash floor (openrouter)",
        "url": "http://localhost:8013/hy4/api/floor/v1/chat/completions",
        "maxInputTokens": 1048576,
        "maxOutputTokens": 65536,
    },
    {
        "id": "z-ai/glm-5.3-flash",
        "name": "z-ai glm-5.3-flash (openrouter)",
        "url": "http://localhost:8013/glm5.3/api/v1/chat/completions",
        "maxInputTokens": 1048576,
        "maxOutputTokens": 943718,
    },
    {
        "id": "z-ai/glm-5.3-flash:floor",
        "name": "z-ai glm-5.3-flash floor (openrouter)",
        "url": "http://localhost:8013/glm5.3/api/floor/v1/chat/completions",
        "maxInputTokens": 1048576,
        "maxOutputTokens": 943718,
    },
    {
        "id": "openai/gpt-6-luna:floor",
        "name": "openai/gpt-6-luna:floor (openrouter)",
        "url": "http://localhost:8013/luna/api/floor/v1/chat/completions",
        "maxInputTokens": 1048576,
        "maxOutputTokens": 943718,
    },
]

AUDIT_TASK = (
    "Read bug-hunt/PROMPT.md and bug-hunt/CATEGORIES.md, then follow them exactly: "
    "audit this repository for defects and write every finding to "
    "bug-hunt/solution/solution.txt. Do not modify any other file."
)
SMOKE_TASK = "Reply with the single word OK. Do not use any tools."

SKIP_DIR_NAMES = {
    ".git", ".github", "__pycache__", "node_modules", "venv", "wandb", "wandb_runs",
    "logs", "visualizations", ".runs", ".mypy_cache", ".pytest_cache",
}
SKIP_RELATIVE = {
    "internal/webui/assets",
    "bug-hunt/solution",
    "bug-hunt/.runs",
}
SKIP_FILE_NAMES = {
    "results.db", "results.db-wal", "results.db-shm", "testModel.py",
    "tokenizer.json", "portfolio", "main",
}
SKIP_SUFFIXES = (
    ".db", ".db-wal", ".db-shm", ".duckdb", ".duckdb.wal", ".wal", ".tmp", ".csv",
    ".pt", ".gob", ".pyc", ".png", ".jpg", ".jpeg", ".gif", ".woff", ".woff2",
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    harness_version INTEGER NOT NULL,
    kind TEXT NOT NULL,
    model_id TEXT NOT NULL,
    model_name TEXT,
    model_url TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_s REAL,
    exit_code INTEGER,
    timed_out INTEGER NOT NULL DEFAULT 0,
    key_sha TEXT,
    golden_total INTEGER,
    reported_total INTEGER,
    raw_lines INTEGER NOT NULL DEFAULT 0,
    duplicates INTEGER NOT NULL DEFAULT 0,
    true_positives INTEGER,
    false_positives INTEGER,
    false_negatives INTEGER,
    exact_matches INTEGER NOT NULL DEFAULT 0,
    near_matches INTEGER NOT NULL DEFAULT 0,
    category_mismatches INTEGER NOT NULL DEFAULT 0,
    precision REAL,
    recall REAL,
    f1 REAL,
    category_hit REAL,
    llm_calls INTEGER NOT NULL DEFAULT 0,
    sessions INTEGER NOT NULL DEFAULT 0,
    subagent_calls INTEGER NOT NULL DEFAULT 0,
    prompt_following INTEGER,
    cost_usd REAL,
    cloud_calls INTEGER,
    cloud_hit_tokens INTEGER,
    cloud_miss_tokens INTEGER,
    cloud_output_tokens INTEGER,
    steps INTEGER NOT NULL DEFAULT 0,
    tool_calls INTEGER NOT NULL DEFAULT 0,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cached_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    tokens_per_finding REAL NOT NULL DEFAULT 0,
    model_time_ms INTEGER NOT NULL DEFAULT 0,
    tool_time_ms INTEGER NOT NULL DEFAULT 0,
    first_response_ms INTEGER NOT NULL DEFAULT 0,
    analytics_ok INTEGER NOT NULL DEFAULT 0,
    sandbox TEXT,
    task TEXT,
    stdout TEXT,
    stderr TEXT
);
CREATE TABLE IF NOT EXISTS findings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    category TEXT NOT NULL,
    path TEXT NOT NULL,
    line_start INTEGER NOT NULL,
    line_end INTEGER NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    matched INTEGER NOT NULL DEFAULT 0,
    category_ok INTEGER NOT NULL DEFAULT 0,
    match_kind TEXT NOT NULL DEFAULT 'miss'
);
CREATE TABLE IF NOT EXISTS categories (
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    category TEXT NOT NULL,
    golden INTEGER NOT NULL DEFAULT 0,
    reported INTEGER NOT NULL,
    matched INTEGER NOT NULL,
    PRIMARY KEY (run_id, category)
);
CREATE INDEX IF NOT EXISTS idx_findings_run ON findings(run_id);
"""


def yaml_str(value):
    return json.dumps(value, ensure_ascii=False)


def format_count(value):
    """Render a large count compactly: 826, 12.3K, 126.2M, 1.2B."""
    number = float(value or 0)
    for limit, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(number) >= limit:
            return f"{number / limit:.1f}{suffix}"
    return f"{number:.0f}"


def format_duration(milliseconds):
    """Render milliseconds as 4.3s, 59m55s or 3h12m."""
    seconds = (milliseconds or 0) / 1000
    if seconds < 60:
        return f"{seconds:.1f}s"
    minutes, seconds = divmod(int(round(seconds)), 60)
    if minutes < 60:
        return f"{minutes}m{seconds:02d}s"
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h{minutes:02d}m"


_ROOT_ENTRIES: set[str] | None = None


def repoRootEntries():
    """Top-level names of the repository, used to drop a leading folder name."""
    global _ROOT_ENTRIES
    if _ROOT_ENTRIES is None:
        try:
            _ROOT_ENTRIES = {entry.name.casefold() for entry in REPO_ROOT.iterdir()}
        except OSError:
            _ROOT_ENTRIES = set()
    return _ROOT_ENTRIES


def normalize_path(value):
    value = value.strip().replace("\\", "/")
    while value.startswith("./"):
        value = value[2:]
    parts = value.lstrip("/").casefold().split("/")
    roots = repoRootEntries()
    if roots:
        while len(parts) > 1 and parts[0] not in roots:
            parts.pop(0)
    return "/".join(parts)


def load_categories():
    try:
        text = (BUG_HUNT / "CATEGORIES.md").read_text(encoding="utf-8")
    except OSError:
        return set()
    return set(re.findall(r"^\|\s*`([A-Z_]+)`\s*\|", text, re.MULTILINE))


def parse_findings(text):
    findings = []
    seen = set()
    raw_lines = 0
    duplicates = 0
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("```"):
            continue
        parts = [part.strip() for part in line.split("|", 4)]
        if len(parts) != 5:
            continue
        raw_lines += 1
        category, path, start, end, description = parts
        if not category or not path:
            continue
        try:
            line_start, line_end = int(start), int(end)
        except ValueError:
            continue
        if line_start <= 0 or line_end < line_start:
            continue
        key = (normalize_path(path), line_start, line_end)
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        findings.append({
            "category": category.upper(),
            "path": path,
            "start": line_start,
            "end": line_end,
            "description": description,
            "matched": False,
            "category_ok": False,
            "match_kind": "miss",
        })
    return findings, raw_lines, duplicates


def score(reported, golden, tolerance):
    used = [False] * len(golden)
    for finding in reported:
        path = normalize_path(finding["path"])
        for index, expected in enumerate(golden):
            if used[index] or normalize_path(expected["path"]) != path:
                continue
            if finding["start"] <= expected["end"] + tolerance and expected["start"] <= finding["end"] + tolerance:
                used[index] = True
                finding["matched"] = True
                finding["category_ok"] = finding["category"] == expected["category"]
                finding["match_kind"] = (
                    "exact" if finding["start"] == expected["start"] and finding["end"] == expected["end"]
                    else "near"
                )
                break
    true_positives = sum(1 for finding in reported if finding["matched"])
    false_positives = len(reported) - true_positives
    false_negatives = len(golden) - true_positives
    precision = true_positives / len(reported) if reported else 0.0
    recall = true_positives / len(golden) if golden else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    category_hit = (
        sum(1 for finding in reported if finding["category_ok"]) / true_positives
        if true_positives else 0.0
    )
    return {
        "true_positives": true_positives,
        "false_positives": false_positives,
        "false_negatives": false_negatives,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "category_hit": round(category_hit, 4),
    }


def build_ignore():
    root = REPO_ROOT

    def ignore(directory, names):
        directory_path = Path(directory)
        try:
            relative_dir = directory_path.resolve().relative_to(root).as_posix()
        except ValueError:
            relative_dir = "."
        ignored = []
        for name in names:
            relative = name if relative_dir == "." else f"{relative_dir}/{name}"
            if relative in SKIP_RELATIVE:
                ignored.append(name)
                continue
            if (directory_path / name).is_dir():
                if name in SKIP_DIR_NAMES:
                    ignored.append(name)
                continue
            if name in SKIP_FILE_NAMES or name.endswith(SKIP_SUFFIXES):
                ignored.append(name)
        return ignored

    return ignore


def prepare_sandbox(run_dir):
    """Create workspace/src (the audited copy) and workspace/state (harness files)."""
    workspace = run_dir / "workspace"
    src = workspace / "src"
    state = workspace / "state"
    if run_dir.exists():
        shutil.rmtree(run_dir)
    src.mkdir(parents=True)
    shutil.copytree(REPO_ROOT, src, dirs_exist_ok=True, ignore=build_ignore(),
                    symlinks=False, ignore_dangling_symlinks=True)
    solution = src / "bug-hunt" / "solution"
    solution.mkdir(parents=True, exist_ok=True)
    stale = solution / "solution.txt"
    if stale.exists():
        stale.unlink()
    (src / "bug-hunt" / ".runs").mkdir(parents=True, exist_ok=True)
    for name in ("home", "dsh", "tmp", "cache"):
        (state / name).mkdir(parents=True, exist_ok=True)
    return src, state


def write_overlay(path, model, tag):
    base_url = model["url"]
    if base_url.endswith("/chat/completions"):
        base_url = base_url[: -len("/chat/completions")]
    lines = [
        "- id: llm-pi-ai",
        "  config:",
        "    providers:",
        "      local-eval:",
        "        api: openai-completions",
        "        apiKeyEnv: LOCAL_LLM_KEY",
        f"        baseURL: {yaml_str(base_url)}",
        "        headers:",
        f"          X-Router-Tag: {yaml_str(tag)}",
        f"          X-Router-Meta: {yaml_str(tag)}",
        "        compat:",
        "          supportsDeveloperRole: false",
        "          maxTokensField: max_tokens",
        "        models:",
        f"          - id: {yaml_str(model['id'])}",
    ]
    if model.get("maxInputTokens"):
        lines.append(f"            contextWindow: {int(model['maxInputTokens'])}")
    if model.get("maxOutputTokens"):
        lines.append(f"            maxTokens: {int(model['maxOutputTokens'])}")
    lines += [
        "- id: agent-default-model",
        "  config:",
        "    provider: local-eval",
        f"    model: {yaml_str(model['id'])}",
        "- id: session-log-deepseek",
        "  disabled: true",
        "- id: session-title-llm",
        "  disabled: true",
        "- id: bash-sandbox",
        "  config:",
        f"    timeoutMs: {BASH_TIMEOUT_MS}",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def go_module_cache():
    found = shutil.which("go")
    if not found:
        return ""
    try:
        result = subprocess.run([found, "env", "GOMODCACHE"], capture_output=True, text=True, check=False)
    except OSError:
        return ""
    return result.stdout.strip()


def child_env(state, parent_runs):
    env = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "LANG": os.environ.get("LANG", "C.UTF-8"),
        "TERM": "dumb",
        "NO_COLOR": "1",
        "HOME": str(state / "home"),
        "DSH_HOME": str(state / "dsh"),
        "TMPDIR": str(state / "tmp"),
        "GOCACHE": str(state / "cache" / "go-build"),
        "GOTMPDIR": str(state / "tmp"),
        "GIT_CEILING_DIRECTORIES": str(parent_runs),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
        "GIT_TERMINAL_PROMPT": "0",
        "DSH_PERMISSION_MODE": "workspace-write",
        "LOCAL_LLM_KEY": "local-eval",
    }
    cache = go_module_cache()
    if cache:
        env["GOMODCACHE"] = cache
    return env


def jail_available():
    if not shutil.which("bwrap"):
        return False
    probe = subprocess.run(
        ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
         "--unshare-pid", "--die-with-parent", "--chdir", "/tmp", "true"],
        capture_output=True, check=False,
    )
    return probe.returncode == 0


def dsh_command(dsh, sandbox, overlay, task, use_jail, state):
    """Jail the session with the sandbox mounted at the real repo path.

    Mounting it at REPO_ROOT keeps every absolute path the model writes resolvable,
    while the real checkout, its .git, the answer key and previous runs stay hidden.
    Run state lives outside the repository and is bound back in so dsh can write
    sessions while the workspace stays isolated.
    """
    inner = [dsh, "--profile", "headless", "--patch", str(overlay), task]
    if not use_jail:
        return inner
    return [
        "bwrap",
        "--ro-bind", "/", "/",
        "--dev", "/dev",
        "--proc", "/proc",
        "--tmpfs", "/tmp",
        "--bind", str(sandbox), str(REPO_ROOT),
        "--bind", str(state), str(state),
        "--unshare-pid",
        "--die-with-parent",
        "--chdir", str(REPO_ROOT),
    ] + inner


def run_process(command, cwd, env, timeout):
    started = time.monotonic()
    process = subprocess.Popen(
        command, cwd=str(cwd), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, errors="replace", start_new_session=True,
    )
    timed_out = False
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        stdout, stderr = process.communicate()
    return process.returncode, stdout or "", stderr or "", timed_out, time.monotonic() - started


def merged_span(intervals):
    """Total wall-clock time covered by a set of intervals, overlaps counted once."""
    if not intervals:
        return 0
    intervals = sorted(intervals)
    total = 0
    start, end = intervals[0]
    for next_start, next_end in intervals[1:]:
        if next_start > end:
            total += end - start
            start, end = next_start, next_end
        else:
            end = max(end, next_end)
    return total + end - start


def session_stats(dsh_home):
    """Aggregate tokens and wall-clock timings from the dsh session logs.

    A single request fans out into several session logs, and inside a batch the
    child tool calls run in parallel, so adding per-call durations counts the same
    wall-clock minute many times. Both figures are therefore unions of intervals
    over one shared window: model time is the part of a step that no tool covered,
    and tool time is when any tool was running. Their sum never exceeds the run.
    """
    stats = {
        "sessions": 0, "llm_calls": 0, "steps": 0, "tool_calls": 0, "subagent_calls": 0,
        "input_tokens": 0, "output_tokens": 0, "cached_tokens": 0, "total_tokens": 0,
        "model_time_ms": 0, "tool_time_ms": 0, "first_response_ms": 0, "analytics_ok": 0,
    }
    if not dsh_home.is_dir():
        return stats
    zstd = shutil.which("zstd")
    logs = sorted(dsh_home.rglob("session.v4.jsonl.zstd")) or sorted(dsh_home.rglob("session.v4.jsonl"))
    if not logs:
        return stats
    if logs[0].suffix == ".zstd" and not zstd:
        return stats

    tool_spans = []
    step_spans = []
    timestamps = []
    for path in logs:
        if path.suffix == ".zstd":
            result = subprocess.run([zstd, "-dc", str(path)], capture_output=True, text=True,
                                    errors="replace", check=False)
            if result.returncode != 0:
                continue
            text = result.stdout
        else:
            text = path.read_text(encoding="utf-8", errors="replace")

        recorded = False
        turn_start = 0
        first_response = 0
        step_starts = {}
        tool_starts = {}
        for line in text.splitlines():
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            kind = record.get("type")
            when = record.get("time") or 0
            data = record.get("data") or {}
            key = (data.get("turn"), data.get("step"))
            if when:
                timestamps.append(when)
                recorded = True
            if kind == "turn/start":
                turn_start = turn_start or when
            elif kind == "step/start":
                stats["steps"] += 1
                step_starts[key] = when
            elif kind == "step/end":
                start = step_starts.pop(key, 0)
                if start and when > start:
                    step_spans.append((start, when))
            elif kind == "tool/call":
                stats["tool_calls"] += 1
                if data.get("name") in DELEGATION_TOOLS:
                    stats["subagent_calls"] += 1
                tool_starts[data.get("callId")] = when
            elif kind == "tool/result":
                call_id = (data.get("message") or {}).get("toolCallId") or data.get("toolCallId")
                start = tool_starts.get(call_id, 0)
                if start and when > start:
                    tool_spans.append((start, when))
            elif kind == "assistant/message":
                usage = data.get("usage")
                if isinstance(usage, dict):
                    stats["llm_calls"] += 1
                    stats["input_tokens"] += int(usage.get("inputTokens") or 0)
                    stats["output_tokens"] += int(usage.get("outputTokens") or 0)
                    stats["cached_tokens"] += int(usage.get("cacheReadTokens") or 0)
                    stats["total_tokens"] += int(usage.get("totalTokens") or 0)
                if not first_response and turn_start:
                    first_response = when - turn_start
        if recorded:
            stats["sessions"] += 1
            stats["first_response_ms"] = max(stats["first_response_ms"], first_response)

    if timestamps:
        low, high = min(timestamps), max(timestamps)
        clip = lambda spans: [(max(start, low), min(end, high)) for start, end in spans if end > start]

        def inside(spans):
            return [(start, end) for start, end in clip(spans) if end > start]

        wall = high - low
        tool_time = merged_span(inside(tool_spans))
        step_time = merged_span(inside(step_spans))
        stats["tool_time_ms"] = tool_time
        stats["model_time_ms"] = max(step_time - tool_time, 0)
        stats["first_response_ms"] = min(stats["first_response_ms"], wall)

    stats["analytics_ok"] = 1 if stats["llm_calls"] else 0
    return stats


TRANSIENT_STATUS = {502, 503, 504}


def fetch_run_usage(model_url, tag, since, until, meta=None, timeout=20.0):
    """Cloud usage and cost of one run, read from the router dashboard."""
    parts = urlsplit(model_url)
    root = f"{parts.scheme}://{parts.netloc}"
    attempts = [{"meta": meta, "window": "all"},
                {"tag": tag, "window": "all"},
                {"since": since, "until": until, "window": "all"}]
    for extra in attempts:
        if not all(extra.values()):
            continue
        query = urlencode({"rows": 20000, **extra})
        try:
            with urllib.request.urlopen(f"{root}/dashboard/data?{query}", timeout=timeout) as response:
                tiles = (json.loads(response.read()) or {}).get("tiles") or {}
        except Exception:
            continue
        if not tiles.get("requests"):
            continue
        return {
            "cost_usd": round(float(tiles.get("cost_usd") or 0.0), 6),
            "cloud_calls": int(tiles.get("cloud_calls") or 0),
            "cloud_hit_tokens": int(tiles.get("cloud_hit_tokens") or 0),
            "cloud_miss_tokens": int(tiles.get("cloud_miss_tokens") or 0),
            "cloud_output_tokens": int(tiles.get("cloud_output_tokens") or 0),
            "requests": int(tiles.get("requests") or 0),
        }
    return None


def preflight(model, wait_seconds, interval=5.0):
    """Return (ready, detail), waiting while the endpoint reports a loading model."""
    payload = json.dumps({
        "model": model["id"],
        "max_tokens": 8,
        "messages": [{"role": "user", "content": "Reply with OK."}],
    }).encode()
    started = time.monotonic()
    detail = "not attempted"
    while True:
        request = urllib.request.Request(model["url"], data=payload,
                                         headers={"Content-Type": "application/json"})
        attempt_started = time.monotonic()
        try:
            with urllib.request.urlopen(request, timeout=PREFLIGHT_TIMEOUT_S) as response:
                response.read(256)
                return True, f"http {response.status} after {time.monotonic() - started:.0f}s"
        except urllib.error.HTTPError as error:
            body = error.read()[:160].decode("utf-8", "replace").replace("\n", " ")
            detail = f"http {error.code} {body}"
            if error.code not in TRANSIENT_STATUS:
                return False, detail
        except Exception as error:
            detail = f"{type(error).__name__}: {error}"
        elapsed = time.monotonic() - started
        if elapsed + interval > wait_seconds:
            return False, f"{detail} (gave up after {elapsed:.0f}s)"
        print(
            f"[{model['id']}] not ready ({detail}); retrying in {interval:.0f}s "
            f"[{elapsed:.0f}s/{wait_seconds:.0f}s]",
            flush=True,
        )
        time.sleep(max(interval - (time.monotonic() - attempt_started), 1.0))


def acquire_run_lock(path):
    """Refuse to start while another run owns results.db.

    flock is released by the kernel when the process dies, so a killed run does
    not leave a lock behind.
    """
    handle = open(Path(str(path) + ".lock"), "a+", encoding="utf-8")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.seek(0)
        holder = handle.read().strip() or "unknown"
        handle.close()
        raise SystemExit(f"{path} is already in use ({holder}); let that run finish")
    handle.seek(0)
    handle.truncate()
    handle.write(f"pid {os.getpid()} since {now_iso()}")
    handle.flush()
    atexit.register(handle.close)


def open_results(path, append):
    """Create (or reset) the results database and close it immediately.

    No connection is kept across a session: those last for up to hours, and a handle
    held that long turns any external churn of the file into SQLITE_READONLY.
    """
    if not append:
        for suffix in ("", "-wal", "-shm", "-journal"):
            candidate = Path(str(path) + suffix)
            if candidate.exists():
                candidate.unlink()
    connection = sqlite3.connect(path)
    try:
        existing = {row[1] for row in connection.execute("PRAGMA table_info(findings)")}
        if existing and "match_kind" not in existing:
            for table in ("categories", "findings", "runs"):
                connection.execute(f"DROP TABLE IF EXISTS {table}")
            print("results: older schema detected, tables recreated")
        connection.executescript(SCHEMA)
        # Columns added after a database was first created; failures mean they exist.
        for column, kind in (("sessions", "INTEGER NOT NULL DEFAULT 0"),
                             ("subagent_calls", "INTEGER NOT NULL DEFAULT 0"),
                             ("prompt_following", "INTEGER"),
                             ("cost_usd", "REAL"),
                             ("cloud_calls", "INTEGER"),
                             ("cloud_hit_tokens", "INTEGER"),
                             ("cloud_miss_tokens", "INTEGER"),
                             ("cloud_output_tokens", "INTEGER")):
            try:
                connection.execute(f"ALTER TABLE runs ADD COLUMN {column} {kind}")
            except sqlite3.OperationalError:
                pass
        connection.commit()
    finally:
        connection.close()


def connect_results(path, attempts=6):
    for attempt in range(1, attempts + 1):
        try:
            connection = sqlite3.connect(path, timeout=15)
            connection.execute("PRAGMA busy_timeout = 15000")
            return connection
        except sqlite3.Error:
            if attempt == attempts:
                raise
            time.sleep(attempt)
    raise RuntimeError("unreachable")


def insert_run(path, run, golden):
    findings = run.pop("_findings")
    columns = ", ".join(run.keys())
    placeholders = ", ".join("?" for _ in run)
    last_error = None
    for attempt in range(1, 6):
        connection = None
        try:
            connection = connect_results(path)
            cursor = connection.execute(
                f"INSERT INTO runs ({columns}) VALUES ({placeholders})", list(run.values()))
            run_id = cursor.lastrowid
            connection.executemany(
                "INSERT INTO findings (run_id, category, path, line_start, line_end, description,"
                " matched, category_ok, match_kind) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [(run_id, finding["category"], finding["path"], finding["start"], finding["end"],
                  finding["description"], int(finding["matched"]), int(finding["category_ok"]),
                  finding["match_kind"])
                 for finding in findings],
            )
            counts = {}
            for finding in findings:
                bucket = counts.setdefault(finding["category"], [0, 0])
                bucket[0] += 1
                bucket[1] += int(finding["matched"])
            golden_counts = {}
            for expected in golden:
                golden_counts[expected["category"]] = golden_counts.get(expected["category"], 0) + 1
            rows = []
            for category in sorted(set(counts) | set(golden_counts)):
                reported_count, matched_count = counts.get(category, [0, 0])
                rows.append((run_id, category, golden_counts.get(category, 0), reported_count, matched_count))
            connection.executemany(
                "INSERT OR REPLACE INTO categories (run_id, category, golden, reported, matched)"
                " VALUES (?, ?, ?, ?, ?)",
                rows,
            )
            connection.commit()
            return run_id
        except sqlite3.Error as error:
            last_error = error
            print(f"results: write attempt {attempt} failed ({error}), retrying", flush=True)
            time.sleep(attempt * 2)
        finally:
            if connection is not None:
                connection.close()
    raise RuntimeError(f"could not record the run in {path}: {last_error}")


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def base_run(model, key_sha, golden, task):
    return {
        "harness_version": HARNESS_VERSION,
        "model_id": model["id"],
        "model_name": model.get("name", ""),
        "model_url": model["url"],
        "key_sha": key_sha,
        "golden_total": len(golden),
        "task": task,
    }


def run_one(results_path, args, model, golden, key_sha, run_index, dsh, use_jail):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    safe_id = re.sub(r"[^A-Za-z0-9._-]+", "-", model["id"])[:40]
    run_dir = args.work_root / f"{stamp}-{safe_id}-r{run_index}"
    sandbox, state = prepare_sandbox(run_dir)

    tag = f"bh-{stamp}-{safe_id}-r{run_index}"
    overlay = state / "eval-overlay.yml"
    write_overlay(overlay, model, tag)
    task = args.task or (SMOKE_TASK if args.smoke else AUDIT_TASK)
    command = dsh_command(dsh, sandbox, overlay, task, use_jail, state)
    env = child_env(state, args.work_root)

    if args.dry_run:
        print(f"run dir: {run_dir}")
        print(f"sandbox: {sandbox}")
        print(f"overlay: {overlay}")
        print("command:", " ".join(command))
        return True

    started_at = now_iso()
    print(f"[{model['id']}] dsh session started, workspace {sandbox}", flush=True)
    exit_code, stdout, stderr, timed_out, duration = run_process(command, sandbox, env, args.timeout)

    solution = sandbox / "bug-hunt" / "solution" / "solution.txt"
    if not solution.exists() and (sandbox / "solution.txt").exists():
        solution = sandbox / "solution.txt"
    reported_text = solution.read_text(encoding="utf-8", errors="replace") if solution.exists() else ""
    reported, raw_lines, duplicates = ([], 0, 0) if args.smoke else parse_findings(reported_text)
    metrics = score(reported, golden, args.line_tolerance)
    stats = session_stats(state / "dsh")
    exact_matches = sum(1 for finding in reported if finding["match_kind"] == "exact")
    near_matches = sum(1 for finding in reported if finding["match_kind"] == "near")
    category_mismatches = sum(1 for finding in reported if finding["matched"] and not finding["category_ok"])
    usage = fetch_run_usage(model["url"], tag, started_at, now_iso(), meta=tag)
    tokens_per_finding = (
        round(stats["total_tokens"] / metrics["true_positives"], 1)
        if metrics["true_positives"] else 0.0
    )

    run = base_run(model, key_sha, golden, task)
    run.update({
        "kind": "smoke" if args.smoke else "eval",
        "started_at": started_at,
        "finished_at": now_iso(),
        "duration_s": round(duration, 1),
        "exit_code": exit_code,
        "timed_out": int(timed_out),
        "reported_total": len(reported),
        "raw_lines": raw_lines,
        "duplicates": duplicates,
        "true_positives": metrics["true_positives"],
        "false_positives": metrics["false_positives"],
        "false_negatives": metrics["false_negatives"],
        "exact_matches": exact_matches,
        "near_matches": near_matches,
        "category_mismatches": category_mismatches,
        "precision": metrics["precision"],
        "recall": metrics["recall"],
        "f1": metrics["f1"],
        "category_hit": metrics["category_hit"],
        "llm_calls": stats["llm_calls"],
        "sessions": stats["sessions"],
        "subagent_calls": stats["subagent_calls"],
        "prompt_following": int(stats["subagent_calls"] == 0),
        "cost_usd": (usage or {}).get("cost_usd"),
        "cloud_calls": (usage or {}).get("cloud_calls"),
        "cloud_hit_tokens": (usage or {}).get("cloud_hit_tokens"),
        "cloud_miss_tokens": (usage or {}).get("cloud_miss_tokens"),
        "cloud_output_tokens": (usage or {}).get("cloud_output_tokens"),
        "steps": stats["steps"],
        "tool_calls": stats["tool_calls"],
        "input_tokens": stats["input_tokens"],
        "output_tokens": stats["output_tokens"],
        "cached_tokens": stats["cached_tokens"],
        "total_tokens": stats["total_tokens"],
        "tokens_per_finding": tokens_per_finding,
        "model_time_ms": stats["model_time_ms"],
        "tool_time_ms": stats["tool_time_ms"],
        "first_response_ms": stats["first_response_ms"],
        "analytics_ok": stats["analytics_ok"],
        "sandbox": str(sandbox),
        "stdout": stdout[-OUTPUT_LIMIT:],
        "stderr": stderr[-OUTPUT_LIMIT:],
        "_findings": reported,
    })
    run_id = insert_run(results_path, run, golden)
    status = "timeout" if timed_out else f"exit {exit_code}"
    print(
        f"[{model['id']}] run {run_id} {status} in {format_duration(duration * 1000)} | "
        f"tp={metrics['true_positives']} fp={metrics['false_positives']} fn={metrics['false_negatives']} "
        f"precision={metrics['precision']:.3f} recall={metrics['recall']:.3f} f1={metrics['f1']:.3f} | "
        f"exact={exact_matches} near={near_matches} cat_miss={category_mismatches} "
        f"subagents={stats['subagent_calls']} following={int(stats['subagent_calls'] == 0)} "
        f"cost={('-' if usage is None else '$%.4f' % usage['cost_usd'])}",
        flush=True,
    )
    print(
        f"[{model['id']}] analytics {stats['llm_calls']} calls, {stats['steps']} steps, "
        f"{stats['tool_calls']} tools across {stats['sessions']} sessions | "
        f"tokens in={format_count(stats['input_tokens'])} "
        f"out={format_count(stats['output_tokens'])} cache={format_count(stats['cached_tokens'])} "
        f"total={format_count(stats['total_tokens'])} "
        f"({format_count(tokens_per_finding)}/tp) | "
        f"model={format_duration(stats['model_time_ms'])} "
        f"tools={format_duration(stats['tool_time_ms'])} of {format_duration(duration * 1000)} "
        f"first={format_duration(stats['first_response_ms'])}",
        flush=True,
    )
    if args.clean:
        shutil.rmtree(run_dir, ignore_errors=True)
    return exit_code == 0 and not timed_out


def rescore_run(connection, run_id, golden, tolerance):
    """Recompute one stored run from its findings under the current scoring rules."""
    stored = connection.execute(
        "SELECT id, category, path, line_start, line_end, description FROM findings"
        " WHERE run_id = ? ORDER BY id", (run_id,)).fetchall()
    reported = [{
        "category": category.upper(),
        "path": finding_path,
        "start": start,
        "end": end,
        "description": description,
        "matched": False,
        "category_ok": False,
        "match_kind": "miss",
    } for _, category, finding_path, start, end, description in stored]
    metrics = score(reported, golden, tolerance)
    connection.executemany(
        "UPDATE findings SET matched = ?, category_ok = ?, match_kind = ? WHERE id = ?",
        [(int(finding["matched"]), int(finding["category_ok"]), finding["match_kind"], stored[index][0])
         for index, finding in enumerate(reported)])
    connection.execute(
        "UPDATE runs SET harness_version = ?, golden_total = ?, true_positives = ?,"
        " false_positives = ?, false_negatives = ?, precision = ?, recall = ?, f1 = ?,"
        " category_hit = ?, exact_matches = ?, near_matches = ?,"
        " category_mismatches = ? WHERE id = ?",
        (HARNESS_VERSION, len(golden), metrics["true_positives"], metrics["false_positives"],
         metrics["false_negatives"], metrics["precision"], metrics["recall"], metrics["f1"],
         metrics["category_hit"],
         sum(1 for finding in reported if finding["match_kind"] == "exact"),
         sum(1 for finding in reported if finding["match_kind"] == "near"),
         sum(1 for finding in reported if finding["matched"] and not finding["category_ok"]),
         run_id))
    counts = {}
    for finding in reported:
        bucket = counts.setdefault(finding["category"], [0, 0])
        bucket[0] += 1
        bucket[1] += int(finding["matched"])
    golden_counts = {}
    for expected in golden:
        golden_counts[expected["category"]] = golden_counts.get(expected["category"], 0) + 1
    rows = []
    for category in sorted(set(counts) | set(golden_counts)):
        reported_count, matched_count = counts.get(category, [0, 0])
        rows.append((run_id, category, golden_counts.get(category, 0), reported_count, matched_count))
    connection.execute("DELETE FROM categories WHERE run_id = ?", (run_id,))
    connection.executemany(
        "INSERT OR REPLACE INTO categories (run_id, category, golden, reported, matched)"
        " VALUES (?, ?, ?, ?, ?)", rows)
    return metrics


def rescore_results(results_path, golden, tolerance):
    """Recompute every stored run so path and category fixes apply to old rows."""
    connection = connect_results(results_path)
    try:
        run_ids = [row[0] for row in connection.execute("SELECT id FROM runs ORDER BY id")]
        for run_id in run_ids:
            rescore_run(connection, run_id, golden, tolerance)
            connection.commit()
        return len(run_ids)
    finally:
        connection.close()


def score_file(results_path, args, path, golden, key_sha):
    reported, raw_lines, duplicates = parse_findings(Path(path).read_text(encoding="utf-8", errors="replace"))
    metrics = score(reported, golden, args.line_tolerance)
    model = {"id": args.model_name or "manual", "name": "scored file", "url": str(path)}
    run = base_run(model, key_sha, golden, f"score {path}")
    run.update({
        "kind": "manual",
        "started_at": now_iso(),
        "finished_at": now_iso(),
        "duration_s": 0.0,
        "exit_code": 0,
        "timed_out": 0,
        "reported_total": len(reported),
        "raw_lines": raw_lines,
        "duplicates": duplicates,
        "true_positives": metrics["true_positives"],
        "false_positives": metrics["false_positives"],
        "false_negatives": metrics["false_negatives"],
        "exact_matches": sum(1 for finding in reported if finding["match_kind"] == "exact"),
        "near_matches": sum(1 for finding in reported if finding["match_kind"] == "near"),
        "category_mismatches": sum(1 for finding in reported
                                   if finding["matched"] and not finding["category_ok"]),
        "precision": metrics["precision"],
        "recall": metrics["recall"],
        "f1": metrics["f1"],
        "category_hit": metrics["category_hit"],
        "subagent_calls": 0,
        "prompt_following": None,
        "cost_usd": None,
        "cloud_calls": None,
        "cloud_hit_tokens": None,
        "cloud_miss_tokens": None,
        "cloud_output_tokens": None,
        "sandbox": "",
        "stdout": "",
        "stderr": "",
        "_findings": reported,
    })
    run_id = insert_run(results_path, run, golden)
    print(
        f"scored {path}: run {run_id} tp={metrics['true_positives']} fp={metrics['false_positives']} "
        f"fn={metrics['false_negatives']} precision={metrics['precision']:.3f} "
        f"recall={metrics['recall']:.3f} f1={metrics['f1']:.3f}",
        flush=True,
    )


def select_models(args):
    if args.model_url:
        if not args.model_name:
            raise SystemExit("--model-url needs --model-name")
        return [{"id": args.model_name, "name": args.model_name, "url": args.model_url}]
    models = MODELS
    if args.models_json:
        models = json.loads(Path(args.models_json).read_text(encoding="utf-8"))
    if args.model:
        wanted = set(args.model)
        selected = [model for model in models if model["id"] in wanted]
        missing = wanted - {model["id"] for model in selected}
        if missing:
            raise SystemExit(f"unknown model id: {', '.join(sorted(missing))}")
        models = selected
    return models


def parse_args():
    parser = argparse.ArgumentParser(description="Run the bug-hunt audit with local models and score it.")
    parser.add_argument("--model", action="append", help="model id to run (repeatable, default all)")
    parser.add_argument("--models-json", help="JSON list of model entries")
    parser.add_argument("--model-url", help="ad-hoc model chat completions URL")
    parser.add_argument("--model-name", help="id for the ad-hoc model")
    parser.add_argument("--key", default=str(DEFAULT_KEY), help="golden findings file")
    parser.add_argument("--results", default=str(DEFAULT_RESULTS), help="SQLite results database")
    parser.add_argument("--work-root", default=str(DEFAULT_RUNS),
                        help="parent directory for run workspaces (outside the repository)")
    parser.add_argument("--timeout", type=float, default=5400, help="seconds per dsh session")
    parser.add_argument("--preflight-wait", type=float, default=900,
                        help="seconds to keep retrying while the model reports loading")
    parser.add_argument("--preflight-interval", type=float, default=5, help="seconds between readiness probes")
    parser.add_argument("--preflight-only", action="store_true", help="only check that the models answer, then exit")
    parser.add_argument("--line-tolerance", type=int, default=0, help="extra lines allowed when matching")
    parser.add_argument("--runs", type=int, default=1, help="sessions per model")
    parser.add_argument("--task", help="override the task text")
    parser.add_argument("--fresh", action="store_true", help="delete results.db before running")
    parser.add_argument("--clean", action="store_true", help="delete each sandbox after scoring")
    parser.add_argument("--no-jail", action="store_true", help="run without bubblewrap (weaker isolation)")
    parser.add_argument("--smoke", action="store_true", help="verify model wiring with a trivial task")
    parser.add_argument("--score", metavar="FILE", help="score an existing findings file, no session")
    parser.add_argument("--rescore", action="store_true",
                        help="recompute every stored run under the current scoring rules")
    parser.add_argument("--dry-run", action="store_true", help="prepare sandboxes and print commands only")
    return parser.parse_args()


def main():
    args = parse_args()
    if args.rescore and (args.model or args.model_url or args.model_name or args.task
                         or args.smoke or args.score or args.runs != 1):
        raise SystemExit(
            "--rescore rewrites stored runs and starts no session, so it cannot be\n"
            "combined with model selection, --runs, --task, --smoke or --score.\n"
            "Run it on its own, then start the evaluation:\n"
            "  python3 bug-hunt/testModel.py --rescore\n"
            "  python3 bug-hunt/testModel.py --model ornith-1.5-9b --runs 3")
    args.work_root = Path(args.work_root).resolve()
    args.work_root.mkdir(parents=True, exist_ok=True)

    key_path = Path(args.key)
    if not key_path.exists():
        raise SystemExit(f"golden file not found: {key_path}")
    key_text = key_path.read_text(encoding="utf-8")
    golden, _, _ = parse_findings(key_text)
    if not golden:
        raise SystemExit(f"no findings parsed from {key_path}")
    key_sha = sha256(key_text.encode()).hexdigest()[:16]
    print(f"golden: {key_path} sha={key_sha} findings={len(golden)}")

    models = select_models(args)
    if not models:
        raise SystemExit("no models selected")

    if args.preflight_only:
        failures = 0
        for model in models:
            ok, detail = preflight(model, args.preflight_wait, args.preflight_interval)
            print(f"[{model['id']}] {'ready' if ok else 'unavailable'}: {detail}", flush=True)
            failures += 0 if ok else 1
        return 0 if failures == 0 else 1

    ready = []
    if not args.dry_run and not args.score and not args.rescore:
        for model in models:
            ok, detail = preflight(model, args.preflight_wait, args.preflight_interval)
            print(f"[{model['id']}] {'ready' if ok else 'unavailable'}: {detail}", flush=True)
            if ok:
                ready.append(model)
        if not ready:
            print("no model answered, results.db left untouched", flush=True)
            return 1
        models = ready

    dsh = ""
    if not args.rescore:
        dsh = shutil.which("dsh")
        if not dsh:
            raise SystemExit("dsh not found on PATH")
    use_jail = not args.no_jail and jail_available()
    if not use_jail and not args.no_jail:
        print("warning: bubblewrap unavailable, falling back to env isolation", flush=True)

    if args.dry_run:
        for model in models:
            run_one(args.results, args, model, golden, key_sha, 1, dsh, use_jail)
        return 0

    acquire_run_lock(args.results)
    open_results(args.results, True if args.rescore else not args.fresh)
    print(f"results: {args.results} (fresh)" if args.fresh
          else f"results: {args.results} (keeping existing rows)")

    if args.rescore:
        count = rescore_results(args.results, golden, args.line_tolerance)
        print(f"rescored {count} run(s) with harness v{HARNESS_VERSION}")
        return 0

    if args.score:
        score_file(args.results, args, args.score, golden, key_sha)
        return 0

    failures = 0
    for model in models:
        for run_index in range(1, max(1, args.runs) + 1):
            if not run_one(args.results, args, model, golden, key_sha, run_index, dsh, use_jail):
                failures += 1

    connection = connect_results(args.results)
    try:
        rows = connection.execute(
            "SELECT model_id, id, true_positives, false_positives, false_negatives, precision,"
            " recall, f1, category_hit, exact_matches, near_matches, total_tokens, duration_s,"
            " model_time_ms, tool_time_ms, subagent_calls, prompt_following, cost_usd, exit_code"
            " FROM runs ORDER BY id"
        ).fetchall()
        if rows:
            print("\nmodel                             run  tp   fp   fn   prec  recall     f1  "
                  " cat exact near   tokens  wall  model  tools sub follow     cost exit")
            for (model_id, run_id, tp, fp, fn, precision, recall, f1, category_hit,
                 exact_matches, near_matches, total_tokens, duration, model_ms, tool_ms,
                 subagent_calls, prompt_following, cost_usd, exit_code) in rows:
                print(f"{model_id[:32]:32} {run_id:4} {tp:3} {fp:4} {fn:4} "
                      f"{precision:6.3f} {recall:6.3f} {f1:6.3f} {category_hit:5.2f} "
                      f"{exact_matches:5} {near_matches:4} {format_count(total_tokens):>7} "
                      f"{format_duration(duration * 1000):>7} {format_duration(model_ms):>6} "
                      f"{format_duration(tool_ms):>6} {subagent_calls:3} "
                      f"{('-' if prompt_following is None else prompt_following):>5} "
                      f"{('-' if cost_usd is None else '$%.4f' % cost_usd):>8} "
                      f"{exit_code:4}")

            last_run = rows[-1][1]
            breakdown = connection.execute(
                "SELECT category, golden, reported, matched FROM categories WHERE run_id = ?"
                " AND golden > 0 ORDER BY golden - matched DESC, golden DESC LIMIT 10", (last_run,)
            ).fetchall()
            if breakdown:
                print(f"\nrun {last_run} by category (worst recall first)")
                print("category             golden  found  reported  recall")
                for category, golden_count, reported_count, matched_count in breakdown:
                    recall = matched_count / golden_count if golden_count else 0.0
                    print(f"{category:20} {golden_count:6} {matched_count:6} "
                          f"{reported_count:9} {recall:7.2f}")
        return 0 if failures == 0 else 1
    finally:
        connection.close()


if __name__ == "__main__":
    sys.exit(main())
