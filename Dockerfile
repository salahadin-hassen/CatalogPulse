# CatalogPulse: one container serving the API and the built dashboard.
# Stage 1 builds the React app; stage 2 is the Python runtime.

FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY pyproject.toml alembic.ini ./
COPY src ./src
COPY migrations ./migrations
# Editable install keeps the package next to alembic.ini and web/dist, which
# the CLI and the app locate relative to the source tree.
RUN pip install -e .
COPY --from=web /web/dist ./web/dist
RUN useradd --create-home --uid 10001 app && chown -R app /app
USER app
EXPOSE 8100
# Single process by design: runs started from the dashboard execute inside it.
CMD ["sh", "-c", "catalogpulse migrate && exec catalogpulse serve --host 0.0.0.0 --port ${PORT:-8100}"]
