# Build context is the repository root (needs both apps/api and data/).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CARBON_DATA_DIR=/srv/data
WORKDIR /srv/api

COPY apps/api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY apps/api/ .
COPY data/activity_rules.csv data/emission_factors.csv data/sample_valid.csv /srv/data/
# Recorded model answers for the demo (no spending on the model): synthetic sample bills,
# and the Q&A page's example questions. Both are checked by the test suite.
COPY data/samples/bills/ /srv/data/samples/bills/
COPY data/samples/qa/ /srv/data/samples/qa/

# Apply migrations and load reference data on start, then serve.
CMD ["sh", "-c", "alembic upgrade head && python -m app.seed && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
