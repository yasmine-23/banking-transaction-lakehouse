# Banking Transaction Lakehouse & Reconciliation

**Status:** Implemented portfolio demonstration

Two data flows share one Iceberg lakehouse:

- **Batch analytics.** The PaySim dataset (6.4 million synthetic mobile-money transactions) is
  transformed with DuckDB into Bronze, Silver and Gold **Apache Iceberg tables**. A six-page
  Streamlit dashboard explores transactions, fraud labels, balance checks and data quality.
- **Change data capture and account reconciliation.** Synthetic bank transactions in PostgreSQL
  are captured with Debezium and published to Kafka. A reconciliation step reads the Kafka
  messages, applies the rules of [`docs/reconciliation-rules.md`](docs/reconciliation-rules.md)
  and compares the calculated balance with a separate reference balance.

The two flows use different data: the PaySim file has no account opening balances or reversals,
so it cannot be reconciled this way.

**Démo en ligne :** [Ouvrir le tableau de bord Streamlit](https://banking-transaction-lakehouse-ntgvkadpvsx4osdrxx3n4z.streamlit.app/)

## Architecture

```mermaid
flowchart TD
    subgraph Batch["Batch analytics (PaySim)"]
        CSV["PaySim CSV<br/>schema contract"] --> Bronze[("Iceberg<br/>bronze")]
        Bronze --> Silver[("Iceberg<br/>silver")]
        Silver --> Gold[("Iceberg<br/>gold")]
    end
    subgraph CDC["CDC and reconciliation"]
        PG["PostgreSQL<br/>logical publication"] --> DBZ["Debezium"]
        DBZ --> Kafka["Kafka topic"]
        Kafka --> Rec["Reconciliation<br/>sql/05"]
        Ref["Opening and reference<br/>balances"] --> Rec
        Rec --> RecT[("Iceberg<br/>event outcomes and balances")]
    end
    Gold --> App["Streamlit dashboard"]
    RecT --> App
```

DuckDB builds each batch layer as a Parquet file in `data/lake/work/` with the SQL files in `sql/`.
Each layer is then loaded into an Iceberg table with PyIceberg. The Iceberg catalog is a SQLite
file (`data/lake/iceberg_catalog.db`) and the data files are in `data/lake/iceberg/`, so
everything runs locally without a server.

## What Iceberg adds

- **Atomic loads.** A load replaces the previous content of a table in one commit. A failed run
  leaves the previous version in place, and running it again does not duplicate rows.
- **Time travel.** Every load is stored with its batch id, so an earlier version stays readable:

  ```python
  from lakehouse import catalog as iceberg

  catalog = iceberg.open_catalog("data/lake")
  snapshot = iceberg.snapshot_for(catalog, "silver.paysim_transactions", "batch_id", "paysim_20261215T101500Z")
  previous = iceberg.read_table(catalog, "silver.paysim_transactions", snapshot)
  ```
- **Schema contract and evolution.** The Bronze step rejects a CSV whose columns or types differ
  from the expected ones. New columns on an existing table are added to its Iceberg schema.

A load is written in chunks of 500,000 rows inside one commit, so one load creates several
snapshots; `snapshot_for` returns the last one, which holds the whole load.

## Batch pipeline (PaySim)

Bronze keeps the source columns with `source_file`, `ingested_at` and `batch_id`. Silver
standardizes names and types, keeps every row, classifies amounts and checks the origin balance.
Gold aggregates by PaySim `step` and transaction type. Three small Gold tables feed the dashboard.
Rules: [`docs/silver-rules.md`](docs/silver-rules.md) and [`docs/gold-rules.md`](docs/gold-rules.md).

### PaySim dataset

The batch pipeline uses the
[PaySim Synthetic Financial Dataset for Fraud Detection](https://www.kaggle.com/datasets/ealaxi/paysim1).
Download `PS_20174392719_1491204439457_log.csv` from Kaggle and keep it outside Git. The dataset
is licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/); the CSV files
of `data/demo/` that come from it stay under the same licence.

> E. A. Lopez-Rojas, A. Elmir, and S. Axelsson, “PaySim: A financial mobile money simulator
> for fraud detection,” 28th European Modeling and Simulation Symposium (EMSS), 2016.

PaySim advises against using its balance fields as fraud-detection features. This project uses
them for a balance-consistency check, not to train or evaluate a fraud model.

### Results

Results from a run on the full dataset:

| Layer or metric | Result |
| --- | ---: |
| Source transactions | 6,362,620 |
| Bronze and Silver rows | 6,362,620 each |
| Gold aggregates | 2,729 step-and-type rows |
| Fraud-labeled transactions | 8,213 |
| Transactions flagged by the source system | 16 |
| Zero-amount transactions retained in Silver | 16 |
| Origin-balance exceptions | 54 |

The balance rule expects `origin_balance_before + amount` for `CASH_IN`, and
`max(origin_balance_before - amount, 0)` for other types. A difference greater than 0.01 is marked
`source_balance_exception`; it is not, by itself, proof of fraud. Of the 54 exceptions, 16 are
labeled as fraud and flagged by the source system, and 38 are not labeled as fraud.

Scale check on synthetic data (not the PaySim file): 6 million rows go through the pipeline in
about 23 seconds, with a peak memory of about 1 GB on a 2-core machine.

## Account reconciliation

The reference scenario: an account opens with EUR 1,000. A EUR 100 payment is delivered twice and
reversed once. A late EUR 40 payment takes effect on December 1. The expected balance on
December 2, 2026 is **EUR 960**, with a difference of EUR 0.

The reconciliation:

- counts repeated deliveries of one event once, and flags deliveries that disagree;
- applies a reversal only if it matches a payment of the same account and amount, and only once;
- keeps a reversal pending while its payment has not arrived, whatever the order of arrival;
- applies late events on their business date, and ignores events after the cutoff;
- reports the calculated balance, the reference balance and the difference for each cutoff.

```bash
python scripts/reconcile_accounts.py
```

In GitHub Actions, the same step runs on the messages read back from the Kafka topic: it must find
EUR 960 on December 2 and EUR 935 on December 3, after the live insert of EUR 25.

## Tests and GitHub Actions

`pytest` (70 tests) covers:

- every Silver rule, including negative and missing amounts, missing balances, the 0.01 tolerance
  and the difference between fraud label and source flag;
- the Gold aggregates, the schema contract and a failing run that leaves nothing written;
- the reconciliation rules (duplicates, reversals, late events, cutoffs, currencies, input order);
- the Debezium message parser, with a check that Kafka messages and CSV files give the same balance;
- Iceberg loads (replacement, chunks, time travel, schema evolution, paths with spaces);
- the dashboard, on the demo files and on a real Iceberg lake.

Two workflows run in GitHub Actions:

- **Lakehouse tests:** ruff, pytest, and a run of the command line on the four-row fixture. The
  full PaySim file is not downloaded in CI.
- **PostgreSQL source check:** PostgreSQL schema, logical publication, Debezium snapshot, Kafka topic,
  a live insert, and the reconciliation of the messages read from Kafka.

I checked that the tests detect errors: removing the deduplication, changing the 0.01 tolerance,
breaking the `CASH_IN` rule, or appending to an Iceberg table instead of replacing it each fails the tests.

## Local setup

Run these commands from the repository root (Git Bash on Windows shown).

```bash
python -m venv .venv
source .venv/Scripts/activate      # macOS or Linux: source .venv/bin/activate
python -m pip install --no-cache-dir -r requirements-dev.txt
```

Test the whole project, then build the lakehouse from the four-row fixture:

```bash
pytest -q
python scripts/run_lakehouse.py --source tests/fixtures/paysim_smoke.csv
```

Build it from the full PaySim file (replace the path), export the demo files and start the dashboard:

```bash
python scripts/run_lakehouse.py --source "F:/path/to/PS_20174392719_1491204439457_log.csv"
python scripts/export_dashboard_demo.py
python -m streamlit run app.py
```

The dashboard is available on `http://localhost:8501`. Without a local lake it shows the files of
`data/demo/`, as the deployed demo does. The deployed demo only needs `requirements.txt`; the
pipeline needs `requirements-pipeline.txt`.

`data/lake/` is excluded from Git. If Iceberg cannot write to your folder (for example a path with
special characters on Windows), set `LAKEHOUSE_WAREHOUSE` to a `file:///` location of your choice,
or run the project in WSL.

## Repository layout

```text
.github/workflows/   Lakehouse tests, PostgreSQL source check (CDC and reconciliation)
data/demo/           CSV files shown by the deployed dashboard
data/reference/      Reconciliation scenario: accounts, events, reference balance
docs/                Silver, Gold and reconciliation rules
lakehouse/           catalog.py (Iceberg), pipeline.py (batch), reconciliation.py, cdc.py
scripts/             run_lakehouse.py, reconcile_accounts.py, export_dashboard_demo.py
sql/                 PostgreSQL setup, Silver, Gold, reconciliation and dashboard queries
tests/               pytest suite and the four-row PaySim fixture
app.py               Streamlit multipage dashboard
dashboard_data.py    Dashboard data access (Iceberg lake, or demo files)
```

## Limitations

- The data is synthetic, and the Iceberg tables are local (SQLite catalog, local files). There is no
  cloud object storage and no query engine other than DuckDB and PyIceberg.
- Each batch run rebuilds all layers. There is no incremental load, scheduling or alerting.
- The reconciliation covers payments and full reversals in one currency. Partial reversals and
  currency conversion are out of scope.
- The publication carries inserts only, so updates and deletes in PostgreSQL are not captured.
- The 6.4 million-row results above come from a local run on the Kaggle file, which CI does not download.
