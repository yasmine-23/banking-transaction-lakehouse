from decimal import Decimal

import pyarrow as pa
import pytest

from lakehouse import catalog as iceberg

SCHEMA = pa.schema([("id", pa.int64()), ("amount", pa.decimal128(18, 2)), ("label", pa.string())])


def table(*rows):
    return pa.Table.from_pylist(
        [{"id": i, "amount": Decimal(a), "label": label} for i, a, label in rows], schema=SCHEMA
    )


def test_write_then_read_keeps_types_and_values(tmp_path):
    catalog = iceberg.open_catalog(tmp_path)
    iceberg.write_table(catalog, "silver.t", table((1, "1.10", "a"), (2, "2.20", "b")))
    result = iceberg.read_table(catalog, "silver.t")
    assert result.schema.field("amount").type == pa.decimal128(18, 2)
    assert sorted(result.to_pylist(), key=lambda r: r["id"])[1]["amount"] == Decimal("2.20")


def test_a_second_write_replaces_the_content_and_the_old_one_stays_readable(tmp_path):
    catalog = iceberg.open_catalog(tmp_path)
    iceberg.write_table(catalog, "silver.t", table((1, "1.00", "old")))
    old_snapshot = iceberg.snapshot_ids(catalog, "silver.t")[-1]
    iceberg.write_table(catalog, "silver.t", table((2, "2.00", "new"), (3, "3.00", "new")))

    assert iceberg.read_table(catalog, "silver.t").num_rows == 2
    old_rows = iceberg.read_table(catalog, "silver.t", old_snapshot).to_pylist()
    assert [r["label"] for r in old_rows] == ["old"]
    assert len(iceberg.snapshot_ids(catalog, "silver.t")) >= 2


def test_loading_a_parquet_file_in_chunks_gives_one_consistent_table(tmp_path):
    import pyarrow.parquet as pq

    rows = [(i, f"{i}.00", "x") for i in range(1, 26)]
    pq.write_table(table(*rows), tmp_path / "data.parquet")
    catalog = iceberg.open_catalog(tmp_path / "lake")
    source = tmp_path / "data.parquet"
    assert iceberg.write_parquet(catalog, "bronze.t", source, chunk_rows=10) == 25
    result = iceberg.read_table(catalog, "bronze.t")
    assert result.num_rows == 25
    assert sorted(result["id"].to_pylist()) == list(range(1, 26))
    # Reloading replaces the 25 rows instead of adding to them.
    iceberg.write_parquet(catalog, "bronze.t", source, chunk_rows=10)
    assert iceberg.read_table(catalog, "bronze.t").num_rows == 25


def test_an_empty_source_empties_the_table(tmp_path):
    catalog = iceberg.open_catalog(tmp_path)
    iceberg.write_table(catalog, "silver.t", table((1, "1.00", "a")))
    iceberg.write_table(catalog, "silver.t", SCHEMA.empty_table())
    assert iceberg.read_table(catalog, "silver.t").num_rows == 0


def test_a_new_column_is_added_to_the_table_schema(tmp_path):
    catalog = iceberg.open_catalog(tmp_path)
    iceberg.write_table(catalog, "silver.t", table((1, "1.00", "a")))
    wider = pa.table({
        "id": [2],
        "amount": pa.array([Decimal("2.00")], pa.decimal128(18, 2)),
        "label": ["b"],
        "extra": ["new column"],
    })
    iceberg.write_table(catalog, "silver.t", wider)
    assert "extra" in iceberg.read_table(catalog, "silver.t").column_names


def test_the_catalog_persists_between_sessions_and_in_a_path_with_spaces(tmp_path):
    lake = tmp_path / "Projets perso" / "lake"
    iceberg.write_table(iceberg.open_catalog(lake), "gold.t", table((1, "1.00", "a")))
    reopened = iceberg.open_catalog(lake)
    assert iceberg.read_table(reopened, "gold.t").num_rows == 1
    assert iceberg.catalog_exists(lake)


def test_catalog_exists_is_false_for_an_empty_folder(tmp_path):
    assert not iceberg.catalog_exists(tmp_path)


def test_reading_an_unknown_table_fails(tmp_path):
    from pyiceberg.exceptions import NoSuchTableError

    with pytest.raises(NoSuchTableError):
        iceberg.read_table(iceberg.open_catalog(tmp_path), "gold.nothing")


def test_a_load_can_be_found_again_by_its_snapshot_property(tmp_path):
    catalog = iceberg.open_catalog(tmp_path)
    iceberg.write_table(catalog, "silver.t", table((1, "1.00", "one")), {"batch_id": "b1"})
    iceberg.write_table(catalog, "silver.t", table((2, "2.00", "two")), {"batch_id": "b2"})
    snapshot = iceberg.snapshot_for(catalog, "silver.t", "batch_id", "b1")
    assert [r["label"] for r in iceberg.read_table(catalog, "silver.t", snapshot).to_pylist()] == [
        "one"
    ]
    assert iceberg.snapshot_for(catalog, "silver.t", "batch_id", "unknown") is None


def test_the_snapshot_of_a_multi_chunk_load_holds_the_whole_load(tmp_path):
    import pyarrow.parquet as pq

    source = tmp_path / "data.parquet"
    pq.write_table(table(*[(i, f"{i}.00", "x") for i in range(1, 31)]), source)
    catalog = iceberg.open_catalog(tmp_path / "lake")
    iceberg.write_parquet(catalog, "bronze.t", source, chunk_rows=7, properties={"batch_id": "b1"})
    iceberg.write_parquet(catalog, "bronze.t", source, chunk_rows=7, properties={"batch_id": "b2"})
    first = iceberg.snapshot_for(catalog, "bronze.t", "batch_id", "b1")
    assert iceberg.read_table(catalog, "bronze.t", first).num_rows == 30
