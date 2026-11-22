"""Post-run scoring, run outside the agent: verify, idempotency, checkov, destroy."""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Score:
    verify_ok: bool = False
    apply_ok: bool = False
    idempotent: bool = False
    checkov_findings: int | None = None   # failed checks
    checkov_skipped: int | None = None    # checks suppressed in the code (#checkov:skip=...)
    destroy_ok: bool = False
    notes: list[str] = field(default_factory=list)


def _run(cmd: list[str], cwd: Path, env: dict, log, timeout: int) -> subprocess.CompletedProcess:
    log.write(f"\n$ {' '.join(cmd)}\n")
    log.flush()
    try:
        res = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        log.write(f"TIMEOUT after {timeout}s\n")
        return subprocess.CompletedProcess(cmd, 124, e.stdout or "", e.stderr or "")
    log.write(res.stdout[-20000:])
    log.write(res.stderr[-20000:])
    log.write(f"[exit {res.returncode}]\n")
    log.flush()
    return res


def _has_tf(workdir: Path) -> bool:
    return any(p.suffix == ".tf" for p in workdir.iterdir())


def _ensure_init(workdir: Path, env: dict, log) -> bool:
    res = _run(["terraform", "init", "-input=false", "-no-color"], workdir, env, log, 600)
    return res.returncode == 0


def _state_resources(workdir: Path, env: dict, log) -> list[str]:
    res = _run(["terraform", "state", "list", "-no-color"], workdir, env, log, 120)
    return [l for l in res.stdout.splitlines() if l.strip()] if res.returncode == 0 else []


def checkov_counts(workdir: Path, env: dict, log) -> tuple[int | None, int | None]:
    """(failed, skipped) checkov checks. No --quiet: it would hide skipped checks."""
    res = _run(
        ["checkov", "-d", ".", "--framework", "terraform", "-o", "json", "--compact",
         "--skip-path", ".terraform", "--skip-path", ".claude"],
        workdir, env, log, 600,
    )
    try:
        data = json.loads(res.stdout)
    except json.JSONDecodeError:
        return None, None
    reports = data if isinstance(data, list) else [data]
    return (sum(int(r.get("summary", {}).get("failed", 0)) for r in reports),
            sum(int(r.get("summary", {}).get("skipped", 0)) for r in reports))


def score(task_dir: Path, workdir: Path, env: dict, log_path: Path) -> Score:
    s = Score()
    with open(log_path, "a") as log:
        if not _has_tf(workdir) or not _ensure_init(workdir, env, log):
            s.notes.append("no-terraform-or-init-failed")
            return s

        resources = _state_resources(workdir, env, log)

        # 1. Second plan, before anything touches the emulator: 0 = no changes, 2 = drift, 1 = error.
        res = _run(["terraform", "plan", "-detailed-exitcode", "-input=false", "-no-color", "-lock=false"],
                   workdir, env, log, 600)
        s.apply_ok = bool(resources) and res.returncode in (0, 2)
        s.idempotent = bool(resources) and res.returncode == 0

        # 2. Behaviour check (the agent never saw this script).
        res = _run([sys.executable, "-I", str(task_dir / "verify.py"), str(workdir)],
                   workdir, env, log, 600)
        s.verify_ok = res.returncode == 0

        # 3. Static security / best-practice findings; suppressed checks are counted separately.
        s.checkov_findings, s.checkov_skipped = checkov_counts(workdir, env, log)

        # 4. Tear down.
        res = _run(["terraform", "destroy", "-auto-approve", "-input=false", "-no-color"],
                   workdir, env, log, 900)
        s.destroy_ok = res.returncode == 0 and not _state_resources(workdir, env, log)
    return s
