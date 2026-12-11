COPY (
    SELECT
        step,
        transaction_type,
        COUNT(*) AS transaction_count,
        SUM(amount) AS total_transaction_amount,
        SUM(CASE WHEN is_fraud THEN 1 ELSE 0 END) AS fraud_transaction_count,
        SUM(CASE
            WHEN is_fraud THEN amount
            ELSE CAST(0 AS DECIMAL(18, 2))
        END) AS fraud_labeled_amount,
        SUM(CASE WHEN is_flagged_fraud THEN 1 ELSE 0 END)
            AS flagged_transaction_count,
        SUM(CASE
            WHEN is_flagged_fraud THEN amount
            ELSE CAST(0 AS DECIMAL(18, 2))
        END) AS flagged_transaction_amount,
        SUM(CASE
            WHEN origin_balance_reconciliation_status = 'source_balance_exception'
            THEN 1 ELSE 0
        END) AS balance_exception_count,
        SUM(CASE
            WHEN amount_quality_status = 'zero_amount'
            THEN 1 ELSE 0
        END) AS zero_amount_count,
        CAST(
            100.0 * SUM(CASE WHEN is_fraud THEN 1 ELSE 0 END) / COUNT(*)
            AS DECIMAL(9, 4)
        ) AS fraud_rate_pct
    FROM read_parquet('data/lake/silver/paysim_transactions.parquet')
    GROUP BY step, transaction_type
)
TO 'data/lake/gold/transaction_metrics_by_step_type.parquet'
(FORMAT PARQUET, COMPRESSION ZSTD);
