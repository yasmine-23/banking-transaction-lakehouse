"""PaySim batch pipeline: CSV -> Bronze -> Silver -> Gold, stored as Iceberg tables.

DuckDB builds each layer as a Parquet file in `<lake>/work/`, using the SQL files in
`sql/`. Each layer is then loaded into an Iceberg table, replacing the previous
content in one commit (the previous content stays readable as an older snapshot).
"""
from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from lakehouse import catalog as iceberg

ROOT = Path(__file__).resolve().parents[1]
SQL_DIR = ROOT / "sql"

# Schema contract of the PaySim CSV: columns, in order, with their types.
SOURCE_COLUMNS = {
    "step": "BIGINT",
    "type": "VARCHAR",
    "amount": "DOUBLE",
    "nameOrig": "VARCHAR",
    "oldbalanceOrg": "DOUBLE",
    "newbalanceOrig": "DOUBLE",
    "nameDest": "VARCHAR",
    "oldbalanceDest": "DOUBLE",
    "newbalanceDest": "DOUBLE",
    "isFraud": "BIGINT",
    "isFlaggedFraud": "BIGINT",
}

BRONZE_TABLE = "bronze.paysim_transactions"
SILVER_TABLE = "silver.paysim_transactions"
GOLD_TABLE = "gold.transaction_metrics_by_step_type"


def sql_string(value: str) -> str:
    """Escape a value used inside a DuckDB SQL string literal."""
    return value.replace("'", "''")


def check_source_header(source_file: Path) -> None:
    """Stop early, with a clear message, when the CSV does not follow the schema contract."""
    with source_file.open(encoding="utf-8-sig") as handle:
        header = handle.readline().strip().split(",")
    expected = list(SOURCE_COLUMNS)
    if header != expected:
        raise ValueError(
            f"{source_file.name}: unexpected columns {header}; expected {expected}"
        )


def render_sql(name: str, **files: Path) -> str:
    text = (SQL_DIR / name).read_text(encoding="utf-8")
    for placeholder, path in files.items():
        text = text.replace("{{" + placeholder + "}}", sql_string(path.as_posix()))
    if "{{" in text:
        raise ValueError(f"{name}: unresolved placeholder")
    return text


def summary_queries(silver_file: Path) -> dict[str, str]:
    """The dashboard summary queries of sql/06, by table name."""
    text = render_sql("06_build_dashboard_summaries.sql", SILVER_FILE=silver_file)
    parts = re.split(r"^-- name: (\w+)\s*$", text, flags=re.MULTILINE)
    return {name: query.strip().rstrip(";") for name, query in zip(parts[1::2], parts[2::2])}


def run_pipeline(
    source: Path,
    lake_dir: Path,
    batch_id: str | None = None,
    chunk_rows: int = iceberg.DEFAULT_CHUNK_ROWS,
) -> dict:
    source = Path(source).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"CSV source introuvable : {source}")
    check_source_header(source)

    lake_dir = Path(lake_dir).resolve()
    work_dir = lake_dir / "work"
    bronze_file = work_dir / "bronze_paysim_transactions.parquet"
    silver_file = work_dir / "silver_paysim_transactions.parquet"
    gold_file = work_dir / "gold_transaction_metrics_by_step_type.parquet"
    work_dir.mkdir(parents=True, exist_ok=True)
    batch_id = batch_id or datetime.now(UTC).strftime("paysim_%Y%m%dT%H%M%SZ")

    columns = ", ".join(f"'{name}': '{kind}'" for name, kind in SOURCE_COLUMNS.items())
    with duckdb.connect() as con:
        # Timestamps are written in UTC, whatever the time zone of the machine.
        con.execute("SET TimeZone = 'UTC'")
        con.execute(f"""
            COPY (
                SELECT
                    *,
                    '{sql_string(source.name)}' AS source_file,
                    current_timestamp AS ingested_at,
                    '{sql_string(batch_id)}' AS batch_id
                FROM read_csv('{sql_string(source.as_posix())}',
                              header = true, columns = {{{columns}}})
            )
            TO '{sql_string(bronze_file.as_posix())}' (FORMAT PARQUET, COMPRESSION ZSTD)
        """)
        con.execute(
            render_sql("03_build_silver_transactions.sql",
                       BRONZE_FILE=bronze_file, SILVER_FILE=silver_file)
        )
        con.execute(
            render_sql("04_build_gold_transaction_metrics.sql",
                       SILVER_FILE=silver_file, GOLD_FILE=gold_file)
        )

        catalog = iceberg.open_catalog(lake_dir)
        tag = {"batch_id": batch_id}  # stored on the snapshots: time travel by batch
        rows = {
            BRONZE_TABLE: iceberg.write_parquet(
                catalog, BRONZE_TABLE, bronze_file, chunk_rows, tag
            ),
            SILVER_TABLE: iceberg.write_parquet(
                catalog, SILVER_TABLE, silver_file, chunk_rows, tag
            ),
            GOLD_TABLE: iceberg.write_parquet(catalog, GOLD_TABLE, gold_file, chunk_rows, tag),
        }
        for name, query in summary_queries(silver_file).items():
            rows[f"gold.{name}"] = iceberg.write_table(
                catalog, f"gold.{name}", con.sql(query).to_arrow_table(), tag
            )

    snapshots = {name: len(iceberg.snapshot_ids(catalog, name)) for name in rows}
    return {"batch_id": batch_id, "rows": rows, "snapshots": snapshots, "lake_dir": lake_dir}
