-- Account reconciliation (rules: docs/reconciliation-rules.md).
-- Input tables:  deliveries, accounts, expected_balances, cutoffs
-- Output tables: event_outcomes (one row per business event), account_balances

CREATE OR REPLACE TABLE event_outcomes AS
WITH first_delivery AS (
    -- Repeated deliveries of one event_id count once: keep the first received.
    SELECT * EXCLUDE (rn)
    FROM (
        SELECT
            *,
            row_number() OVER (
                PARTITION BY event_id ORDER BY received_at, delivery_id
            ) AS rn
        FROM deliveries
    )
    WHERE rn = 1
),
delivery_stats AS (
    SELECT
        event_id,
        count(*) AS delivery_count,
        -- More than one version means the deliveries disagree on a business field.
        count(DISTINCT (account_id, event_type, amount_cents, original_event_id, event_at))
            AS version_count
    FROM deliveries
    GROUP BY event_id
),
stage1 AS (
    SELECT
        f.*,
        s.delivery_count,
        a.opening_at,
        CASE
            WHEN s.version_count > 1 THEN 'conflicting_duplicate'
            WHEN a.account_id IS NULL THEN 'unknown_account'
            WHEN f.event_at < a.opening_at THEN 'before_account_opening'
            WHEN f.event_type NOT IN ('payment', 'reversal') THEN 'unsupported_event_type'
            WHEN f.event_type = 'payment' THEN 'applied'
            ELSE 'reversal_to_check'
        END AS pre_status
    FROM first_delivery AS f
    JOIN delivery_stats AS s USING (event_id)
    LEFT JOIN accounts AS a USING (account_id)
),
reversal_checks AS (
    SELECT
        r.event_id,
        CASE
            WHEN r.original_event_id IS NULL THEN 'invalid_reversal'
            -- The original payment has not arrived yet: keep the reversal pending.
            WHEN o.event_id IS NULL THEN 'pending_original'
            WHEN o.pre_status <> 'applied'
                 OR o.event_type <> 'payment'
                 OR o.account_id <> r.account_id
                 OR o.amount_cents <> r.amount_cents THEN 'invalid_reversal'
            ELSE 'valid_reversal'
        END AS check_status
    FROM stage1 AS r
    LEFT JOIN stage1 AS o ON o.event_id = r.original_event_id
    WHERE r.pre_status = 'reversal_to_check'
),
reversal_rank AS (
    -- A payment can be fully reversed once: later reversals are duplicates.
    SELECT
        c.event_id,
        row_number() OVER (
            PARTITION BY s.original_event_id ORDER BY s.event_at, s.event_id
        ) AS reversal_position
    FROM reversal_checks AS c
    JOIN stage1 AS s USING (event_id)
    WHERE c.check_status = 'valid_reversal'
),
resolved AS (
    SELECT
        s.*,
        CASE
            WHEN s.pre_status <> 'reversal_to_check' THEN s.pre_status
            WHEN c.check_status <> 'valid_reversal' THEN c.check_status
            WHEN k.reversal_position = 1 THEN 'applied'
            ELSE 'duplicate_reversal'
        END AS status
    FROM stage1 AS s
    LEFT JOIN reversal_checks AS c USING (event_id)
    LEFT JOIN reversal_rank AS k USING (event_id)
)
SELECT
    event_id,
    account_id,
    event_type,
    amount_cents,
    original_event_id,
    event_at,
    delivery_count,
    status,
    CASE
        WHEN status <> 'applied' THEN 0
        WHEN event_type = 'payment' THEN -amount_cents
        ELSE amount_cents
    END AS signed_amount_cents
FROM resolved;

CREATE OR REPLACE TABLE account_balances AS
WITH per_cutoff AS (
    SELECT
        a.account_id,
        c.as_of,
        a.currency,
        a.opening_balance_cents,
        CAST(coalesce(sum(
            CASE WHEN o.status = 'applied' AND o.event_at BETWEEN a.opening_at AND c.as_of
                 THEN o.signed_amount_cents END
        ), 0) AS BIGINT) AS applied_total_cents,
        count(CASE WHEN o.status = 'applied' AND o.event_at BETWEEN a.opening_at AND c.as_of
                   THEN 1 END) AS applied_event_count,
        count(CASE WHEN o.status = 'pending_original' AND o.event_at <= c.as_of
                   THEN 1 END) AS pending_event_count,
        count(CASE WHEN o.status NOT IN ('applied', 'pending_original')
                        AND o.event_at <= c.as_of
                   THEN 1 END) AS review_event_count
    FROM accounts AS a
    JOIN cutoffs AS c ON c.as_of >= a.opening_at
    LEFT JOIN event_outcomes AS o ON o.account_id = a.account_id
    GROUP BY a.account_id, c.as_of, a.currency, a.opening_balance_cents
)
SELECT
    p.account_id,
    p.as_of,
    p.currency,
    p.opening_balance_cents,
    p.opening_balance_cents + p.applied_total_cents AS calculated_balance_cents,
    e.expected_balance_cents,
    p.opening_balance_cents + p.applied_total_cents - e.expected_balance_cents
        AS difference_cents,
    p.applied_event_count,
    p.pending_event_count,
    p.review_event_count,
    CASE
        WHEN e.account_id IS NULL THEN 'no_reference'
        WHEN e.currency <> p.currency THEN 'currency_mismatch'
        WHEN p.opening_balance_cents + p.applied_total_cents = e.expected_balance_cents
            THEN 'matched'
        ELSE 'mismatch'
    END AS reconciliation_status
FROM per_cutoff AS p
LEFT JOIN expected_balances AS e
    ON e.account_id = p.account_id AND e.as_of = p.as_of;
