# syntax=docker/dockerfile:1.7
FROM --platform=$BUILDPLATFORM node:22-bookworm-slim AS web
WORKDIR /src/app
COPY app/package.json app/package-lock.json ./
RUN npm ci
COPY app/ ./
RUN npm run build

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    LISTEN_HOST=0.0.0.0 \
    LISTEN_PORT=8080 \
    WEB_ROOT=/app/app/dist/web \
    DOCS_ROOT=/app/.docs \
    REGISTRY_DIR=/app/registry \
    EVAL_DIR=/app/evals

# Debian slim already has nobody at 65534. Keep that uid so the local and
# GitOps runAsUser values stay valid.
RUN getent passwd 65534 >/dev/null || useradd --system --uid 65534 --home /app --shell /usr/sbin/nologin harness
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY registry ./registry
COPY evals ./evals
COPY .docs ./.docs
COPY --from=web /src/app/dist ./app/dist
RUN pip install --no-cache-dir .
USER 65534:65534
EXPOSE 8080
ENTRYPOINT ["python", "-m", "redrover_harness"]
CMD ["control"]
