import csv
import hashlib
import io
import json
import secrets
from datetime import datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend import analytics, auth, main, redis_store
from backend.main import app, get_db
from backend.models import Base, ImportBatch, ReconciliationResult, ReconciliationRun, Transaction, User


# Create an isolated, in-memory SQLite database for tests
TEST_DATABASE_URL = "sqlite://"

engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)

TestingSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)

Base.metadata.create_all(bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)
analyst_hash = auth.hasher.hash(secrets.token_urlsafe(32))


@pytest.fixture(autouse=True)
def reset_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestingSessionLocal.begin() as db:
        analyst = User(email="analyst@example.org", role="ANALYST", password_hash=analyst_hash)
        db.add(analyst)
        db.flush()
        client.headers["Authorization"] = "Bearer " + auth.issue_token(analyst)
    yield
    client.headers.pop("Authorization", None)


def test_home_endpoint():
    response = client.get("/")

    assert response.status_code == 200
    assert response.json()["message"] == (
        "Financial Reconciliation System is running!"
    )


def test_health_endpoint():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy", "redis": "connected"}


def test_create_transaction():
    payload = {
        "transaction_reference": "API001",
        "source": "BANK_A",
        "amount": "1500.00",
        "currency": "INR",
        "status": "SUCCESS",
        "transaction_date": "2026-10-26T10:00:00",
    }

    response = client.post("/transactions", json=payload)

    assert response.status_code == 201

    data = response.json()
    assert data["transaction_reference"] == "API001"
    assert data["batch_id"] is None
    assert data["source"] == "BANK_A"
    assert Decimal(data["amount"]) == Decimal("1500.00")
    assert data["status"] == "SUCCESS"
    assert "id" in data


def test_reject_invalid_transaction_status():
    payload = {
        "transaction_reference": "API002",
        "source": "BANK_A",
        "amount": "1500.00",
        "currency": "INR",
        "status": "INVALID",
        "transaction_date": "2026-10-26T10:00:00",
    }

    response = client.post("/transactions", json=payload)

    assert response.status_code == 422


def test_reject_zero_transaction_amount():
    payload = {
        "transaction_reference": "API003",
        "source": "BANK_A",
        "amount": "0",
        "currency": "INR",
        "status": "SUCCESS",
        "transaction_date": "2026-10-26T10:00:00",
    }

    response = client.post("/transactions", json=payload)

    assert response.status_code == 422


def test_get_transactions():
    payload = {
        "transaction_reference": "API004",
        "source": "BANK_A",
        "amount": "250.00",
        "currency": "INR",
        "status": "SUCCESS",
        "transaction_date": "2026-10-26T10:00:00",
    }

    client.post("/transactions", json=payload)
    response = client.get("/transactions")

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["transaction_reference"] == "API004"


def test_reconcile_matching_transactions():
    payload = {
        "source_a": [
            {
                "transaction_reference": "MATCH001",
                "amount": "500.00",
                "status": "SUCCESS",
                "transaction_date": "2026-10-26T10:00:00",
            }
        ],
        "source_b": [
            {
                "transaction_reference": "MATCH001",
                "amount": "500.00",
                "status": "SUCCESS",
                "transaction_date": "2026-10-26T10:00:00",
            }
        ],
    }

    response = client.post("/reconcile", json=payload)

    assert response.status_code == 200
    assert response.json() == [
        {
            "transaction_reference": "MATCH001",
            "status": "MATCHED",
        }
    ]


def test_reconcile_rejects_invalid_status():
    payload = {
        "source_a": [
            {
                "transaction_reference": "MATCH002",
                "amount": "500.00",
                "status": "INVALID",
            }
        ],
        "source_b": [],
    }

    response = client.post("/reconcile", json=payload)

    assert response.status_code == 422


def test_get_reconciliation_results():
    payload = {
        "source_a": [
            {
                "transaction_reference": "MATCH003",
                "amount": "700.00",
                "status": "SUCCESS",
            }
        ],
        "source_b": [
            {
                "transaction_reference": "MATCH003",
                "amount": "700.00",
                "status": "SUCCESS",
            }
        ],
    }

    client.post("/reconcile", json=payload)
    response = client.get("/reconciliation-results")

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["transaction_reference"] == "MATCH003"
    assert response.json()[0]["status"] == "MATCHED"

@pytest.fixture
def valid_csv():
    return (
        "transaction_reference,source,amount,currency,status,transaction_date\n"
        "CSV001,BANK_A,1500.00,INR,SUCCESS,2026-12-15T10:00:00\n"
        "CSV002,BANK_B,2500.00,INR,PENDING,2026-12-15T11:00:00\n"
    ).encode("utf-8")


def upload_csv(contents, filename="transactions.csv"):
    return client.post(
        "/transactions/import-csv",
        files={"file": (filename, contents, "text/csv")},
    )


def import_rows(*rows):
    header = "transaction_reference,source,amount,currency,status,transaction_date"
    response = upload_csv("\n".join((header, *rows)).encode())
    assert response.status_code == 200
    return response.json()["batch_id"]


def compare_batches(a, b):
    return client.post(
        "/reconcile/batches",
        json={"source_a_batch_id": a, "source_b_batch_id": b},
    )


@pytest.fixture
def run_sources():
    a = import_rows(
        "OK,A,15.00,USD,SUCCESS,2026-01-02T01:00:00+05:30",
        "AMT,A,9999999999.99,INR,SUCCESS,2026-01-01",
        "DUP,A,20,EUR,FAILED,2026-01-02T01:00:00+05:30",
        "DUP,A,25,GBP,PENDING,2026-01-03",
        "ONLY_A,A,1,INR,SUCCESS,2026-01-01",
    )
    b = import_rows(
        "OK,B,15.00,USD,SUCCESS,2026-01-01T19:30:00Z",
        "AMT,B,9999999999.98,INR,SUCCESS,2026-01-01",
        "DUP,B,30,EUR,SUCCESS,2026-01-01",
        "DUP,B,35,EUR,SUCCESS,2026-01-02",
    )
    return {"source_a_batch_id": a, "source_b_batch_id": b}


