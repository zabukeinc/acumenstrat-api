from datetime import date, datetime
from decimal import Decimal

import pytest
import requests
from fastapi.testclient import TestClient

import main
from models.customer import Customer


@pytest.fixture()
def app_and_db(tmp_path):
    db_path = tmp_path / "ingestion-test.db"
    app = main.create_app(database_url=f"sqlite:///{db_path}")

    app.state.Base.metadata.drop_all(bind=app.state.engine)
    app.state.Base.metadata.create_all(bind=app.state.engine)

    yield app

    app.state.Base.metadata.drop_all(bind=app.state.engine)


def test_ingest_customers_fetches_all_pages_and_upserts(monkeypatch, app_and_db):
    from services import ingestion

    pages = {
        1: {
            "data": [
                {
                    "customer_id": "CUST-001",
                    "first_name": "Ava",
                    "last_name": "Johnson",
                    "email": "ava.johnson@example.com",
                    "phone": "+1-555-1001",
                    "address": "101 Oak Street, Austin, TX",
                    "date_of_birth": "1990-01-15",
                    "account_balance": 1250.75,
                    "created_at": "2024-01-01T10:00:00",
                }
            ],
            "total": 2,
            "page": 1,
            "limit": 1,
        },
        2: {
            "data": [
                {
                    "customer_id": "CUST-001",
                    "first_name": "Ava",
                    "last_name": "Johnson-Smith",
                    "email": "ava.johnson@example.com",
                    "phone": None,
                    "address": "500 Updated Street, Austin, TX",
                    "date_of_birth": "1990-01-15",
                    "account_balance": "1300.50",
                    "created_at": "2024-01-05T12:30:00",
                },
                {
                    "customer_id": "CUST-002",
                    "first_name": "Liam",
                    "last_name": "Smith",
                    "email": "liam.smith@example.com",
                    "phone": "+1-555-1002",
                    "address": "202 Pine Avenue, Denver, CO",
                    "date_of_birth": None,
                    "account_balance": None,
                    "created_at": None,
                },
            ],
            "total": 3,
            "page": 2,
            "limit": 2,
        },
    }
    calls = []
    loaded_records = []
    loaded_database_urls = []

    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self.payload

    def fake_get(url, params, timeout):
        calls.append((url, params, timeout))
        return FakeResponse(pages[params["page"]])

    monkeypatch.setattr(ingestion.requests, "get", fake_get)

    def fake_load_with_dlt(records, database_url):
        loaded_records.extend(records)
        loaded_database_urls.append(database_url)

        with app_and_db.state.SessionLocal() as session:
            for values in records:
                session.flush()
                existing = session.get(Customer, values["customer_id"])
                if existing is None:
                    session.add(Customer(**values))
                    session.flush()
                    continue

                for key, value in values.items():
                    setattr(existing, key, value)

            session.commit()

    monkeypatch.setattr(ingestion, "_load_customers_with_dlt", fake_load_with_dlt)

    with app_and_db.state.SessionLocal() as session:
        processed = ingestion.ingest_customers(session, "http://mock-server", page_size=1)

    assert processed == 3
    assert calls == [
        ("http://mock-server/api/customers", {"page": 1, "limit": 1}, 10),
        ("http://mock-server/api/customers", {"page": 2, "limit": 1}, 10),
    ]
    assert [record["customer_id"] for record in loaded_records] == [
        "CUST-001",
        "CUST-001",
        "CUST-002",
    ]
    assert len(loaded_database_urls) == 1
    assert loaded_database_urls[0].startswith("sqlite:///")

    with app_and_db.state.SessionLocal() as session:
        rows = session.query(Customer).order_by(Customer.customer_id).all()

    assert [row.customer_id for row in rows] == ["CUST-001", "CUST-002"]
    assert rows[0].last_name == "Johnson-Smith"
    assert rows[0].phone is None
    assert rows[0].address == "500 Updated Street, Austin, TX"
    assert rows[0].date_of_birth == date(1990, 1, 15)
    assert rows[0].account_balance == Decimal("1300.50")
    assert rows[0].created_at == datetime(2024, 1, 5, 12, 30, 0)
    assert rows[1].date_of_birth is None
    assert rows[1].account_balance is None
    assert rows[1].created_at is None


def test_parse_customer_normalizes_date_decimal_and_datetime():
    from services import ingestion

    values = ingestion.parse_customer(
        {
            "customer_id": "CUST-777",
            "first_name": "Mia",
            "last_name": "Garcia",
            "email": "mia.garcia@example.com",
            "phone": "+1-555-7777",
            "address": "777 Test Avenue",
            "date_of_birth": "1992-07-08",
            "account_balance": 430.2,
            "created_at": "2024-01-03T10:00:00",
        }
    )

    assert values["date_of_birth"] == date(1992, 7, 8)
    assert values["account_balance"] == Decimal("430.2")
    assert values["created_at"] == datetime(2024, 1, 3, 10, 0, 0)


def test_post_ingest_returns_processed_count(monkeypatch, app_and_db):
    from services import ingestion

    monkeypatch.setattr(ingestion, "ingest_customers", lambda db, mock_server_url: 2)

    with TestClient(app_and_db) as client:
        response = client.post("/api/ingest")

    assert response.status_code == 200
    assert response.json() == {"status": "success", "records_processed": 2}


