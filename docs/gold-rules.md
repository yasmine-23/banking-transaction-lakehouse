# Gold layer rules

## Grain

Each row represents one PaySim `step` and one transaction type.
The `step` column is a relative time counter from the dataset, not a calendar
date.

## Metrics

For each step and transaction type, calculate:

- transaction count and total transaction amount;
- count and amount of transactions labeled as fraud;
- count and amount of transactions flagged by the source system;
- count of origin balance exceptions;
- count of zero-amount transactions;
- percentage of transactions labeled as fraud.

Fraud-labeled amounts are dataset indicators. They must not be interpreted as
actual financial losses.

## Data retention

Gold aggregates all rows from Silver. It does not remove transactions.
