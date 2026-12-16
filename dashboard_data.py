from pathlib import Path

import duckdb
import streamlit as st

PROJECT_DIR = Path(__file__).resolve().parent
LAKE_DIR = PROJECT_DIR / "data" / "lake"
DEMO_DIR = PROJECT_DIR / "data" / "demo"


def _read_iceberg(identifier: str):
    """Arrow table from the local Iceberg lake, or None when the lake is not available.

    The deployed demo has no local lake (and does not need PyIceberg): it falls back
    to the CSV files of data/demo/.
    """
    try:
        from lakehouse import catalog as iceberg
    except ImportError:
        return None
    if not iceberg.catalog_exists(LAKE_DIR):
        return None
    try:
        return iceberg.read_table(iceberg.open_catalog(LAKE_DIR), identifier)
    except Exception:  # table not built yet: use the demo file
        return None


def _load_table_or_demo(identifier: str, demo_filename: str):
    """Use the Iceberg table when the lake exists, otherwise the demo CSV file."""
    arrow_table = _read_iceberg(identifier)
    with duckdb.connect() as con:
        if arrow_table is not None:
            return con.from_arrow(arrow_table).df()
        demo_file = DEMO_DIR / demo_filename
        if not demo_file.exists():
            raise FileNotFoundError(f"Données introuvables : {identifier} et {demo_file}")
        demo_path = demo_file.as_posix().replace("'", "''")
        return con.execute(f"SELECT * FROM read_csv_auto('{demo_path}')").fetchdf()


@st.cache_data(show_spinner=False)
def load_gold():
    return _load_table_or_demo(
        "gold.transaction_metrics_by_step_type", "gold_transaction_metrics.csv"
    )


@st.cache_data(show_spinner=False)
def load_amount_quality_summary():
    return _load_table_or_demo("gold.amount_quality_summary", "amount_quality_summary.csv")


@st.cache_data(show_spinner=False)
def load_reconciliation_exceptions():
    return _load_table_or_demo(
        "gold.reconciliation_exceptions", "reconciliation_exceptions.csv"
    )


@st.cache_data(show_spinner=False)
def load_account_balances():
    return _load_table_or_demo(
        "gold.account_balance_reconciliation", "account_balance_reconciliation.csv"
    )


@st.cache_data(show_spinner=False)
def load_account_events():
    return _load_table_or_demo("silver.account_event_outcomes", "account_event_outcomes.csv")
