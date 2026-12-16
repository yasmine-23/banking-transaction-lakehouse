"""Export the CSV files of data/demo/ used by the deployed dashboard.

    python scripts/export_dashboard_demo.py

The account-reconciliation files are rebuilt from the reference scenario. The PaySim
files are exported from the local Iceberg lake, so they need a previous run of
scripts/run_lakehouse.py on the full dataset; they are left unchanged otherwise.
"""
import sys
from pathlib import Path

import duckdb
import pyarrow.csv as pacsv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lakehouse import catalog as iceberg
from lakehouse.reconciliation import read_reference, reconcile

LAKE_DIR = ROOT / "data" / "lake"
OUTPUT_DIR = ROOT / "data" / "demo"

PAYSIM_TABLES = {
    "gold_transaction_metrics.csv": "gold.transaction_metrics_by_step_type",
    "amount_quality_summary.csv": "gold.amount_quality_summary",
    "balance_summary.csv": "gold.balance_summary",
    "reconciliation_exceptions.csv": "gold.reconciliation_exceptions",
}


def export_paysim_tables() -> None:
    if not iceberg.catalog_exists(LAKE_DIR):
        print("Aucun lac local : les fichiers PaySim de data/demo/ restent inchangés.")
        return
    catalog = iceberg.open_catalog(LAKE_DIR)
    with duckdb.connect() as con:
        for filename, identifier in PAYSIM_TABLES.items():
            table = iceberg.read_table(catalog, identifier)
            output_path = (OUTPUT_DIR / filename).as_posix().replace("'", "''")
            con.register("export_source", table)
            con.execute(
                f"COPY (SELECT * FROM export_source) TO '{output_path}' (HEADER, DELIMITER ',')"
            )
            con.unregister("export_source")
            print(f"Créé : data/demo/{filename}")


def export_reconciliation_demo() -> None:
    result = reconcile(read_reference())
    pacsv.write_csv(result.event_outcomes, OUTPUT_DIR / "account_event_outcomes.csv")
    pacsv.write_csv(result.account_balances, OUTPUT_DIR / "account_balance_reconciliation.csv")
    print("Créé : data/demo/account_event_outcomes.csv")
    print("Créé : data/demo/account_balance_reconciliation.csv")


if __name__ == "__main__":
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    export_paysim_tables()
    export_reconciliation_demo()
    print("Export terminé.")
