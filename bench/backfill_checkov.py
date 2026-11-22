"""Add the `checkov_skipped` column to an existing results.csv without re-running claude.

Re-runs checkov on each row's workdir (the .tf files stay in runs/ after destroy), checks that
the failed count still matches the recorded `checkov_findings`, and rewrites the CSV with the
current column order from run.py.

  uv run python -m bench.backfill_checkov
"""

from __future__ import annotations

import csv
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from bench.safety import check_no_real_credentials, sandbox_env
from bench.score import checkov_counts

REPO = Path(__file__).resolve().parent.parent
RESULTS = REPO / "results" / "results.csv"


def main() -> None:
    sys.path.insert(0, str(REPO))
    from run import FIELDS  # noqa: PLC0415

    check_no_real_credentials()
    env = sandbox_env({})
    with RESULTS.open() as f:
        rows = list(csv.DictReader(f))

    def fill(row: dict) -> dict:
        if row.get("checkov_skipped") not in (None, ""):
            return row
        wd = REPO / row["log_path"]
        with open(wd / "checkov_backfill.log", "w") as log:
            failed, skipped = checkov_counts(wd, env, log)
        if failed is None:
            raise SystemExit(f"checkov failed on {wd}")
        if str(failed) != str(row["checkov_findings"]):
            raise SystemExit(f"{wd}: checkov now reports {failed} failed, CSV has {row['checkov_findings']}")
        return {**row, "checkov_skipped": skipped}

    with ThreadPoolExecutor(8) as ex:
        rows = list(ex.map(fill, rows))
    tmp = RESULTS.with_suffix(".csv.tmp")
    with tmp.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows({k: r.get(k, "") for k in FIELDS} for r in rows)
    tmp.replace(RESULTS)
    print(f"backfilled {len(rows)} rows; skipped checks total = "
          f"{sum(int(r['checkov_skipped']) for r in rows)}")


if __name__ == "__main__":
    main()
