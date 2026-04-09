import json
from math import ceil
from pathlib import Path

from flask import Flask, abort, jsonify, request

app = Flask(__name__)

DATA_PATH = Path(__file__).parent / "data" / "customers.json"


def load_customers() -> list[dict]:
    with DATA_PATH.open("r", encoding="utf-8") as file:
        customers = json.load(file)

    if not isinstance(customers, list):
        raise ValueError("customers.json must contain a top-level list")

    return customers


def paginate(items: list[dict], page: int, limit: int) -> dict:
    page = max(page, 1)
    limit = max(limit, 1)
    start = (page - 1) * limit
    end = start + limit
    total = len(items)
    pages = ceil(total / limit) if total else 0

    return {
        "data": items[start:end],
        "total": total,
        "page": page,
        "limit": limit,
        "pages": pages,
    }


@app.get("/api/health")
def health_check():
    return jsonify({"status": "healthy"})


@app.errorhandler(404)
def not_found(error):
    message = getattr(error, "description", None) or "Not found"
    return jsonify({"error": message}), 404


@app.get("/api/customers")
def list_customers():
    page = request.args.get("page", default=1, type=int) or 1
    limit = request.args.get("limit", default=10, type=int) or 10
    customers = load_customers()
    return jsonify(paginate(customers, page, limit))


@app.get("/api/customers/<customer_id>")
def get_customer(customer_id: str):
    customer = next(
        (
            item
            for item in load_customers()
            if isinstance(item, dict) and item.get("customer_id") == customer_id
        ),
        None,
    )

    if customer is None:
        abort(404, description="Customer not found")

    return jsonify(customer)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
