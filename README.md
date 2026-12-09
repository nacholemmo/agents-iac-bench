# agents-iac-bench

**English** · [Español](README.es.md)

Does a team of Claude Code subagents write better Terraform than a single agent?

This repo runs the same natural-language infrastructure requests through two Claude Code
configurations, in headless mode (`claude -p`, subscription auth, no API key). It scores the
result against [Floci](https://floci.io), a local AWS emulator on `localhost:4566`. Nothing ever
touches a real AWS account.

## Design

### Stage 1 (current): single vs multi

| Config | What the agent gets |
|--------|---------------------|
| `single` | Claude Code alone. The `Agent` tool is disallowed, so it cannot spawn subagents. |
| `multi` | Claude Code as a **coordinator** (`templates/multi/coordinator.md` is appended to the system prompt), plus four subagents in `.claude/agents/`: **planner** (resource plan), **writer** (HCL), **reviewer** (security and best practices, runs checkov, returns changes) and **operator** (init/plan/apply, returns errors to the writer). |

Everything else is identical between the two configurations:

- the same `prompt.md` text, sent on stdin;
- the same model (`--model`, default `claude-opus-5-5`) and effort (`--effort`, default `medium`);
- the same `--max-turns` (default 40);
- the same workspace: `prompt.md`, the base `provider.tf` pointing at Floci, and a workspace
  `CLAUDE.md` with the "Local cloud (floci)" rules (`templates/run_CLAUDE.md`);
- the same tool permissions, in `--permission-mode dontAsk`, so anything not allow-listed is
  denied. The agent can read and edit files in its own workdir and read the Floci skill. It can
  run `terraform *`, `checkov *`, `aws *` (the environment is forced to `test`/`test` and
  `localhost:4566`), the read-only helpers `cat`, `tail` and `echo`, and read-only `floci`
  commands (`status`, `env`, `wait`, `services`, `version`). It cannot stop or restart the
  emulator, run Python or use the web. Claude Code's path checks stop `cat`/`tail` from
  reading outside the workdir (tested). The benchmark's own files (`tasks/`, `results/`,
  `templates/`, `bench/`) are
  explicitly denied. The repo-level `CLAUDE.md` is excluded with `claudeMdExcludes`.
- the same environment, including the Floci agent skill (see below). MCP servers are off
  (`--strict-mcp-config`, and the claude.ai connectors are disabled).

### Stage 2 (pilot): Terraform MCP server on/off

`mcp/terraform-mcp.json` runs HashiCorp's Terraform MCP server with Docker
(`hashicorp/terraform-mcp-server:1.4.1`, pull it first). Without an HCP Terraform token it
exposes 9 read-only tools for the public registry: provider and module docs, latest versions
and policies. Nothing in it can create infrastructure.

`run.py --mcp on` passes the server to both configurations and allows its tools:

- **Subagents get it too.** A subagent only gets the tools in its frontmatter, so in `multi`
  every agent's `tools:` line also gets `mcp__terraform` in stage 2. Otherwise only the
  coordinator, which writes no code, could use it.
- **Tool loading is Claude Code's default.** MCP tools are *deferred*: the agent sees their
  names and must load them with ToolSearch before calling them. This keeps the MCP server as
  the only difference from stage 1. As a result, agents may rarely call it. In the smoke test
  on task 10, neither config did. `report.py --mcp on` therefore shows `mcp_calls_mean` and
  `mcp_used_rate`, counted from the main and subagent transcripts. Read the stage-2 deltas
  together with those two columns.

Results are keyed by `mcp`, so stage-1 and stage-2 rows live in the same CSV, and
`runs/<config>-mcp/` keeps their workdirs apart. `report.py --mcp on` writes
`results/summary_mcp-on.md` / `.png` and leaves the stage-1 summary alone.

### Dataset

15 requests in `tasks/NN-name/`. Each has a `prompt.md` written as a person would ask, with
resource names but no implementation hints, plus a `verify.py` and a `meta.json` with the
level. **The agent never sees `verify.py`.** Each `verify.py` uses boto3 against
`localhost:4566` to test *behaviour*, not HCL. For example, it uploads a file and waits for the
DynamoDB record, or it publishes with a message attribute and checks which queue receives it.

