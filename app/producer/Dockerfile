FROM python:3.12-slim

WORKDIR /app

# Install dependencies first for layer caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY producer.py .

# Run as non-root user
RUN adduser --disabled-password --gecos "" appuser
USER appuser

CMD ["python", "-u", "producer.py"]
