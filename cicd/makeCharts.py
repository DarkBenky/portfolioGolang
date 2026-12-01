#!/usr/bin/env python3
"""Turn bug-hunt/results.db into the results chart embedded in README.md.

Runs are filtered before aggregating: a session that timed out, exited non-zero or
wrote no findings was scored against a partial answer set, so averaging it in
punishes a model for an infrastructure failure instead of its own quality. Only
the newest harness_version counts, because scoring semantics change between
harness versions and older rows are not comparable.
"""

import sqlite3
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

DARK_BG = "#0d1117"
plt.style.use("dark_background")
plt.rcParams.update({"figure.facecolor": DARK_BG, "axes.facecolor": DARK_BG,
                     "savefig.facecolor": DARK_BG, "grid.color": "#8b949e"})

DB_PATH = Path("bug-hunt/results.db")
CHART_PATH = Path("bug-hunt/charts/results.png")
README_PATH = Path("README.md")
MARK_START = "<!-- bug-hunt-results:start -->"
MARK_END = "<!-- bug-hunt-results:end -->"

QUALIFYING = "kind = 'eval' AND exit_code = 0 AND timed_out = 0 AND reported_total > 0"
PANELS = (("precision", "#58a6ff"), ("recall", "#3fb950"), ("f1", "#f0883e"))


def mean(values):
    return sum(values) / len(values)


def loadRuns(dbPath):
    connection = sqlite3.connect(dbPath)
    connection.row_factory = sqlite3.Row
    try:
        version = connection.execute(
            f"SELECT max(harness_version) FROM runs WHERE {QUALIFYING}").fetchone()[0]
        if version is None:
            return [], 0, 0
        rows = connection.execute(
            f"SELECT * FROM runs WHERE {QUALIFYING} AND harness_version = ? "
            "ORDER BY model_id, id", (version,)).fetchall()
        total = connection.execute(
            "SELECT count(*) FROM runs WHERE harness_version = ?", (version,)).fetchone()[0]
        return rows, version, total - len(rows)
    finally:
        connection.close()


def aggregate(rows):
    byModel = {}
    for row in rows:
        byModel.setdefault(row["model_id"], []).append(row)
    return [{
        "model": modelId,
        "runs": len(runs),
        "f1": mean([row["f1"] for row in runs]),
        "precision": mean([row["precision"] for row in runs]),
        "recall": mean([row["recall"] for row in runs]),
        "tokens": mean([row["total_tokens"] for row in runs]),
        "minutes": mean([row["duration_s"] for row in runs]) / 60,
    } for modelId, runs in sorted(byModel.items())]


def drawChart(summary, rows, path):
    labels = [entry["model"] for entry in summary]
    positions = list(range(len(summary)))
    figure, axes = plt.subplots(2, 2, figsize=(12, 8))

    width = 0.26
    scorePanel = axes[0][0]
    for offset, (key, colour) in zip((-width, 0.0, width), PANELS):
        scorePanel.bar([p + offset for p in positions],
                       [entry[key] for entry in summary], width, label=key, color=colour)
    scorePanel.set_title("Precision / recall / F1 (mean of qualifying runs)")
    scorePanel.set_ylim(0, 1)
    scorePanel.legend(fontsize=8)

    spread = axes[0][1]
    for index, label in enumerate(labels):
        scores = [row["f1"] for row in rows if row["model_id"] == label]
        spread.scatter([index] * len(scores), scores, s=50, color="#a371f7")
        spread.hlines(summary[index]["f1"], index - 0.28, index + 0.28, color="#a371f7")
    spread.set_title("F1 of every run, with the mean")
    spread.set_ylim(0, 1)

    axes[1][0].bar(positions, [entry["tokens"] / 1e6 for entry in summary], color="#d29922")
    axes[1][0].set_title("Tokens per run (millions, mean)")
    axes[1][1].bar(positions, [entry["minutes"] for entry in summary], color="#f85149")
    axes[1][1].set_title("Wall clock per run (minutes, mean)")

    for panel in axes.flat:
        panel.set_xticks(positions)
        panel.set_xticklabels(labels, rotation=18, ha="right", fontsize=8)
        panel.grid(axis="y", alpha=0.25)
    figure.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=130)


def buildSection(summary, version, excluded):
    lines = [MARK_START, "", "![Bug hunt model comparison](bug-hunt/charts/results.png)", ""]
    lines.append(f"Bug hunt audit scores over {sum(entry['runs'] for entry in summary)} "
                 f"qualifying runs (harness v{version}; "
                 f"{excluded} timed out, crashed or empty run(s) excluded):")
    lines.append("")
    lines.append("| model | runs | F1 | precision | recall | tokens | minutes |")
    lines.append("| --- | --: | --: | --: | --: | --: | --: |")
    for entry in summary:
        lines.append(f"| `{entry['model']}` | {entry['runs']} | {entry['f1']:.3f} "
                     f"| {entry['precision']:.3f} | {entry['recall']:.3f} "
                     f"| {entry['tokens'] / 1e6:.1f}M | {entry['minutes']:.1f} |")
    lines.append("")
    lines.append(MARK_END)
    return "\n".join(lines)


def updateReadme(text, section):
    if MARK_START in text and MARK_END in text:
        return text.split(MARK_START, 1)[0] + section + text.split(MARK_END, 1)[1]
    lines = text.splitlines(keepends=True)
    insertAt = 0
    while insertAt < len(lines) and lines[insertAt].strip():
        insertAt += 1
    return "".join(lines[:insertAt]) + "\n" + section + "\n" + "".join(lines[insertAt:])


def main():
    if not DB_PATH.exists():
        print(f"no {DB_PATH} on this branch, nothing to chart")
        return 0
    rows, version, excluded = loadRuns(DB_PATH)
    if not rows:
        print("no qualifying runs, README left unchanged")
        return 0
    summary = aggregate(rows)
    drawChart(summary, rows, CHART_PATH)
    README_PATH.write_text(
        updateReadme(README_PATH.read_text(encoding="utf-8"), buildSection(summary, version, excluded)),
        encoding="utf-8")
    print(f"chart: {CHART_PATH} from {len(rows)} runs over {len(summary)} models "
          f"({excluded} excluded)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
