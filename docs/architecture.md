# Request and data flow

[Project overview](../README.md) · [API](api.md) · [Storage](database.md)

## Comparing two batches

The [React workspace](../frontend/src/Workflow.tsx) collects files and batch IDs. The [typed client](../frontend/src/api.ts) sends requests through the Vite proxy in local development. The Python service owns comparison decisions.

```mermaid
sequenceDiagram
    participant Browser
    participant API as FastAPI
    participant DB as PostgreSQL
    participant Cache as Redis
    loop Each CSV
        Browser->>API: Multipart upload
        API->>API: Validate headers, rows and file digest
        API->>DB: Commit batch and transactions together
        API->>Cache: Invalidate affected analytics
        API-->>Browser: Batch ID and count
    end
    Browser->>API: Two different batch IDs
    API->>DB: Load both transaction sets
    API->>API: Group and compare references
    API->>DB: Commit run, counts and result snapshots
    API->>Cache: Invalidate summary and trends
    API-->>Browser: Saved run ID and totals
    Browser->>API: Request filtered result page
```

Each successful import is independent. If the second file fails, reuse the first batch and correct only the rejected file. Repeating a comparison creates another run and contributes again to historical counts.

## Read paths

The dashboard combines inventory counts with the latest run's rates. Trends aggregate saved runs by day. Transaction aggregates keep currencies separate. The [cache](../backend/redis_store.py) uses a prefix, version and invalidation generations. Summary entries live for 30 seconds, trends and transaction aggregates for 60 seconds, and individual run analytics for 300 seconds. Cache misses use PostgreSQL. A Redis outage can degrade analytics caching and prevents login when throttling cannot run.

A result link can carry a focus ID. The server filters before locating that result's page. The browser selects the corresponding queue item, avoiding a full run download.

## Session boundary

The browser restores a session with a credentialed POST. Successful renewal rotates a signed random credential under a database row lock. Only a digest and session metadata persist in the database. Access JWTs expire within 30 minutes and refresh sessions have an absolute seven-day lifetime.

The client coalesces concurrent renewals and uses Web Locks across tabs when available. An immediately previous credential reused within five seconds receives a conflict without a new token. Older signed replays revoke the session. Logout and account deactivation take effect on subsequent protected requests. Data already displayed cannot be remotely erased.

Use the same origin where possible. For HTTPS hosting preserve the public Host and scheme through trusted proxy configuration, force `COOKIE_SECURE=1` and restrict `CORS_ORIGINS` to exact trusted origins. The local HTTP cookie is for loopback development.
