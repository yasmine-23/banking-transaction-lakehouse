CREATE PUBLICATION banking_transactions_publication
FOR TABLE public.transaction_deliveries
WITH (publish = 'insert');