def save_run(payload):
    response = client.post("/reconciliation-runs", json=payload)
    assert response.status_code == 201
    return response.json()


def test_run_summary_and_discrepancy_snapshots(run_sources):
    run = save_run(run_sources)
    path = f"/reconciliation-runs/{run['id']}"
    assert client.get(path).json() == run
    assert run["total_references"] == 4
    assert run["matched_count"] == 1
    assert run["discrepancy_count"] == 3
    assert datetime.fromisoformat(run["created_at"])
    assert all(run[key] == value for key, value in run_sources.items())
    results = client.get(path + "/results").json()
    preview = compare_batches(*run_sources.values()).json()
    assert [{"transaction_reference": r["transaction_reference"], "status": r["status"]}
            for r in results] == preview
    assert all(r["run_id"] == run["id"] for r in results)
    amounts, duplicates, matched, missing = [r["details"] for r in results]
    assert matched is None
    assert missing["source_b_count"] == 0
    assert missing["source_b"] == []
    assert amounts["source_a"][0]["amount"] == "9999999999.99"
    assert amounts["source_b"][0]["amount"] == "9999999999.98"
    assert duplicates["source_a_count"] == duplicates["source_b_count"] == 2
    a, b = duplicates["source_a"], duplicates["source_b"]
    assert len({row["transaction_id"] for row in a + b}) == 4
    assert [row["amount"] for row in a + b] == ["20.00", "25.00", "30.00", "35.00"]
    assert a[0]["transaction_date"] == "2026-01-01T19:30:00Z"
    assert a[0]["status"] == "FAILED"
    assert a[1]["currency"] == "GBP"


def test_run_history_pagination_and_filters(run_sources):
    first = save_run(run_sources)
    second = save_run(run_sources)
    assert first["id"] != second["id"]
    assert client.get("/reconciliation-runs").json() == [second, first]
    assert client.get("/reconciliation-runs?skip=1&limit=1").json() == [first]
    path = f"/reconciliation-runs/{first['id']}/results"
    page = client.get(path + "?skip=1&limit=1").json()
    assert len(page) == 1 and page[0]["status"] == "DUPLICATE_TRANSACTION"
    assert client.get(path + "?status=DUPLICATE_TRANSACTION&limit=1").json() == page
    assert client.get(path + "?status=STATUS_MISMATCH").json() == []
    assert client.get(path + "?status=INVALID").status_code == 422
    assert client.get(path + "?skip=-1").status_code == 400
    assert client.get("/reconciliation-runs?limit=501").status_code == 400


def test_run_rejects_invalid_sources_and_unknown_history(run_sources):
    a = run_sources["source_a_batch_id"]
    for b, expected in [(a, 400), (999, 404), (0, 422)]:
        response = client.post("/reconciliation-runs", json={**run_sources, "source_b_batch_id": b})
        assert response.status_code == expected
    assert client.get("/reconciliation-runs").json() == []
    assert client.get("/reconciliation-runs/999").status_code == 404
    assert client.get("/reconciliation-runs/999/results").status_code == 404


def test_failed_result_insert_rolls_back_only_new_run(run_sources):
    first = save_run(run_sources)

    def fail_insert(mapper, connection, target):
        raise IntegrityError("insert result", {}, ValueError("forced failure"))

    event.listen(ReconciliationResult, "after_insert", fail_insert)
    try:
        response = client.post("/reconciliation-runs", json=run_sources)
    finally:
        event.remove(ReconciliationResult, "after_insert", fail_insert)
    assert response.status_code == 500
    with TestingSessionLocal() as db:
        assert db.query(ReconciliationRun).one().id == first["id"]
        assert db.query(ReconciliationResult).count() == 4
        assert db.query(ReconciliationResult).filter_by(run_id=first["id"]).count() == 4


def test_legacy_history_and_preview_stay_separate(run_sources):
    legacy = {"transaction_reference": "OLD", "status": "SUCCESS", "amount": "12.50"}
    result = client.post("/reconcile", json={"source_a": [legacy], "source_b": []})
    assert result.json() == [{"transaction_reference": "OLD", "status": "MISSING_IN_SOURCE_B"}]
    with TestingSessionLocal() as db:
        row = db.query(ReconciliationResult).one()
        assert row.run_id is None and row.details is None
        expected = [{"id": row.id, **result.json()[0]}]
    assert compare_batches(*run_sources.values()).status_code == 200
    assert client.get("/reconciliation-runs").json() == []
    save_run(run_sources)
    assert client.get("/reconciliation-results").json() == expected


@pytest.mark.parametrize("path,operation,group,ttl", [
    ("/analytics/summary", "dashboard", "summary", 30),
    ("/analytics/runs/{id}", "run_statistics", "run", 300),
    ("/analytics/trends", "daily_trends", "trends", 60),
    ("/analytics/transactions", "transaction_groups", "transactions", 60),
])
def test_cache_hit_miss_and_expiration(path, operation, group, ttl, run_sources, redis_client, monkeypatch):
    path = path.format(id=save_run(run_sources)["id"])
    original = getattr(analytics, operation)
    calls = []

    def counted(*args):
        calls.append(True)
        return original(*args)

    monkeypatch.setattr(analytics, operation, counted)
    first = client.get(path)
    assert first.status_code == 200
    assert client.get(path).json() == first.json()
    assert len(calls) == 1
    key, = [k for k in redis_client.keys(f"*:analytics:{group}:*") if not k.endswith(b":generation")]
    assert 0 < redis_client.ttl(key) <= ttl
    redis_client.expire(key, 0)
    assert client.get(path).json() == first.json()
    assert len(calls) == 2
    redis_client.set(key, b"broken")
    assert client.get(path).json() == first.json()
    assert len(calls) == 3


