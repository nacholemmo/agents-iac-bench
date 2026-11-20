# agents-iac-bench

Benchmark: single Claude Code agent vs. a coordinator + 4 subagents writing Terraform for AWS,
scored against the Floci emulator. See README.md for the design.

- Python via `uv` (`uv run run.py ...`, `uv run report.py`).
- `tasks/NN-name/` holds `prompt.md` (given to the agent), `verify.py` (never given to the agent)
  and `meta.json` (level).
- `templates/` is what gets copied into each run workdir. Changing it changes the experiment:
  keep single and multi identical except for `templates/multi/`.
- Never launch the full matrix of runs; the user launches it from the terminal.

## Local cloud (floci)

- Never run anything against a real AWS account. Credentials are always `test`/`test` and every
  endpoint is `http://localhost:4566`. If real credentials show up in the environment
  (`AWS_PROFILE`, non-test keys, `~/.aws/credentials`), stop.
- Always start the emulator before testing: `floci aws start --detach && floci aws wait`,
  then `eval "$(floci aws env -o text)"`.
- To get a clean state, restart it: `floci aws stop && floci aws start --detach && floci aws wait`
  (state is in memory; a new container starts empty).
