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

# Install dependencies (including dev dependencies for testing) without installing the project itself yet
RUN uv sync --frozen --no-install-project

# Copy the rest of the application code into the container
COPY . .

ENV PATH="/opt/venv/bin:$PATH"

# Expose the port the FastAPI app runs on
EXPOSE 8000

# Start the application using Uvicorn
CMD ["uvicorn", "customer_support_management_api.main:app", "--host", "0.0.0.0", "--port", "8000"]