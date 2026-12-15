from datetime import datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.main import app, get_db
from backend.models import Base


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


@pytest.fixture(autouse=True)
def reset_database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


def test_home_endpoint():
    response = client.get("/")

    assert response.status_code == 200
    assert response.json()["message"] == (
        "Financial Reconciliation System is running!"
    )


def test_health_endpoint():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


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

def test_import_csv_success():
    csv_content = (
        "transaction_reference,source,amount,currency,status,transaction_date\n"
        "CSV001,BANK_A,1500.00,INR,SUCCESS,2026-12-15T10:00:00\n"
        "CSV002,BANK_B,2500.00,INR,PENDING,2026-12-15T11:00:00\n"
    )

    response = client.post(
        "/transactions/import-csv",
        files={
            "file": ("transactions.csv", csv_content, "text/csv")
        }
    )

    assert response.status_code == 200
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