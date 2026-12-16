import subprocess
import sys
from pathlib import Path

from lakehouse import catalog as iceberg
from lakehouse.pipeline import BRONZE_TABLE, GOLD_TABLE, SILVER_TABLE, run_pipeline

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "paysim_smoke.csv"


def counts(lake):
    catalog = iceberg.open_catalog(lake)
    silver = iceberg.read_table(catalog, SILVER_TABLE).to_pylist()
    gold = iceberg.read_table(catalog, GOLD_TABLE).to_pylist()
    return {
        "bronze": iceberg.read_table(catalog, BRONZE_TABLE).num_rows,
        "silver": (
            len(silver),
            sum(r["amount_quality_status"] == "zero_amount" for r in silver),
            sum(
                r["origin_balance_reconciliation_status"] == "source_balance_exception"
                for r in silver
            ),
            sum(r["is_fraud"] for r in silver),
            sum(r["is_flagged_fraud"] for r in silver),
        ),
        "gold": (
            len(gold),
            sum(r["transaction_count"] for r in gold),
            sum(r["fraud_transaction_count"] for r in gold),
            sum(r["flagged_transaction_count"] for r in gold),
            sum(r["balance_exception_count"] for r in gold),
            sum(r["zero_amount_count"] for r in gold),
        ),
    }


def test_command_line_builds_the_expected_layers(tmp_path):
    completed = subprocess.run(
        [sys.executable, "scripts/run_lakehouse.py", "--source", str(FIXTURE),
         "--lake-dir", str(tmp_path / "lake")],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert counts(tmp_path / "lake") == {
        "bronze": 4, "silver": (4, 1, 1, 2, 1), "gold": (4, 4, 2, 1, 1, 1),
    }


def test_summary_tables_for_the_dashboard_are_written(tmp_path):
    run_pipeline(FIXTURE, tmp_path / "lake")
    catalog = iceberg.open_catalog(tmp_path / "lake")
    exceptions = iceberg.read_table(catalog, "gold.reconciliation_exceptions")
    assert exceptions.num_rows == 1
    quality = {r["amount_quality_status"]: r["transaction_count"]
               for r in iceberg.read_table(catalog, "gold.amount_quality_summary").to_pylist()}
    assert quality == {"valid_positive_amount": 3, "zero_amount": 1}


def test_a_second_run_replaces_the_data_and_keeps_the_first_as_a_snapshot(tmp_path):
    lake = tmp_path / "lake"
    first = run_pipeline(FIXTURE, lake, batch_id="batch_one")
    second = run_pipeline(FIXTURE, lake, batch_id="batch_two")
    catalog = iceberg.open_catalog(lake)

    assert second["rows"] == first["rows"]  # same data, not doubled
    assert iceberg.read_table(catalog, BRONZE_TABLE).num_rows == 4
    assert second["snapshots"][BRONZE_TABLE] > first["snapshots"][BRONZE_TABLE]

    first_batch = iceberg.snapshot_for(catalog, BRONZE_TABLE, "batch_id", "batch_one")
    assert first_batch is not None
    old_rows = iceberg.read_table(catalog, BRONZE_TABLE, first_batch).to_pylist()
    new_rows = iceberg.read_table(catalog, BRONZE_TABLE).to_pylist()
    old_batches = {r["batch_id"] for r in old_rows}
    new_batches = {r["batch_id"] for r in new_rows}
    assert old_batches == {"batch_one"}
    assert new_batches == {"batch_two"}


def test_a_missing_source_file_is_reported(tmp_path):
    import pytest

    with pytest.raises(FileNotFoundError, match="introuvable"):
        run_pipeline(tmp_path / "nothing.csv", tmp_path / "lake")