def test_cached_analytics_follow_commits_and_preserve_decimal_values(run_sources):
    summary = "/analytics/summary"
    groups = "/analytics/transactions"
    assert client.get(summary).json()["total_transactions"] == 9
    assert client.get(groups + "?currency=GBP").json() != []
    assert client.get(groups + "?currency=INR&source=A").json()[0]["total_amount"] == "10000000000.99"
    manual = {"transaction_reference": "M", "source": "A", "amount": "0.02", "status": "SUCCESS",
              "currency": "INR", "transaction_date": "2026-01-01"}
    assert client.post("/transactions", json=manual).status_code == 201
    assert client.get(summary).json()["total_transactions"] == 10
    filtered = groups + "?currency=INR&source=A"
    assert client.get(filtered).json()[0]["total_amount"] == "10000000001.01"
    assert client.get(filtered).json()[0]["total_amount"] == "10000000001.01"
    import_rows("CSV,A,1.01,INR,SUCCESS,2026-01-01")
    assert client.get(filtered).json()[0]["total_amount"] == "10000000002.02"
    assert client.get(summary).json()["total_import_batches"] == 3
    assert client.get("/analytics/trends").json() == []
    run = save_run(run_sources)
    assert client.get(summary).json()["latest_run"] == run
    assert client.get("/analytics/trends").json()[0]["run_count"] == 1
    assert client.get("/analytics/trends?skip=1").json() == []
    assert client.get("/analytics/runs/999").status_code == 404
    assert client.get(f"/analytics/runs/{run['id']}").json()["run_id"] == run["id"]


def test_failed_commit_keeps_cached_summary(valid_csv, monkeypatch):
    original = client.get("/analytics/summary").json()

    def fail_insert(mapper, connection, target):
        raise IntegrityError("forced", {}, ValueError())

    event.listen(Transaction, "after_insert", fail_insert)
    try:
        assert upload_csv(valid_csv).status_code == 500
    finally:
        event.remove(Transaction, "after_insert", fail_insert)
    monkeypatch.setattr(analytics, "dashboard", lambda db: pytest.fail("cache invalidated on rollback"))
    assert client.get("/analytics/summary").json() == original


def test_redis_outage_health_fallback_and_recovery(valid_csv, redis_client, monkeypatch):
    path = "/analytics/summary"
    assert client.get(path).json()["total_transactions"] == 0

    def offline(*args, **kwargs):
        raise RedisConnectionError("connection unavailable")

    with monkeypatch.context() as patch:
        for method in ("get", "ping", "mset", "set"):
            patch.setattr(redis_client, method, offline)
        assert client.get("/health").json() == {"status": "degraded", "redis": "unavailable"}
        assert client.get("/analytics/transactions").json() == []
        assert upload_csv(valid_csv).status_code == 200
        assert client.get(path).json()["total_transactions"] == 2
    assert client.get(path).json()["total_transactions"] == 2
    monkeypatch.setattr(redis_client, "set", offline)
    assert len(client.get("/analytics/transactions").json()) == 2


def test_inflight_read_cannot_repopulate_current_generation(redis_client):
    def stale_query():
        redis_store.invalidate("trends")
        return []

    assert redis_store.cached("trends", (), stale_query) == []
    calls = []
    redis_store.cached("trends", (), lambda: calls.append(True) or [])
    assert calls == [True]


def test_empty_analytics_exclude_legacy_results():
    for legacy in (False, True):
        if legacy:
            row = {"transaction_reference": "OLD", "amount": "1.00", "status": "SUCCESS"}
            assert client.post("/reconcile", json={"source_a": [row], "source_b": []}).status_code == 200
        assert client.get("/analytics/summary").json() == {
            "total_transactions": 0, "total_import_batches": 0, "total_reconciliation_runs": 0,
            "latest_run": None, "match_rate": 0, "discrepancy_rate": 0,
        }
        assert client.get("/analytics/trends").json() == []
        assert client.get("/analytics/transactions").json() == []


def test_summary_counts_stored_rows_and_uses_only_latest_run(run_sources):
    save_run(run_sources)
    save_run(run_sources)
    latest = save_run({
        "source_a_batch_id": import_rows("SAME,A,10,USD,SUCCESS,2026-01-01"),
        "source_b_batch_id": import_rows("SAME,B,10,USD,SUCCESS,2026-01-01"),
    })
    assert client.get("/analytics/summary").json() == {
        "total_transactions": 11, "total_import_batches": 4, "total_reconciliation_runs": 3,
        "latest_run": latest, "match_rate": 100, "discrepancy_rate": 0,
    }


def test_run_analytics_counts_references_and_source_rows(run_sources):
    run = save_run(run_sources)
    save_run(run_sources)
    data = client.get(f"/analytics/runs/{run['id']}").json()
    assert data["total_references"] == 4
    assert (data["matched_count"], data["unmatched_count"]) == (1, 3)
    assert (data["match_rate"], data["discrepancy_rate"]) == (25, 75)
    assert data["discrepancy_distribution"] == {
        "AMOUNT_MISMATCH": 1, "DUPLICATE_TRANSACTION": 1, "MISSING_IN_SOURCE_B": 1,
    }
    assert data["source_a"] == {
        "batch_id": run_sources["source_a_batch_id"], "transaction_count": 5,
        "distinct_references": 4, "duplicate_rows": 1, "missing_references": 0,
    }
    assert data["source_b"] == {
        "batch_id": run_sources["source_b_batch_id"], "transaction_count": 4,
        "distinct_references": 3, "duplicate_rows": 1, "missing_references": 1,
    }


