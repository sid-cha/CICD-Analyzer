FROM python:3.12-slim

WORKDIR /app

# psycopg2-binary doesn't need build-essential, but keep this minimal layer
# in case you swap in psycopg2 (non-binary) later for a smaller final image.
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ .

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
