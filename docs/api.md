# HTTP API

[Setup](../README.md#run-locally) · [Local Swagger UI](http://localhost:8000/docs)

Paths below are relative to `http://localhost:8000`. The local web app prefixes them with `/api` through Vite. Read the generated `/openapi.json` for full request and response schemas.

## Access

| Method and path | Purpose |
|---|---|
| `GET /`, `GET /health` | Public API and dependency status |
| `POST /auth/login` | JSON email and password. Returns access JWT and sets refresh cookie |
| `POST /auth/refresh`, `POST /auth/logout` | Rotate or revoke the cookie session |
| `GET /auth/me` | Current authenticated identity |
| `GET /users` | Admin directory with `q`, `role`, `active`, `skip`, `limit` |
| `POST /users`, `PATCH /users/{user_id}/active` | Admin creation of accounts and status changes |

Send `X-Ledgerly: 1` for browser login and cookie requests. Use an allowed Origin and include cookies. Protected business, identity and administration requests require `Authorization: Bearer <access-token>`. The frontend handles these steps. Never paste real tokens into examples or issue reports.

## Financial operations

All three roles can read and export. ADMIN and ANALYST can submit business POST requests.

| Request | Behavior |
|---|---|
| `POST /transactions`, `GET /transactions` | Create one transaction or list transactions |
| `POST /transactions/import-csv` | Upload multipart field `file`. Returns `batch_id` and `imported_count` |
| `GET /import-batches` | List reusable imports |
| `POST /reconcile/batches` | Compare saved batches without saving a run |
| `POST /reconciliation-runs` | Persist a comparison and return run totals |
| `GET /reconciliation-runs`, `GET /reconciliation-runs/{id}` | List runs or fetch one |
| `GET /reconciliation-runs/{id}/results` | Filter and page through results |
| `GET /reconciliation-runs/{id}/export` | Download CSV, optionally filtered by `status` |
| `POST /reconcile`, `GET /reconciliation-results` | Direct array comparison persists standalone outcomes. The GET lists results |
| `GET /analytics/summary`, `GET /analytics/runs/{id}` | Dashboard totals and run breakdown |
| `GET /analytics/trends`, `GET /analytics/transactions` | Daily trends and grouped transaction values |

Both batch comparison requests accept this JSON shape. Substitute actual IDs from two imports.

```json
{"source_a_batch_id": 1, "source_b_batch_id": 2}
```

CSV files must be UTF-8, at most 5 MiB, 10,000 data rows and 50 columns. Use the [six required headers](../sample-data/bank.csv). Amounts must be positive with up to two fractional digits. Supported currencies are INR, USD, EUR and GBP. Payment states are SUCCESS, FAILED and PENDING.

For results use `?detailed=true&discrepancies=true&skip=0&limit=50`. Add `reference`, `status` or `focus_id` when needed. The maximum result page size is 500. Read `X-Total-Count` and `X-Page-Offset` for navigation.

Choose `?layout=analyst` for side-specific columns. The default machine format has four columns including JSON details and leaves matched details blank. Analyst exports preserve duplicates as separate occurrences. A minus B is blank unless there is one row per side with the same currency.

## Handling failures

A 400 can indicate malformed CSV or identical batch IDs. A 422 indicates validation failure. A 409 can indicate a duplicate file, an existing email or a concurrent refresh. A 401 requires authentication and a 403 indicates an access or browser-origin restriction. Respect `Retry-After` for throttled or unavailable login requests.
