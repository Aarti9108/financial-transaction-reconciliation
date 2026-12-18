# One-service Render deployment

This is an operator guide for a future deployment. [Local development](../README.md#run-locally) still uses FastAPI and Vite separately.

## Target and routing

Use one free Python web service in [Singapore](https://render.com/docs/regions), one isolated Neon PostgreSQL database and one Upstash Redis database. Select Singapore for both data providers when available on their free plans. Stop if the console requires a paid plan. Keep real financial data out of the demo environment. All authorized users can read and export the entire dataset.

The [Blueprint](../render.yaml) uses the repository root, disables automatic deploys and does not provision databases. Creating the service can start its first deploy. Prepare the data services and complete the manual setup below first.

- Python `3.13.18` and Node `24.24.0` are pinned with `PYTHON_VERSION` and `NODE_VERSION`.
- Build with `python -m pip install -r requirements.txt && npm --prefix frontend ci --include=dev && npm --prefix frontend run build`.
- Start with `python -m uvicorn backend.web:create_app --factory --host 0.0.0.0 --port $PORT --workers 1 --limit-concurrency 16 --no-proxy-headers --no-access-log`.
- Set the health check to `/healthz`. It checks application liveness after the static build is loaded, without repeatedly waking the database or consuming Redis commands. Inspect `/api/health` separately after deployment. Check the JSON for `healthy` and `connected` because degraded Redis can still return HTTP 200.

The [web entry point](../backend/web.py) serves the built index only at known React routes, including direct requests with query strings. Vite assets and the icon have dedicated paths. The production client always uses `/api`. The same FastAPI backend retains its original URLs, including `/docs` and `/health`. The original API root is available at `/api/`. Missing API routes return API errors. Add future browser paths to `PAGES` when changing React Router.

## Service environment

Use the Render environment settings. These formats contain no credentials. Percent-encode special characters in URI credentials. Do not store secrets in the repository, commands, frontend settings or screenshots.

| Variable | Setting |
|---|---|
| `DATABASE_URL` | `postgresql://USER:PASSWORD@HOST/DATABASE?sslmode=verify-full&sslrootcert=system&channel_binding=require` |
| `REDIS_URL` | `rediss://default:PASSWORD@HOST:6379/0` using the provider's TCP port |
| `JWT_SECRET_KEY` | Generate once with Render's secret generator. The Blueprint specifies `generateValue`. Keep this stable through restarts |
| `JWT_EXPIRE_MINUTES` | `30` |
| `REDIS_PREFIX` | `ledgerly-render-demo` or a unique, stable prefix for the installation |
| `COOKIE_SECURE`, `PYTHON_DOTENV_DISABLED` | Both `1` |
| `CORS_ORIGINS`, `VITE_API_URL` | Leave unset. Do not add any secret `VITE_*` values |
| `RENDER`, `RENDER_EXTERNAL_HOSTNAME`, `PORT` | [Supplied by Render](https://render.com/docs/environment-variables). Keep the default public hostname |

The server accepts Neon `postgresql://` and `postgresql+psycopg://` URLs. The application can use the [pooled endpoint](https://neon.com/docs/connect/connection-pooling). Use the **direct** endpoint for migrations. Retain TLS and channel binding. The example uses full certificate and hostname verification with system roots. The provider's `sslmode=require` option is accepted for encrypted connections. Prefer full verification with a trusted CA bundle. See [libpq settings](https://www.postgresql.org/docs/current/libpq-connect.html).

The Redis client requires a password-protected [TLS connection](https://upstash.com/docs/redis/features/security) on Render. Use the TCP connection string without query parameters. An HTTPS REST URL or read-only token cannot perform the atomic login reservations. Check [command compatibility](https://upstash.com/docs/redis/overall/compatibility) and quotas if login returns 503.

The default Render hostname is the only trusted public host. The expected browser origin is its HTTPS origin even when the internal request uses HTTP. The API retains the `X-Ledgerly: 1` check, Strict HttpOnly host cookies, refresh rotation and logout revocation. The service ignores untrusted forwarded headers. Requests arriving through the same proxy may share the peer throttle. Check this during rollout. A custom domain requires a deliberate host and origin configuration change.

## Operator-only initialization

[Render's pre-deploy command](https://render.com/docs/deploys) requires a paid service. Neither build nor startup executes migrations or seeds accounts. Run the following later from a trusted, fresh PowerShell session with the project dependencies installed. Use the exact revision selected for deployment.

1. Verify the Neon project, branch, database and role in the provider console. Use a new empty database for a demo. For future upgrades, arrange a verified backup and a maintenance window. Do not allow concurrent migrations.
2. Set the direct connection URI privately in the current process. This example hides input and disables local dotenv loading. The temporary signing key only permits importing CLI modules. No tokens are issued by setup.

```powershell
$env:PYTHON_DOTENV_DISABLED = "1"
$env:DATABASE_URL = [System.Net.NetworkCredential]::new("", (Read-Host "Direct Neon URI" -AsSecureString)).Password
$env:JWT_SECRET_KEY = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(48))"
.\.venv\Scripts\python.exe -m alembic current
```

3. Stop on any error or unexpected revision. For a new database expect no current revision. Review the upgrade target, then run each command separately and verify the resulting head `f621cb09e415`.

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
```

4. **Optional demo, before creating an administrator.** Run the following only on an empty migrated database, with application traffic stopped. Type the intended direct hostname and database as `hostname/database` at confirmation. Choose a dedicated viewer email and a unique password of 15–256 characters at the hidden prompts. Share viewer access only with intended reviewers.

```powershell
.\.venv\Scripts\python.exe -m backend.seed_demo
```

The [CLI](../backend/seed_demo.py) locks the application tables and refuses any existing row or conflicting writer. Its transaction creates one VIEWER, two synthetic batches, 23 transactions and a 12-reference run with five matches and seven discrepancies. A repeat attempt refuses to seed again. The account can export data but cannot write business records or manage users. Never mix real records into this database.

5. If an administrator is needed, use the existing interactive command once. Use a separate private email and password. Never share administrator access or put account passwords in Render variables. If skipping the demo, create the administrator immediately after migration.

```powershell
.\.venv\Scripts\python.exe -m backend.create_admin
```

6. Close the dedicated shell after use, including on failure, to discard its process environment. There is no web initialization endpoint. Create or manually deploy the service only after verification.

## Post-deploy checks and resource limits

Check the actual HTTPS host, static assets, deep links, viewer sign-in and reload, protected navigation, export, logout and a blocked return to the dashboard. Verify the refresh cookie has Secure, HttpOnly and SameSite Strict flags without copying its value. Verify report totals and database access. Review provider usage and errors without logging headers or credentials.

One worker, up to four PostgreSQL connections, eight Redis connections and two simultaneous Argon2 operations limit memory pressure. Connection checks and recycling help recover from idle database connections. Heavy CSV workloads can still exceed the 512 MB budget. Start with the included samples. [Free services](https://render.com/docs/free) can spin down and cold starts can delay access. No hosted capacity or availability guarantee has been tested.
