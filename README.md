# agents-iac-bench

Does a team of Claude Code subagents write better Terraform than a single agent?

(Work in progress — full design, usage and limitations are filled in as the harness is built.)

## Environment (pinned for every run, both configurations)

| Component | Version |
|-----------|---------|
| Claude Code | 2.1.329 (headless `claude -p`, subscription auth) |
| Terraform | 1.15.9, AWS provider `~> 6.0` |
| Floci (AWS emulator) | server 2.5.0 `floci-always-free`, image `floci/floci@sha256:a0fbf944…58e19`, CLI 1.0.0 |
| Floci agent skill | `floci` from `floci-io/floci-cli` @ `2b721ae` (plugin.json 1.0.6), installed user-level at `~/.claude/skills/floci` |
| checkov | 3.4.6 |
