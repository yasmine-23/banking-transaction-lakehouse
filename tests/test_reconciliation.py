import pytest

from lakehouse.reconciliation import (
    ReconciliationInputs,
    read_deliveries_csv,
    read_reference,
    reconcile,
)

ACCOUNT = {
    "account_id": "acct_001", "currency": "EUR",
    "opening_at": "2026-12-01T00:00:00Z", "opening_balance_cents": "100000",
}
CUTOFF = "2026-12-02T23:59:59Z"


def delivery(delivery_id, event_id, event_type="payment", amount=1000, original=None,
             event_at="2026-12-02T09:00:00Z", received_at="2026-12-02T09:01:00Z",
             account="acct_001"):
    return {
        "delivery_id": delivery_id, "event_id": event_id, "account_id": account,
        "event_type": event_type, "amount_cents": str(amount),
        "original_event_id": original or "", "event_at": event_at, "received_at": received_at,
    }


def run(deliveries, expected_cents=None, accounts=(ACCOUNT,), currency="EUR", extra=()):
    expected = []
    if expected_cents is not None:
        expected = [{"account_id": "acct_001", "as_of": CUTOFF, "currency": currency,
                     "expected_balance_cents": str(expected_cents)}]
    return reconcile(
        ReconciliationInputs(list(deliveries), list(accounts), expected), extra_cutoffs=extra
    )


def balance(result, as_of=CUTOFF, account="acct_001"):
    rows = [
        r for r in result.balances()
        if f"{r['as_of']:%Y-%m-%dT%H:%M:%SZ}" == as_of and r["account_id"] == account
    ]
    assert len(rows) == 1
    return rows[0]


def test_reference_scenario_gives_960_euros_and_no_difference():
    result = reconcile(read_reference())
    row = balance(result)
    assert row["calculated_balance_cents"] == 96000
    assert row["difference_cents"] == 0
    assert row["reconciliation_status"] == "matched"
    outcomes = result.outcomes()
    assert outcomes["pay_001"]["delivery_count"] == 2
    assert {e["status"] for e in outcomes.values()} == {"applied"}


def test_a_payment_delivered_twice_is_counted_once():
    result = run(
        [delivery("d1", "pay_1"), delivery("d2", "pay_1", received_at="2026-12-02T09:05:00Z")],
        expected_cents=99000,
    )
    assert balance(result)["calculated_balance_cents"] == 99000
    assert result.outcomes()["pay_1"]["delivery_count"] == 2


def test_deliveries_that_disagree_are_flagged_and_left_out_of_the_balance():
    result = run(
        [delivery("d1", "pay_1", amount=1000),
         delivery("d2", "pay_1", amount=2000, received_at="2026-12-02T09:05:00Z")],
        expected_cents=100000,
    )
    assert result.outcomes()["pay_1"]["status"] == "conflicting_duplicate"
    row = balance(result)
    assert row["calculated_balance_cents"] == 100000
    assert row["review_event_count"] == 1


def test_a_full_reversal_cancels_its_payment():
    result = run(
        [delivery("d1", "pay_1"),
         delivery("d2", "rev_1", "reversal", original="pay_1", event_at="2026-12-02T10:00:00Z")],
        expected_cents=100000,
    )
    assert balance(result)["calculated_balance_cents"] == 100000
    assert result.outcomes()["rev_1"]["status"] == "applied"


def test_a_reversal_received_before_its_payment_is_applied_once_the_payment_arrives():
    result = run(
        [delivery("d1", "rev_1", "reversal", original="pay_1",
                  event_at="2026-12-02T10:00:00Z", received_at="2026-12-02T10:01:00Z"),
         delivery("d2", "pay_1", received_at="2026-12-02T11:00:00Z")],
        expected_cents=100000,
    )
    assert result.outcomes()["rev_1"]["status"] == "applied"
    assert balance(result)["pending_event_count"] == 0


def test_a_reversal_stays_pending_while_its_payment_is_missing():
    result = run(
        [delivery("d1", "rev_1", "reversal", original="pay_404", event_at="2026-12-02T10:00:00Z")],
        expected_cents=100000,
    )
    assert result.outcomes()["rev_1"]["status"] == "pending_original"
    row = balance(result)
    assert row["calculated_balance_cents"] == 100000
    assert row["pending_event_count"] == 1


@pytest.mark.parametrize(
    ("reversal", "reason"),
    [
        ({"amount": 999}, "amount differs from the payment"),
        ({"account": "acct_other"}, "another account"),
        ({"original": None}, "no original event"),
    ],
)
def test_invalid_reversals_are_flagged_and_not_applied(reversal, reason):
    other = {**ACCOUNT, "account_id": "acct_other"}
    args = {"original": "pay_1", "amount": 1000, "account": "acct_001"} | reversal
    result = run(
        [delivery("d1", "pay_1"),
         delivery("d2", "rev_1", "reversal", event_at="2026-12-02T10:00:00Z", **args)],
        expected_cents=99000, accounts=(ACCOUNT, other),
    )
    assert result.outcomes()["rev_1"]["status"] == "invalid_reversal", reason
    assert balance(result)["calculated_balance_cents"] == 99000


