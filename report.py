#!/usr/bin/env python3
"""Summarize results/results.csv by configuration and level: markdown table + chart.

  uv run report.py                 # writes results/summary.md and results/summary.png
  uv run report.py --mcp on        # only stage-2 rows -> summary_mcp-on.md / .png
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from bench.metrics import derive  # noqa: E402

REPO = Path(__file__).resolve().parent
RESULTS = REPO / "results"
LEVELS = ["easy", "medium", "hard", "all"]
# Categorical slots 1-2 of the validated default palette (blue, orange); fixed per config.
COLORS = {"single": "#2a78d6", "multi": "#eb6834"}
INK, MUTED, GRID, SURFACE = "#0b0b0b", "#52514e", "#e4e3df", "#fcfcfb"


def enrich(df: pd.DataFrame) -> pd.DataFrame:
    """Recompute turns/duration/tokens/cost from each run's transcripts (see bench/metrics.py)."""
    rows = []
    for _, r in df.iterrows():
        d = derive(REPO / r["log_path"])
        r = r.copy()
        for k in ("duration_s", "input_tokens", "output_tokens", "cache_creation_tokens",
                  "cache_read_tokens", "cost_usd"):
            if d.get(k) is not None:
                r[k] = d[k]
        r["turns"] = d.get("turns_main", r["turns"])
        r["turns_total"] = d.get("turns_total", r["turns"])
        r["subagent_calls"] = d.get("subagent_calls", 0)
        r["mcp_calls"] = d.get("mcp_calls", 0)
        rows.append(r)
    return pd.DataFrame(rows)


def summarize(df: pd.DataFrame) -> pd.DataFrame:
    if "checkov_skipped" not in df:
        df = df.assign(checkov_skipped=0)
    df = df.assign(checkov_total=df["checkov_findings"] + df["checkov_skipped"])
    df = pd.concat([df, df.assign(level="all")])
    g = df.groupby(["config", "level"])
    out = pd.DataFrame({
        "runs": g.size(),
        "success_rate": g["verify_ok"].mean(),
        "apply_rate": g["apply_ok"].mean(),
        "idempotent_rate": g["idempotent"].mean(),
        "destroy_rate": g["destroy_ok"].mean(),
        "checkov_median": g["checkov_findings"].median(),
        "checkov_mean": g["checkov_findings"].mean(),
        "checkov_skipped_mean": g["checkov_skipped"].mean(),
        "checkov_total_mean": g["checkov_total"].mean(),
        "turns_median": g["turns"].median(),
        "turns_total_median": g["turns_total"].median(),
        "duration_median_s": g["duration_s"].median(),
        "cost_median_usd": g["cost_usd"].median(),
        "mcp_calls_mean": g["mcp_calls"].mean(),
        "mcp_used_rate": g["mcp_calls"].apply(lambda x: (x > 0).mean()),
    }).reset_index()
    out["level"] = pd.Categorical(out["level"], LEVELS, ordered=True)
    return out.sort_values(["level", "config"])


