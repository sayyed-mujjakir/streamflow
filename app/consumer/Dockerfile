FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq-dev gcc && \
    rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY consumer.py .

RUN adduser --disabled-password --gecos "" appuser
USER appuser

EXPOSE 9090

CMD ["python", "-u", "consumer.py"]
