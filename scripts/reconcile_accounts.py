"""Reconcile account balances from the reference CSV files or from Kafka deliveries.

    python scripts/reconcile_accounts.py
    python scripts/reconcile_accounts.py --deliveries kafka.jsonl --format debezium \
        --as-of 2026-12-03T23:59:59Z --write-iceberg

The exit code is 1 when a balance does not match its reference balance.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lakehouse import catalog as iceberg
from lakehouse.cdc import read_deliveries_jsonl
from lakehouse.reconciliation import (
    REFERENCE_DIR,
    format_report,
    read_deliveries_csv,
    read_reference,
    reconcile,
)

FAILED_STATUSES = ("mismatch", "currency_mismatch")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reference-dir", type=Path, default=REFERENCE_DIR,
                        help="Folder with accounts.csv and expected_balances.csv.")
    parser.add_argument("--deliveries", type=Path,
                        help="Deliveries file; default: transaction_events.csv of the reference.")
    parser.add_argument("--format", choices=("csv", "debezium"), default="csv",
                        help="csv, or debezium (JSON messages read from the Kafka topic).")
    parser.add_argument("--as-of", action="append", default=[],
                        help="Extra cutoff (ISO 8601). Can be repeated.")
    parser.add_argument("--write-iceberg", action="store_true",
                        help="Store the results as Iceberg tables in --lake-dir.")
    parser.add_argument("--lake-dir", type=Path, default=ROOT / "data" / "lake")
    args = parser.parse_args()

    inputs = read_reference(args.reference_dir)
    if args.deliveries:
        reader = read_deliveries_jsonl if args.format == "debezium" else read_deliveries_csv
        inputs.deliveries = reader(args.deliveries)
    result = reconcile(inputs, extra_cutoffs=args.as_of)
    print(f"Deliveries read: {len(inputs.deliveries)}")
    print(format_report(result))

    if args.write_iceberg:
        catalog = iceberg.open_catalog(args.lake_dir)
        iceberg.write_table(catalog, "silver.account_event_outcomes", result.event_outcomes)
        iceberg.write_table(catalog, "gold.account_balance_reconciliation", result.account_balances)
        print(f"Iceberg tables written in {args.lake_dir}")

    failed = [r for r in result.balances() if r["reconciliation_status"] in FAILED_STATUSES]
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
