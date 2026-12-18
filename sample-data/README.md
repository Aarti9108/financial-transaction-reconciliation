# A settlement with seven exceptions

Import [bank.csv](bank.csv) as A (12 rows) and [gateway.csv](gateway.csv) as B (11 rows). Select the two saved batches and run the comparison. These fictional payments cover every outcome. Use a disposable database for experiments. Imports and saved runs persist, and importing identical file bytes again returns HTTP 409. Reuse the saved batches instead.

Expect **12 references, 5 matches and 7 discrepancies**. The analyst CSV contains 13 data rows because the bank recorded PAY-84209 twice.

| Reference | Outcome | Explanation |
|---|---|---|
| PAY-84201 | `MATCHED` | Different times on the same UTC day |
| PAY-84202 | `AMOUNT_MISMATCH` | USD 634.50 vs 649.50, a difference of −15.00 |
| PAY-84203 | `MATCHED` | Same GBP amount |
| PAY-84204 | `STATUS_MISMATCH` | SUCCESS vs PENDING |
| PAY-84205 | `DATE_MISMATCH` | April 28 vs April 29 UTC |
| PAY-84206 | `CURRENCY_MISMATCH` | USD vs EUR, no subtraction |
| PAY-84207 | `MISSING_IN_SOURCE_B` | Bank only |
| PAY-84208 | `MISSING_IN_SOURCE_A` | Gateway only |
| PAY-84209 | `DUPLICATE_TRANSACTION` | Two bank rows, one gateway row |
| PAY-84210 | `MATCHED` | Both report FAILED. Agreement does not imply payment success |
| PAY-84211 | `MATCHED` | Same INR amount |
| PAY-84212 | `MATCHED` | Same USD amount |
