FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PMI_DATABASE_URL=sqlite:////app/data/plataforma.db \
    PMI_DATA_DIR=/app/data

WORKDIR /app
COPY pyproject.toml README.md ./
COPY app ./app
RUN pip install --no-cache-dir . \
    && useradd --create-home --uid 10001 plataforma \
    && mkdir -p /app/data/media \
    && chown -R plataforma:plataforma /app
USER plataforma

EXPOSE 8000
CMD ["python", "-m", "app.entrypoint"]