def test_trends_utc_boundaries_and_weighted_rates(run_sources):
    runs = [save_run(run_sources), save_run({
        "source_a_batch_id": import_rows("S,A,1,INR,SUCCESS,2026-01-01"),
        "source_b_batch_id": import_rows("S,B,1,INR,SUCCESS,2026-01-01"),
    }), save_run(run_sources)]
    with TestingSessionLocal() as db:
        for run, instant in zip(runs, ["2026-01-01T00:00:00", "2026-01-01T23:59:59.999999", "2026-01-02T00:00:00"]):
            db.get(ReconciliationRun, run["id"]).created_at = datetime.fromisoformat(instant)
        db.commit()
    path = "/analytics/trends"
    days = client.get(path).json()
    assert len(days) == 2
    assert days[0] == {
        "day": "2026-01-01", "run_count": 2, "reference_checks": 5,
        "matched_count": 2, "discrepancy_count": 3, "match_rate": 40, "discrepancy_rate": 60,
    }
    assert days[1]["match_rate"] == 25
    assert client.get(path + "?start_date=2026-01-01&end_date=2026-01-01").json() == days[:1]
    assert client.get(path + "?start_date=2026-01-02").json() == days[1:]
    assert client.get(path + "?end_date=2025-12-31").json() == []
    assert client.get(path + "?skip=1&limit=1").json() == days[1:]


def test_zero_reference_rates_and_header_only_export():
    with TestingSessionLocal() as db:
        for name in ("a", "b"):
            db.add(ImportBatch(filename=name, file_hash=name * 64, transaction_count=0))
        db.flush()
        db.add(ReconciliationRun(source_a_batch_id=1, source_b_batch_id=2,
                                 total_references=0, matched_count=0, discrepancy_count=0))
        db.commit()
    for data in [client.get("/analytics/summary").json(), client.get("/analytics/runs/1").json(),
                 client.get("/analytics/trends").json()[0]]:
        assert data["match_rate"] == data["discrepancy_rate"] == 0
    assert client.get("/reconciliation-runs/1/export").text.splitlines() == [
        '"run_id","transaction_reference","status","details"'
    ]


def test_transaction_analytics_exact_currency_groups_and_filters():
    import_rows(
        "ONE,A,9999999999.99,INR,SUCCESS,2026-01-01",
        "TWO,A,0.02,INR,SUCCESS,2026-01-01",
        "THREE,A,2.50,USD,SUCCESS,2026-01-01",
        "FOUR,A,1.10,INR,FAILED,2026-01-01",
    )
    assert client.post("/transactions", json={
        "transaction_reference": "MANUAL", "source": "B", "amount": "12.30",
        "currency": "INR", "status": "SUCCESS", "transaction_date": "2026-01-02",
    }).status_code == 201
    path = "/analytics/transactions"
    rows = client.get(path).json()
    assert [(r["source"], r["status"], r["currency"], r["transaction_count"], r["total_amount"])
            for r in rows] == [
        ("A", "FAILED", "INR", 1, "1.10"), ("A", "SUCCESS", "INR", 2, "10000000000.01"),
        ("A", "SUCCESS", "USD", 1, "2.50"), ("B", "SUCCESS", "INR", 1, "12.30"),
    ]
    assert client.get(path + "?source=A&status=SUCCESS&currency=INR").json() == rows[1:2]
    assert client.get(path + "?skip=1&limit=2").json() == rows[1:3]
    assert client.get(path + "?currency=EUR").json() == []
    assert client.get("/analytics/summary").json()["total_transactions"] == 5


@pytest.mark.parametrize("url,code", [
    ("/analytics/trends?start_date=2026-02-01&end_date=2026-01-01", 400),
    ("/analytics/trends?end_date=bad", 422),
    ("/analytics/trends?limit=501", 400),
    ("/analytics/transactions?skip=-1", 400),
    ("/analytics/transactions?source=%20", 422),
    ("/analytics/transactions?currency=XXX", 422),
    ("/analytics/transactions?status=BAD", 422),
    ("/analytics/runs/999", 404),
    ("/reconciliation-runs/999/export", 404),
    ("/reconciliation-runs/999/export?status=UNKNOWN", 422),
])
def test_analytics_invalid_requests(url, code):
    assert client.get(url).status_code == code


def test_csv_report_details_and_filter(run_sources):
    run = save_run(run_sources)
    save_run(run_sources)
    path = f"/reconciliation-runs/{run['id']}/export"
    report = client.get(path)
    assert report.status_code == 200
    assert report.headers["content-type"].startswith("text/csv")
    assert f'reconciliation-{run["id"]}.csv' in report.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(report.text)))
    assert len(rows) == 4
    assert all(row["run_id"] == str(run["id"]) for row in rows)
    assert rows[2]["details"] == ""
    assert json.loads(rows[0]["details"])["source_a"][0]["amount"] == "9999999999.99"
    assert len(json.loads(rows[1]["details"])["source_b"]) == 2
    filtered = client.get(path + "?status=DUPLICATE_TRANSACTION")
    assert list(csv.DictReader(io.StringIO(filtered.text))) == rows[1:2]
    assert len(client.get(path + "?status=DATE_MISMATCH").text.splitlines()) == 1


def test_csv_report_streams_every_row_across_chunks():
    rows = [f"ROW{i:04},A,10,INR,SUCCESS,2026-01-01" for i in range(600)]
    run = save_run({
        "source_a_batch_id": import_rows(*rows),
        "source_b_batch_id": import_rows("EXTRA,B,1,USD,SUCCESS,2026-01-01"),
    })
    report = client.get(f"/reconciliation-runs/{run['id']}/export")
    assert len(report.content) > 65536
    exported = list(csv.DictReader(io.StringIO(report.text)))
    assert [r["transaction_reference"] for r in exported] == [
        "EXTRA", *[f"ROW{i:04}" for i in range(600)]
    ]


