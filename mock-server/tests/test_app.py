from app import app


def test_health_endpoint():
    client = app.test_client()
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.get_json()["status"] == "healthy"


def test_customers_endpoint_returns_paginated_data():
    client = app.test_client()
    response = client.get("/api/customers?page=2&limit=7")
    payload = response.get_json()

    assert response.status_code == 200
    assert len(payload["data"]) == 7
    assert payload["page"] == 2
    assert payload["limit"] == 7
    assert payload["pages"] == 3
    assert payload["total"] >= 20
    assert payload["data"][0]["customer_id"] == "CUST-008"


def test_customer_lookup_returns_404_for_missing_record():
    client = app.test_client()
    response = client.get("/api/customers/does-not-exist")

    assert response.status_code == 404
    assert response.is_json
    assert response.get_json() == {"error": "Customer not found"}


def test_customer_lookup_returns_customer_details():
    client = app.test_client()
    response = client.get("/api/customers/CUST-001")
    payload = response.get_json()

    assert response.status_code == 200
    assert payload["customer_id"] == "CUST-001"
    assert payload["first_name"] == "Ava"


def test_customer_lookup_skips_rows_missing_customer_id(monkeypatch):
    from app import load_customers

    def fake_load_customers():
        customers = load_customers()
        return [{"first_name": "Broken"}, *customers]

    monkeypatch.setattr("app.load_customers", fake_load_customers)

    client = app.test_client()
    response = client.get("/api/customers/CUST-001")
    payload = response.get_json()

    assert response.status_code == 200
    assert payload["customer_id"] == "CUST-001"


def test_customer_lookup_skips_non_dict_rows(monkeypatch):
    from app import load_customers

    def fake_load_customers():
        customers = load_customers()
        return ["malformed-row", *customers]

    monkeypatch.setattr("app.load_customers", fake_load_customers)

    client = app.test_client()
    response = client.get("/api/customers/CUST-002")
    payload = response.get_json()

    assert response.status_code == 200
    assert payload["customer_id"] == "CUST-002"
