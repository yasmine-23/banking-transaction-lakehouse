COPY (
    WITH standardized AS (
        SELECT
            CAST(step AS BIGINT) AS step,
            UPPER(TRIM(type)) AS transaction_type,
            CAST(ROUND(amount, 2) AS DECIMAL(18, 2)) AS amount,
            TRIM(nameOrig) AS origin_account_id,
            CAST(ROUND(oldbalanceOrg, 2) AS DECIMAL(18, 2)) AS origin_balance_before,
            CAST(ROUND(newbalanceOrig, 2) AS DECIMAL(18, 2)) AS origin_balance_after,
            TRIM(nameDest) AS destination_account_id,
            CAST(ROUND(oldbalanceDest, 2) AS DECIMAL(18, 2)) AS destination_balance_before,
            CAST(ROUND(newbalanceDest, 2) AS DECIMAL(18, 2)) AS destination_balance_after,
            CAST(isFraud = 1 AS BOOLEAN) AS is_fraud,
            CAST(isFlaggedFraud = 1 AS BOOLEAN) AS is_flagged_fraud,
            CASE
                WHEN amount IS NULL THEN 'missing_amount'
                WHEN amount = 0 THEN 'zero_amount'
                WHEN amount < 0 THEN 'negative_amount'
                ELSE 'valid_positive_amount'
            END AS amount_quality_status,
            source_file,
            ingested_at,
            batch_id
        FROM read_parquet('data/lake/bronze/paysim_transactions.parquet')
    ),
    reconciled AS (
        SELECT
            *,
            CASE
                WHEN amount IS NULL OR origin_balance_before IS NULL THEN NULL
                WHEN transaction_type = 'CASH_IN'
                    THEN origin_balance_before + amount
                ELSE GREATEST(
                    origin_balance_before - amount,
                    CAST(0 AS DECIMAL(18, 2))
                )
            END AS expected_origin_balance_after
        FROM standardized
    )
    SELECT
        *,
        CASE
            WHEN expected_origin_balance_after IS NULL
                 OR origin_balance_after IS NULL
                THEN NULL
            ELSE CAST(
                origin_balance_after - expected_origin_balance_after
                AS DECIMAL(18, 2)
            )
        END AS origin_balance_variance,
        CASE
            WHEN expected_origin_balance_after IS NULL
                 OR origin_balance_after IS NULL
                THEN 'missing_reconciliation_input'
            WHEN ABS(origin_balance_after - expected_origin_balance_after) <= 0.01
                THEN 'consistent'
            ELSE 'source_balance_exception'
        END AS origin_balance_reconciliation_status
    FROM reconciled
)
TO 'data/lake/silver/paysim_transactions.parquet'
(FORMAT PARQUET, COMPRESSION ZSTD);
