-- Small Gold tables read by the dashboard. {{SILVER_FILE}} is replaced by the Silver Parquet
-- file. Every "-- name:" line starts one table; the query below it builds that table.
-- name: amount_quality_summary
SELECT
    amount_quality_status,
    COUNT(*) AS transaction_count,
    SUM(CASE WHEN is_fraud THEN 1 ELSE 0 END) AS fraud_count,
    SUM(CASE WHEN is_flagged_fraud THEN 1 ELSE 0 END) AS flagged_count
FROM read_parquet('{{SILVER_FILE}}')
GROUP BY amount_quality_status
ORDER BY amount_quality_status;

-- name: balance_summary
SELECT
    origin_balance_reconciliation_status AS reconciliation_status,
    transaction_type,
    COUNT(*) AS transaction_count,
    SUM(CASE WHEN is_fraud THEN 1 ELSE 0 END) AS fraud_count,
    SUM(CASE WHEN is_flagged_fraud THEN 1 ELSE 0 END) AS flagged_count
FROM read_parquet('{{SILVER_FILE}}')
GROUP BY reconciliation_status, transaction_type
ORDER BY reconciliation_status, transaction_type;

-- name: reconciliation_exceptions
SELECT
    step,
    transaction_type,
    origin_account_id,
    destination_account_id,
    amount,
    origin_balance_before,
    origin_balance_after,
    expected_origin_balance_after,
    origin_balance_variance,
    is_fraud,
    is_flagged_fraud
FROM read_parquet('{{SILVER_FILE}}')
WHERE origin_balance_reconciliation_status = 'source_balance_exception'
ORDER BY step, transaction_type;
