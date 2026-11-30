# Summary (mcp=on, 10 runs)

| level | config | runs | success_rate | apply_rate | idempotent_rate | destroy_rate | checkov_median | checkov_mean | checkov_skipped_mean | checkov_total_mean | turns_median | turns_total_median | duration_median_s | cost_median_usd | mcp_calls_mean | mcp_used_rate |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| medium | single | 5 | 100% | 100% | 100% | 100% | 8.0 | 8.8 | 0.0 | 8.8 | 10 | 10 | 130 | $0.28 | 0.0 | 0% |
| hard | single | 5 | 100% | 100% | 100% | 100% | 14.0 | 12.0 | 0.0 | 12.0 | 8 | 8 | 107 | $0.31 | 0.0 | 0% |
| all | single | 10 | 100% | 100% | 100% | 100% | 9.5 | 10.4 | 0.0 | 10.4 | 9 | 9 | 124 | $0.28 | 0.0 | 0% |

success = verify.py passed; rates are fractions of runs; medians over runs. checkov = failed checks; checkov_skipped = checks the agent suppressed in the code with `#checkov:skip=...`; checkov_total = failed + skipped (means are per run). turns = main session API turns; turns_total adds subagent turns; duration, turns, tokens and cost are recomputed from transcripts (results/results_enriched.csv). mcp_calls = Terraform MCP tool calls per run (main session + subagents); mcp_used_rate = share of runs with at least one call.