def test_csv_report_neutralizes_formulas_and_quotes_fields(run_sources):
    run = save_run(run_sources)
    references = ["=1+1", "+2", "-3", "@A1", "  =1", "\ttext", "\rtext", "\ntext", "\ufeff=1"]
    safe = 'ordinary,"quoted"\nreference'
    with TestingSessionLocal() as db:
        for ref in references + [safe]:
            db.add(ReconciliationResult(run_id=run["id"], transaction_reference=ref, status="MATCHED"))
        db.commit()
    report = client.get(f"/reconciliation-runs/{run['id']}/export?status=MATCHED")
    rows = list(csv.DictReader(io.StringIO(report.text, newline="")))
    assert [r["transaction_reference"] for r in rows] == ["OK", *["'" + ref for ref in references], safe]


def test_import_batches_newest_first_and_pagination(valid_csv):
    assert client.get("/import-batches").json() == []
    ids = []
    for i in range(3):
        response = upload_csv(valid_csv.replace(b"CSV", f"B{i}".encode()), f"{i}.csv")
        ids.append(response.json()["batch_id"])
    batches = client.get("/import-batches").json()
    assert [batch["id"] for batch in batches] == ids[::-1]
    assert batches[0]["filename"] == "2.csv"
    assert batches[0]["transaction_count"] == 2
    assert datetime.fromisoformat(batches[0]["created_at"])
    assert "file_hash" not in batches[0]
    assert client.get("/import-batches?skip=1&limit=1").json() == batches[1:2]
    assert client.get("/import-batches?skip=3").json() == []


@pytest.mark.parametrize("query", ["skip=-1", "limit=0", "limit=501"])
def test_import_batch_invalid_pagination(query):
    assert client.get(f"/import-batches?{query}").status_code == 400


def test_batch_comparison_is_read_only_and_uses_utc_dates():
    a = import_rows("REF,A,9999999999.99,USD,SUCCESS,2026-01-02T01:00:00+05:30")
    b = import_rows("REF,B,9999999999.99,USD,SUCCESS,2026-01-01T19:30:00Z")
    import_rows("IGNORE,C,12.00,EUR,FAILED,2026-01-01T00:00:00Z")
    before = client.get("/transactions").json()
    assert {t["batch_id"] for t in before if t["transaction_reference"] == "REF"} == {a, b}
    assert client.post("/reconcile", json={
        "source_a": [{"transaction_reference": "OLD", "amount": "1", "status": "SUCCESS"}],
        "source_b": [],
    }).status_code == 200
    history = client.get("/reconciliation-results").json()
    assert len(history) == 1
    for _ in range(2):
        response = compare_batches(a, b)
        assert response.status_code == 200
        assert response.json() == [{"transaction_reference": "REF", "status": "MATCHED"}]
    assert client.get("/reconciliation-results").json() == history
    assert client.get("/transactions").json() == before


def test_batch_discrepancies_preserve_selected_source_order():
    b = import_rows(
        "AMT,B,9999999999.98,INR,SUCCESS,2026-01-01",
        "CUR,B,10,EUR,SUCCESS,2026-01-01",
        "DATE,B,10,INR,SUCCESS,2026-01-02",
        "ONLY_B,B,10,INR,SUCCESS,2026-01-01",
        "STATUS,B,10,INR,FAILED,2026-01-01",
    )
    a = import_rows(
        "AMT,A,9999999999.99,INR,SUCCESS,2026-01-01",
        "CUR,A,10,USD,SUCCESS,2026-01-01",
        "DATE,A,10,INR,SUCCESS,2026-01-01",
        "DUP,A,10,INR,SUCCESS,2026-01-01",
        "DUP,A,10,INR,SUCCESS,2026-01-01",
        "ONLY_A,A,10,INR,SUCCESS,2026-01-01",
        "STATUS,A,10,INR,SUCCESS,2026-01-01",
    )
    response = compare_batches(a, b)
    assert response.status_code == 200
    assert [(r["transaction_reference"], r["status"]) for r in response.json()] == [
        ("AMT", "AMOUNT_MISMATCH"),
        ("CUR", "CURRENCY_MISMATCH"),
        ("DATE", "DATE_MISMATCH"),
        ("DUP", "DUPLICATE_TRANSACTION"),
        ("ONLY_A", "MISSING_IN_SOURCE_B"),
        ("ONLY_B", "MISSING_IN_SOURCE_A"),
        ("STATUS", "STATUS_MISMATCH"),
    ]
    run = save_run({"source_a_batch_id": a, "source_b_batch_id": b})
    assert run["discrepancy_count"] == run["total_references"] == 7
    saved = client.get(f"/reconciliation-runs/{run['id']}/results").json()
    assert [{"transaction_reference": r["transaction_reference"], "status": r["status"]}
            for r in saved] == response.json()
    assert all(r["details"] is not None for r in saved)


@pytest.mark.parametrize("a,b", [(0, 1), (1, -1), (True, 2), (1, None)])
def test_batch_ids_must_be_positive_integers(a, b):
    assert compare_batches(a, b).status_code == 422


def test_batch_selection_errors(valid_csv):
    batch_id = upload_csv(valid_csv).json()["batch_id"]
    with TestingSessionLocal() as db:
        empty = ImportBatch(filename="empty.csv", file_hash="0" * 64, transaction_count=0)
        db.add(empty)
        db.commit()
        empty_id = empty.id
    assert compare_batches(batch_id, batch_id).status_code == 400
    for a, b in [(batch_id, empty_id), (empty_id, batch_id)]:
        assert compare_batches(a, b).status_code == 400
    assert compare_batches(batch_id, 999).status_code == 404
    assert compare_batches(999, batch_id).status_code == 404
    assert compare_batches(999, 1000).status_code == 404


def assert_no_imports():
    with TestingSessionLocal() as db:
        assert db.query(ImportBatch).count() == 0
        assert db.query(Transaction).count() == 0


