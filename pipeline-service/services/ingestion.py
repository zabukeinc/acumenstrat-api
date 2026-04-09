from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from importlib import import_module
from tempfile import mkdtemp

import requests

from models.customer import Customer


class IngestionError(Exception):
    def __init__(self, code: str, message: str, status_code: int):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code

    def to_detail(self) -> dict:
        return {"code": self.code, "message": self.message}


def _required_string(payload: dict, field_name: str) -> str:
    value = payload[field_name]
    if not isinstance(value, str) or not value.strip():
        raise IngestionError(
            code="INGEST_PARSE_ERROR",
            message="Failed to parse one or more customer records.",
            status_code=422,
        )
    return value


def parse_customer(payload: dict) -> dict:
    try:
        return {
            "customer_id": _required_string(payload, "customer_id"),
            "first_name": _required_string(payload, "first_name"),
            "last_name": _required_string(payload, "last_name"),
            "email": _required_string(payload, "email"),
            "phone": payload.get("phone"),
            "address": payload.get("address"),
            "date_of_birth": date.fromisoformat(payload["date_of_birth"]) if payload.get("date_of_birth") else None,
            "account_balance": Decimal(str(payload["account_balance"])) if payload.get("account_balance") is not None else None,
            "created_at": datetime.fromisoformat(payload["created_at"]) if payload.get("created_at") else None,
        }
    except (KeyError, TypeError, ValueError, InvalidOperation) as exc:
        raise IngestionError(
            code="INGEST_PARSE_ERROR",
            message="Failed to parse one or more customer records.",
            status_code=422,
        ) from exc


def _extract_batch(payload: object) -> list[dict]:
    if not isinstance(payload, dict):
        raise IngestionError(
            code="INGEST_PAYLOAD_ERROR",
            message="Received malformed customer payload from upstream service.",
            status_code=502,
        )

    batch = payload.get("data")
    if not isinstance(batch, list):
        raise IngestionError(
            code="INGEST_PAYLOAD_ERROR",
            message="Received malformed customer payload from upstream service.",
            status_code=502,
        )

    return batch


def _coerce_positive_int(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and value > 0:
        return value
    return None


def _has_more_pages(payload: dict, page: int, page_size: int, batch_size: int, records_fetched: int) -> bool:
    total_pages = _coerce_positive_int(payload.get("pages"))
    if total_pages is not None:
        return page < total_pages

    total_records = _coerce_positive_int(payload.get("total"))
    if total_records is not None and records_fetched >= total_records:
        return False

    return batch_size == page_size and batch_size > 0


def fetch_all_customers(mock_server_url: str, page_size: int = 50) -> list[dict]:
    page = 1
    records: list[dict] = []

    while True:
        try:
            response = requests.get(
                f"{mock_server_url}/api/customers",
                params={"page": page, "limit": page_size},
                timeout=10,
            )
            response.raise_for_status()
        except requests.RequestException as exc:
            raise IngestionError(
                code="INGEST_UPSTREAM_ERROR",
                message="Failed to fetch customers from upstream service.",
                status_code=502,
            ) from exc

        try:
            payload = response.json()
        except ValueError as exc:
            raise IngestionError(
                code="INGEST_PAYLOAD_ERROR",
                message="Received malformed customer payload from upstream service.",
                status_code=502,
            ) from exc

        batch = _extract_batch(payload)
        records.extend(batch)

        if not batch or not _has_more_pages(payload, page=page, page_size=page_size, batch_size=len(batch), records_fetched=len(records)):
            return records

        page += 1


def _database_url_from_session(db) -> str:
    return db.get_bind().url.render_as_string(hide_password=False)


def _dlt_dataset_name(database_url: str) -> str | None:
    if database_url.startswith("postgresql"):
        return "public"
    return None


def _load_customers_with_dlt(records: list[dict], database_url: str) -> None:
    dlt = import_module("dlt")
    pipeline = dlt.pipeline(
        pipeline_name="customer_pipeline",
        destination="postgres" if database_url.startswith("postgresql") else "filesystem",
        dataset_name=_dlt_dataset_name(database_url),
        pipelines_dir=mkdtemp(prefix="customer-pipeline-"),
    )
    pipeline.run(
        records,
        table_name="customers",
        credentials=database_url if database_url.startswith("postgresql") else None,
        write_disposition="merge",
        primary_key="customer_id",
    )


def ingest_customers(db, mock_server_url: str, page_size: int = 50) -> int:
    records = fetch_all_customers(mock_server_url, page_size=page_size)
    parsed_records = [parse_customer(raw_record) for raw_record in records]
    _load_customers_with_dlt(parsed_records, _database_url_from_session(db))

    return len(records)
