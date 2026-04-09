from datetime import date, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Column, Integer, Table, inspect

import main


@pytest.fixture()
def app_and_db(tmp_path):
    db_path = tmp_path / "test.db"
    app = main.create_app(database_url=f"sqlite:///{db_path}")

    app.state.Base.metadata.drop_all(bind=app.state.engine)
    app.state.Base.metadata.create_all(bind=app.state.engine)

    yield app

    app.state.Base.metadata.drop_all(bind=app.state.engine)


def test_get_customers_returns_paginated_rows(app_and_db):
    app = app_and_db
    customer = main.Customer(
        customer_id="CUST-001",
        first_name="Ava",
        last_name="Johnson",
        email="ava.johnson@example.com",
        phone="+1-555-1001",
        address="101 Oak Street, Austin, TX",
        date_of_birth=date(1990, 1, 15),
        account_balance=Decimal("1250.75"),
        created_at=datetime(2024, 1, 1, 10, 0, 0),
    )

    with app.state.SessionLocal() as session:
        session.add(customer)
        session.commit()

    with TestClient(app) as client:
        response = client.get("/api/customers?page=1&limit=10")

    assert response.status_code == 200
    payload = response.json()
    assert payload["page"] == 1
    assert payload["limit"] == 10
    assert payload["total"] == 1
    assert len(payload["data"]) == 1
    assert payload["data"][0]["customer_id"] == "CUST-001"
    assert payload["data"][0]["date_of_birth"] == "1990-01-15"
    assert payload["data"][0]["account_balance"] == "1250.75"
    assert payload["data"][0]["created_at"] == "2024-01-01T10:00:00"
    assert not hasattr(app.state, "database")


def test_get_customer_returns_404_when_missing(app_and_db):
    app = app_and_db
    with TestClient(app) as client:
        response = client.get("/api/customers/does-not-exist")

    assert response.status_code == 404
    assert response.json()["detail"] == "Customer not found"


def test_get_customers_rejects_limit_above_upper_bound(app_and_db):
    app = app_and_db
    with TestClient(app) as client:
        response = client.get("/api/customers?limit=101")

    assert response.status_code == 422


def test_startup_creates_any_missing_table(tmp_path):
    db_path = tmp_path / "startup-test.db"
    app = main.create_app(database_url=f"sqlite:///{db_path}")
    temp_table = Table(
        "customer_audit_log",
        app.state.Base.metadata,
        Column("id", Integer, primary_key=True),
    )

    try:
        with app.state.engine.begin() as connection:
            main.Customer.__table__.create(bind=connection)

        assert not inspect(app.state.engine).has_table(temp_table.name)

        with TestClient(app):
            pass

        assert inspect(app.state.engine).has_table(temp_table.name)
    finally:
        app.state.Base.metadata.remove(temp_table)
