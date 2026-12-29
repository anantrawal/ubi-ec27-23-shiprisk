FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libpq-dev curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --default-timeout=120 --retries 10 -r requirements.txt

COPY . .

# Seed users on startup, then launch uvicorn
CMD ["sh", "-c", "python db/create_tables.py && python db/seed.py && uvicorn main:app --host 0.0.0.0 --port 8000"]
