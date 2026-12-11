from pathlib import Path

import duckdb
import streamlit as st

PROJECT_DIR = Path(__file__).resolve().parent
GOLD_FILE = PROJECT_DIR / "data" / "lake" / "gold" / "transaction_metrics_by_step_type.parquet"
SILVER_FILE = PROJECT_DIR / "data" / "lake" / "silver" / "paysim_transactions.parquet"


def _file_path_for_sql(file_path: Path) -> str:
    if not file_path.exists():
        raise FileNotFoundError(
            f"Fichier absent : {file_path}. "
            "Il faut d'abord générer les données Bronze, Silver et Gold."
        )
    return file_path.as_posix().replace("'", "''")


@st.cache_data(show_spinner=False)
def load_gold():
    path = _file_path_for_sql(GOLD_FILE)
    with duckdb.connect() as con:
        return con.execute(
            f"SELECT * FROM read_parquet('{path}')"
        ).fetchdf()


@st.cache_data(show_spinner=False)
def load_amount_quality_summary():
    path = _file_path_for_sql(SILVER_FILE)
    with duckdb.connect() as con:
        return con.execute(f"""
            SELECT
                amount_quality_status,
                COUNT(*) AS transaction_count,
                SUM(CASE WHEN is_fraud THEN 1 ELSE 0 END) AS fraud_count,
                SUM(CASE WHEN is_flagged_fraud THEN 1 ELSE 0 END) AS flagged_count
            FROM read_parquet('{path}')
            GROUP BY amount_quality_status
            ORDER BY amount_quality_status
        """).fetchdf()


@st.cache_data(show_spinner=False)
def load_balance_summary():
    path = _file_path_for_sql(SILVER_FILE)
    with duckdb.connect() as con:
        return con.execute(f"""
            SELECT
                origin_balance_reconciliation_status AS reconciliation_status,
                transaction_type,
                COUNT(*) AS transaction_count,
                SUM(CASE WHEN is_fraud THEN 1 ELSE 0 END) AS fraud_count,
                SUM(CASE WHEN is_flagged_fraud THEN 1 ELSE 0 END) AS flagged_count
            FROM read_parquet('{path}')
            GROUP BY reconciliation_status, transaction_type
            ORDER BY reconciliation_status, transaction_type
        """).fetchdf()


@st.cache_data(show_spinner=False)
def load_reconciliation_exceptions():
    path = _file_path_for_sql(SILVER_FILE)
    with duckdb.connect() as con:
        return con.execute(f"""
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
            FROM read_parquet('{path}')
            WHERE origin_balance_reconciliation_status = 'source_balance_exception'
            ORDER BY step, transaction_type
        """).fetchdf()