@pytest.mark.parametrize("column", [b"amount", b"source"])
def test_duplicate_csv_header_rejected(valid_csv, column):
    header, row, _ = valid_csv.splitlines()
    response = upload_csv(header + b"," + column + b"\n" + row + b",20")
    assert response.status_code == 400
    assert "duplicate" in response.json()["detail"]
    assert_no_imports()


@pytest.mark.parametrize("extra", [True, False])
def test_malformed_row_after_valid_row(valid_csv, extra):
    _, _, second = valid_csv.splitlines()
    malformed = second + b",extra" if extra else second.rsplit(b",", 1)[0]
    response = upload_csv(valid_csv.replace(second, malformed))
    assert response.status_code == 400
    assert "row 3" in response.json()["detail"]
    assert_no_imports()


def test_missing_optional_column_value_rejected(valid_csv):
    header, row, _ = valid_csv.splitlines()
    response = upload_csv(header + b",note\n" + row)
    assert response.status_code == 400
    assert_no_imports()


@pytest.mark.parametrize(
    "bad_row",
    [b'"unterminated', b"x" * (csv.field_size_limit() + 1)],
    ids=["unclosed-quote", "oversized-field"],
)
def test_csv_parser_error_returns_400(valid_csv, bad_row):
    response = upload_csv(valid_csv + bad_row)
    assert response.status_code == 400
    assert response.json()["detail"] == "Malformed CSV file."
    assert_no_imports()


@pytest.mark.parametrize("columns", [50, 51])
def test_csv_column_limit(valid_csv, columns):
    header, row, _ = valid_csv.splitlines()
    additional = columns - 6
    names = b"".join(f",optional{i}".encode() for i in range(additional))
    response = upload_csv(header + names + b"\n" + row + b"," * additional)
    if columns == 50:
        assert response.status_code == 200
    else:
        assert response.status_code == 400
        assert_no_imports()


@pytest.mark.parametrize("rows", [10_000, 10_001])
def test_csv_data_row_limit(valid_csv, rows):
    header, row, _ = valid_csv.splitlines(keepends=True)
    response = upload_csv(header + row * rows)
    if rows == 10_000:
        assert response.status_code == 200
        assert response.json()["imported_count"] == rows
    else:
        assert response.status_code == 400
        assert_no_imports()


def test_csv_error_details_capped_but_all_invalid_rows_counted(valid_csv):
    header, good, bad = valid_csv.splitlines(keepends=True)
    bad = bad.replace(b"PENDING", b"INVALID")
    response = upload_csv(header + good + bad * 52 + good + bad)
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["total_errors"] == 53
    assert [item["row"] for item in detail["errors"]] == list(range(3, 53))
    assert_no_imports()


def test_duplicate_skips_csv_parsing(valid_csv, monkeypatch):
    assert upload_csv(valid_csv).status_code == 200

    def unexpected_parse(*args, **kwargs):
        pytest.fail("Duplicate content should be rejected before parsing")

    monkeypatch.setattr(main.csv, "reader", unexpected_parse)
    assert upload_csv(valid_csv, "renamed.csv").status_code == 409


def test_csv_validation_releases_lookup_transaction(valid_csv, monkeypatch):
    original_reader = csv.reader
    with TestingSessionLocal() as db:
        monkeypatch.setitem(app.dependency_overrides, get_db, lambda: db)

        def checked_reader(*args, **kwargs):
            assert not db.in_transaction()
            return original_reader(*args, **kwargs)

        monkeypatch.setattr(main.csv, "reader", checked_reader)
        assert upload_csv(valid_csv).status_code == 200


def test_unique_constraint_handles_stale_duplicate_lookup(valid_csv, monkeypatch):
    original = upload_csv(valid_csv)
    assert original.status_code == 200
    check = main.reject_existing_import

    def miss_first_lookup(db, file_hash):
        # Simulate another request committing after the initial lookup.
        monkeypatch.setattr(main, "reject_existing_import", check)

    monkeypatch.setattr(main, "reject_existing_import", miss_first_lookup)
    assert upload_csv(valid_csv).status_code == 409
    with TestingSessionLocal() as db:
        assert db.query(ImportBatch).one().id == original.json()["batch_id"]
        assert db.query(Transaction).count() == 2


def test_unrelated_batch_integrity_error_is_500(valid_csv):
    def violate_not_null(mapper, connection, target):
        target.filename = None

    event.listen(ImportBatch, "before_insert", violate_not_null)
    try:
        response = upload_csv(valid_csv)
    finally:
        event.remove(ImportBatch, "before_insert", violate_not_null)
    assert response.status_code == 500
    assert response.json()["detail"] == "Failed to import transactions."
    assert_no_imports()
    assert upload_csv(valid_csv).status_code == 200


def test_import_csv_success(valid_csv):
    response = upload_csv(valid_csv)
    assert response.status_code == 200
    assert response.json()["message"] == "CSV imported successfully."
    assert response.json()["imported_count"] == 2
    
    saved = client.get("/transactions")

    assert saved.status_code == 200

    transactions = saved.json()

    assert len(transactions) == 2

    references = {
        txn["transaction_reference"]
        for txn in transactions
    }

    assert references == {"CSV001", "CSV002"}


def test_csv_batch_metadata_and_transaction_links(valid_csv):
    response = upload_csv(valid_csv)
    assert response.status_code == 200
    with TestingSessionLocal() as db:
        batch = db.query(ImportBatch).one()
        assert batch.id == response.json()["batch_id"]
        assert batch.filename == "transactions.csv"
        assert batch.file_hash == hashlib.sha256(valid_csv).hexdigest()
        assert batch.transaction_count == 2
        assert db.query(Transaction).filter_by(batch_id=batch.id).count() == 2


@pytest.mark.parametrize("filename", ["transactions.csv", "renamed.csv"])
def test_duplicate_csv_preserves_original_batch(valid_csv, filename):
    original = upload_csv(valid_csv)
    assert original.status_code == 200
    assert upload_csv(valid_csv, filename).status_code == 409
    with TestingSessionLocal() as db:
        assert db.query(ImportBatch).one().id == original.json()["batch_id"]
        assert db.query(Transaction).count() == 2