def test_a_payment_can_only_be_reversed_once():
    result = run(
        [delivery("d1", "pay_1"),
         delivery("d2", "rev_1", "reversal", original="pay_1", event_at="2026-12-02T10:00:00Z"),
         delivery("d3", "rev_2", "reversal", original="pay_1", event_at="2026-12-02T11:00:00Z")],
        expected_cents=100000,
    )
    outcomes = result.outcomes()
    assert outcomes["rev_1"]["status"] == "applied"
    assert outcomes["rev_2"]["status"] == "duplicate_reversal"
    assert balance(result)["calculated_balance_cents"] == 100000


def test_a_reversal_of_a_reversal_is_invalid():
    result = run(
        [delivery("d1", "pay_1"),
         delivery("d2", "rev_1", "reversal", original="pay_1", event_at="2026-12-02T10:00:00Z"),
         delivery("d3", "rev_2", "reversal", original="rev_1", event_at="2026-12-02T11:00:00Z")],
        expected_cents=100000,
    )
    assert result.outcomes()["rev_2"]["status"] == "invalid_reversal"


def test_a_late_event_takes_effect_on_its_business_date():
    late = delivery("d1", "pay_late", amount=4000, event_at="2026-12-01T17:00:00Z",
                    received_at="2026-12-05T08:00:00Z")
    result = run([late], expected_cents=96000)
    assert balance(result)["calculated_balance_cents"] == 96000
    earlier = run([late], extra=["2026-12-01T12:00:00Z"])
    assert balance(earlier, "2026-12-01T12:00:00Z")["calculated_balance_cents"] == 100000


def test_events_after_the_cutoff_are_not_counted():
    after = delivery("d1", "pay_next_day", amount=2500, event_at="2026-12-03T09:00:00Z")
    result = run([after], expected_cents=100000, extra=["2026-12-03T23:59:59Z"])
    assert balance(result)["calculated_balance_cents"] == 100000
    assert balance(result, "2026-12-03T23:59:59Z")["calculated_balance_cents"] == 97500


def test_events_before_the_account_opened_or_on_unknown_accounts_are_flagged():
    result = run(
        [delivery("d1", "pay_early", event_at="2026-11-30T09:00:00Z"),
         delivery("d2", "pay_ghost", account="acct_ghost")],
        expected_cents=100000,
    )
    outcomes = result.outcomes()
    assert outcomes["pay_early"]["status"] == "before_account_opening"
    assert outcomes["pay_ghost"]["status"] == "unknown_account"
    assert balance(result)["calculated_balance_cents"] == 100000


def test_an_unsupported_event_type_is_flagged():
    result = run([delivery("d1", "cb_1", "chargeback")], expected_cents=100000)
    assert result.outcomes()["cb_1"]["status"] == "unsupported_event_type"


def test_a_wrong_reference_balance_is_reported_as_a_difference():
    result = run([delivery("d1", "pay_1")], expected_cents=95000)
    row = balance(result)
    assert (row["calculated_balance_cents"], row["difference_cents"]) == (99000, 4000)
    assert row["reconciliation_status"] == "mismatch"


def test_a_reference_in_another_currency_is_not_compared():
    result = run([delivery("d1", "pay_1")], expected_cents=99000, currency="USD")
    assert balance(result)["reconciliation_status"] == "currency_mismatch"


def test_a_cutoff_without_a_reference_balance_has_the_no_reference_status():
    row = balance(run([delivery("d1", "pay_1")], expected_cents=99000,
                      extra=["2026-12-04T00:00:00Z"]), "2026-12-04T00:00:00Z")
    assert row["reconciliation_status"] == "no_reference"
    assert row["expected_balance_cents"] is None


def test_without_any_event_the_balance_is_the_opening_balance():
    assert balance(run([], expected_cents=100000))["calculated_balance_cents"] == 100000


def test_each_account_is_reconciled_separately():
    second = {**ACCOUNT, "account_id": "acct_002", "opening_balance_cents": "5000"}
    result = run([delivery("d1", "pay_1", account="acct_002", amount=500)],
                 expected_cents=100000, accounts=(ACCOUNT, second), extra=[CUTOFF])
    by_account = {r["account_id"]: r["calculated_balance_cents"] for r in result.balances()}
    assert by_account == {"acct_001": 100000, "acct_002": 4500}


def test_the_result_does_not_depend_on_the_order_of_the_deliveries():
    rows = [delivery("d1", "pay_1"),
            delivery("d2", "rev_1", "reversal", original="pay_1", event_at="2026-12-02T10:00:00Z"),
            delivery("d3", "pay_2", amount=300)]
    forward = run(rows, expected_cents=99700).outcomes()
    backward = run(rows[::-1], expected_cents=99700).outcomes()
    assert {k: v["status"] for k, v in forward.items()} == {
        k: v["status"] for k, v in backward.items()
    }


def test_a_csv_with_a_missing_column_is_rejected(tmp_path):
    path = tmp_path / "events.csv"
    path.write_text("delivery_id,event_id\nd1,e1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing columns"):
        read_deliveries_csv(path)
