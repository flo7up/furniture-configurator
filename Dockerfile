# The configurator as one container: the built web app served by the FastAPI backend on port 8000.
# Build: docker build -t furniture-configurator .   (or `az acr build`, see deploy/azure.md)
# Quality data (ratings, criteria edits, the spend ledger) goes to /data: mount persistent storage there.

FROM node:22-slim AS web
WORKDIR /app/web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --extra api --extra azure --no-install-project
COPY src/ src/
COPY catalog/ catalog/
COPY evals/ evals/
RUN uv sync --frozen --extra api --extra azure
COPY --from=web /app/web/dist web/dist
COPY deploy/start.sh /app/start.sh
RUN useradd --uid 1000 --create-home app && mkdir -p /data && chown app /data && chmod +x /app/start.sh
USER app
ENV PATH="/app/.venv/bin:$PATH" FC_DATA_DIR=/data FC_CRITERIA=/data/criteria.yaml
EXPOSE 8000
CMD ["/app/start.sh"]
