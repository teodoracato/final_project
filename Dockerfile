FROM python:3.14-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN pip install --no-cache-dir poetry

COPY pyproject.toml poetry.lock ./
RUN poetry config virtualenvs.create false \
    && poetry install --no-interaction --no-ansi --only main

COPY app ./app
COPY alembic.ini ./
COPY migrations ./migrations

EXPOSE 8000

# Apply database migrations first, then start the server. "exec" makes uvicorn
# the main process, so it receives the stop signal from "docker stop".
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