def to_markdown(s: pd.DataFrame, show_mcp: bool = False) -> str:
    cols = ["level", "config", "runs", "success_rate", "apply_rate", "idempotent_rate", "destroy_rate",
            "checkov_median", "checkov_mean", "checkov_skipped_mean", "checkov_total_mean", "turns_median", "turns_total_median", "duration_median_s", "cost_median_usd"]
    if show_mcp:
        cols += ["mcp_calls_mean", "mcp_used_rate"]
    fmt = {
        "success_rate": "{:.0%}", "apply_rate": "{:.0%}", "idempotent_rate": "{:.0%}", "destroy_rate": "{:.0%}",
        "checkov_median": "{:.1f}", "checkov_mean": "{:.1f}", "checkov_skipped_mean": "{:.1f}",
        "checkov_total_mean": "{:.1f}", "turns_median": "{:.0f}", "turns_total_median": "{:.0f}", "duration_median_s": "{:.0f}",
        "cost_median_usd": "${:.2f}", "mcp_calls_mean": "{:.1f}", "mcp_used_rate": "{:.0%}",
    }
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in s[cols].iterrows():
        cells = []
        for c in cols:
            v = r[c]
            cells.append("–" if pd.isna(v) else fmt.get(c, "{}").format(v))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def chart(s: pd.DataFrame, path: Path) -> None:
    panels = [("success_rate", "Verified success rate", True), ("idempotent_rate", "Idempotent rate", True),
              ("checkov_mean", "Mean checkov findings: failed + suppressed (hatched)", False), ("turns_total_median", "Median turns (incl. subagents)", False)]
    configs = [c for c in COLORS if c in set(s["config"])]
    fig, axes = plt.subplots(2, 2, figsize=(10, 7), facecolor=SURFACE)
    width = 0.8 / max(len(configs), 1)
    for ax, (col, title, pct) in zip(axes.flat, panels):
        ax.set_facecolor(SURFACE)
        for i, cfg in enumerate(configs):
            sub = s[s["config"] == cfg].set_index("level").reindex(LEVELS)
            xs = [j + (i - (len(configs) - 1) / 2) * width for j in range(len(LEVELS))]
            ax.bar(xs, sub[col].fillna(0), width * 0.92, color=COLORS[cfg], label=cfg, zorder=2)
            if col == "checkov_mean":
                # Checks the agent suppressed with #checkov:skip, stacked on top of the failed ones.
                ax.bar(xs, sub["checkov_skipped_mean"].fillna(0), width * 0.92, bottom=sub[col].fillna(0),
                       color=SURFACE, edgecolor=COLORS[cfg], hatch="////", linewidth=1, zorder=2)
        ax.set_title(title, loc="left", color=INK, fontsize=11)
        ax.set_xticks(range(len(LEVELS)), LEVELS, color=MUTED)
        ax.tick_params(colors=MUTED, length=0)
        ax.grid(axis="y", color=GRID, linewidth=0.8, zorder=0)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color(GRID)
        if pct:
            ax.set_ylim(0, 1)
            ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    handles, labels = axes.flat[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper right", frameon=False, ncols=len(configs))
    fig.suptitle("Single agent vs multi-agent team (Terraform on Floci)", x=0.02, ha="left", color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(path, dpi=150, facecolor=SURFACE)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", default=str(RESULTS / "results.csv"))
    ap.add_argument("--out", default=str(RESULTS), help="output directory")
    ap.add_argument("--mcp", default="off", choices=["off", "on", "any"])
    args = ap.parse_args()

    df = pd.read_csv(args.csv)
    if args.mcp != "any":
        df = df[df["mcp"] == args.mcp]
    if df.empty:
        raise SystemExit("no rows to report")
    df = enrich(df)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    sfx = "" if args.mcp == "off" else f"_mcp-{args.mcp}"  # stage 1 keeps the plain names
    df.to_csv(out / f"results_enriched{sfx}.csv", index=False)
    s = summarize(df)
    md = to_markdown(s, show_mcp=args.mcp != "off")
    (out / f"summary{sfx}.md").write_text(
        f"# Summary (mcp={args.mcp}, {len(df)} runs)\n\n{md}\n\n"
        "success = verify.py passed; rates are fractions of runs; medians over runs. "
        "checkov = failed checks; checkov_skipped = checks the agent suppressed in the code with "
        "`#checkov:skip=...`; checkov_total = failed + skipped (means are per run). "
        "turns = main session API turns; turns_total adds subagent turns; duration, turns, tokens and "
        "cost are recomputed from transcripts (results/results_enriched.csv). "
        "mcp_calls = Terraform MCP tool calls per run (main session + subagents); "
        "mcp_used_rate = share of runs with at least one call.\n")
    chart(s, out / f"summary{sfx}.png")
    print(md)
    print(f"\nwrote {out / f'summary{sfx}.md'} and {out / f'summary{sfx}.png'}")


if __name__ == "__main__":
    main()
