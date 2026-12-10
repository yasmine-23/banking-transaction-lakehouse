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
