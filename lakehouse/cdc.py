"""Read the Debezium change events that PostgreSQL publishes to Kafka.

The Kafka console consumer prints one JSON message per line. Debezium messages are
either wrapped (`{"schema": ..., "payload": {...}}`) or bare (`{"before": ..., "after": ...}`).
Only creations (`c`) and snapshot reads (`r`) are kept: the publication carries inserts only.
"""
from __future__ import annotations

import json
from pathlib import Path

from lakehouse.reconciliation import DELIVERY_COLUMNS

KEPT_OPERATIONS = ("c", "r")


def parse_debezium_line(line: str) -> dict | None:
    """Return the delivery row of one message, or None when it carries no new row."""
    line = line.strip()
    if not line:
        return None
    try:
        message = json.loads(line)
    except json.JSONDecodeError:
        return None  # the console consumer may print non-JSON lines
    if message is None:
        return None  # tombstone
    payload = message.get("payload", message)
    if not isinstance(payload, dict) or payload.get("op") not in KEPT_OPERATIONS:
        return None
    after = payload.get("after")
    if not isinstance(after, dict):
        return None
    if missing := set(DELIVERY_COLUMNS) - set(after):
        raise ValueError(f"Debezium message is missing columns: {sorted(missing)}")
    return {column: after[column] for column in DELIVERY_COLUMNS}


def read_deliveries_jsonl(path: Path) -> list[dict]:
    if not Path(path).is_file():
        raise FileNotFoundError(f"Missing {path}")
    rows = []
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            row = parse_debezium_line(line)
            if row is not None:
                rows.append(row)
    return rows
