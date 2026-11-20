# Banking Transaction Lakehouse & Reconciliation

**Status:** Planned

This project simulates a banking data platform that captures database changes
from PostgreSQL and streams synthetic payments and reversals into a lakehouse.
The pipeline will preserve transaction history and reconcile processed balances
with the source system.

The demo will replay a payment and process a late reversal to verify that the
final balance remains correct and each movement is traceable.

**Stack:** PostgreSQL, Debezium, Kafka, Apache Spark, Apache Iceberg  
**Data:** Synthetic accounts, payments, and reversals  
**Deliverables:** Streaming pipeline, reconciliation tests, audit trail,
and a reproducible failure-and-recovery demo.
