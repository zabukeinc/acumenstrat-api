import os
from contextlib import asynccontextmanager
from datetime import date, datetime
from decimal import Decimal

from fastapi import Depends, FastAPI, HTTPException, Query
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

import database as default_database
from models.customer import Customer
from services import ingestion


def _build_engine(database_url: str):
    engine_kwargs = {}
    if database_url.startswith("sqlite"):
        engine_kwargs["connect_args"] = {"check_same_thread": False}
    return create_engine(database_url, **engine_kwargs)


def create_app(database_url: str | None = None) -> FastAPI:
    if database_url is None:
        engine = default_database.engine
        session_factory = default_database.SessionLocal
    else:
        engine = _build_engine(database_url)
        session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        default_database.Base.metadata.create_all(bind=engine)
        yield

    app = FastAPI(title="Customer Pipeline Service", lifespan=lifespan)
    app.state.engine = engine
    app.state.SessionLocal = session_factory
    app.state.Base = default_database.Base
    app.state.mock_server_url = os.getenv("MOCK_SERVER_URL", "http://localhost:5000")

    def serialize_customer(customer: Customer) -> dict:
        return {
            "customer_id": customer.customer_id,
            "first_name": customer.first_name,
            "last_name": customer.last_name,
            "email": customer.email,
            "phone": customer.phone,
            "address": customer.address,
            "date_of_birth": customer.date_of_birth.isoformat() if isinstance(customer.date_of_birth, date) else None,
            "account_balance": str(customer.account_balance) if customer.account_balance is not None else None,
            "created_at": customer.created_at.isoformat() if isinstance(customer.created_at, datetime) else None,
        }

    @app.get("/api/customers")
    def get_customers(
        page: int = Query(default=1, ge=1),
        limit: int = Query(default=10, ge=1, le=100),
        db: Session = Depends(get_db),
    ):
        offset = (page - 1) * limit
        total = db.execute(select(func.count()).select_from(Customer)).scalar_one()
        rows = db.execute(select(Customer).order_by(Customer.customer_id).offset(offset).limit(limit)).scalars().all()
        return {
            "data": [serialize_customer(row) for row in rows],
            "total": total,
            "page": page,
            "limit": limit,
        }

    @app.get("/api/customers/{customer_id}")
    def get_customer(customer_id: str, db: Session = Depends(get_db)):
        row = db.get(Customer, customer_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Customer not found")
        return serialize_customer(row)

    @app.post("/api/ingest")
    def ingest_customers(db: Session = Depends(get_db)):
        try:
            processed = ingestion.ingest_customers(db, app.state.mock_server_url)
        except ingestion.IngestionError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.to_detail()) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail={"code": "INGESTION_FAILED", "message": "Customer ingestion failed."},
            ) from exc
        return {"status": "success", "records_processed": processed}

    return app


app = create_app()
