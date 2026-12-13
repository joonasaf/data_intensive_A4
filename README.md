# SQL and NoSQL Sales Data Management System

A full-stack Data-Intensive Systems course project demonstrating storage partitioning, searching, editing, and application-level replication across PostgreSQL and MongoDB.

## Technology stack

- **Frontend:** React, Vite, JavaScript, CSS
- **Backend:** Python, FastAPI, SQLAlchemy, Psycopg, PyMongo, Pydantic
- **Databases:** PostgreSQL (SQL) and MongoDB (NoSQL)
- **Development:** VS Code, pgAdmin 4, MongoDB Compass

## Dataset and preparation

The professor-provided `Sales_transactions_2022_2025.csv` contains 18,045 rows and 36 transaction fields, covering 2022–2025. Data validation identified 45 exact duplicate rows. The cleaned dataset, `data/Sales_transactions_2022_2025_cleaned.csv`, contains **18,000 unique transactions**. The accompanying data dictionary explains the source fields.

Missing source values are preserved as database `NULL` / MongoDB `null`, rather than being replaced with fabricated values. In particular, a blank return reason can be legitimate when the transaction was not returned. `Storage_Type` and `Version` are application-managed metadata added during import, not original source columns.

The earlier 300-row synthetic data generator was used during initial development; the application now uses the professor-provided cleaned dataset.

## Data partitioning

| Storage group | Unique transactions | PostgreSQL rows | MongoDB documents |
|---|---:|---:|---:|
| `SQL_ONLY` | 6,000 | 6,000 | 0 |
| `NOSQL_ONLY` | 6,000 | 0 | 6,000 |
| `SHARED` | 6,000 | 6,000 | 6,000 |
| **Total** | **18,000** | **12,000** | **12,000** |

The importer assigns storage groups deterministically after sorting by `Transaction_ID`. Shared transactions have the same `transaction_id` in both databases.

## Architecture and functionality

`React + Vite` → HTTP/JSON → `FastAPI` → `SQLAlchemy/PostgreSQL` and `PyMongo/MongoDB`.

### Search

- Search PostgreSQL only, MongoDB only, or both databases.
- Search text, identifiers, dates, and selected numeric values.
- Combined results are deduplicated by `transaction_id` so shared transactions appear once.
- Server-side pagination uses `limit` and `offset`; the API returns `items`, `total`, `limit`, and `offset`.

Examples:

```http
GET /api/search/sql?q=Laptop&limit=50&offset=0
GET /api/search/nosql?q=Laptop&limit=50&offset=0
GET /api/search/all?q=Laptop&limit=50&offset=0
```

Response structure:

```json
{
  "items": [],
  "total": 18000,
  "limit": 50,
  "offset": 0
}
```

`total` above is an illustrative unfiltered All Data value; filtered searches return their own matching count.

### Partial updates and replication

```http
PATCH /api/transactions/{transaction_id}
```

Example request body:

```json
{"customer_rating": 5}
```

- `SQL_ONLY` updates PostgreSQL.
- `NOSQL_ONLY` updates MongoDB.
- `SHARED` updates both databases and increments the version number.
- Shared updates compare versions and report synchronization status; a compensating restore is attempted if a PostgreSQL commit fails after the MongoDB update.
- The implementation is **application-level synchronous replication**, not a distributed ACID transaction. A failure during compensation may require manual reconciliation.
- Partial updates support intentionally setting nullable fields to `null`.

The React interface provides source selection, search, paginated results, and an Edit form. It sends only changed fields in PATCH requests.

## Project structure

```text
data_intensive_A4/
├── data/
│   ├── Sales_transactions_2022_2025_cleaned.csv
│   ├── sales_data_dictionary.csv
│   └── generate_mock_data.py           # earlier development utility, if retained
├── backend/
│   ├── .env.example
│   ├── requirements.txt
│   ├── create_tables.py
│   ├── import_data.py
│   ├── test_connection.py
│   └── app/
│       ├── config.py
│       ├── database.py
│       ├── models.py
│       ├── schemas.py
│       ├── search.py
│       ├── replication.py
│       └── main.py
├── frontend/
│   ├── package.json
│   ├── vite.config.js
│   └── src/
│       ├── api.js
│       ├── App.jsx
│       ├── index.css
│       └── main.jsx
├── .gitignore
└── README.md
```

The structure is representative; check optional files and the dictionary filename against the repository before publishing.

## Local setup (Windows / PowerShell)

### Prerequisites

Python, Node.js/npm, PostgreSQL, and MongoDB Community Server must be installed and running.

### 1. Database configuration

Create PostgreSQL database `sales_sql_db`. MongoDB database `sales_nosql_db` is created when documents are first inserted.

Create `backend/.env` from `.env.example`:

```env
SQL_DATABASE_URL=postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/sales_sql_db
MONGODB_URL=mongodb://localhost:27017
MONGODB_DATABASE=sales_nosql_db
```

Keep the actual `.env` outside version control. If a password contains special URL characters, URL-encode it.

### 2. Backend

From `backend/`:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python test_connection.py
python create_tables.py
python import_data.py
```

The last command is **validation-only**. It checks the CSV and prepares the 6,000/6,000/6,000 partition without changing database contents.

**Warning:** The following command deletes/replaces the existing transaction data in both databases. Back up both databases, verify the target database names and schema, then run it only when replacement is intended:

```powershell
python import_data.py --apply --replace
```

Start the API:

```powershell
uvicorn app.main:app --reload
```

API documentation: `http://127.0.0.1:8000/docs`.

### 3. Frontend

In a separate terminal, from `frontend/`:

```powershell
npm.cmd install
npm.cmd run dev
```

Open the local URL displayed by Vite (typically `http://localhost:5173`). The Vite proxy forwards `/api` requests to FastAPI on port 8000.

## Verification

1. Run the importer in validation-only mode: 18,000 unique transactions, 6,000 in each storage group.
2. Verify PostgreSQL has 12,000 rows and MongoDB has 12,000 documents after import.
3. Search `all` with an empty query: `total` should be 18,000, with no duplicate shared transactions.
4. Verify pagination (`limit=50`, `offset=0` and `offset=50`) returns different pages.
5. PATCH a SQL-only, a NoSQL-only, and a shared transaction; confirm each update reaches the intended database(s).
6. For a shared update, verify the same changed value and version in both databases.
7. Check that nullable fields display correctly and can be updated to `null`.

## Security and limitations

- Never commit `.env`, `.venv`, `node_modules`, or database backups containing credentials.
- The cleaned CSV is course data: confirm the instructor permits publishing it in a public repository. If not, keep it outside Git and explain how to obtain it.
- Combined All Data search currently merges matching SQL and MongoDB records in backend memory before applying pagination. This is suitable for the course dataset but should be optimized for substantially larger datasets.
- Local development setup does not implement production authentication, authorization, or distributed transaction guarantees.

## Author

Joonas Romppanen  
Data-Intensive Systems course project
