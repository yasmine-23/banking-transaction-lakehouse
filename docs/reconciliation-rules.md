# Banking Reconciliation Rules

## Amounts and event identity

- The reference scenario uses EUR. Amounts are stored as integer cents.
- Each delivery has its own `delivery_id`. The `event_id` identifies the
  business event that can affect the balance.
- Repeated deliveries of the same event affect the balance once.
  If the same `event_id` carries conflicting business fields, flag it
  for review.

## Payments and reversals

- A payment debits the account by its amount.
- A full reversal credits the original payment amount. It must reference
  a payment on the same account with the same amount.
- A payment can be fully reversed once. If the original payment has
  not arrived, keep the reversal pending until it can be validated.

## Timing and reconciliation

- `event_at` determines the business date in UTC.
- `received_at` records when the pipeline received the delivery.
- A late event updates the balance for its business date when processed.
- For a given account and cutoff, add the signed amounts of valid events
  effective between account opening and the cutoff to the opening balance.
- Compare the calculated balance with the separately supplied reference
  balance for the same account, currency, and cutoff.

## Reference result

The account opens with EUR 1,000. A EUR 100 payment is delivered twice
and reversed once. A late EUR 40 payment takes effect on December 1.

Expected closing balance on December 2, 2026: EUR 960.
Expected reconciliation difference: EUR 0.

## Event outcomes

Every business event (one `event_id`) receives one status. Only `applied` events change the
balance; the others are reported for review.

| Status | Meaning |
|---|---|
| `applied` | Counted in the balance (a payment, or a valid reversal). |
| `pending_original` | A reversal whose original payment has not arrived yet. |
| `conflicting_duplicate` | Deliveries of the same `event_id` disagree on a business field. |
| `duplicate_reversal` | A second reversal of a payment that is already reversed. |
| `invalid_reversal` | No original event, a different account or amount, or the original is not a valid payment (for example another reversal). |
| `before_account_opening` | The event is effective before the account opened. |
| `unknown_account` | The account is not in the account list. |
| `unsupported_event_type` | Neither a payment nor a reversal. |

Statuses are computed from all deliveries received, so a reversal that arrives before its
payment is applied as soon as the payment is known. A cutoff only decides which events are
effective by that date.

## Balance result

For each account and cutoff, the balance table holds the opening balance, the calculated
balance, the reference balance and the difference, with the number of applied, pending and
reviewed events. The status is `matched`, `mismatch`, `currency_mismatch` (the reference is in
another currency, so it is not compared) or `no_reference` (no reference balance for that cutoff).

## Implementation

`sql/05_reconcile_account_balances.sql` applies these rules in DuckDB and
`lakehouse/reconciliation.py` runs it. The same code reconciles the reference CSV files and the
deliveries read back from the Kafka topic (`lakehouse/cdc.py`). The results are stored as the
Iceberg tables `silver.account_event_outcomes` and `gold.account_balance_reconciliation`.

