from pathlib import Path

import duckdb

PROJECT_DIR = Path(__file__).resolve().parents[1]
GOLD_FILE = PROJECT_DIR / "data" / "lake" / "gold" / "transaction_metrics_by_step_type.parquet"
SILVER_FILE = PROJECT_DIR / "data" / "lake" / "silver" / "paysim_transactions.parquet"
OUTPUT_DIR = PROJECT_DIR / "data" / "demo"

queries = {
    "gold_transaction_metrics.csv": f"""
        SELECT *
        FROM read_parquet('{GOLD_FILE.as_posix()}')
    """,
    "amount_quality_summary.csv": f"""
        SELECT
            amount_quality_status,
            COUNT(*) AS transaction_count,
            SUM(CASE WHEN is_fraud THEN 1 ELSE 0 END) AS fraud_count,
            SUM(CASE WHEN is_flagged_fraud THEN 1 ELSE 0 END) AS flagged_count
        FROM read_parquet('{SILVER_FILE.as_posix()}')
        GROUP BY amount_quality_status
        ORDER BY amount_quality_status
    """,
    "balance_summary.csv": f"""
        SELECT
            origin_balance_reconciliation_status AS reconciliation_status,
            transaction_type,
            COUNT(*) AS transaction_count,
            SUM(CASE WHEN is_fraud THEN 1 ELSE 0 END) AS fraud_count,
            SUM(CASE WHEN is_flagged_fraud THEN 1 ELSE 0 END) AS flagged_count
        FROM read_parquet('{SILVER_FILE.as_posix()}')
        GROUP BY reconciliation_status, transaction_type
        ORDER BY reconciliation_status, transaction_type
    """,
    "reconciliation_exceptions.csv": f"""
        SELECT
            step,
            transaction_type,
            origin_account_id,
            destination_account_id,
            amount,
            origin_balance_before,
            origin_balance_after,
            expected_origin_balance_after,
            origin_balance_variance,
            is_fraud,
            is_flagged_fraud
        FROM read_parquet('{SILVER_FILE.as_posix()}')
        WHERE origin_balance_reconciliation_status = 'source_balance_exception'
        ORDER BY step, transaction_type
    """,
}

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

with duckdb.connect() as con:
    for filename, query in queries.items():
        output_path = (OUTPUT_DIR / filename).as_posix().replace("'", "''")
        con.execute(
            f"COPY ({query}) TO '{output_path}' (HEADER, DELIMITER ',')"
        )
        print(f"Créé : data/demo/{filename}")

print("Export terminé.")