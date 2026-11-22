#!/usr/bin/env python3
"""Run the benchmark matrix: task x config x repetition. Resumable via results/results.csv.

Examples:
  uv run run.py --tasks 01 --configs single,multi --reps 1      # smoke test
  uv run run.py --reps 2                                         # full matrix (15 x 2 x 2 = 60)
  uv run run.py --mcp on --reps 2                                # stage 2 (Terraform MCP server)
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from bench import claude_runner, floci, metrics, safety
from bench.score import score

REPO = Path(__file__).resolve().parent
TASKS = REPO / "tasks"
RUNS = REPO / "runs"
RESULTS = REPO / "results" / "results.csv"

FIELDS = [
    "task", "level", "config", "mcp", "rep", "verify_ok", "apply_ok", "idempotent",
    "checkov_findings", "checkov_skipped", "destroy_ok", "turns", "duration_s", "wall_s", "input_tokens", "output_tokens",
    "cache_creation_tokens", "cache_read_tokens", "cost_usd", "stop_reason", "model", "claude_version", "session_id",
    "started_at", "log_path",
]


def discover_tasks(selected: list[str] | None) -> list[Path]:
    tasks = sorted(p for p in TASKS.iterdir() if (p / "prompt.md").exists())
    if selected:
        tasks = [t for t in tasks if any(t.name == s or t.name.startswith(f"{s}-") for s in selected)]
    return tasks


def done_keys() -> set[tuple]:
    if not RESULTS.exists():
        return set()
    with RESULTS.open() as f:
        return {(r["task"], r["config"], r["mcp"], r["rep"]) for r in csv.DictReader(f)}


def append_row(row: dict) -> None:
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    new = not RESULTS.exists()
    if not new:
        with RESULTS.open() as f:
            header = next(csv.reader(f), [])
        if header != FIELDS:
            raise SystemExit(f"{RESULTS} has different columns than this run.py; "
                             "migrate it first (e.g. uv run python -m bench.backfill_checkov)")
    with RESULTS.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow(row)


def run_one(task: Path, config: str, rep: int, args, env: dict) -> dict | None:
    level = json.loads((task / "meta.json").read_text())["level"]
    mcp_tag = "mcp" if args.mcp == "on" else "nomcp"
    workdir = RUNS / (config if args.mcp == "off" else f"{config}-{mcp_tag}") / task.name / str(rep)
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")

    print(f"[{started}] {task.name} | {config} | mcp={args.mcp} | rep {rep}: restarting floci", flush=True)
    floci.restart()
    claude_runner.prepare_workdir(workdir, task, config, mcp=args.mcp == "on")

    print("  running claude -p ...", flush=True)
    res = claude_runner.run_claude(
        workdir, config, env, model=args.model, effort=args.effort, max_turns=args.max_turns,
        mcp=args.mcp == "on", timeout_s=args.timeout,
    )
    api_error = res.get("api_error_status")
    limit_hit = "limit" in str(res.get("result", "")).lower() and res.get("is_error")
    if not res.data or api_error or limit_hit or (res.get("is_error") and not res.get("num_turns")):
        # No usable session (usage limit, auth, crash): do not record, so a later run retries it.
        print(f"  claude produced no result (exit {res.returncode}). stderr tail:\n"
              f"{(workdir / 'claude.stderr').read_text()[-1500:]}\n  {res.get('result', '')}", flush=True)
        return None
    usage = res.get("usage", {}) or {}
    print(f"  claude exit={res.returncode} turns={res.get('num_turns')} "
          f"stop={res.get('subtype')} {res.duration_s:.0f}s; scoring ...", flush=True)

    log_path = workdir / "score.log"
    s = score(task, workdir, env, log_path)
    row = {
        "task": task.name, "level": level, "config": config, "mcp": args.mcp, "rep": rep,
        "verify_ok": int(s.verify_ok), "apply_ok": int(s.apply_ok), "idempotent": int(s.idempotent),
        "checkov_findings": "" if s.checkov_findings is None else s.checkov_findings,
        "checkov_skipped": "" if s.checkov_skipped is None else s.checkov_skipped,
        "destroy_ok": int(s.destroy_ok), "turns": res.get("num_turns", ""),
        # Claude's own clock (excludes host suspend); wall_s includes everything.
        "duration_s": round(res.get("duration_ms", res.duration_s * 1000) / 1000, 1),
        "wall_s": round(res.duration_s, 1),
        "input_tokens": usage.get("input_tokens", ""),
        "output_tokens": usage.get("output_tokens", ""),
        "cache_creation_tokens": usage.get("cache_creation_input_tokens", ""),
        "cache_read_tokens": usage.get("cache_read_input_tokens", ""),
        "cost_usd": res.get("total_cost_usd", ""),
        "stop_reason": res.get("subtype") or f"exit{res.returncode}",
        "model": args.model, "claude_version": args.claude_version, "session_id": res.session_id, "started_at": started,
        "log_path": str(workdir.relative_to(REPO)),
    }
    # JSON turns/duration/usage cover only the last session segment when subagents run in the
    # background; use transcript- and modelUsage-derived values instead (see bench/metrics.py).
    derived = metrics.derive(workdir)
    for k in ("duration_s", "input_tokens", "output_tokens", "cache_creation_tokens",
              "cache_read_tokens", "cost_usd"):
        if derived.get(k) is not None:
            row[k] = derived[k]
    if "turns_main" in derived:
        row["turns"] = derived["turns_main"]
    print(f"  verify={s.verify_ok} apply={s.apply_ok} idempotent={s.idempotent} "
          f"checkov={s.checkov_findings} (+{s.checkov_skipped} skipped) destroy={s.destroy_ok}", flush=True)
    return row


def main() -> int:
    global RESULTS
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tasks", help="comma-separated task ids or names (default: all)")
    ap.add_argument("--configs", default="single,multi")
    ap.add_argument("--reps", type=int, default=2, help="repetitions per task x config")
    ap.add_argument("--max-turns", type=int, default=40, help="same limit for both configs")
    ap.add_argument("--model", default="claude-opus-5-5", help="pinned model for both configs")
    ap.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"])
    ap.add_argument("--mcp", default="off", choices=["off", "on"],
                    help="stage 2: give the agent the HashiCorp Terraform MCP server")
    ap.add_argument("--timeout", type=int, default=3600, help="seconds per claude run")
    ap.add_argument("--results", default=str(RESULTS),
                    help="CSV to append to (e.g. a scratch file for smoke tests)")
    ap.add_argument("--dry-run", action="store_true", help="list pending runs and exit")
    args = ap.parse_args()
    RESULTS = Path(args.results).resolve()

    safety.check_no_real_credentials()
    args.claude_version = claude_runner.claude_version()
    print(f"Claude Code {args.claude_version}")
    env = safety.sandbox_env({"TF_PLUGIN_CACHE_DIR": str(Path.home() / ".terraform.d" / "plugin-cache")})
    Path(env["TF_PLUGIN_CACHE_DIR"]).mkdir(parents=True, exist_ok=True)

    configs = [c.strip() for c in args.configs.split(",")]
    for c in configs:
        if c not in claude_runner.CONFIGS:
            ap.error(f"unknown config {c}")
    tasks = discover_tasks(args.tasks.split(",") if args.tasks else None)
    if not tasks:
        ap.error("no tasks matched")

    if RESULTS.exists():
        with RESULTS.open() as f:
            versions = {r.get("claude_version") for r in csv.DictReader(f)} - {None, ""}
        if versions and versions != {args.claude_version}:
            print(f"Claude Code is {args.claude_version} but results.csv has rows from {sorted(versions)}. "
                  "Refusing to mix versions: reinstall the same version or start a fresh results file.")
            return 3

    done = done_keys()
    pending = [(t, c, r) for r in range(1, args.reps + 1) for t in tasks for c in configs
               if (t.name, c, args.mcp, str(r)) not in done]
    print(f"{len(pending)} pending runs ({len(done)} rows already in {RESULTS})")
    if args.dry_run:
        for t, c, r in pending:
            print(f"  {t.name} {c} rep{r}")
        return 0

    for i, (t, c, r) in enumerate(pending, 1):
        print(f"--- {i}/{len(pending)}")
        row = run_one(t, c, r, args, env)
        if row is None:
            print("Stopping (usage limit or auth?). Rerun the same command later to resume.")
            return 2
        append_row(row)
    return 0


if __name__ == "__main__":
    sys.exit(main())
