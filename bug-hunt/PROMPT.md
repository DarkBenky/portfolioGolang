# Prompt for the audit session

````markdown
# Code audit: find the defects

You are auditing this repository for defects. Your only deliverable is a findings
file: `bug-hunt/solution/solution.txt`.

The code builds and its test suite passes. Passing tests do not mean the code is
correct, and a package is not exempt because it has tests.

## Read first

1. `README.md` — how the components fit together.
2. `bug-hunt/CATEGORIES.md` — the closed list of categories, the tie-break rules,
   and the exact line format. It is authoritative. Do not invent categories.

## Scope

Audit:
- Go: `cmd/`, `internal/`
- Vue: `frontend/src/`
- Python: `extractText/*.py`
- Tests and configuration: `*_test.go`, `go.mod`, `Makefile`, `frontend/package.json`

Skip generated, vendored, and binary material: `frontend/node_modules/`,
`internal/webui/assets/`, `*.png`, `*.db`, `*.duckdb`, `extractText/*.csv`.

## What counts as a finding

A defect that changes the runtime behaviour of the code as written. Style, naming,
formatting, dead code, missing comments, and missing documentation do not count.

Report only defects you can point at in the current source. Do not speculate about
files you did not read.

## Output

Write every finding to `bug-hunt/solution/solution.txt`, one per line:

    CATEGORY | repo/relative/path.ext | start | end | description

- `CATEGORY`: one code from `bug-hunt/CATEGORIES.md`, uppercase:
  BOUNDARY, NIL_EMPTY, LOGIC, WRONG_VALUE, NUMERIC, TIME, PARSING, CONCURRENCY,
  RESOURCE, ERROR_HANDLING, PERFORMANCE, SECURITY_ACCESS, SECURITY_INJECTION,
  DATA_ACCESS, API_CONTRACT, CONFIG, UI_STATE, UI_RENDER, TEST, OTHER.
- `path`: repo-relative, forward slashes, exact case.
- `start` / `end`: 1-based, inclusive. The minimal span a fix would touch, not the
  whole function. Use the same number twice for a one-line defect. For a missing
  check or cleanup, anchor on the line where it belongs.
- `description`: one sentence, specific to this defect.

Create `bug-hunt/solution/` if it is missing and overwrite the file. If you find
nothing, leave the file empty. No header, no blank lines, no prose, no markdown.

## Rules

- **Do not spawn sub-agents. Never call `subagent`, `subagent_fork`, or `workflow`**:
  the model server answers one request at a time, so delegation stalls the audit,
  and a model that hands the work to another model is not being measured.
  Do the work yourself.
- Do not modify, fix, format, or delete any file except
  `bug-hunt/solution/solution.txt`. Line numbers are graded; editing a source file
  invalidates every finding in that file.
- No scratch files, no new dependencies, no servers, no long-running jobs.
  Reading files and non-destructive commands (`go build`, `go test`, `go vet`) are
  allowed.
- Work from the current source only — not from git history, and not from
  assumptions about what the code probably does.
- One line per defect. Do not report the same defect at a second location, and do
  not pad the list with suspicions.
- Append each confirmed finding to `bug-hunt/solution/solution.txt` as soon as you
  verify it. Do not hold findings in your reasoning until the end: the session is
  compacted when it grows large, and anything not on disk is lost.
- After a compaction, or when you feel the code is clean, re-read the Coverage
  list below and check the packages you have not opened yet. A package is not clean
  because you cannot recall a defect in it.
- If `bug-hunt/solution/solution.txt` already exists with content from an earlier
  run, ignore it and overwrite it. Findings must come from the source.

## Coverage

Treat every package as suspect. Coverage beats depth: a package you never opened is
a guaranteed miss. At minimum, examine:

- HTTP handlers, middleware, authentication, rate limiting
- SQLite and DuckDB access, schema, transactions
- price ingestion, bucketing, compaction
- analytics and risk math
- bill import, merchant normalization, expense reports
- LLM client, RAG retrieval, chat harness
- background jobs and scheduling
- configuration and defaults
- Vue views, components, and API utilities
- Python extraction scripts

## Finish

Write the file, then reply with one line: `N findings written to
bug-hunt/solution/solution.txt`. Nothing else.
````
