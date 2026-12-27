# Use the project's supported Python version.
FROM python:3.13-slim

# Copy pre-built uv and uvx binaries directly from Astral's official image
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# Set the working directory inside the container
WORKDIR /app

# Prevent Python from writing pyc files and buffer stdout/stderr
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# Keep the virtual environment outside /app so the Compose source bind mount cannot hide it.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv
ENV PYTHONPATH=/app/src

# Copy dependency definition files first for optimal Docker layer caching
COPY pyproject.toml uv.lock ./

# Set INSTALL_DEV=true for local Compose; production defaults to no dev dependencies.
ARG INSTALL_DEV=false
RUN if [ "$INSTALL_DEV" = "true" ]; then \
      uv sync --frozen --no-install-project; \
    else \
      uv sync --frozen --no-dev --no-install-project; \
    fi

COPY . .

ENV PATH="/opt/venv/bin:$PATH"

EXPOSE 8000

# Use Railway's PORT and allow worker count to be configured.
CMD ["sh", "-c", "exec uvicorn customer_support_management_api.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers ${UVICORN_WORKERS:-2}"]
