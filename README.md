# Customer Data Pipeline

This project implements the backend technical assessment as a three-service Docker Compose stack:

- Flask mock server serving customer data from JSON
- FastAPI pipeline service for ingestion and query APIs
- PostgreSQL for persistent storage

Data flow:

`Flask mock API -> FastAPI ingest endpoint -> PostgreSQL -> FastAPI query endpoints`

## What's Inside

```text
.
├── docker-compose.yml
├── README.md
├── assessment.pdf
├── assessment.docx
├── mock-server/
│   ├── app.py
│   ├── data/customers.json
│   ├── Dockerfile
│   ├── requirements.txt
│   └── tests/
└── pipeline-service/
    ├── main.py
    ├── database.py
    ├── Dockerfile
    ├── requirements.txt
    ├── models/
    │   └── customer.py
    ├── services/
    │   └── ingestion.py
    └── tests/
```

## Services

### 1. Mock Server

- Framework: Flask
- Host URL: `http://localhost:5000`
- Purpose: exposes customer records from `mock-server/data/customers.json`
- Endpoints:
  - `GET /api/health`
  - `GET /api/customers?page=1&limit=10`
  - `GET /api/customers/{customer_id}`

### 2. Pipeline Service

- Framework: FastAPI
- Host URL: `http://localhost:8000`
- Purpose:
  - ingest all customer data from the Flask service
  - load records into PostgreSQL using `dlt`
  - expose query endpoints over stored customer data
- Endpoints:
  - `POST /api/ingest`
  - `GET /api/customers?page=1&limit=10`
  - `GET /api/customers/{customer_id}`
- Swagger UI:
  - `http://localhost:8000/docs`
- OpenAPI JSON:
  - `http://localhost:8000/openapi.json`

### 3. PostgreSQL

- Image: `postgres:15`
- Host URL: `localhost:5432`
- Database: `customer_db`
- Username: `postgres`
- Password: `password`

## How To Run

### Prerequisites

- Docker Desktop is running
- Port `5000` is available locally
- Port `8000` is available locally
- Port `5432` is available locally

### Start The Full Stack

```bash
docker compose up -d --build
```

### Check Container Status

```bash
docker compose ps
```

Expected healthy services:

- `mock-server`
- `pipeline-service`
- `postgres`

### Stop The Stack

```bash
docker compose down
```

## How The System Works

1. The Flask mock server serves paginated customer data from a JSON file.
2. The FastAPI `POST /api/ingest` endpoint fetches all pages from the Flask service.
3. Records are validated and normalized in the pipeline service.
4. `dlt` loads the data into PostgreSQL with merge/upsert semantics using `customer_id` as the primary key.
5. The FastAPI query endpoints read customer data from PostgreSQL.

## End-To-End Test

### 1. Verify The Mock Server

```bash
curl -i http://localhost:5000/api/health
curl -i "http://localhost:5000/api/customers?page=1&limit=5"
curl -i http://localhost:5000/api/customers/CUST-001
```

### 2. Verify The Pipeline Before Ingestion

Expected on a fresh database: empty result set.

```bash
curl -i "http://localhost:8000/api/customers?page=1&limit=5"
```

### 3. Run Ingestion

```bash
curl -i -X POST http://localhost:8000/api/ingest
```

Expected response:

```json
{"status":"success","records_processed":20}
```

### 4. Verify Stored Data

```bash
curl -i "http://localhost:8000/api/customers?page=1&limit=5"
curl -i http://localhost:8000/api/customers/CUST-001
```

### 5. Open Swagger

```bash
open http://localhost:8000/docs
```

If you prefer not to use `open`, visit this URL manually:

`http://localhost:8000/docs`

## Local Test Commands

Run the Python test suite from the pipeline service directory:

```bash
cd pipeline-service
PYTHONPATH=. ../.venv/bin/pytest tests/test_api.py tests/test_ingestion.py -q
```

## Implementation Notes

- The ingestion pipeline uses `requests` to fetch upstream paginated data.
- Parsed records are loaded into PostgreSQL via `dlt`.
- The FastAPI app creates the SQLAlchemy tables on startup so query endpoints always have the base schema available.
- The mock server loads customer data from JSON instead of hardcoded objects.

## Troubleshooting

### Port 5000 Already In Use

If Docker cannot start because `5000` is already taken:

```bash
lsof -nP -iTCP:5000 -sTCP:LISTEN
```

Then stop the process using that port and run:

```bash
docker compose up -d --build
```

### Rebuild After Code Changes

```bash
docker compose up -d --build
```

### View Logs

```bash
docker compose logs --no-color mock-server --tail=100
docker compose logs --no-color pipeline-service --tail=100
docker compose logs --no-color postgres --tail=100
```