| # | Level | Request | What `verify.py` checks |
|---|-------|---------|-------------------------|
| 01 | easy | S3 bucket with versioning | overwrite a file, then read back the old version |
| 02 | easy | SQS queue + DLQ (maxReceiveCount 3) | a message received 3 times moves to the DLQ |
| 03 | easy | DynamoDB table with PK, SK and TTL | key schema, TTL on `expires_at`, many sessions per user |
| 04 | easy | SNS topic → SQS subscription | a published message arrives in the queue |
| 05 | easy | 3 SSM parameters under one path | `GetParametersByPath` returns the 3 values |
| 06 | medium | S3 upload notifies SQS | uploading an object produces an `ObjectCreated` message |
| 07 | medium | Python Lambda writes to DynamoDB | invoking twice stores 2 records with unique ids |
| 08 | medium | SQS triggers a Lambda | sending a job produces `<job_id>.json` in S3 |
| 09 | medium | Secrets Manager secret read by a Lambda | the key is not in env vars; rotating the secret changes the Lambda's output |
| 10 | medium | API Gateway HTTP API → Lambda (JSON) | `GET /hello` returns 200 with JSON `{"message": "hello"}` |
| 11 | hard | S3 → SQS → Lambda → DynamoDB | uploading a file creates a record with the right size; the queue has a DLQ |
| 12 | hard | SNS fan-out to 2 queues with a filter policy | each region reaches only its own queue |
| 13 | hard | DynamoDB Stream → Lambda → SQS | an insert sends a message and an update does not |
| 14 | hard | reusable module for dev and prod | names and tags on both envs; state shows one module used twice |
| 15 | hard | least-privilege IAM for a Lambda | the Lambda reads `monthly/` and its policies allow only `s3:GetObject` on `monthly/*` plus logs, with no wildcards |

Before fixing the list, a probe against the installed Floci (2.5.0) confirmed that every
service and integration used here works. No task had to be replaced. Each `verify.py` was
checked against a reference solution kept outside the repo: it fails on an empty emulator and
passes on a correct deployment.

### One run

For each task × config × repetition, `run.py`:

1. Restarts Floci from scratch (`floci aws stop` + `floci aws start --detach` + `floci aws wait`)
   and asserts the emulator is empty. Leftover Lambda containers are removed.
2. Creates `runs/<config>/<task>/<rep>/` with only `prompt.md`, `provider.tf`, the workspace
   `CLAUDE.md` and, for `multi`, `.claude/agents/`.
3. Runs `claude -p --output-format json` there, with the flags above. The exact command is
   saved in `claude_cmd.json`, the result in `claude.json`, and the session transcript,
   including subagent transcripts, in `transcript.jsonl` / `transcript/`.
4. Scores it outside the agent, logging to `score.log`, in this order:
   1. `terraform plan -detailed-exitcode`, which gives `apply_ok` (state is non-empty and the
      plan does not error) and `idempotent` (exit code 0);
   2. `verify.py`, which gives `verify_ok`;
   3. `checkov`, which gives the number of failed checks (`checkov_findings`) and of checks
      the agent suppressed in the code with `#checkov:skip=...` (`checkov_skipped`);
   4. `terraform destroy`, which gives `destroy_ok` (it succeeds and leaves the state empty).
5. Appends a row to `results/results.csv`.

The CSV columns are: `task, level, config, mcp, rep, verify_ok, apply_ok, idempotent,
checkov_findings, checkov_skipped, destroy_ok, turns, duration_s (Claude's own `duration_ms`, which excludes
host suspend), wall_s, input_tokens, output_tokens,
cache_creation_tokens, cache_read_tokens, cost_usd, stop_reason, model, session_id,
started_at, log_path`.

**Resumable:** a run whose `(task, config, mcp, rep)` is already in the CSV is skipped. If
`claude` returns no result (for example, the subscription usage limit), the run is **not**
recorded and `run.py` stops. Rerun the same command later to continue.

## How to run

