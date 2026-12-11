import argparse
from datetime import datetime, timezone
from pathlib import Path
import os

import duckdb


def sql_string(value: str) -> str:
    """Escape a value used inside a DuckDB SQL string literal."""
    return value.replace("'", "''")


def report_file(con, layer_name: str, file_path: Path) -> None:
    sql_path = sql_string(file_path.as_posix())
    row_count = con.execute(
        f"SELECT COUNT(*) FROM read_parquet('{sql_path}')"
    ).fetchone()[0]
    size_mb = file_path.stat().st_size / (1024 * 1024)
    print(f"{layer_name}: {row_count:,} lignes | {size_mb:.1f} Mo")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build the PaySim Bronze, Silver, and Gold layers."
    )
    parser.add_argument(
        "--source",
        required=True,
        help="Path to the PaySim CSV file.",
    )
    args = parser.parse_args()

    project_dir = Path(__file__).resolve().parents[1]
    source_file = Path(args.source).expanduser()

    if not source_file.is_file():
        raise SystemExit(f"CSV source introuvable : {source_file}")

    source_file = source_file.resolve()
    os.chdir(project_dir)

    bronze_file = Path("data/lake/bronze/paysim_transactions.parquet")
    silver_file = Path("data/lake/silver/paysim_transactions.parquet")
    gold_file = Path("data/lake/gold/transaction_metrics_by_step_type.parquet")

    for output_file in (bronze_file, silver_file, gold_file):
        output_file.parent.mkdir(parents=True, exist_ok=True)

    batch_id = datetime.now(timezone.utc).strftime("paysim_%Y%m%dT%H%M%SZ")
    source_path_sql = sql_string(source_file.as_posix())
    source_name_sql = sql_string(source_file.name)
    bronze_path_sql = sql_string(bronze_file.as_posix())

    with duckdb.connect() as con:
        con.execute(f"""
            COPY (
                SELECT
                    *,
                    '{source_name_sql}' AS source_file,
                    current_timestamp AS ingested_at,
                    '{batch_id}' AS batch_id
                FROM read_csv_auto('{source_path_sql}')
            )
            TO '{bronze_path_sql}'
            (FORMAT PARQUET, COMPRESSION ZSTD)
        """)
        report_file(con, "Bronze", bronze_file)

        for sql_file, layer_name, output_file in (
            (
                Path("sql/03_build_silver_transactions.sql"),
                "Silver",
                silver_file,
            ),
            (
                Path("sql/04_build_gold_transaction_metrics.sql"),
                "Gold",
                gold_file,
            ),
        ):
            con.execute(sql_file.read_text(encoding="utf-8"))
            report_file(con, layer_name, output_file)


if __name__ == "__main__":
    main()
