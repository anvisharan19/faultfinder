FROM node:24-alpine AS web
WORKDIR /web
COPY web/package*.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.12-slim AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv
COPY requirements.txt ./
RUN pip install --no-cache-dir -q -r requirements.txt
COPY app ./app
COPY demo ./demo

FROM base AS test
COPY requirements-dev.txt pyproject.toml ./
RUN pip install --no-cache-dir -q -r requirements-dev.txt
COPY tests ./tests
COPY scripts ./scripts
CMD ["sh", "-c", "ruff check . && pytest -q"]

FROM base AS final
COPY scripts ./scripts
COPY --from=web /web/dist ./web/dist
USER nobody
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
