"""Build the PaySim Bronze, Silver and Gold layers as Iceberg tables."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lakehouse.pipeline import BRONZE_TABLE, GOLD_TABLE, SILVER_TABLE, run_pipeline


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, help="Path to the PaySim CSV file.")
    parser.add_argument("--lake-dir", default=str(ROOT / "data" / "lake"))
    parser.add_argument("--batch-id", help="Batch identifier (default: UTC start time).")
    args = parser.parse_args()

    try:
        result = run_pipeline(Path(args.source), Path(args.lake_dir), args.batch_id)
    except (FileNotFoundError, ValueError) as error:
        raise SystemExit(str(error)) from error

    for label, table in (("Bronze", BRONZE_TABLE), ("Silver", SILVER_TABLE), ("Gold", GOLD_TABLE)):
        print(
            f"{label}: {result['rows'][table]:,} lignes | table Iceberg {table} "
            f"| {result['snapshots'][table]} snapshot(s)"
        )
    print(f"Lot : {result['batch_id']} | catalogue : {result['lake_dir'] / 'iceberg_catalog.db'}")


if __name__ == "__main__":
    main()
