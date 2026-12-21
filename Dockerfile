# ---------- Stage 1: builder ----------
# Installs the app's dependencies into a virtual environment with Poetry.
# Poetry itself stays in this stage and never reaches the final image.
FROM python:3.14-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    POETRY_NO_INTERACTION=1 \
    POETRY_VIRTUALENVS_IN_PROJECT=true

RUN pip install "poetry>=2.0,<3.0"

WORKDIR /app
COPY pyproject.toml poetry.lock ./
RUN poetry install --only main --no-root


# ---------- Stage 2: runtime ----------
# A clean Python image with only the ready-made virtual environment and the app code.
FROM python:3.14-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

# Run as an ordinary user, not root. uid 1000 matches the first user in WSL,
# so the ~/.aws folder mounted by docker-compose is readable in local development.
RUN useradd --uid 1000 --create-home app

WORKDIR /app
COPY --from=builder /app/.venv ./.venv
COPY app ./app
COPY alembic.ini ./
COPY migrations ./migrations
# The only folder the app writes to (local file storage); everything else stays read-only.
RUN mkdir uploads && chown app:app uploads

USER app

EXPOSE 8000

# Docker marks the container "unhealthy" when GET / stops answering.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/', timeout=3)"]

# Apply database migrations first, then start the server. "exec" makes uvicorn
# the main process, so it receives the stop signal from "docker stop" or ECS.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
