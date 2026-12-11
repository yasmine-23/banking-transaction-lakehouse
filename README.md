# Banking Transaction Lakehouse & Reconciliation



**Status:** Implemented portfolio demonstration



This project demonstrates a batch analytics lakehouse and a separate change

data capture (CDC) pipeline for synthetic banking transactions.



The batch pipeline transforms the PaySim dataset into Bronze, Silver, and Gold

Parquet layers with DuckDB. A five-page Streamlit dashboard explores transaction,

fraud-label, and balance-reconciliation metrics.



A separate CDC demonstration captures synthetic PostgreSQL transaction

deliveries with Debezium and publishes them to Kafka. These CDC records are not

currently consumed by the PaySim batch lakehouse.

**Démo on ligne :** [Ouvrir le tableau de bord Streamlit](https://banking-transaction-lakehouse-ntgvkadpvsx4osdrxx3n4z.streamlit.app/)

## Architecture



### Batch analytics



PaySim CSV → Bronze Parquet → Silver Parquet → Gold Parquet → Streamlit



- **Bronze:** source columns preserved, with source-file, ingestion-time, and

   batch metadata.

- **Silver:** standardized column names, decimal amounts and balances, Boolean

   fraud indicators, amount-quality status, and origin-balance reconciliation.

- **Gold:** aggregate metrics by PaySim step and transaction type.

- **Streamlit:** overview, fraud analysis, reconciliation, data quality, and

   architecture pages.



### CDC demonstration



PostgreSQL → logical publication → Debezium → Kafka topic



GitHub Actions starts PostgreSQL and Kafka, registers the Debezium PostgreSQL

connector, checks the initial snapshot, and verifies that a new insert reaches

the topic `banking.public.transaction_deliveries`.



## Technology



- Python 3.12

- DuckDB 2.0.1

- Parquet

- PostgreSQL 17

- Apache Kafka 4.1.2

- Debezium Connect 3.5.2.Final

- Streamlit 1.68.0

- GitHub Actions



## PaySim dataset



The batch pipeline uses the

[PaySim Synthetic Financial Dataset for Fraud Detection](https://www.kaggle.com/datasets/ealaxi/paysim1).

Download `PS_20174392719_1491204439457_log.csv` from Kaggle and keep it outside

Git. The dataset is licensed under

[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).



The full file used here contains 6,362,620 transactions and 11 columns. PaySim

is synthetic mobile-money data; amounts are expressed in the dataset's local

currency units.



Dataset reference:



> E. A. Lopez-Rojas, A. Elmir, and S. Axelsson, “PaySim: A financial mobile

> money simulator for fraud detection,” 28th European Modeling and Simulation

> Symposium (EMSS), 2016.



### Important dataset limitation



PaySim advises against using balance fields as fraud-detection features. This

project uses those fields for a separate balance-reconciliation demonstration,

not to train or evaluate a fraud-detection model.



## Results



Results from the full local dataset run:



| Layer or metric | Result |

| --- | ---: |

| Source transactions | 6,362,620 |

| Bronze Parquet | 6,362,620 rows, 177.3 MB |

| Silver Parquet | 6,362,620 rows, 175.1 MB |

| Gold Parquet | 2,729 step-and-type aggregates |

| Fraud-labeled transactions | 8,213 |

| Transactions flagged by the source system | 16 |

| Zero-amount transactions retained in Silver | 16 |

| Origin-balance exceptions | 54 |



The balance rule expects `origin_balance_before + amount` for `CASH_IN`, and

`max(origin_balance_before - amount, 0)` for other transaction types. A

difference greater than 0.01 is marked as `source_balance_exception`. Such an

exception is not, by itself, proof of fraud.



Of the 54 balance exceptions, 16 are labeled as fraud and flagged by the source

system; the other 38 are not labeled as fraud. The 16 zero-amount transactions

are also retained and marked with the `zero_amount` quality status.



## Local setup



Run these commands from the repository root. Download the PaySim CSV from

Kaggle before running the batch pipeline.



```bash

python -m venv .venv

```



Activate the environment:



```bash

# Windows Git Bash

source .venv/Scripts/activate

```



```bash

# macOS or Linux

source .venv/bin/activate

```



Install the dependencies:



```bash

python -m pip install --no-cache-dir -r requirements.txt

```



Build Bronze, Silver, and Gold from the downloaded CSV. Replace the example

path with the actual location of your file:



```bash

python scripts/run_lakehouse.py --source "F:/path/to/PS_20174392719_1491204439457_log.csv"

```



Start the dashboard:



```bash

python -m streamlit run app.py

```



Streamlit displays the local dashboard URL in the terminal, usually

`http://localhost:8501`.



Generated lake files are stored under `data/lake/` and are excluded from Git.

The original PaySim CSV is not included in this repository.



## GitHub Actions



Two workflows validate separate parts of the project:



- **Batch lakehouse smoke check:** rebuilds Bronze, Silver, and Gold from a

   four-row fixture and checks expected row counts and metrics. It does not

   download the full PaySim dataset.

- **PostgreSQL source check:** validates the PostgreSQL schema, logical

   publication, Debezium snapshot, Kafka topic, and a live insert event.



## Repository layout



```text

.github/workflows/       GitHub Actions workflows

data/reference/          Small synthetic reconciliation scenario

docs/                    Reconciliation and layer rules

scripts/                 Reproducible batch pipeline runner

sql/                     Silver and Gold transformations, PostgreSQL setup

tests/fixtures/          Small CSV fixture for batch CI

app.py                   Streamlit multipage dashboard

dashboard_data.py        Shared DuckDB queries for dashboard pages

requirements.txt         Python dependencies

```
