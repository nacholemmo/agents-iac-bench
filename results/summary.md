# Summary (mcp=off, 60 runs)

| level | config | runs | success_rate | apply_rate | idempotent_rate | destroy_rate | checkov_median | checkov_mean | checkov_skipped_mean | checkov_total_mean | turns_median | turns_total_median | duration_median_s | cost_median_usd |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| easy | multi | 10 | 100% | 100% | 100% | 100% | 0.0 | 1.0 | 0.8 | 1.8 | 6 | 28 | 276 | $0.77 |
| easy | single | 10 | 100% | 100% | 100% | 100% | 2.5 | 2.9 | 0.0 | 2.9 | 5 | 5 | 58 | $0.14 |
| medium | multi | 10 | 100% | 90% | 90% | 90% | 9.5 | 6.9 | 1.9 | 8.8 | 7 | 35 | 369 | $1.09 |
| medium | single | 10 | 100% | 100% | 100% | 100% | 9.0 | 9.6 | 0.0 | 9.6 | 9 | 9 | 108 | $0.24 |
| hard | multi | 10 | 100% | 100% | 100% | 100% | 4.0 | 5.3 | 3.1 | 8.4 | 7 | 34 | 405 | $1.18 |
| hard | single | 10 | 100% | 100% | 100% | 100% | 14.0 | 11.8 | 0.0 | 11.8 | 10 | 10 | 132 | $0.29 |
| all | multi | 30 | 100% | 97% | 97% | 97% | 2.0 | 4.4 | 1.9 | 6.3 | 6 | 32 | 367 | $1.07 |
| all | single | 30 | 100% | 100% | 100% | 100% | 7.0 | 8.1 | 0.0 | 8.1 | 8 | 8 | 114 | $0.22 |

success = verify.py passed; rates are fractions of runs; medians over runs. checkov = failed checks; checkov_skipped = checks the agent suppressed in the code with `#checkov:skip=...`; checkov_total = failed + skipped (means are per run). turns = main session API turns; turns_total adds subagent turns; duration, turns, tokens and cost are recomputed from transcripts (results/results_enriched.csv). mcp_calls = Terraform MCP tool calls per run (main session + subagents); mcp_used_rate = share of runs with at least one call.
