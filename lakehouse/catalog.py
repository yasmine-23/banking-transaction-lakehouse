"""Apache Iceberg tables for the lakehouse layers, stored under `<lake>/iceberg`.

The catalog is a SQLite file (PyIceberg `SqlCatalog`), so everything is local and
needs no server. Every write replaces the table content in one atomic commit; the
previous content stays readable through its snapshot (time travel).
"""
from __future__ import annotations

import os
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from pyiceberg.catalog.sql import SqlCatalog
from pyiceberg.exceptions import NoSuchTableError

NAMESPACES = ("bronze", "silver", "gold")
CATALOG_NAME = "banking"
DEFAULT_CHUNK_ROWS = 500_000


def catalog_file(lake_dir: Path) -> Path:
    return Path(lake_dir).resolve() / "iceberg_catalog.db"


def open_catalog(lake_dir: Path) -> SqlCatalog:
    """Open (and create when needed) the Iceberg catalog stored in `lake_dir`.

    `LAKEHOUSE_WAREHOUSE` overrides the warehouse (a file:/// URI, or a plain path on Windows).
    """
    lake_dir = Path(lake_dir).resolve()
    warehouse_dir = lake_dir / "iceberg"
    warehouse_dir.mkdir(parents=True, exist_ok=True)
    # On Windows PyIceberg only understands a plain drive path ("C:\\..."): a file:// URI
    # becomes "/C:/..." with percent-encoded spaces and the file system rejects it.
    default_warehouse = str(warehouse_dir) if os.name == "nt" else warehouse_dir.as_uri()
    warehouse = os.environ.get("LAKEHOUSE_WAREHOUSE") or default_warehouse
    catalog = SqlCatalog(
        CATALOG_NAME,
        uri=f"sqlite:///{catalog_file(lake_dir).as_posix()}",
        warehouse=warehouse,
    )
    for namespace in NAMESPACES:
        catalog.create_namespace_if_not_exists(namespace)
    return catalog


def catalog_exists(lake_dir: Path) -> bool:
    return catalog_file(lake_dir).is_file()


def _table_for(catalog: SqlCatalog, identifier: str, schema: pa.Schema):
    try:
        table = catalog.load_table(identifier)
    except NoSuchTableError:
        return catalog.create_table(identifier, schema=schema)
    # New columns are added to the table; incompatible changes are rejected by PyIceberg.
    with table.update_schema() as update:
        update.union_by_name(schema)
    return table


def write_batches(
    catalog: SqlCatalog,
    identifier: str,
    schema: pa.Schema,
    batches,
    properties: dict[str, str] | None = None,
) -> int:
    """Replace the table content with `batches` in a single commit; return the row count.

    `properties` (for example the batch id) are stored on every snapshot of the commit,
    so a given load can be found again later with `snapshot_for`.
    """
    properties = properties or {}
    table = _table_for(catalog, identifier, schema)
    rows = 0
    first = True
    with table.transaction() as transaction:
        for batch in batches:
            chunk = pa.Table.from_batches([batch], schema=schema)
            rows += chunk.num_rows
            if first:
                # A new table has nothing to replace; otherwise replace the previous content.
                if table.current_snapshot() is None:
                    transaction.append(chunk, snapshot_properties=properties)
                else:
                    transaction.overwrite(chunk, snapshot_properties=properties)
                first = False
            else:
                transaction.append(chunk, snapshot_properties=properties)
        if first and table.current_snapshot() is not None:  # no rows at all: empty the table
            transaction.overwrite(schema.empty_table(), snapshot_properties=properties)
    return rows


def write_table(
    catalog: SqlCatalog,
    identifier: str,
    data: pa.Table,
    properties: dict[str, str] | None = None,
) -> int:
    return write_batches(catalog, identifier, data.schema, data.to_batches() or [], properties)


def write_parquet(
    catalog: SqlCatalog,
    identifier: str,
    parquet_file: Path,
    chunk_rows: int = DEFAULT_CHUNK_ROWS,
    properties: dict[str, str] | None = None,
) -> int:
    """Load a Parquet file into an Iceberg table, `chunk_rows` rows at a time."""
    reader = pq.ParquetFile(parquet_file)
    return write_batches(
        catalog,
        identifier,
        reader.schema_arrow,
        reader.iter_batches(batch_size=chunk_rows),
        properties,
    )


def read_table(catalog: SqlCatalog, identifier: str, snapshot_id: int | None = None) -> pa.Table:
    return catalog.load_table(identifier).scan(snapshot_id=snapshot_id).to_arrow()


def snapshot_ids(catalog: SqlCatalog, identifier: str) -> list[int]:
    """Snapshot ids of a table, oldest first."""
    table = catalog.load_table(identifier)
    return [s.snapshot_id for s in sorted(table.snapshots(), key=lambda s: s.timestamp_ms)]


def snapshot_for(catalog: SqlCatalog, identifier: str, key: str, value: str) -> int | None:
    """Latest snapshot stored with the property `key=value` (the table as that load left it)."""
    table = catalog.load_table(identifier)
    matching = [
        s for s in table.snapshots() if (s.summary.additional_properties or {}).get(key) == value
    ]
    if not matching:
        return None
    return max(matching, key=lambda s: s.timestamp_ms).snapshot_id
