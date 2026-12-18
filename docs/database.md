# Database guide

[Relationship diagram](../README.md#database-relationships) · [SQLAlchemy models](../backend/models.py) · [Migrations](../alembic/versions/)

| Table | Storage contract |
|---|---|
| `import_batches` | Unique file digest, filename, row count and import time. Identical bytes cannot be imported twice |
| `transactions` | Optional batch ID, reference, source, positive `NUMERIC(12,2)` amount, currency, payment status and timestamp |
| `reconciliation_runs` | Two required batch IDs, creation time and saved counts of references, matches and discrepancies |
| `reconciliation_results` | Optional run ID, reference, outcome and nullable JSON details |
| `users` | Unique email, password hash, role, active flag and token version |
| `refresh_sessions` | User FK, session ID, credential digest, rotation generation, version, timestamps and revocation state |

## Reading a saved decision

New saved comparisons include both sides in result JSON. Amounts are strings to retain decimal precision. The sum of matched and discrepant references equals the run total. Duplicate rows count as one reference, so CSV occurrence counts can exceed that total.

Detailed reads can recover old matches if each original batch has exactly one surviving candidate for the reference, both candidates predate or coincide with the run and a fresh comparison agrees. Recovered rows are labeled. Ambiguous or conflicting evidence stays unavailable. Recovery does not rewrite the stored result.

## Dates and historical review

Date-only values start at midnight UTC. Zone-free times are interpreted as UTC. Explicit offsets are converted to UTC before calendar-day comparison. For example, `2026-04-29T01:00:00+05:30` falls on April 28 UTC.

Older imports could interpret a zone-free value using the PostgreSQL session timezone. The stored instant alone cannot recover the intended day. Preserve the original source files, establish each source's timezone convention and compare candidate results in isolation. Keep any authorized correction separate and traceable to the original.

## Operations

Inspect the intended target and current Alembic revision before upgrading. Use a private PostgreSQL custom-format backup outside the checkout and test restoration against a separate empty database. Verify the revision, table counts and ordered data checksums. Never use a development or shared database as a disposable test target.

The current migration `f621cb09e415` follows `d7e91f3582ca` and adds refresh sessions with indexes for user and expiry. It performs no business-data backfill. Expired session metadata requires a retention policy.
