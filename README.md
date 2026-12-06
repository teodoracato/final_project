# VCF Variant Analysis API

![CI](https://github.com/teodoracato/final_project/actions/workflows/ci.yml/badge.svg)

A web API for managing bioinformatics projects, VCF files, genetic variants
and their annotations. Built as the final project of the EPAM Scientific
Informatics course.

> **Current stage (Task 1):** project setup, CI pipeline and project endpoints.

## Tech stack

- **Python 3.14**, **FastAPI**
- **PostgreSQL 17** with **SQLAlchemy** (async ORM) and **asyncpg**
- **Alembic** for database migrations
- **Pydantic** for request/response validation
- **Poetry** for dependency management
- **Docker** and **Docker Compose** for local development
- **Ruff**, **pre-commit**, **pytest** and **GitHub Actions** for code quality and CI

## Project structure

```
app/
├── api/           # API route handlers (routers)
├── core/          # settings, logging setup, domain exceptions
├── db/            # database engine, session and base model
├── models/        # SQLAlchemy models (database tables)
├── repositories/  # database queries
├── schemas/       # Pydantic schemas (request/response validation)
├── services/      # business logic
└── main.py        # FastAPI application entry point
migrations/        # Alembic migrations
tests/             # API, service and logging tests
```

## Getting started

### Prerequisites

- [Docker](https://docs.docker.com/get-docker/) and Docker Compose
- [Poetry](https://python-poetry.org/docs/#installation) (only for local development)
- Python 3.14 (only for local development)

### 1. Clone the repository

```bash
git clone git@github.com:teodoracato/final_project.git
cd final_project
```

### 2. Configure environment variables

Copy the example file and set your own values:

```bash
cp .env.example .env
```

| Variable            | Required | Description                                   |
|---------------------|----------|-----------------------------------------------|
| `POSTGRES_USER`     | yes      | database user                                 |
| `POSTGRES_PASSWORD` | yes      | database password                             |
| `POSTGRES_DB`       | yes      | database name                                 |
| `LOG_LEVEL`         | no       | log level, default `INFO`                     |
| `SQL_ECHO`          | no       | log every SQL statement, default `false`      |

### 3. Run with Docker (recommended)

```bash
docker compose up -d --build
```

Database migrations are applied automatically when the container starts.

The API is available at http://localhost:8000 and the interactive
documentation at http://localhost:8000/docs.

To stop the containers:

```bash
docker compose down
```

### Alternative: run locally with Poetry

Start only the database in Docker, then run the app with auto-reload:

```bash
docker compose up -d db
poetry install
poetry run alembic upgrade head
poetry run uvicorn app.main:app --reload
```

## API endpoints

| Method   | Endpoint                   | Description                                             |
|----------|----------------------------|---------------------------------------------------------|
| `GET`    | `/`                        | Health check                                            |
| `POST`   | `/projects/`               | Create a project (`201`; `409` if the name is taken)    |
| `GET`    | `/projects/`               | List projects, with `limit` (1–100, default 20) and `offset` |
| `DELETE` | `/projects/{project_id}/`  | Delete a project (`204`; `404` if it does not exist)    |

Project names must be 1–255 characters after surrounding whitespace is removed.

## Development

### Run tests

```bash
poetry run pytest -v
```

By default the tests use an in-memory SQLite database, so Docker is not required.
To run them against PostgreSQL, the same engine as production, point
`TEST_DATABASE_URL` at a test database:

```bash
TEST_DATABASE_URL=postgresql+asyncpg://user:password@localhost:5432/test_db poetry run pytest -v
```

The tests drop and recreate every table in that database, so the database
name must contain `test`. The tests refuse to run otherwise.

### Database migrations

The schema is managed by Alembic, not by `create_all`.

```bash
poetry run alembic upgrade head          # apply all migrations
poetry run alembic downgrade -1          # undo the last migration
poetry run alembic revision --autogenerate -m "describe the change"
poetry run alembic check                 # fail if the models differ from the migrations
```

If your database was created before Alembic was added, mark it as the
baseline first, then upgrade:

```bash
poetry run alembic stamp 298626d5de2e
poetry run alembic upgrade head
```

### Logging

Logs go to stdout. Each request is logged with its method, path, status and
duration (`app.access`). Creating, deleting and rejected requests are logged
by the service layer (`app.services.project_service`). Set `LOG_LEVEL` to change
the verbosity.

### Linting and formatting

```bash
poetry run ruff check .
poetry run ruff format .
```

### Pre-commit hooks

Install the hooks once after cloning:

```bash
poetry run pre-commit install
```

From then on, Ruff, trailing-whitespace and end-of-file checks run
automatically before every commit.

## CI

GitHub Actions runs on every push and pull request, in three stages:
**lint** (`ruff check`), **format** (`ruff format --check`) and **tests**.

The test stage starts a PostgreSQL 17 service container, checks that the
migrations upgrade, downgrade and upgrade again and match the models
(`alembic check`), then runs `pytest` against that PostgreSQL database.