def test_ingest_customers_uses_dlt_loader_with_validated_records(monkeypatch, app_and_db):
    from services import ingestion

    payload = {
        "data": [
            {
                "customer_id": "CUST-011",
                "first_name": "Harper",
                "last_name": "Thomas",
                "email": "harper.thomas@example.com",
                "phone": "+1-555-1011",
                "address": "1111 Aspen Circle, Atlanta, GA",
                "date_of_birth": "1996-06-23",
                "account_balance": "3025.10",
                "created_at": "2024-01-11T10:00:00",
            }
        ],
        "total": 1,
        "page": 1,
        "limit": 50,
        "pages": 1,
    }
    captured_records = []
    captured_database_urls = []

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return payload

    monkeypatch.setattr(ingestion.requests, "get", lambda *args, **kwargs: FakeResponse())

    def fake_load_with_dlt(records, database_url):
        captured_records.extend(records)
        captured_database_urls.append(database_url)

    monkeypatch.setattr(ingestion, "_load_customers_with_dlt", fake_load_with_dlt)

    with app_and_db.state.SessionLocal() as session:
        processed = ingestion.ingest_customers(session, "http://mock-server")

    assert processed == 1
    assert captured_database_urls == [str(app_and_db.state.engine.url)]
    assert captured_records == [
        {
            "customer_id": "CUST-011",
            "first_name": "Harper",
            "last_name": "Thomas",
            "email": "harper.thomas@example.com",
            "phone": "+1-555-1011",
            "address": "1111 Aspen Circle, Atlanta, GA",
            "date_of_birth": date(1996, 6, 23),
            "account_balance": Decimal("3025.10"),
            "created_at": datetime(2024, 1, 11, 10, 0, 0),
        }
    ]


def test_fetch_all_customers_prefers_pages_metadata_when_total_is_stale(monkeypatch):
    from services import ingestion

    pages = {
        1: {
            "data": [{"customer_id": "CUST-001"}],
            "total": 1,
            "page": 1,
            "limit": 1,
            "pages": 2,
        },
        2: {
            "data": [{"customer_id": "CUST-002"}],
            "total": 1,
            "page": 2,
            "limit": 1,
            "pages": 2,
        },
    }
    requested_pages = []

    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self.payload

    def fake_get(url, params, timeout):
        requested_pages.append(params["page"])
        return FakeResponse(pages[params["page"]])

    monkeypatch.setattr(ingestion.requests, "get", fake_get)

    records = ingestion.fetch_all_customers("http://mock-server", page_size=1)

    assert requested_pages == [1, 2]
    assert [record["customer_id"] for record in records] == ["CUST-001", "CUST-002"]


def test_post_ingest_returns_stable_error_payload_for_upstream_failure(monkeypatch, app_and_db):
    from services import ingestion

    def fake_get(*args, **kwargs):
        raise requests.RequestException("mock server unavailable")

    monkeypatch.setattr(ingestion.requests, "get", fake_get)

    with TestClient(app_and_db) as client:
        response = client.post("/api/ingest")

    assert response.status_code == 502
    assert response.json() == {
        "detail": {
            "code": "INGEST_UPSTREAM_ERROR",
            "message": "Failed to fetch customers from upstream service.",
        }
    }


def test_ingest_customers_raises_stable_error_for_parse_failures(monkeypatch, app_and_db):
    from services import ingestion

    payload = {
        "data": [
            {
                "customer_id": "CUST-009",
                "first_name": "Bad",
                "last_name": "Date",
                "email": "bad.date@example.com",
                "phone": None,
                "address": None,
                "date_of_birth": "not-a-date",
                "account_balance": 1,
                "created_at": "2024-01-01T10:00:00",
            }
        ],
        "total": 1,
        "page": 1,
        "limit": 50,
        "pages": 1,
    }

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return payload

    monkeypatch.setattr(ingestion.requests, "get", lambda *args, **kwargs: FakeResponse())

    with app_and_db.state.SessionLocal() as session:
        with pytest.raises(ingestion.IngestionError) as exc_info:
            ingestion.ingest_customers(session, "http://mock-server")

    assert exc_info.value.code == "INGEST_PARSE_ERROR"
    assert exc_info.value.status_code == 422


def test_fetch_all_customers_raises_stable_error_for_malformed_payload(monkeypatch):
    from services import ingestion

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"page": 1, "pages": 1}

    monkeypatch.setattr(ingestion.requests, "get", lambda *args, **kwargs: FakeResponse())

    with pytest.raises(ingestion.IngestionError) as exc_info:
        ingestion.fetch_all_customers("http://mock-server")

    assert exc_info.value.code == "INGEST_PAYLOAD_ERROR"
    assert exc_info.value.status_code == 502


def test_post_ingest_returns_stable_error_for_null_required_field(monkeypatch, app_and_db):
    from services import ingestion

    payload = {
        "data": [
            {
                "customer_id": "CUST-010",
                "first_name": None,
                "last_name": "Broken",
                "email": "broken@example.com",
                "phone": None,
                "address": None,
                "date_of_birth": "1990-01-15",
                "account_balance": "100.00",
                "created_at": "2024-01-01T10:00:00",
            }
        ],
        "total": 1,
        "page": 1,
        "limit": 50,
        "pages": 1,
    }

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return payload

    monkeypatch.setattr(ingestion.requests, "get", lambda *args, **kwargs: FakeResponse())

    with TestClient(app_and_db) as client:
        response = client.post("/api/ingest")

    assert response.status_code == 422
    assert response.json() == {
        "detail": {
            "code": "INGEST_PARSE_ERROR",
            "message": "Failed to parse one or more customer records.",
        }
    }
