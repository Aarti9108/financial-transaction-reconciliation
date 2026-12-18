# Verification guide

[Quick checks](../README.md#testing) · [CI configuration](../.github/workflows/ci.yml)

## What the numbers measure

| Layer | Passed in the full local run | Unit counted |
|---|---:|---|
| Backend | 140 | pytest cases including four deployment checks |
| Frontend | 13 | Vitest cases with jsdom and HTTP fixtures |
| API | 79 | Checks against FastAPI, PostgreSQL and Redis |
| Timezones | 10 | Five timestamp pairs in each of Asia/Calcutta and UTC |
| Browser | 122 | Playwright assertions in Edge |
| Total | 364 | Cases and individual assertions |

An integration test function can verify many behaviors. The totals count those checks once, excluding the wrapper functions, retries, screenshots, migration rehearsals and build steps. The [workflow](../.github/workflows/ci.yml) runs the first two layers, TypeScript, ESLint and the production build on pushes and pull requests. The table describes local verification only.

The [deployment tests](../tests/test_deployment.py) exercise routing with temporary assets, HTTPS session behavior, empty-only demo initialization and offline TLS client configuration. They require no hosted resources. The original 360 total predates these four cases.

## Optional Windows integration run

Start with the dependencies from [setup](../README.md#run-locally). Install PostgreSQL 17 under `C:\Program Files\PostgreSQL\17`, Microsoft Edge and a local test Redis on `127.0.0.1:6379`. Run as a regular user from the repository root. Install the browser driver after `npm ci`, which replaces `node_modules`.

```powershell
npm.cmd install --prefix frontend/node_modules/.verify --no-save --package-lock=false playwright-core@1.66.1
.\.venv\Scripts\python.exe testing/run.py
.\.venv\Scripts\python.exe testing/run.py --dates-only --utc
```

The [runner](../testing/run.py) creates a password-protected temporary cluster, exercises Alembic in both directions there, starts a separate API, seeds synthetic accounts and checks restart persistence. Redis keys use a random prefix. The browser uses its own Vite proxy. The second command repeats the date cases with a UTC database session. Generated JSON and images are private under `testing/output/`. Inspect exit status and each JSON check's `ok` field.

The root pytest configuration deliberately selects isolated substitutes. Use the runner for [API contracts](../testing/contracts.py) and [date cases](../testing/dates.py). Do not aim these write-based checks at an existing database. The separate `testing/live.py` diagnostic reads configured local application data and should only be run with permission. Keep its output private.

## Reproducing timing issues

```powershell
Set-Location frontend
npm.cmd test -- --reporter=verbose
```

One earlier frontend run reported a failure without the test name. Ten consecutive verbose runs passed unchanged. Capture the failing name, timings and assertion output if it recurs. Repeated passes cannot identify the original cause.

Browser coverage includes role restrictions, session restoration, a 503-response recovery case, all six themes and selection of a discrepancy beyond the first page. It covers one browser engine and sampled viewports. It is not a full accessibility or performance assessment.
