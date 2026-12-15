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
