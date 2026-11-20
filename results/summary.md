# Summary (mcp=off, 2 runs)

| level | config | runs | success_rate | apply_rate | idempotent_rate | destroy_rate | checkov_median | turns_median | duration_median_s | cost_median_usd |
|---|---|---|---|---|---|---|---|---|---|---|
| easy | multi | 1 | 100% | 100% | 100% | 100% | 4.0 | 6 | 354 | $0.97 |
| easy | single | 1 | 100% | 100% | 100% | 100% | 5.0 | 6 | 61 | $0.15 |
| all | multi | 1 | 100% | 100% | 100% | 100% | 4.0 | 6 | 354 | $0.97 |
| all | single | 1 | 100% | 100% | 100% | 100% | 5.0 | 6 | 61 | $0.15 |

success = verify.py passed; rates are fractions of runs; medians over runs.
