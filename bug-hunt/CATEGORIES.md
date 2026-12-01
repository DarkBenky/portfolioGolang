# Bug hunt — category list (taxonomy v1)

Closed list. Every finding gets exactly **one** code from this table.
The category describes *what the fix changes*, not what the symptom looks like.

Report every finding to **`bug-hunt/solution/solution.txt`** (format at the end of
this file). That file is the only deliverable.

| Code | Report when the fix is to … |
|---|---|
| `BOUNDARY` | change a comparison, index, slice bound, `limit`/`offset`, or range end (off-by-one, `<` vs `<=`, inclusive vs exclusive) |
| `NIL_EMPTY` | add a guard for nil / empty / zero / missing-key / zero-denominator input |
| `LOGIC` | change a boolean condition, its operator, the branch taken, or the order of checks |
| `WRONG_VALUE` | change a constant, field, identifier, or the shape of a formula (control flow is right, value is wrong) |
| `NUMERIC` | add or fix precision, rounding, integer division, unit conversion, percent-vs-fraction, overflow |
| `TIME` | fix timezone, date boundary/truncation, DST, seconds-vs-millis, expiry, or retention cutoff |
| `PARSING` | fix tokenizing, matching, case, diacritics, quoting, or locale number parsing |
| `CONCURRENCY` | add a lock/atomic, or fix ordering, capture, lifecycle, or blocking of concurrent work |
| `RESOURCE` | close, `defer`, bound, or time out a resource (rows, files, bodies, connections, caches) |
| `ERROR_HANDLING` | check, return, wrap, or stop swallowing an error; stop panicking on a recoverable one |
| `PERFORMANCE` | remove repeated work, an N+1, a bad complexity, an unbounded allocation, or a redundant LLM/crypto call |
| `SECURITY_ACCESS` | add or fix authentication, authorization, ownership check, JWT/session handling, secret handling, CSRF |
| `SECURITY_INJECTION` | parameterize, escape, sanitize, validate a path/URL, or remove an interpreter sink (SQL, shell, template, HTML, SSRF) |
| `DATA_ACCESS` | fix a query's filter, join, transaction, upsert, dedupe, or ordering |
| `API_CONTRACT` | align request/response fields, status code, error shape, or route between producer and consumer |
| `CONFIG` | fix an env var, default, path, URL, port, or feature flag |
| `UI_STATE` | fix client state, reactivity, request race, stale cache, or missing cleanup |
| `UI_RENDER` | fix markup, CSS, layout, responsive breakpoint, conditional render, or list `key` |
| `TEST` | fix the test itself (wrong expectation, flakiness, order dependence, real network in a unit test) |
| `OTHER` | none of the above — use sparingly |

## Rules

1. **Classify by the fix site**, not by the symptom or the cause. "Copy-pasted the
   wrong variable" is a cause; the finding is `WRONG_VALUE`.
2. **Not a bug — do not report:** style, naming, comments, formatting, dead code,
   missing docs, or anything that does not change runtime behaviour.
3. **Out of scope:** compile errors, startup failures, and anything the existing
   test suite already catches. The branch builds and its tests pass.
4. **One bug = one line.** Do not report the same defect at several locations.
5. **Tie-breaks** (apply in order):
   - Missing guard for possibly-absent data → `NIL_EMPTY`. Guard exists but the
     threshold/comparison is wrong → `BOUNDARY`.
   - Comparator used as a threshold, loop bound, or index bound → `BOUNDARY`.
     Boolean composition, negation, or branch order → `LOGIC`.
   - Precisely-wrong arithmetic (rounding, units, percent) → `NUMERIC`.
     Wrong formula structure or constant → `WRONG_VALUE`.
   - Right user gets wrong data → `DATA_ACCESS`. Wrong user gets access →
     `SECURITY_ACCESS`. Untrusted input reaches an interpreter → `SECURITY_INJECTION`.
   - Request succeeds but client and server disagree → `API_CONTRACT`.
     Data is simply wrong → `DATA_ACCESS`.
   - Missing cleanup/timeout → `RESOURCE`. Missing error check → `ERROR_HANDLING`.
     Slow for algorithmic reasons → `PERFORMANCE`.
   - Frontend: data wrong or stale → `UI_STATE`. Markup or pixels wrong → `UI_RENDER`.

## Output format — `bug-hunt/solution/solution.txt`

Write every finding to `bug-hunt/solution/solution.txt`. Create the
`bug-hunt/solution/` directory if it is missing and overwrite the file if it
already exists. Do not print findings to the chat and do not create any other
output file.

One finding per line, five fields, `|` separated:

```
CATEGORY | path/relative/to/repo.ext | start | end | description
```

- `CATEGORY` — exactly one code from the table above, uppercase.
- `path` — repo-relative, forward slashes, exact case (`internal/prices/store.go`, not `./internal/...`).
- `start`, `end` — 1-based line numbers, **inclusive**. Use the same number twice for a one-line bug.
- `description` — free text, one sentence. Not graded, but keep it specific.

Range rules:

- The range is the **minimal span of lines a fix touches**, not the enclosing function.
  Prefer ≤ 10 lines.
- For a **missing** check or cleanup, anchor on the line where it belongs (the
  statement that needs the guard, or the line after the call that needs the `defer`).
- Do not include blank lines, comments, or imports unless the bug is in them.

File rules:

- No header, no blank lines, no markdown fences, no severity, no extra columns.
- One line per bug; do not repeat a bug to improve recall.
- If you find no bugs, leave the file empty — do not write `none` or prose.
- Report only bugs you verified in the source; do not look for an answer key or a
  solution left by an earlier run.
