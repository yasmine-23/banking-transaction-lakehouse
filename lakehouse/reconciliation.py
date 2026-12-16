"""Account reconciliation: apply the rules of docs/reconciliation-rules.md.

The inputs are plain dictionaries, so the same code reconciles the reference CSV
files and deliveries read back from Kafka. The rules themselves are in
sql/05_reconcile_account_balances.sql and run in DuckDB.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pyarrow as pa

ROOT = Path(__file__).resolve().parents[1]
SQL_FILE = ROOT / "sql" / "05_reconcile_account_balances.sql"
REFERENCE_DIR = ROOT / "data" / "reference"

DELIVERY_COLUMNS = (
    "delivery_id", "event_id", "account_id", "event_type", "amount_cents",
    "original_event_id", "event_at", "received_at",
)
ACCOUNT_COLUMNS = ("account_id", "currency", "opening_at", "opening_balance_cents")
EXPECTED_COLUMNS = ("account_id", "as_of", "currency", "expected_balance_cents")

STATUSES_NEEDING_REVIEW = (
    "conflicting_duplicate", "unknown_account", "before_account_opening",
    "unsupported_event_type", "invalid_reversal", "duplicate_reversal",
)


def _insert_all(con, statement: str, rows: list[tuple]) -> None:
    if rows:  # DuckDB refuses executemany() with no parameter sets
        con.executemany(statement, rows)


def parse_timestamp(value: str | datetime) -> datetime:
    """Parse an ISO 8601 timestamp; a value without a zone is read as UTC."""
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


@dataclass
class ReconciliationInputs:
    deliveries: list[dict]
    accounts: list[dict]
    expected_balances: list[dict] = field(default_factory=list)


@dataclass
class ReconciliationResult:
    event_outcomes: pa.Table
    account_balances: pa.Table

    def balances(self) -> list[dict]:
        return self.account_balances.to_pylist()

    def outcomes(self) -> dict[str, dict]:
        return {row["event_id"]: row for row in self.event_outcomes.to_pylist()}


def _read_csv(path: Path, required: tuple[str, ...]) -> list[dict]:
    if not path.is_file():
        raise FileNotFoundError(f"Missing {path}")
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if missing := set(required) - set(reader.fieldnames or ()):
            raise ValueError(f"{path.name} is missing columns: {sorted(missing)}")
        return list(reader)


def read_deliveries_csv(path: Path) -> list[dict]:
    return _read_csv(path, DELIVERY_COLUMNS)


def read_reference(directory: Path = REFERENCE_DIR) -> ReconciliationInputs:
    return ReconciliationInputs(
        deliveries=read_deliveries_csv(directory / "transaction_events.csv"),
        accounts=_read_csv(directory / "accounts.csv", ACCOUNT_COLUMNS),
        expected_balances=_read_csv(directory / "expected_balances.csv", EXPECTED_COLUMNS),
    )


def reconcile(inputs: ReconciliationInputs, extra_cutoffs=()) -> ReconciliationResult:
    """Reconcile at every cutoff of the reference balances plus `extra_cutoffs`."""
    with duckdb.connect() as con:
        con.execute("SET TimeZone = 'UTC'")
        con.execute(
            """
            CREATE TABLE deliveries (
                delivery_id VARCHAR, event_id VARCHAR, account_id VARCHAR,
                event_type VARCHAR, amount_cents BIGINT, original_event_id VARCHAR,
                event_at TIMESTAMPTZ, received_at TIMESTAMPTZ
            )
            """
        )
        _insert_all(con, 
            "INSERT INTO deliveries VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    row["delivery_id"], row["event_id"], row["account_id"],
                    row["event_type"], int(row["amount_cents"]),
                    row.get("original_event_id") or None,
                    parse_timestamp(row["event_at"]), parse_timestamp(row["received_at"]),
                )
                for row in inputs.deliveries
            ],
        )
        con.execute(
            """
            CREATE TABLE accounts (
                account_id VARCHAR, currency VARCHAR,
                opening_at TIMESTAMPTZ, opening_balance_cents BIGINT
            )
            """
        )
        _insert_all(con, 
            "INSERT INTO accounts VALUES (?, ?, ?, ?)",
            [
                (
                    row["account_id"], row["currency"], parse_timestamp(row["opening_at"]),
                    int(row["opening_balance_cents"]),
                )
                for row in inputs.accounts
            ],
        )
        con.execute(
            """
            CREATE TABLE expected_balances (
                account_id VARCHAR, as_of TIMESTAMPTZ, currency VARCHAR,
                expected_balance_cents BIGINT
            )
            """
        )
        _insert_all(con, 
            "INSERT INTO expected_balances VALUES (?, ?, ?, ?)",
            [
                (
                    row["account_id"], parse_timestamp(row["as_of"]), row["currency"],
                    int(row["expected_balance_cents"]),
                )
                for row in inputs.expected_balances
            ],
        )
        cutoffs = {parse_timestamp(row["as_of"]) for row in inputs.expected_balances}
        cutoffs |= {parse_timestamp(value) for value in extra_cutoffs}
        con.execute("CREATE TABLE cutoffs (as_of TIMESTAMPTZ)")
        _insert_all(con, "INSERT INTO cutoffs VALUES (?)", [(c,) for c in sorted(cutoffs)])

        con.execute(SQL_FILE.read_text(encoding="utf-8"))
        outcomes = con.sql(
            "SELECT * FROM event_outcomes ORDER BY event_at, event_id"
        ).to_arrow_table()
        balances = con.sql(
            "SELECT * FROM account_balances ORDER BY account_id, as_of"
        ).to_arrow_table()
    return ReconciliationResult(outcomes, balances)


def format_report(result: ReconciliationResult) -> str:
    lines = ["Event outcomes:"]
    for row in result.event_outcomes.to_pylist():
        lines.append(
            f"  {row['event_id']:<10} {row['event_type']:<9} {row['amount_cents']:>9,} cents "
            f"deliveries={row['delivery_count']} -> {row['status']}"
        )
    lines.append("Balances:")
    for row in result.account_balances.to_pylist():
        expected = row["expected_balance_cents"]
        lines.append(
            f"  {row['account_id']} at {row['as_of']:%Y-%m-%d %H:%M:%S}Z: "
            f"calculated={row['calculated_balance_cents']} expected={expected} "
            f"difference={row['difference_cents']} pending={row['pending_event_count']} "
            f"review={row['review_event_count']} -> {row['reconciliation_status']}"
        )
    return "\n".join(lines)
