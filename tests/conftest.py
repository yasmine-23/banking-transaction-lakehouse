import csv
from pathlib import Path

import pytest

from lakehouse.pipeline import SOURCE_COLUMNS

FIXTURE = Path(__file__).parent / "fixtures" / "paysim_smoke.csv"


@pytest.fixture
def write_paysim(tmp_path):
    """Write a PaySim-style CSV from rows given as dictionaries (missing keys stay empty)."""

    def write(rows, name="paysim.csv"):
        path = tmp_path / name
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(SOURCE_COLUMNS), lineterminator="\n")
            writer.writeheader()
            for row in rows:
                writer.writerow(row)
        return path

    return write