def test_same_filename_different_contents_creates_new_batch(valid_csv):
    first = upload_csv(valid_csv)
    second = upload_csv(valid_csv.replace(b"CSV00", b"NEW00"))
    assert first.status_code == second.status_code == 200
    assert first.json()["batch_id"] != second.json()["batch_id"]


@pytest.mark.parametrize("existing_batch", [False, True])
def test_transaction_insert_failure_rolls_back_batch_and_all_rows(valid_csv, existing_batch):
    if existing_batch:
        original = upload_csv(valid_csv.replace(b"CSV00", b"OLD00"))
        assert original.status_code == 200
        original_id = original.json()["batch_id"]

    def fail_after_insert(mapper, connection, target):
        raise IntegrityError("transaction insert", {}, ValueError("forced failure"))

    event.listen(Transaction, "after_insert", fail_after_insert)
    try:
        response = upload_csv(valid_csv)
    finally:
        event.remove(Transaction, "after_insert", fail_after_insert)

    assert response.status_code == 500
    if existing_batch:
        with TestingSessionLocal() as db:
            assert db.query(ImportBatch).one().id == original_id
            rows = db.query(Transaction).order_by(Transaction.id).all()
            assert [(r.batch_id, r.transaction_reference, r.amount) for r in rows] == [
                (original_id, "OLD001", Decimal("1500.00")),
                (original_id, "OLD002", Decimal("2500.00")),
            ]
    else:
        assert_no_imports()
    assert upload_csv(valid_csv).status_code == 200
    
def test_import_csv_missing_columns():
    csv_content = (
        "transaction_reference,source,amount\n"
        "CSV001,BANK_A,1500.00\n"
    )

    response = client.post(
        "/transactions/import-csv",
        files={
            "file": ("invalid.csv", csv_content, "text/csv")
        }
    )

    assert response.status_code == 400
    assert "missing required columns" in response.json()["detail"]["message"]
    
def test_import_csv_invalid_row():
    csv_content = (
        "transaction_reference,source,amount,currency,status,transaction_date\n"
        "CSV001,BANK_A,1500.00,INR,SUCCESS,2026-12-15T10:00:00\n"
        "CSV002,BANK_B,-500.00,INR,SUCCESS,2026-12-15T11:00:00\n"
    )

    response = client.post(
        "/transactions/import-csv",
        files={
            "file": ("invalid.csv", csv_content, "text/csv")
        }
    )

    assert response.status_code == 422
    with TestingSessionLocal() as db:
        assert db.query(ImportBatch).count() == 0

    saved = client.get("/transactions")

    assert saved.status_code == 200
    assert saved.json() == []
    
