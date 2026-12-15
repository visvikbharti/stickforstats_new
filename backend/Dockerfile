# Production Dockerfile for StickForStats Backend
# Multi-stage build for optimized production image

# The base image is pinned by digest: the multi-platform index that the tag python:3.11-slim-bookworm
# pointed to on 17 Nov 2026. The Python patch release and the system libraries therefore do not
# change between builds. To move to a newer base image, replace the digest in both FROM lines.

# Stage 1: Build stage with compilation dependencies
FROM python:3.11-slim-bookworm@sha256:a83ba18aef0f865b1a4a611c2cf460fe446f2795673bbb9fe43be570439e3b39 AS builder

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Install build dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    gcc \
    g++ \
    gfortran \
    libopenblas-dev \
    liblapack-dev \
    zlib1g-dev \
    pkg-config \
    && rm -rf /var/lib/apt/lists/*

# Create virtual environment
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Install Python dependencies from the lock file: every package is pinned to one version and
# every download is checked against its hash. (requirements.in is the loose list it is compiled from.)
# pip is the one that ships in the pinned base image. It is not upgraded here: an upgrade would
# install whichever pip, setuptools and wheel are newest on the day of the build.
COPY requirements.txt .
RUN pip install --require-hashes -r requirements.txt

# Stage 2: the environment of the count models for RNA-seq counts: R with edgeR, limma and DESeq2.
# It is made from its lock (core/services/genomics/environment.linux-64.lock, the copy of
# paper/replication/case_study_4/environment.linux-64.lock), which names every package with its
# build. So nothing is solved and nothing is compiled here, and the versions are those of the
# article. The lock is for linux-64: this image is built for linux/amd64.
# The image of micromamba is pinned by digest, as the base image is.
FROM mambaorg/micromamba@sha256:e1476182cd40eb1f7c0cfae4adec9bfd78f3d7f05c61368306abfdc8939c1198 AS count-models
USER root
COPY core/services/genomics/environment.linux-64.lock /tmp/environment.linux-64.lock
RUN micromamba create --yes --prefix /opt/count-models --file /tmp/environment.linux-64.lock \
    && micromamba clean --all --yes

# Stage 3: Production image
FROM python:3.11-slim-bookworm@sha256:a83ba18aef0f865b1a4a611c2cf460fe446f2795673bbb9fe43be570439e3b39 AS production

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONFAULTHANDLER=1 \
    PATH="/opt/venv/bin:$PATH" \
    DJANGO_SETTINGS_MODULE=stickforstats.settings

# Install runtime dependencies only
RUN apt-get update && apt-get install -y --no-install-recommends \
    libopenblas0 \
    liblapack3 \
    curl \
    && rm -rf /var/lib/apt/lists/* \
    && apt-get clean

# Create non-root user for security
RUN groupadd --gid 1000 appgroup && \
    useradd --uid 1000 --gid appgroup --shell /bin/bash --create-home appuser

# Set working directory
WORKDIR /app

# Copy virtual environment from builder
COPY --from=builder /opt/venv /opt/venv

# R and the packages of the count models stand beside the application, at the path at which the
# environment was made. Rscript and R are put on the PATH, and nothing else of that environment is.
COPY --from=count-models /opt/count-models /opt/count-models
RUN ln -s /opt/count-models/bin/Rscript /usr/local/bin/Rscript && ln -s /opt/count-models/bin/R /usr/local/bin/R

# Copy application code
COPY --chown=appuser:appgroup . .

# Create necessary directories. /app/count_model_jobs is the folder of the count-model jobs, which
# the backend and the worker of the count models share as a volume: it is made here, and owned by
# the user of the application, so that the volume is writable by both.
RUN mkdir -p /app/static /app/media /app/logs /app/audit_logs /app/count_model_jobs && \
    chown -R appuser:appgroup /app

# Collect static files
RUN python manage.py collectstatic --noinput --clear 2>/dev/null || true

# Health check.
#
# This check used to be `curl -f http://localhost:8000/api/health/`, and it passed
# VACUOUSLY: that path does not exist (404), but plain HTTP is 301-redirected to
# HTTPS by Django's SECURE_SSL_REDIRECT *before routing*, and `curl -f` treats a
# 301 as success (exit 0). So the container reported "healthy" because of a
# redirect — it would have kept reporting healthy with Django 500-ing on every
# request. Verified on the live host: raw -> 301/exit 0; with the proto header ->
# 404/exit 22.
#
# The real endpoint is /api/v1/health/ (api/v1/urls.py), and it reports database
# connectivity, not just liveness. X-Forwarded-Proto tells Django this is already
# HTTPS so it routes instead of redirecting. Verified non-vacuous in the running
# container: /api/v1/health/ -> 200/exit 0, a bogus path -> 404/exit 22.
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD curl -fsS -H "X-Forwarded-Proto: https" http://localhost:8000/api/v1/health/ || exit 1

# Switch to non-root user
USER appuser

# Expose port
EXPOSE 8000

# Set labels for metadata
LABEL maintainer="StickForStats Platform Team" \
    version="1.0.0" \
    description="StickForStats Statistical Analysis Platform - Backend API"

# Default command - run with gunicorn for production
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "4", "--threads", "2", \
    "--worker-class", "gthread", "--worker-tmp-dir", "/dev/shm", \
    "--access-logfile", "-", "--error-logfile", "-", \
    "--capture-output", "--enable-stdio-inheritance", \
    "stickforstats.wsgi:application"]
