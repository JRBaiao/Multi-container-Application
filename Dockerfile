# =============================================================================
# TaskFlow — Flask application image
#
# python:3.12-slim is a multi-architecture official image, so the same
# Dockerfile builds natively on Apple Silicon (arm64) and Intel/AMD (amd64).
# =============================================================================
FROM python:3.12-slim

# Python/pip settings for containers:
#  - no .pyc files, unbuffered logs (so `docker logs` shows output immediately)
#  - no pip cache or version check (smaller image, quieter build)
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Create an unprivileged user to run the application (never run as root).
RUN groupadd --system app && useradd --system --gid app --no-create-home app

# Install dependencies first: this layer is cached until requirements.txt
# changes, which makes rebuilds after code edits much faster.
COPY requirements.txt .
RUN pip install -r requirements.txt

# Copy only the application code (see .dockerignore for what is excluded).
COPY app ./app
COPY wsgi.py .

USER app

EXPOSE 5000

# Docker marks the container "unhealthy" if /health stops returning 200.
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/health', timeout=4)" || exit 1

# Gunicorn is a production-grade WSGI server; Flask's built-in server is for
# development only. Debug mode is never enabled here.
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "2", "--threads", "2", \
     "--timeout", "30", "--access-logfile", "-", "--error-logfile", "-", "wsgi:app"]