def test_import_csv_empty():
    csv_content = (
        "transaction_reference,source,amount,currency,status,transaction_date\n"
    )

    response = client.post(
        "/transactions/import-csv",
        files={
            "file": ("empty.csv", csv_content, "text/csv")
        }
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "The CSV contains no transactions."
    
def test_import_csv_invalid_extension():
    response = client.post(
        "/transactions/import-csv",
        files={
            "file": ("transactions.txt", "sample data", "text/plain")
        }
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Please upload a CSV file."
    
def test_import_csv_invalid_encoding():
    csv_content = b"\xff\xfe\xfa"

    response = client.post(
        "/transactions/import-csv",
        files={
            "file": ("invalid.csv", csv_content, "text/csv")
        }
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "CSV must use UTF-8 encoding."
    
def test_import_csv_size_limit():
    csv_content = b"a" * (5 * 1024 * 1024 + 1)

    response = client.post(
        "/transactions/import-csv",
        files={
            "file": ("large.csv", csv_content, "text/csv")
        }
    )

    assert response.status_code == 413
    assert response.json()["detail"] == "File size must not exceed 5 MB."
    
def test_transaction_pagination():
    for i in range(5):
        response = client.post(
            "/transactions",
            json={
                "transaction_reference": f"TXN{i}",
                "source": "BANK_A",
                "amount": 100,
                "currency": "INR",
                "status": "SUCCESS",
                "transaction_date": "2026-12-15T10:00:00"
            }
        )
        assert response.status_code == 201

    response = client.get("/transactions?skip=1&limit=2")

    assert response.status_code == 200

    transactions = response.json()

    assert len(transactions) == 2
    assert transactions[0]["transaction_reference"] == "TXN3"
    assert transactions[1]["transaction_reference"] == "TXN2"
    
def test_invalid_pagination():
    response = client.get("/transactions?skip=-1")
    assert response.status_code == 400

    response = client.get("/transactions?limit=0")
    assert response.status_code == 400

    response = client.get("/transactions?limit=501")
    assert response.status_code == 400
    
def test_filter_transactions_by_status():
    for status in ["SUCCESS", "FAILED", "PENDING"]:
        response = client.post(
            "/transactions",
            json={
                "transaction_reference": f"TXN_{status}",
                "source": "BANK_A",
                "amount": 100,
                "currency": "INR",
                "status": status,
                "transaction_date": "2026-12-15T10:00:00"
            }
        )
        assert response.status_code == 201

    response = client.get("/transactions?status=FAILED")

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["status"] == "FAILED"
    
def test_filter_transactions_by_source():
    for source in ["BANK_A", "BANK_B", "BANK_C"]:
        response = client.post(
            "/transactions",
            json={
                "transaction_reference": f"TXN_{source}",
                "source": source,
                "amount": 100,
                "currency": "INR",
                "status": "SUCCESS",
                "transaction_date": "2026-12-15T10:00:00"
            }
        )
        assert response.status_code == 201

    response = client.get("/transactions?source=BANK_A")

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["source"] == "BANK_A"
    
def test_search_transactions_by_reference():
    for reference in ["PAY001", "PAY002", "REF001"]:
        response = client.post(
            "/transactions",
            json={
                "transaction_reference": reference,
                "source": "BANK_A",
                "amount": 100,
                "currency": "INR",
                "status": "SUCCESS",
                "transaction_date": "2026-12-15T10:00:00"
            }
        )
        assert response.status_code == 201

    response = client.get("/transactions?reference=pay")

    assert response.status_code == 200
    assert len(response.json()) == 2

    references = {
        txn["transaction_reference"]
        for txn in response.json()
    }

    assert references == {"PAY001", "PAY002"}
    
def test_combined_filters():
    for reference, source, status in [
        ("TXN001", "BANK_A", "FAILED"),
        ("TXN002", "BANK_A", "SUCCESS"),
        ("TXN003", "BANK_B", "FAILED")
    ]:
        response = client.post(
            "/transactions",
            json={
                "transaction_reference": reference,
                "source": source,
                "amount": 100,
                "currency": "INR",
                "status": status,
                "transaction_date": "2026-12-15T10:00:00"
            }
        )
        assert response.status_code == 201

    response = client.get(
        "/transactions?source=BANK_A&status=FAILED"
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["transaction_reference"] == "TXN001"
    
def test_invalid_status_filter():
    response = client.get("/transactions?status=UNKNOWN")

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Invalid status. Use SUCCESS, FAILED, or PENDING."
    )
    
def test_reconcile_currency_mismatch():
    response = client.post(
        "/reconcile",
        json={
            "source_a": [
                {
                    "transaction_reference": "TXN001",
                    "amount": 100,
                    "currency": "INR",
                    "status": "SUCCESS"
                }
            ],
            "source_b": [
                {
                    "transaction_reference": "TXN001",
                    "amount": 100,
                    "currency": "USD",
                    "status": "SUCCESS"
                }
            ]
        }
    )

    assert response.status_code == 200
    assert response.json()[0]["status"] == "CURRENCY_MISMATCH"
    
def test_reconcile_invalid_currency():
    response = client.post(
        "/reconcile",
        json={
            "source_a": [
                {
                    "transaction_reference": "TXN001",
                    "amount": 100,
                    "currency": "XYZ",
                    "status": "SUCCESS"
                }
            ],
            "source_b": []
        }
    )

    assert response.status_code == 422



def test_detailed_matches_are_immutable_and_legacy_is_guarded(run_sources):
    run = save_run(run_sources)
    path = f"/reconciliation-runs/{run['id']}/results?status=MATCHED&detailed=true"
    details = client.get(path).json()[0]["details"]
    assert details["source_a"][0]["source"] == "A"
    assert details["source_b"][0]["transaction_date"] == "2026-01-01T19:30:00Z"
    with TestingSessionLocal.begin() as db:
        db.query(Transaction).filter_by(source="A", transaction_reference="OK").one().amount = Decimal("17.00")
    assert client.get(path).json()[0]["details"] == details
    with TestingSessionLocal.begin() as db:
        db.query(ReconciliationResult).filter_by(status="MATCHED").one().details = None
    assert client.get(path).json()[0]["details"] is None
    with TestingSessionLocal.begin() as db:
        db.query(Transaction).filter_by(source="A", transaction_reference="OK").one().amount = Decimal("15.00")
    assert client.get(path).json()[0]["details"]["recovered"] is True


def test_analyst_csv_precision_missing_and_duplicates(run_sources):
    run = save_run(run_sources)
    path = f"/reconciliation-runs/{run['id']}/export?layout=analyst"
    rows = list(csv.DictReader(io.StringIO(client.get(path).text)))
    assert len(rows) == 5 and "details" not in rows[0]
    amt, dup1, dup2, matched, missing = rows
    diff = "amount_difference_a_minus_b"
    assert amt[diff] == "0.01" and amt["a_amount"] == "9999999999.99"
    assert dup1[diff] == dup2[diff] == "" and dup2["occurrence"] == "2"
    assert matched[diff] == "0.00" and matched["a_source"] == "A"
    assert missing["b_amount"] == missing[diff] == ""


def test_analyst_csv_cross_currency_and_formula_safety():
    a = import_rows("=ref,+A,2,USD,SUCCESS,2026-01-01")
    b = import_rows("=ref,@B,1,INR,SUCCESS,2026-01-01")
    run = save_run(dict(source_a_batch_id=a, source_b_batch_id=b))
    result = client.get(f"/reconciliation-runs/{run['id']}/export?layout=analyst")
    row = next(csv.DictReader(io.StringIO(result.text)))
    assert row["amount_difference_a_minus_b"] == ""
    assert (row["transaction_reference"],row["a_source"],row["b_source"]) == ("'=ref","'+A","'@B")


def test_filtered_focus_page():
    a = import_rows(*[f"Q{i:03},A,1,GBP,SUCCESS,2026-01-01" for i in range(175)])
    b = import_rows("Q000,B,1,GBP,SUCCESS,2026-01-01")
    run = save_run(dict(source_a_batch_id=a, source_b_batch_id=b))
    path = f"/reconciliation-runs/{run['id']}/results?discrepancies=true&limit=50"
    last = client.get(path+"&reference=q174").json()[0]
    response = client.get(path+f"&focus_id={last['id']}")
    assert response.headers["x-page-offset"] == "150"
    assert response.headers["x-total-count"] == "174"
    assert len(response.json()) == 24 and response.json()[-1] == last
    assert client.get(path+"&reference=%25").json() == []


def test_csv_validation_omits_values_and_explains_fields():
    result = upload_csv(b"transaction_reference,source,amount,currency,status,transaction_date\n"
                        b"A,B,private-value,XYZ,OTHER,not-a-date\n")
    assert result.status_code == 422 and "private-value" not in result.text
    issues = result.json()["detail"]["errors"][0]["issues"]
    assert {i["field"] for i in issues} == {"amount","currency","status","transaction_date"}
