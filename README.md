# Ledgerly

[![Live Demo](https://img.shields.io/badge/Live_Demo-Open_Ledgerly-0F766E?style=flat)](https://ledgerly-52ua.onrender.com)

![Python](https://img.shields.io/badge/Python-306998?style=flat) ![FastAPI](https://img.shields.io/badge/FastAPI-00796B?style=flat) ![React](https://img.shields.io/badge/React-166580?style=flat) ![TypeScript](https://img.shields.io/badge/TypeScript-275D99?style=flat) ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-336791?style=flat) ![Redis](https://img.shields.io/badge/Redis-B32A22?style=flat) ![Tailwind CSS](https://img.shields.io/badge/Tailwind%20CSS-0E7490?style=flat)

Ledgerly compares a bank statement with a payment gateway or ledger export. It groups payments by reference, records a decision for each reference and shows both records behind a discrepancy.

**[Open the live demo](https://ledgerly-52ua.onrender.com)** · The free service may take a minute to wake up. Choose **Sign In** and use the viewer credentials shared privately by the project owner. Request access privately if needed. All demo records are synthetic. Viewers can inspect and export results but cannot import files, run comparisons or manage users.

**Stack** · React, TypeScript and Tailwind CSS power the workspace. A Python API built with FastAPI runs comparisons, stores results in PostgreSQL and uses Redis for analytics caching and login throttling.

A settlement can balance in total while individual payments are missing, duplicated or posted in the wrong currency. Ledgerly lets a reviewer trace a difference back to its source rows, revisit a saved run and export the findings without editing the original transactions.

![Dashboard with transaction counts, daily comparisons and discrepancy types](docs/screenshots/dashboard.png)

[Run locally](#run-locally) · [Try the sample](#try-the-sample) · [API guide](docs/api.md) · [Testing](docs/testing.md) · [Render setup](docs/deployment.md)

## From statement to investigation

1. Import two UTF-8 CSV files or reuse saved batches. Invalid rows stop the entire file import.
2. Review the match rate and the seven possible discrepancy types. Filter by outcome or reference.
3. Inspect each side's amount, currency, payment status, source and UTC date. Download a structured CSV for follow-up.
4. Revisit runs in the history timeline. Compare daily activity and review transaction totals grouped by currency.

| Select two batches | Review the saved decisions |
|---|---|
| ![CSV comparison workspace](docs/screenshots/comparison.png) | ![Reconciliation results table](docs/screenshots/results.png) |
| **Investigate an amount difference** | **Return to a previous run** |
| ![Side-by-side bank and ledger records](docs/screenshots/investigation.png) | ![History timeline with report actions](docs/screenshots/history.png) |

<details>
<summary>Landing page, user management, dark theme and mobile layout</summary>

| Landing page | Administrator directory |
|---|---|
| ![Ledgerly introduction](docs/screenshots/landing.png) | ![Role and account management](docs/screenshots/users.png) |

![Obsidian and Indigo dashboard](docs/screenshots/dark.png)

<img src="docs/screenshots/mobile.png" width="300" alt="Dashboard on a phone-sized screen">

</details>

Playwright captured these views with synthetic payments and example accounts. The dashboard includes several demonstration batches. A fresh installation starts empty.

## Try the sample

After [setup](#run-locally), open **Reconciliation** as an administrator or analyst. Import [bank.csv](sample-data/bank.csv) as A and [gateway.csv](sample-data/gateway.csv) as B, then choose **Run Comparison**. These actions save data. Use a dedicated demo database.

```csv
transaction_reference,source,amount,currency,status,transaction_date
PAY-84202,Bank,634.50,USD,SUCCESS,2026-04-28T09:12:00Z
```

Expect **12 references, 5 matches and 7 discrepancies**. Open `PAY-84202` to see why the bank is USD 15.00 below the gateway. Both sides of `PAY-84210` report a failed payment, so the records agree. See the [expected outcome for every reference](sample-data/README.md).

### How matching works

```mermaid
flowchart LR
    A[Bank CSV] --> V[Validate each file]
    B[Gateway CSV] --> V
    V -->|valid| I[Store separate batches]
    V -->|invalid| E[Reject that file]
    I --> G[Group both batches by reference]
    G --> D[Apply first matching rule]
    D --> S[Save run and source snapshots]
    S --> Q[Review discrepancies]
    S --> X[Export CSV]
```

The [Python engine](backend/reconciliation.py) trims input references during validation and compares them case-sensitively. It produces one outcome per distinct reference in sorted order. The first applicable rule wins.

| Priority | Condition | Outcome |
|---|---|---|
| 1 | More than one row on either side | `DUPLICATE_TRANSACTION` |
| 2 | No row on A or B | `MISSING_IN_SOURCE_A` or `MISSING_IN_SOURCE_B` |
| 3 | Currency codes differ | `CURRENCY_MISMATCH` |
| 4 | Exact decimal amounts differ | `AMOUNT_MISMATCH` |
| 5 | Payment statuses differ | `STATUS_MISMATCH` |
| 6 | UTC calendar dates differ | `DATE_MISMATCH` |
| 7 | All checks agree | `MATCHED` |

Source names and times within the same UTC day can differ. There is no exchange-rate conversion, tolerance or fuzzy matching.

## Architecture

The frontend uses React, TypeScript, React Router, Vite and Tailwind CSS. FastAPI validates requests with Pydantic. SQLAlchemy and psycopg persist data in PostgreSQL, with Alembic managing schema revisions. Redis supports analytics caching and login throttling.

```mermaid
flowchart LR
    UI[React browser client] -->|/api via Vite locally| API[FastAPI]
    API --> Auth[Authentication and role checks]
    Auth --> R[(Redis)]
    Auth --> DB[(PostgreSQL)]
    API --> E[Python reconciliation engine]
    API -->|SQLAlchemy| DB
    API -->|Analytics cache| R
```

### Database relationships

```mermaid
erDiagram
    import_batches o|--o{ transactions : contains
    import_batches ||--o{ reconciliation_runs : source_A
    import_batches ||--o{ reconciliation_runs : source_B
    reconciliation_runs o|--o{ reconciliation_results : groups
    users ||--o{ refresh_sessions : owns
```

Standalone transactions and results can exist without a batch or run. [Database notes](docs/database.md) explain snapshots and legacy data. [Architecture notes](docs/architecture.md) cover cache invalidation and request boundaries.

### Authentication and access

Passwords are hashed with Argon2. The browser keeps the access JWT in memory. A rotating HttpOnly cookie restores the session after reload. Logout revokes the session on the server. The API checks permissions independently of navigation.

| Action | ADMIN | ANALYST | VIEWER |
|---|:---:|:---:|:---:|
| View analytics, history and discrepancies | Yes | Yes | Yes |
| Export results | Yes | Yes | Yes |
| Import transactions and run comparisons | Yes | Yes | No |
| List, create and activate or deactivate accounts | Yes | No | No |

### API overview

| Area | Representative requests |
|---|---|
| Health and identity | `GET /health`, `POST /auth/login`, `GET /auth/me` |
| Intake | `POST /transactions/import-csv`, `GET /import-batches` |
| Comparison | `POST /reconciliation-runs`, `GET /reconciliation-runs/{id}/results` |
| Reporting | `GET /analytics/summary`, `GET /reconciliation-runs/{id}/export` |
| Administration | `GET /users`, `PATCH /users/{id}/active` |

See the [endpoint guide](docs/api.md) or [interactive OpenAPI documentation](http://localhost:8000/docs) when running locally.

## Run locally

These Windows PowerShell steps assume Python 3.13 with the `py` launcher, Node.js 24 with npm, PostgreSQL 17 with its command-line tools on PATH, and Docker Desktop for Redis. Start in the repository root on a fresh checkout.

### 1. Install dependencies

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd --prefix frontend ci
```

### 2. Start local storage

With PostgreSQL running, create a dedicated non-superuser role and database once. Supply the new role password at the prompt. Replace `postgres` if your local administrator uses another name.

```powershell
createuser -h 127.0.0.1 -U postgres --pwprompt ledgerly
createdb -h 127.0.0.1 -U postgres --owner=ledgerly ledgerly
docker run --name ledgerly-redis -p 127.0.0.1:6379:6379 -d redis:7-alpine
docker exec ledgerly-redis redis-cli ping
```

Expect `PONG`. Reuse an existing local Redis instance if port 6379 is occupied. For a stopped container created above, run `docker start ledgerly-redis`.

### 3. Configure the backend

Create a local `.env` from [.env.example](.env.example) with a random 48-byte signing secret. This command refuses to overwrite an existing file and prints no secret.

```powershell
.\.venv\Scripts\python.exe -c "from pathlib import Path; import secrets; template=Path('.env.example').read_text(); f=open('.env','x',encoding='utf-8'); f.write(template.replace('JWT_SECRET_KEY=', 'JWT_SECRET_KEY='+secrets.token_hex(48))); f.close()"
```

In your private editor replace `REPLACE_ME` in `DATABASE_URL` with the URL-encoded role password. Verify the host, port and database. Keep a distinct `REDIS_PREFIX` per environment. The defaults use a 30-minute access lifetime, same-origin proxy and localhost HTTP. Never place secrets in `VITE_*` variables.

### 4. Migrate and start FastAPI

Check the target before running migrations. Back up any existing database first. Run the interactive administrator command only for the first administrator on a new installation.

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m backend.create_admin
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

Use an email and a password of 15–256 characters. Verify [API health](http://localhost:8000/health) reports `healthy` and Redis `connected`.

### 5. Start the frontend

In a second PowerShell terminal from the repository root, run

```powershell
Set-Location frontend
$env:VITE_API_URL = "/api"
npm.cmd run dev
```

Open [localhost:5173](http://localhost:5173) and sign in. Use the same hostname throughout the session. The development proxy forwards `/api` to localhost port 8000.

## Testing

```powershell
.\.venv\Scripts\python.exe -m pytest -q
Set-Location frontend
npm.cmd run check
npm.cmd run lint
npm.cmd test
npm.cmd run build
```

The last full isolated verification passed **364 tests and individual assertions**. This combines 140 pytest cases, 13 Vitest cases, 79 API assertions, 10 timezone cases and 122 Playwright assertions. The grouped integration checks are counted individually, without adding their wrapper tests. [Testing notes](docs/testing.md) distinguish this local run from the smaller [CI workflow](.github/workflows/ci.yml).

## Security and limits

- Restrict access to the database, Redis, exports and backups. All business roles can read the shared dataset. There is no tenant isolation.
- Local HTTP is for development. Use HTTPS, secure cookies and explicit trusted origins for hosted environments. Do not log credentials, tokens or cookies.
- New zone-free timestamps mean UTC. Older imports may have used the database session timezone, causing false matches or discrepancies. Review original files and timezone policies before relying on affected history. No automatic correction is applied.
- The investigation queue is read-only. The app does not resolve disputes or initiate payments. Local verification does not establish production readiness.

Potential next steps include a review workflow with an audit trail, historical import provenance and a broader browser and accessibility test matrix.
