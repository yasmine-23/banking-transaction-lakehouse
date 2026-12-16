# Silver layer rules

## Source

The Silver layer is built from the Bronze layer created from the PaySim CSV dataset.
The source contains 6,362,620 transactions.

The Bronze step enforces the schema of the CSV: the 11 expected columns, in order, with
fixed types. A file with other columns, or a non-numeric amount, stops the pipeline before
anything is written. All three layers are stored as Iceberg tables
(`bronze.paysim_transactions`, `silver.paysim_transactions` and
`gold.transaction_metrics_by_step_type`).

## Row retention

- Keep every source row.
- Do not deduplicate transactions because the source does not provide a
  transaction identifier that can safely identify duplicates.
- Preserve the original fraud labels for analysis.

## Standardization

- Rename columns to clear snake_case names.
- Keep `step` as the dataset's relative time counter. Do not interpret it as a
  calendar date.
- Store transaction amounts and balances as decimal values with two digits
  after the decimal point.
- Convert `isFraud` and `isFlaggedFraud` into separate Boolean columns.
- Preserve `source_file`, `ingested_at`, and `batch_id` from Bronze.

## Amount quality classification

Assign a status to each amount:

- `missing_amount` when the amount is null.
- `zero_amount` when the amount equals zero.
- `negative_amount` when the amount is below zero.
- `valid_positive_amount` when the amount is above zero.

Keep zero and negative amount rows in Silver; classify them instead of deleting
them. The source profile found 16 zero-amount `CASH_OUT` rows. All 16 are
labeled as fraud, but none is flagged by the source system.

## Fraud indicators

- `is_fraud` represents the source dataset's fraud label.
- `is_flagged_fraud` represents whether the source system flagged the
  transaction.
- Do not treat these two fields as interchangeable. The profile found 16
  positive-amount `TRANSFER` rows labeled as fraud and flagged by the source
  system.

## Origin balance reconciliation

For the source-level balance check, calculate the expected origin balance after
each transaction as follows:

- For `CASH_IN`: origin balance before + transaction amount.
- For other transaction types: the greater of origin balance before - transaction
  amount and zero.

A balance is considered consistent when the observed origin balance after the
transaction differs from the expected balance by no more than 0.01.

- Keep every transaction, including balance exceptions.
- Mark non-matching rows as `source_balance_exception`.
- Do not interpret a balance exception as proof of fraud.
- Keep the fraud label and source-system flag as separate fields.

The profile found 54 remaining balance exceptions: 33 `CASH_IN`, 4 `CASH_OUT`,
and 17 `TRANSFER`. Of these, 16 `TRANSFER` rows are labeled as fraud and flagged
by the source system; the other 38 exceptions are not labeled as fraud.
- If the amount or either required origin balance is missing, mark the
  reconciliation status as `missing_reconciliation_input`.
