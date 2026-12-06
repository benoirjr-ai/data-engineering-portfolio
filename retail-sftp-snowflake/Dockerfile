
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install uv so dependency versions can be reproduced from uv.lock.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# Copy dependency definitions first to improve build caching.
COPY pyproject.toml uv.lock ./

# Install dependencies without installing the project package itself.
RUN uv sync --frozen --no-dev --no-install-project

# Copy the application source code.
COPY src/ ./src/

# The caller supplies the daily filename.
ENTRYPOINT ["uv", "run", "--frozen", "--no-sync", "python", "-m", "src.run_ingestion"]
