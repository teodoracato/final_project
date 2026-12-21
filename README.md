# VCF Variant Analysis API

![CI](https://github.com/teodoracato/final_project/actions/workflows/ci.yml/badge.svg)

A web API for managing bioinformatics projects, VCF files, genetic variants
and their annotations. Built as the final project of the EPAM Scientific
Informatics course.

> **Current stage (Task 4):** the app runs on AWS: uploaded files in Amazon S3, the database
> in Amazon RDS, the container on Amazon ECS Fargate behind an Application Load Balancer, and
> every merge to `main` is deployed automatically by GitHub Actions.

## Tech stack

- **Python 3.14**, **FastAPI**
- **PostgreSQL 17** with **SQLAlchemy** (async ORM) and **asyncpg**
- **Alembic** for database migrations
- **Pydantic** for request/response validation
- **Poetry** for dependency management
- **Docker** and **Docker Compose** for local development
- **Ruff**, **pre-commit**, **pytest** and **GitHub Actions** for code quality and CI/CD
- **AWS**: S3 (files, via **boto3**), RDS for PostgreSQL, ECR, ECS Fargate,
  Application Load Balancer, CloudWatch Logs, Systems Manager Parameter Store

## Project structure

```
app/
├── api/           # API route handlers (routers)
├── core/          # settings, logging setup, domain exceptions
├── db/            # database engine, session and base model
├── models/        # SQLAlchemy models (database tables)
├── parsers/       # VCF and ClinVar parsers (no database or file access)
├── repositories/  # database queries
├── schemas/       # Pydantic schemas (request/response validation)
├── services/      # business logic
├── storage/       # where uploaded files are kept (local disk or Amazon S3)
└── main.py        # FastAPI application entry point
deploy/            # ECS task definition used by the deployment pipeline
migrations/        # Alembic migrations
tests/             # API, service, storage and logging tests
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
| `POSTGRES_HOST`     | no       | database host, default `localhost` (Docker Compose sets `db`) |
| `POSTGRES_PORT`     | no       | database port, default `5432`                 |
| `LOG_LEVEL`         | no       | log level, default `INFO`                     |
| `SQL_ECHO`          | no       | log every SQL statement, default `false`      |
| `STORAGE_BACKEND`   | no       | where uploaded files are kept: `local` (default) or `s3` |
| `UPLOAD_DIR`        | no       | folder for uploaded files when `STORAGE_BACKEND=local`, default `uploads` |
| `S3_BUCKET`         | with `s3` | bucket for uploaded files when `STORAGE_BACKEND=s3` |
| `AWS_REGION`        | no       | AWS region of the bucket, default `eu-central-1` |
| `MAX_UPLOAD_BYTES`  | no       | largest accepted upload in bytes, default `536870912` (512 MiB); bigger files get `413` |
| `VARIANT_BATCH_SIZE` | no      | variant rows per INSERT when a VCF file is stored, default `1000` |

### 3. Run with Docker (recommended)

```bash
docker compose up -d --build
```

Database migrations are applied automatically when the container starts.
The app runs as an ordinary user (`app`, uid 1000), not as root. With `STORAGE_BACKEND=s3`,
Docker Compose mounts your `~/.aws` folder read-only, so the app uses your AWS CLI credentials.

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

| Method   | Endpoint                                              | Description                                                   |
|----------|-------------------------------------------------------|---------------------------------------------------------------|
| `GET`    | `/`                                                   | Health check                                                  |
| `POST`   | `/projects/`                                          | Create a project (`201`; `409` if the name is taken)          |
| `GET`    | `/projects/`                                          | List projects, with `limit` (1–100, default 20) and `offset`  |
| `DELETE` | `/projects/{project_id}/`                             | Delete a project with all its files (`204`; `404`)            |
| `POST`   | `/projects/{project_id}/vcf/`                         | Upload a VCF file (`201`; `404`; `413` if too large; `422` if the file is invalid) |
| `GET`    | `/projects/{project_id}/vcf/`                         | List the VCF files of a project, with `limit` (1–1000, default 100) and `offset` (`200`; `404`) |
| `GET`    | `/projects/{project_id}/vcf/{vcf_id}`                 | VCF file metadata and its variants, with `limit` (1–1000, default 100) and `offset` (`200`; `404`) |
| `DELETE` | `/projects/{project_id}/vcf/{vcf_id}`                 | Delete a VCF file and its variants (`204`; `404`)             |
| `POST`   | `/projects/{project_id}/annotation/`                  | Upload a ClinVar annotation file (`201`; `404`; `413` if too large; `422`) |
| `GET`    | `/projects/{project_id}/annotation/`                  | List the annotation files of a project, with `limit` (1–1000, default 100) and `offset` (`200`; `404`) |
| `DELETE` | `/projects/{project_id}/annotation/{annotation_id}`   | Delete an annotation file and its annotations (`204`; `404`)  |
| `POST`   | `/analysis/{vcf_id}/annotate?assembly=GRCh38`         | Annotate the variants with the project's ClinVar files (`200` with counts; `404`; `422`) |
| `GET`    | `/analysis/{vcf_id}/variants`                         | Filter variants: `min_quality`, `max_quality`, `min_af`, `max_af`, `chrom`, `gene`, `significance`, `limit` (1–1000, default 50), `offset` (`200`; `404`; `422`) |
| `GET`    | `/analysis/{vcf_id}/summary`                          | QUAL statistics, AF distribution, top 10 genes, counts per significance (`200`; `404`) |
| `GET`    | `/analysis/{vcf_id}/high-risk-variants`               | Pathogenic / likely pathogenic variants with `min_qual` (default 100) and `min_af` (default 0.1), `limit`, `offset` (`200`; `404`; `422`) |

## File uploads

### VCF files

- Accepted extensions: `.vcf` and `.vcf.gz` (gzip and bgzip).
- The file needs a `##fileformat=VCF...` line and a `#CHROM` header with the eight
  standard columns. An invalid file is rejected with `422` and the line number of the problem.
- Every variant is stored in the `variants` table. A multi-allelic line (for example
  `ALT=T,A`) becomes one row per ALT allele, each with its own allele frequency.
- `AF` is read from the INFO column. It must have one value per ALT allele, otherwise the
  file is rejected. If a line has no `AF`, the variant is stored with an empty `af`.
- A `.` value means "no value". In the `variants` table, `ALT .` is stored as `NULL`, the same
  as `.` in `ID`, `QUAL` and `FILTER`. Variants with `ALT .` (reference only) are kept.
- Repeated variants are kept, and so is a repeated upload. Uploading the same file twice
  creates two VCF file records, each with its own variants. No duplicate check is made.
- The file is read line by line and its variants are written in batches of 1000 rows, so a
  large file is never loaded into memory at once. A file that is invalid part-way through is
  rejected as a whole, and nothing from it is saved.
- The original file is also kept, exactly as uploaded (`.vcf` or `.vcf.gz`), in file storage
  under `vcf/<uuid>.vcf[.gz]`, a name generated by the server. Its key is stored in
  `vcf_files.storage_key`. Deleting the VCF file, or its whole project, also removes the stored file.

### Upload size limit

Every upload is limited to `MAX_UPLOAD_BYTES` (default 512 MiB). The limit is checked while the
file is read, so a larger file gets `413` and nothing is stored. The request body is still
received by the server before the check runs, so a reverse proxy in front of the app (for
example nginx `client_max_body_size`) is the place to stop very large requests early.

### ClinVar annotation files

- Accepted extensions: `.txt` and `.tsv`, optionally `.gz`.
- Two formats are recognised from the header line:
  - **full** NCBI `variant_summary` format: `AlleleID` (or `#AlleleID`) first, at least 32 columns;
  - **simplified** 12-column format: `AlleleID, Type, Name, GeneSymbol, ClinicalSignificance,
    ReviewStatus, Assembly, Chromosome, Start, Stop, ReferenceAlleleVCF, AlternateAlleleVCF`.
- A row is a **valid entry** when it has every column, a numeric `AlleleID`, a chromosome and
  positive `Start` ≤ `Stop`. Rows without coordinates are counted as invalid. Both counts are
  returned (`entry_count`, `invalid_count`).
- The file itself is saved in file storage under `annotations/<uuid>.tsv[.gz]`, a name generated
  by the server (never the uploaded file name), and its metadata in the database.
- A full-format file whose header lacks `Chromosome`, `Start` or `Stop` is rejected with `422`.
- Uploading the same file twice stores two annotation files. No duplicate check is made.
- Deleting an annotation file, or its whole project, also removes the stored file.

### File storage

Uploaded files are kept in one of two places, chosen by `STORAGE_BACKEND`:

- `local`: a folder on disk (`UPLOAD_DIR`). In Docker Compose this is the `uploads_data` volume.
  Used by default and by the tests.
- `s3`: an Amazon S3 bucket (`S3_BUCKET`). The bucket is private (Block Public Access on),
  versioned, encrypted, and its policy refuses connections that are not HTTPS.

Both implement the same `FileStorage` interface (`save`, `read`, `delete`), so the services do
not know which one they use. S3 errors are raised as `OSError`, like disk errors. Credentials
are never in the code: boto3 finds them itself (`~/.aws` locally, the ECS task role on AWS).

A database row and its file cannot share one transaction, so the order is chosen to never leave
a row without its file: on upload the file is saved before the commit (and removed if the
commit fails); on delete the file is removed after the commit (a failure is only logged).

## Variant analysis

- **Annotate** applies every annotation file of the VCF file's project. A variant matches a
  ClinVar row of the chosen `assembly` (`GRCh37` or `GRCh38`, default `GRCh38`) on chromosome
  (`chr1` equals `1`, `chrM` equals `MT`), position, REF and ALT. The simplified format uses
  `Start` as the position, the full format `PositionVCF`.
- Each match is stored in the `annotations` table with the gene and the clinical significance.
  Running annotate again replaces the earlier annotations (no duplicates). Deleting a VCF file
  or an annotation file removes its annotations.
- Significance is stored as the ClinVar VCF writes it (`Likely_pathogenic`); the filter also
  accepts `Likely pathogenic` and rejects `na` or `-` with `422`.
- Filters: bounds are inclusive; a variant without QUAL or AF never passes a bound on it;
  a minimum above its maximum is `422`; `chrom` is exact (`chr1`, as in the file);
  `gene` and `significance` must hold on the same annotation.
- **High-risk**: `Pathogenic` or `Likely_pathogenic` only
  with QUAL ≥ `min_qual` and AF ≥ `min_af`.
- **Summary**: QUAL statistics over variants that have a QUAL; AF in ten buckets of width 0.1
  (1.0 goes in the last) plus a count of variants without AF; top 10 genes and counts per
  significance, counted by distinct variant.

### Example

```bash
curl -X POST http://localhost:8000/projects/ -H "Content-Type: application/json" -d '{"name": "Demo"}'
curl -X POST http://localhost:8000/projects/1/vcf/ -F "file=@calls.vcf.gz"
curl "http://localhost:8000/projects/1/vcf/1?limit=10"
curl -X POST http://localhost:8000/projects/1/annotation/ -F "file=@clinvar_simplified.tsv"
curl -X POST "http://localhost:8000/analysis/1/annotate?assembly=GRCh38"
curl "http://localhost:8000/analysis/1/variants?significance=Pathogenic&min_quality=30"
curl http://localhost:8000/analysis/1/summary
curl http://localhost:8000/analysis/1/high-risk-variants
```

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
by the service layer (`app.services.*`). Upload summaries include the file name and the time
taken, and each annotation run logs its ids, counts and duration. Filter values are never
logged. Set `LOG_LEVEL` to change the verbosity.

Every response has an `X-Request-ID` header, and every log line carries the same ID in
brackets. Send your own `X-Request-ID` (letters, digits, `.`, `_` and `-`, up to 64 characters)
to trace a request, or let the server generate one. Other values are replaced. If a request
fails with `500`, the response carries its request ID, so you can find the traceback in the log.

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

## Deployment on AWS

```
Internet ──► Application Load Balancer (HTTP :80)
                 │
                 ▼
             ECS Fargate task (container port 8000) ──► RDS PostgreSQL (:5432)
                 │
                 └──► S3 bucket, ECR, Parameter Store, CloudWatch Logs
```

All resources are in `eu-central-1` (Frankfurt), in the default VPC.

| Resource | Name | Purpose |
|---|---|---|
| S3 bucket | `vcf-app-teodora` | uploaded VCF and annotation files |
| RDS for PostgreSQL 17 | `vcf-app-db` (`db.t4g.micro`, database `vcfdb`) | application database |
| ECR repository | `vcf-app` | Docker images, scan on push, keeps the last 5 images |
| ECS cluster / service | `vcf-app-cluster` / `vcf-app-service` | runs 1 Fargate task (0.25 vCPU, 1 GB) |
| Application Load Balancer | `vcf-app-alb`, target group `vcf-app-tg` | public URL, health check on `GET /` |
| CloudWatch log group | `/ecs/vcf-app` | container logs, kept 1 week |
| Parameter Store | `/vcf-app/db-password` (SecureString) | database password |

### Security groups

Each layer accepts traffic only from the layer in front of it:

| Security group | Inbound |
|---|---|
| `vcf-app-alb-sg` | HTTP 80 from anywhere |
| `vcf-app-ecs-sg` | TCP 8000 from `vcf-app-alb-sg` only |
| `vcf-app-rds-sg` | PostgreSQL 5432 from `vcf-app-ecs-sg` (and the developer's IP for migrations) |

### IAM roles

| Role | Used by | Permissions |
|---|---|---|
| `ecsTaskExecutionRole` | ECS, before the app starts | pull the image, write logs, read `/vcf-app/*` parameters |
| `vcf-app-task-role` | the app code (boto3) | `vcf-app-s3-access`: list the bucket, get/put/delete its objects |
| `github-actions-deploy` | the CI/CD pipeline, via OIDC | push to `vcf-app` in ECR, register task definitions, update `vcf-app-service`, pass the two roles above to ECS |

### Configuration

The container is configured only through environment variables, so the same image runs
locally and on AWS. They are set in [`deploy/task-definition.json`](deploy/task-definition.json).
The database password is not in that file: ECS reads it from Parameter Store when the task
starts (`secrets`). The task definition contains no secrets and is kept in git.

### Docker image

The `Dockerfile` is a multi-stage build: Poetry installs the main dependencies into a virtual
environment in a builder stage, and only that environment and the app code are copied into a
clean `python:3.14-slim` image. The container runs as a non-root user, has a `HEALTHCHECK` on
`GET /`, and applies the migrations before starting uvicorn.

Building and pushing by hand (the pipeline does the same):

```bash
AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
REGISTRY=$AWS_ACCOUNT_ID.dkr.ecr.eu-central-1.amazonaws.com
aws ecr get-login-password --region eu-central-1 | docker login --username AWS --password-stdin $REGISTRY
docker build --provenance=false -t $REGISTRY/vcf-app:latest .
docker push $REGISTRY/vcf-app:latest
```

### Running locally against RDS

Put the RDS settings in a `.env.rds` file (ignored by git and Docker), then:

```bash
( set -a; source .env.rds; poetry run alembic upgrade head )   # create the tables on RDS
docker run --rm -p 8000:8000 --env-file .env.rds -v ~/.aws:/home/app/.aws:ro vcf-app
```

The parentheses run the command in a subshell, so the RDS settings do not stay in your terminal.

## CI/CD

GitHub Actions runs on every push and pull request, in four stages:
**lint** (`ruff check`), **format** (`ruff format --check`), **tests** and **deploy**.

The test stage starts a PostgreSQL service container, checks that the
migrations upgrade, downgrade and upgrade again and match the models
(`alembic check`), then runs `pytest` against that PostgreSQL database.

The deploy stage runs only on a push to `main` (a merged pull request), and only after the
other three stages pass. It:

1. signs in to AWS with OpenID Connect: GitHub issues a short-lived token, and AWS trades it
   for temporary credentials of the `github-actions-deploy` role, which only `main` of this
   repository may assume. No AWS keys are stored in GitHub;
2. builds the image and pushes it to ECR, tagged with the commit SHA and `latest`;
3. writes the new image into `deploy/task-definition.json` and registers a new revision;
4. updates `vcf-app-service` and waits until the new task is healthy. If it never becomes
   healthy, the ECS deployment circuit breaker rolls back to the previous revision.
