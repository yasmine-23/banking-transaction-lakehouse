import csv
import json

import pytest

from lakehouse.cdc import parse_debezium_line, read_deliveries_jsonl
from lakehouse.reconciliation import REFERENCE_DIR, read_reference, reconcile

AFTER = {
    "delivery_id": "delivery_001", "event_id": "pay_001", "account_id": "acct_001",
    "event_type": "payment", "amount_cents": 10000, "original_event_id": None,
    "event_at": "2026-12-02T09:00:00.000000Z", "received_at": "2026-12-02T09:01:00.000000Z",
}


def message(op="c", after=AFTER, wrapped=True):
    body = {"before": None, "after": after, "source": {"db": "banking"}, "op": op}
    return json.dumps({"schema": {"type": "struct"}, "payload": body} if wrapped else body)


@pytest.mark.parametrize("wrapped", [True, False])
@pytest.mark.parametrize("op", ["c", "r"])
def test_creations_and_snapshot_reads_give_a_delivery_row(op, wrapped):
    row = parse_debezium_line(message(op, wrapped=wrapped))
    assert row["delivery_id"] == "delivery_001"
    assert row["amount_cents"] == 10000
    assert set(row) == set(AFTER)


@pytest.mark.parametrize(
    "line",
    ["", "   ", "null", "Processed a total of 4 messages", message("d"), message("u"),
     message("c", after=None)],
)
def test_other_lines_are_ignored(line):
    assert parse_debezium_line(line) is None


def test_a_message_without_a_required_column_is_an_error():
    incomplete = {k: v for k, v in AFTER.items() if k != "amount_cents"}
    with pytest.raises(ValueError, match="amount_cents"):
        parse_debezium_line(message(after=incomplete))


def test_kafka_deliveries_give_the_same_balance_as_the_csv_files(tmp_path):
    reference = read_reference()
    lines = []
    with (REFERENCE_DIR / "transaction_events.csv").open() as handle:
        sources = list(csv.DictReader(handle))
    for index, source in enumerate(sources):
        after = {
            **source,
            "amount_cents": int(source["amount_cents"]),
            "original_event_id": source["original_event_id"] or None,
            # Debezium writes timestamps with microseconds
            "event_at": source["event_at"].replace("Z", ".000000Z"),
            "received_at": source["received_at"].replace("Z", ".000000Z"),
        }
        lines.append(message("r" if index < 2 else "c", after, wrapped=index % 2 == 0))
    path = tmp_path / "topic.jsonl"
    path.write_text("\n".join(lines) + "\n\n", encoding="utf-8")

    from_kafka = reference.__class__(read_deliveries_jsonl(path), reference.accounts,
                                     reference.expected_balances)
    assert len(from_kafka.deliveries) == 4
    assert reconcile(from_kafka).balances() == reconcile(reference).balances()


def test_a_missing_file_is_reported(tmp_path):
    with pytest.raises(FileNotFoundError, match="topic.jsonl"):
        read_deliveries_jsonl(tmp_path / "topic.jsonl")
