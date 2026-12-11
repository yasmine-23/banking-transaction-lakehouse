from pathlib import Path

import duckdb
import streamlit as st

PROJECT_DIR = Path(__file__).resolve().parent
GOLD_FILE = PROJECT_DIR / "data" / "lake" / "gold" / "transaction_metrics_by_step_type.parquet"
SILVER_FILE = PROJECT_DIR / "data" / "lake" / "silver" / "paysim_transactions.parquet"
DEMO_DIR = PROJECT_DIR / "data" / "demo"


def _sql_path(file_path: Path) -> str:
    return file_path.as_posix().replace("'", "''")


def _load_parquet_or_demo(parquet_file: Path, demo_filename: str, query: str):
    """Utilise le Parquet local s'il existe, sinon le CSV de démonstration."""
    if parquet_file.exists():
        source_path = _sql_path(parquet_file)
        sql = query.format(source=f"read_parquet('{source_path}')")
    else:
        demo_file = DEMO_DIR / demo_filename
        if not demo_file.exists():
            raise FileNotFoundError(
                f"Données introuvables : {parquet_file} et {demo_file}"
            )
        source_path = _sql_path(demo_file)
        sql = f"SELECT * FROM read_csv_auto('{source_path}')"

    with duckdb.connect() as con:
        return con.execute(sql).fetchdf()


@st.cache_data(show_spinner=False)
def load_gold():
    return _load_parquet_or_demo(
        GOLD_FILE,
        "gold_transaction_metrics.csv",
        "SELECT * FROM {source}",
    )


@st.cache_data(show_spinner=False)
def load_amount_quality_summary():
    return _load_parquet_or_demo(
        SILVER_FILE,
        "amount_quality_summary.csv",
        """
        SELECT
            amount_quality_status,
            COUNT(*) AS transaction_count,
            SUM(CASE WHEN is_fraud THEN 1 ELSE 0 END) AS fraud_count,
            SUM(CASE WHEN is_flagged_fraud THEN 1 ELSE 0 END) AS flagged_count
        FROM {source}
        GROUP BY amount_quality_status
        ORDER BY amount_quality_status
        """,
    )


@st.cache_data(show_spinner=False)
def load_balance_summary():
    return _load_parquet_or_demo(
        SILVER_FILE,
        "balance_summary.csv",
        """
        SELECT
            origin_balance_reconciliation_status AS reconciliation_status,
            transaction_type,
            COUNT(*) AS transaction_count,
            SUM(CASE WHEN is_fraud THEN 1 ELSE 0 END) AS fraud_count,
            SUM(CASE WHEN is_flagged_fraud THEN 1 ELSE 0 END) AS flagged_count
        FROM {source}
        GROUP BY reconciliation_status, transaction_type
        ORDER BY reconciliation_status, transaction_type
        """,
    )


@st.cache_data(show_spinner=False)
def load_reconciliation_exceptions():
    return _load_parquet_or_demo(
        SILVER_FILE,
        "reconciliation_exceptions.csv",
        """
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
        FROM {source}
        WHERE origin_balance_reconciliation_status = 'source_balance_exception'
        ORDER BY step, transaction_type
        """,
    )