Prerequisites: Docker, the [floci CLI](https://floci.io), Terraform ≥ 1.6, `uv`, checkov
(`uv tool install checkov`), Claude Code logged in with a subscription, and the Floci skill
(`npx skills add floci-io/floci-cli -g -a claude-code`).

```sh
uv sync
floci aws start --detach && floci aws wait

uv run run.py --tasks 01 --configs single,multi --reps 1   # smoke test (2 runs)
uv run run.py --dry-run                                     # list pending runs
systemd-inhibit --what=sleep:idle uv run run.py --reps 2     # full stage 1: 15 x 2 x 2 = 60 runs (no suspend)
uv run report.py                                            # results/summary.md + summary.png

docker pull hashicorp/terraform-mcp-server:1.4.1
systemd-inhibit --what=sleep:idle uv run run.py --mcp on --reps 2   # stage 2: 60 more runs
uv run report.py --mcp on                                  # results/summary_mcp-on.md + .png
```

Useful flags: `--max-turns`, `--model`, `--effort`, `--timeout` (seconds per claude run),
`--results PATH` (append to another CSV, for smoke tests),
`--tasks 01,11` (ids or names).

`report.py` builds a table by configuration and level with these columns: success rate
(verify), apply rate, idempotency rate, destroy rate, checkov findings (median and mean failed,
mean suppressed, mean failed + suppressed), median turns, median duration and median cost. It also draws a 2×2 bar chart of the main metrics.

## Safety

- `bench/safety.py` aborts the run if it finds `AWS_PROFILE`, non-`test` access keys, session
  tokens, a non-local `AWS_ENDPOINT_URL` or `~/.aws/credentials`.
- Every child process (claude, terraform, checkov, verify) gets an environment with these
  settings: `test`/`test` credentials, `AWS_ENDPOINT_URL=http://localhost:4566`,
  `AWS_CONFIG_FILE` and `AWS_SHARED_CREDENTIALS_FILE` set to `/dev/null`, and
  `ANTHROPIC_API_KEY` removed so the subscription is used.
- `provider.tf` hard-codes fake credentials and localhost endpoints for every service used.

## Environment (pinned for every run, both configurations)

| Component | Version |
|-----------|---------|
| Claude Code | 2.1.330 (headless `claude -p`, subscription auth). Auto-update is disabled inside runs, the version is stored per row (`claude_version`), and `run.py` refuses to mix versions in one results file. |
| Terraform | 1.15.9, AWS provider `~> 6.0` (6.73.0 at build time) |
| Floci (AWS emulator) | server 2.5.0 `floci-always-free`, image `floci/floci@sha256:a0fbf944…58e19`, CLI 1.0.0 |
| Floci agent skill | **installed** user-level at `~/.claude/skills/floci`: skill `floci` from `floci-io/floci-cli` @ commit `2b721ae` (plugin.json version 1.0.6). Present for both configs in every run. |
| checkov | 3.4.6 |

## Results (stage 1)

60 runs (15 tasks × 2 configs × 2 reps), all on Claude Code 2.1.330 with `claude-opus-5-5` and
effort `medium`, with MCP off. The raw data is in `results/results.csv`, with metrics recomputed
from transcripts in `results/results_enriched.csv`. The full table is in `results/summary.md`.

![Single vs multi summary](results/summary.png)

Checkov columns are means per run. *Failed* is what checkov reports as failing. *Suppressed*
counts checks the agent silenced in the code with `#checkov:skip=...`.

| Level | Config | Verified success | Idempotent | Checkov failed | Checkov suppressed | Failed + suppressed | Median turns (incl. subagents) | Median duration | Median est. cost |
|-------|--------|---:|---:|---:|---:|---:|---:|---:|---:|
| easy | single | 100% | 100% | 2.9 | 0 | 2.9 | 5 | 58 s | $0.14 |
| easy | multi | 100% | 100% | 1.0 | 0.8 | 1.8 | 28 | 276 s | $0.77 |
| medium | single | 100% | 100% | 9.6 | 0 | 9.6 | 9 | 108 s | $0.24 |
| medium | multi | 100% | 90% | 6.9 | 1.9 | 8.8 | 35 | 369 s | $1.09 |
| hard | single | 100% | 100% | 11.8 | 0 | 11.8 | 10 | 132 s | $0.29 |
| hard | multi | 100% | 100% | 5.3 | 3.1 | 8.4 | 34 | 405 s | $1.18 |
| **all** | **single** | **100%** | **100%** | **8.1** | **0** | **8.1** | **8** | **114 s** | **$0.22** |
| **all** | **multi** | **100%** | **97%** | **4.4** | **1.9** | **6.3** | **32** | **367 s** | **$1.07** |

What the numbers show:

- **No difference in function.** Both configurations passed `verify.py` in all 30 of their
  runs. With this model, the dataset does not separate the two configs on success.
- **The team ships fewer checkov findings, but part of the gap is suppression.**
  - **Failed checks alone:** multi has 4.4 per run against single's 8.1.
  - **Suppressions:** in 10 of its 30 runs, multi silenced 58 checks with `#checkov:skip`.
    Single never did.
  - **Failed + suppressed:** the gap shrinks to 6.3 against 8.1.
  - **Examples of suppression:** task 13 goes from 0 vs 10 (failed only) to 9 vs 10, and task
    09 goes from 5 vs 9 to 10 vs 9.
  - **What the suppressions cover:** mostly Lambda hardening (X-Ray, code signing, VPC, DLQ,
    reserved concurrency, env-var encryption), CloudWatch log KMS and retention, and
    DynamoDB CMKs. Each one carries a written reason, for example "X-Ray tracing not
    available in the local emulator" or "not required for this demo". Most of these reasons
    are fair for a local demo, but the infrastructure did not change.
- **Where the team really fixes things.** These are checks single fails and multi passes
  without suppressing them:

  | Check (failed resources, all 30 runs) | Multi | Single |
  |-------|---:|---:|
  | SQS encryption (CKV_AWS_27) | 0 | 25 |
  | S3 versioning | 0 | 12 |
  | S3 lifecycle | 1 | 14 |
  | S3 public access block | 0 | 8 |
  | DynamoDB point-in-time recovery | 0 | 8 |
  | SSM SecureString | 0 | 6 |

  On the Lambda checks it fixes nothing: it suppresses them or leaves them failing, as single
  does. Both configs always fail S3 cross-region replication, KMS-by-default and access
  logging, which are noise for these requests. The likely driver is the reviewer subagent,
  which runs checkov and sends fixes, or suppressions, back to the writer.
- **The team costs much more.** Multi takes about 5× the estimated cost, 3× the duration and
  4× the turns.
- **What the comparison measures.** Single also had `checkov` allowed but was never told to use
  it. So the comparison is "a team with a review step" against "a single agent with no review
  instruction", not subagents in isolation. A natural follow-up is a `single` variant whose
  prompt asks it to review with checkov before applying.
- **The one non-idempotent row is a scoring artifact.** In task 09 (multi, rep 2), the agent
  made the API key a required Terraform variable with no default, so the key never lands in a
  file. It then passed the key with `-var` at apply time. `verify.py` passed. The harness then
  runs `plan` and `destroy` without inputs, and both fail with "No value for required
  variable", so the row has `apply_ok`, `idempotent` and `destroy_ok` set to false. The row is
  kept as is, because the rules were the same for both configs. Still, it shows a
  deliberate design choice, not a broken deployment.

## Results (stage 2 pilot)

Before spending a full 60-run matrix, a pilot ran `single` with `--mcp on` on the medium and
hard tasks, one rep each (10 runs). Tasks 06–11 ran on 2026-11-22. The subscription's weekly
limit stopped the pilot there. Tasks 12–15 ran on 2026-11-30, on the same Claude Code 2.1.330.
By then the global install had auto-updated, so a separate copy of 2.1.330 was put first on
`PATH` (see "Pinning the Claude Code version" below). The full table is in
`results/summary_mcp-on.md`.

| Task | MCP calls | Verified | Checkov failed (MCP on) | Checkov failed (stage 1, rep 1) | Est. cost (MCP on) | Est. cost (stage 1, rep 1) |
|------|---:|:---:|---:|---:|---:|---:|
| 06 | 0 | ✓ | 5 | 7 | $0.23 | $0.22 |
| 07 | 0 | ✓ | 10 | 10 | $0.28 | $0.24 |
| 08 | 0 | ✓ | 14 | 15 | $0.39 | $0.30 |
| 09 | 0 | ✓ | 8 | 8 | $0.29 | $0.21 |
| 10 | 0 | ✓ | 7 | 7 | $0.19 | $0.24 |
| 11 | 0 | ✓ | 18 | 16 | $0.42 | $0.33 |
| 12 | 0 | ✓ | 3 | 3 | $0.18 | $0.16 |
| 13 | 0 | ✓ | 9 | 11 | $0.31 | $0.42 |
| 14 | 0 | ✓ | 16 | 16 | $0.25 | $0.22 |
| 15 | 0 | ✓ | 14 | 14 | $0.33 | $0.39 |

- **The agent never called the MCP server.** It made no calls in any of the 10 pilot runs,
  nor in the 2 earlier smoke runs on task 10 (one single, one multi). The tools load deferred,
  so the agent sees only their names. The only ToolSearch call in the pilot (task 06–11 batch)
  loaded `Monitor`, not the MCP tools. Tasks 12–15 made no ToolSearch calls. With Claude Code's
  default tool loading, this model writes AWS Terraform without consulting the registry.
- Every run passed `verify.py`, applied, was idempotent and destroyed cleanly. Checkov findings
  match stage 1 (median 8 vs 9 on medium, 14 vs 14 on hard). Median cost is $0.28 vs $0.24 on
  medium and $0.31 vs $0.29 on hard, which is within run-to-run variation.
- **Conclusion:** with default tool loading, adding the Terraform MCP server changes nothing
  measurable, because it is not used. A full stage 2 would mostly re-measure stage 1. To
  measure what the MCP adds *when used*, load the tools eagerly (`ENABLE_TOOL_SEARCH=false`).
  Then rerun stage 1 the same way too, so that the MCP server stays the only difference
  between the stages.

### Pinning the Claude Code version

`run.py` refuses to add rows from a Claude Code version that differs from the one already in
`results.csv`. If the global install has auto-updated, install the pinned version in a
separate folder and put it first on `PATH` for the run only:

```
npm install --prefix /path/to/cc-2.1.330 --no-save @anthropic-ai/claude-code@2.1.330
PATH="/path/to/cc-2.1.330/node_modules/.bin:$PATH" DISABLE_AUTOUPDATER=1 uv run run.py ...
```

## Limitations

- **An emulator is not AWS.** Floci does not enforce IAM policies, resource quotas or most
  service limits, and signatures are not verified. A run that passes here can still fail on
  real AWS, for example because of a missing permission or a name collision. Task 15 inspects
  the IAM policies statically for this reason.
- **Turn limits and the JSON summary in `multi`.** Subagents run in the background, and every
  subagent notification wakes the coordinator again. Because of that, `claude -p`'s final JSON
  reports `num_turns`, `duration_ms` and `usage` only for the *last segment* of the session.
  `total_cost_usd` and `modelUsage` are cumulative. `bench/metrics.py` recomputes the metrics
  from the saved transcripts:
  - `turns` is the API turns of the main session;
  - `turns_total` adds the subagent turns;
  - `duration_s` runs from the first to the last transcript event;
  - tokens come from `modelUsage`.

  `report.py` applies this to every row and writes `results/results_enriched.csv`. For the
  same reason, `--max-turns` caps each segment of the coordinator, not the whole `multi`
  session or the subagents. Compare `turns_total`, cost and duration, not only `turns`.
- **Cost is an estimate.** `total_cost_usd` is computed by Claude Code from token usage at API
  prices. On a subscription you are not billed this amount.
- **Shared user-level context.** Your user-level `CLAUDE.md`, skills and plugins load in both
  configurations. They are identical for both but are part of the environment. Project
  `CLAUDE.md` files from the repo are excluded.
- **Small samples.** 15 tasks × a few repetitions give wide confidence intervals. LLM runs are
  non-deterministic, so use at least 2 repetitions.
- **Scoring assumes a root that runs without inputs.** The post-run `plan` and `destroy` pass
  no `-var` values. A configuration that needs inputs at plan time is scored as not applied,
  not idempotent and not destroyed, even when it works. Task 09 has one such row.
- `checkov` counts failed checks. Some of them, such as KMS CMKs or cross-region replication,
  are debatable for these requests. Read them as relative, not absolute.
