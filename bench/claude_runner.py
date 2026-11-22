"""Build and run one headless `claude -p` session for a configuration."""

from __future__ import annotations

import json
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TEMPLATES = REPO / "templates"
MCP_TERRAFORM = REPO / "mcp" / "terraform-mcp.json"
SKILL_DIR = Path.home() / ".claude" / "skills" / "floci"

CONFIGS = ("single", "multi")

# Bash commands the agent may run. Identical for both configurations.
BASH_ALLOW = [
    "Bash(terraform *)",
    "Bash(checkov *)",
    "Bash(floci aws status*)",
    "Bash(floci aws env*)",
    "Bash(floci aws wait*)",
    "Bash(floci aws services*)",
    "Bash(floci aws version*)",
    "Bash(floci status*)",
    "Bash(floci env*)",
    "Bash(floci wait*)",
    "Bash(floci services*)",
    "Bash(floci version*)",
    # Read-only helpers (the AWS env is forced to test/test + localhost by bench/safety.py).
    "Bash(aws *)",
    "Bash(cat *)",
    "Bash(tail *)",
    "Bash(echo *)",
]


@dataclass
class ClaudeResult:
    returncode: int
    duration_s: float
    data: dict
    session_id: str

    def get(self, key, default=None):
        return self.data.get(key, default)


def claude_version() -> str:
    out = subprocess.run(["claude", "--version"], capture_output=True, text=True)
    return out.stdout.split()[0] if out.stdout else "unknown"


def prepare_workdir(workdir: Path, task_dir: Path, config: str, mcp: bool = False) -> None:
    """Copy only what the agent is allowed to see. verify.py is never copied."""
    if workdir.exists():
        shutil.rmtree(workdir)
    workdir.mkdir(parents=True)
    shutil.copy(task_dir / "prompt.md", workdir / "prompt.md")
    shutil.copy(TEMPLATES / "provider.tf", workdir / "provider.tf")
    shutil.copy(TEMPLATES / "run_CLAUDE.md", workdir / "CLAUDE.md")
    if config == "multi":
        shutil.copytree(TEMPLATES / "multi" / "agents", workdir / ".claude" / "agents")
        if mcp:
            # Subagents only get the tools listed in their frontmatter. In stage 2 every subagent
            # also gets the Terraform MCP server, so the team sees the same tools as `single`.
            for f in (workdir / ".claude" / "agents").glob("*.md"):
                lines = f.read_text().splitlines(keepends=True)
                i = next(n for n, l in enumerate(lines) if l.startswith("tools:"))
                lines[i] = lines[i].rstrip("\n") + ", mcp__terraform\n"
                f.write_text("".join(lines))
    # Own (empty) git repo: otherwise Claude Code injects the benchmark repo's git status and
    # commit messages into the system prompt.
    subprocess.run(["git", "init", "-q", str(workdir)], check=True)


def _settings(workdir: Path) -> dict:
    wd = str(workdir.resolve())
    allow = [
        f"Read(/{wd}/**)",
        f"Edit(/{wd}/**)",
        f"Write(/{wd}/**)",
        f"Read(/{SKILL_DIR}/**)",
        "Glob",
        "Grep",
        "Skill",
        "TodoWrite",
        *BASH_ALLOW,
    ]
    return {
        "permissions": {
            "defaultMode": "dontAsk",
            "allow": allow,
            # The benchmark's own files must stay invisible even if a tool is pointed at them.
            "deny": [
                f"Read(/{REPO}/tasks/**)",
                f"Read(/{REPO}/results/**)",
                f"Read(/{REPO}/templates/**)",
                f"Read(/{REPO}/bench/**)",
                f"Read(/{REPO}/*.py)",
                "WebFetch",
                "WebSearch",
            ],
        },
        # The repo-level CLAUDE.md describes the benchmark (verify.py etc.): keep it out.
        "claudeMdExcludes": [str(REPO / "CLAUDE.md")],
        "autoMemoryEnabled": False,
    }


def build_command(workdir: Path, config: str, *, model: str, effort: str, max_turns: int,
                  mcp: bool, session_id: str) -> list[str]:
    settings = _settings(workdir)
    if config == "multi":
        settings["permissions"]["allow"].append("Agent")
    cmd = [
        "claude", "-p",
        "--output-format", "json",
        "--model", model,
        "--effort", effort,
        "--max-turns", str(max_turns),
        "--permission-mode", "dontAsk",
        "--settings", "__SETTINGS__",
        "--session-id", session_id,
        "--strict-mcp-config",
    ]
    if mcp:  # Stage 2 only: HashiCorp Terraform MCP server (docker).
        settings["permissions"]["allow"].append("mcp__terraform")
        cmd += ["--mcp-config", str(MCP_TERRAFORM)]
    if config == "single":
        cmd += ["--disallowedTools", "Agent"]
    else:
        cmd += ["--append-system-prompt", (TEMPLATES / "multi" / "coordinator.md").read_text()]
    cmd[cmd.index("__SETTINGS__")] = json.dumps(settings)
    return cmd


def _copy_transcript(workdir: Path, session_id: str) -> None:
    """Copy the session transcript (and subagent transcripts) next to the run for auditing."""
    projects = Path.home() / ".claude" / "projects"
    for path in projects.glob(f"*/{session_id}.jsonl"):
        shutil.copy(path, workdir / "transcript.jsonl")
        sub = path.with_suffix("")
        if sub.is_dir():
            shutil.copytree(sub, workdir / "transcript", dirs_exist_ok=True)
        break


def run_claude(workdir: Path, config: str, env: dict, *, model: str, effort: str, max_turns: int,
               mcp: bool, timeout_s: int) -> ClaudeResult:
    session_id = str(uuid.uuid4())
    cmd = build_command(workdir, config, model=model, effort=effort, max_turns=max_turns,
                        mcp=mcp, session_id=session_id)
    prompt = (workdir / "prompt.md").read_text()
    (workdir / "claude_cmd.json").write_text(json.dumps(cmd, indent=2))
    # No auto-update mid-experiment (it swaps the binary and changes the environment).
    env = {**env, "ENABLE_CLAUDEAI_MCP_SERVERS": "false", "DISABLE_AUTOUPDATER": "1"}
    t0 = time.time()
    try:
        res = subprocess.run(cmd, cwd=workdir, env=env, input=prompt, capture_output=True,
                             text=True, timeout=timeout_s)
        rc, out, err = res.returncode, res.stdout, res.stderr
    except subprocess.TimeoutExpired as e:
        rc, out, err = 124, (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or ""), "timeout"
    duration = time.time() - t0
    (workdir / "claude.json").write_text(out)
    (workdir / "claude.stderr").write_text(err)
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        data = {}
    _copy_transcript(workdir, session_id)
    return ClaudeResult(rc, duration, data, session_id)
