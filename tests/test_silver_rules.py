from decimal import Decimal

import pytest

from lakehouse import catalog as iceberg
from lakehouse.pipeline import GOLD_TABLE, SILVER_TABLE, run_pipeline


def row(account, kind, amount, before, after, fraud=0, flagged=0, step=1):
    return {
        "step": step, "type": kind, "amount": amount, "nameOrig": account,
        "oldbalanceOrg": before, "newbalanceOrig": after, "nameDest": "D" + account,
        "oldbalanceDest": 0, "newbalanceDest": 0, "isFraud": fraud, "isFlaggedFraud": flagged,
    }


ROWS = [
    row("a_payment", "PAYMENT", "10.00", "100.00", "90.00"),
    row("a_cash_in", "CASH_IN", "5.00", "20.00", "25.00"),
    row("a_transfer_bad", "TRANSFER", "7.00", "7.00", "7.00"),
    row("a_zero", "CASH_OUT", "0.00", "0.00", "0.00", fraud=1),
    row("a_debit", "DEBIT", "2.50", "10.00", "7.50"),
    row("a_negative", "PAYMENT", "-5.00", "10.00", "15.00"),
    row("a_missing_amount", "PAYMENT", "", "10.00", "10.00"),
    row("a_missing_balance", "PAYMENT", "4.00", "", "6.00"),
    row("a_tolerance_ok", "PAYMENT", "10.00", "100.00", "90.01"),
    row("a_tolerance_over", "PAYMENT", "10.00", "100.00", "90.02"),
    row("a_overdraw", "CASH_OUT", "50.00", "20.00", "0.00"),
    row("a_fraud_not_flagged", "TRANSFER", "100.00", "100.00", "0.00", fraud=1),
    row("a_fraud_flagged", "TRANSFER", "200.00", "200.00", "0.00", fraud=1, flagged=1),
]


@pytest.fixture
def silver(tmp_path, write_paysim):
    lake = tmp_path / "lake"
    run_pipeline(write_paysim(ROWS), lake)
    table = iceberg.read_table(iceberg.open_catalog(lake), SILVER_TABLE)
    return {r["origin_account_id"]: r for r in table.to_pylist()}


def test_every_source_row_is_kept(silver):
    assert len(silver) == len(ROWS)


@pytest.mark.parametrize(
    ("account", "amount_status", "balance_status", "variance"),
    [
        ("a_payment", "valid_positive_amount", "consistent", "0.00"),
        ("a_cash_in", "valid_positive_amount", "consistent", "0.00"),
        ("a_transfer_bad", "valid_positive_amount", "source_balance_exception", "7.00"),
        ("a_zero", "zero_amount", "consistent", "0.00"),
        ("a_debit", "valid_positive_amount", "consistent", "0.00"),
        ("a_negative", "negative_amount", "consistent", "0.00"),
        ("a_missing_amount", "missing_amount", "missing_reconciliation_input", None),
        ("a_missing_balance", "valid_positive_amount", "missing_reconciliation_input", None),
        ("a_tolerance_ok", "valid_positive_amount", "consistent", "0.01"),
        ("a_tolerance_over", "valid_positive_amount", "source_balance_exception", "0.02"),
        ("a_overdraw", "valid_positive_amount", "consistent", "0.00"),
    ],
)
def test_amount_and_balance_rules(silver, account, amount_status, balance_status, variance):
    result = silver[account]
    assert result["amount_quality_status"] == amount_status
    assert result["origin_balance_reconciliation_status"] == balance_status
    expected_variance = None if variance is None else Decimal(variance)
    assert result["origin_balance_variance"] == expected_variance


def test_fraud_label_and_source_flag_stay_separate(silver):
    labeled_only = silver["a_fraud_not_flagged"]
    labeled_and_flagged = silver["a_fraud_flagged"]
    assert (labeled_only["is_fraud"], labeled_only["is_flagged_fraud"]) == (True, False)
    assert (labeled_and_flagged["is_fraud"], labeled_and_flagged["is_flagged_fraud"]) == (
        True,
        True,
    )
    assert silver["a_payment"]["is_fraud"] is False


def test_amounts_are_exact_decimals(silver):
    assert silver["a_debit"]["amount"] == Decimal("2.50")
    assert isinstance(silver["a_debit"]["origin_balance_before"], Decimal)


def test_gold_aggregates_by_step_and_type(tmp_path, write_paysim):
    rows = [
        row("g1", "TRANSFER", "10.00", "10.00", "0.00", fraud=1, step=1),
        row("g2", "TRANSFER", "30.00", "30.00", "0.00", step=1),
        row("g3", "TRANSFER", "5.00", "5.00", "0.00", step=2),
        row("g4", "PAYMENT", "1.00", "9.00", "8.00", step=1),
    ]
    lake = tmp_path / "lake"
    run_pipeline(write_paysim(rows), lake)
    gold = iceberg.read_table(iceberg.open_catalog(lake), GOLD_TABLE).to_pylist()
    by_key = {(g["step"], g["transaction_type"]): g for g in gold}
    assert len(gold) == 3
    first = by_key[(1, "TRANSFER")]
    assert first["transaction_count"] == 2
    assert first["total_transaction_amount"] == Decimal("40.00")
    assert first["fraud_transaction_count"] == 1
    assert first["fraud_labeled_amount"] == Decimal("10.00")
    assert first["fraud_rate_pct"] == Decimal("50.0000")
    assert sum(g["transaction_count"] for g in gold) == len(rows)


def test_a_csv_with_other_columns_is_rejected(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("step,type,amount\n1,PAYMENT,10\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unexpected columns"):
        run_pipeline(bad, tmp_path / "lake")
    assert not (tmp_path / "lake" / "iceberg_catalog.db").exists()


def test_a_non_numeric_amount_stops_the_pipeline(tmp_path, write_paysim):
    path = write_paysim([row("x", "PAYMENT", "ten", "10.00", "0.00")])
    with pytest.raises(Exception, match="amount|ten|Conversion"):
        run_pipeline(path, tmp_path / "lake")
