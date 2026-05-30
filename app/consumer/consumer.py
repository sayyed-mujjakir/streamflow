"""
StreamFlow Event Consumer
Reads events from Kinesis, enriches them, writes to PostgreSQL and S3.
Designed to run as a long-lived Kubernetes worker pod.
"""

import json
import logging
import os
import time
from datetime import datetime, timezone
from typing import Any, Generator

import boto3
import psycopg2
import psycopg2.extras
import redis
from botocore.exceptions import ClientError
from prometheus_client import Counter, Histogram, start_http_server

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("streamflow.consumer")

# ── Config ────────────────────────────────────────────────────────────────────
STREAM_NAME     = os.environ["KINESIS_STREAM_NAME"]
AWS_REGION      = os.environ.get("AWS_REGION", "us-east-1")
S3_RAW_BUCKET   = os.environ["S3_RAW_BUCKET"]
DB_HOST         = os.environ["DB_HOST"]
DB_PORT         = int(os.environ.get("DB_PORT", "5432"))
DB_NAME         = os.environ["DB_NAME"]
DB_USER         = os.environ["DB_USER"]
DB_PASSWORD     = os.environ["DB_PASSWORD"]
REDIS_HOST      = os.environ["REDIS_HOST"]
REDIS_PORT      = int(os.environ.get("REDIS_PORT", "6379"))
METRICS_PORT    = int(os.environ.get("METRICS_PORT", "9090"))
POLL_INTERVAL   = float(os.environ.get("POLL_INTERVAL_SEC", "1.0"))

# ── Prometheus metrics ────────────────────────────────────────────────────────
events_processed = Counter(
    "streamflow_events_processed_total",
    "Total events processed",
    ["event_type", "status"],
)
processing_duration = Histogram(
    "streamflow_event_processing_seconds",
    "Time spent processing each event",
    buckets=[0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1.0],
)


# ── DB helpers ────────────────────────────────────────────────────────────────
def get_db_conn():
    return psycopg2.connect(
        host=DB_HOST, port=DB_PORT, dbname=DB_NAME,
        user=DB_USER, password=DB_PASSWORD,
        connect_timeout=10,
    )


def ensure_schema(conn) -> None:
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id          UUID PRIMARY KEY,
                event_type  TEXT        NOT NULL,
                user_id     TEXT        NOT NULL,
                session_id  TEXT        NOT NULL,
                occurred_at TIMESTAMPTZ NOT NULL,
                properties  JSONB,
                enriched_at TIMESTAMPTZ DEFAULT now(),
                shard_id    TEXT,
                sequence_no TEXT
            );
            CREATE INDEX IF NOT EXISTS events_user_id_idx    ON events (user_id);
            CREATE INDEX IF NOT EXISTS events_event_type_idx ON events (event_type);
            CREATE INDEX IF NOT EXISTS events_occurred_at_idx ON events (occurred_at DESC);
        """)
    conn.commit()
    logger.info("Schema ensured")


def insert_event(conn, event: dict, shard_id: str, seq: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO events
                (id, event_type, user_id, session_id, occurred_at, properties, shard_id, sequence_no)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (
                event["event_id"],
                event["event_type"],
                event["user_id"],
                event["session_id"],
                event["timestamp"],
                psycopg2.extras.Json(event.get("properties", {})),
                shard_id,
                seq,
            ),
        )
    conn.commit()


# ── Kinesis shard iterator ────────────────────────────────────────────────────
def iter_records(
    kinesis_client: Any,
    stream_name: str,
) -> Generator[tuple[dict, str, str], None, None]:
    """Infinite generator: yields (parsed_event, shard_id, sequence_number)."""
    stream_info = kinesis_client.describe_stream(StreamName=stream_name)
    shards = stream_info["StreamDescription"]["Shards"]

    iterators: dict[str, str] = {}
    for shard in shards:
        sid = shard["ShardId"]
        resp = kinesis_client.get_shard_iterator(
            StreamName=stream_name,
            ShardId=sid,
            ShardIteratorType="LATEST",
        )
        iterators[sid] = resp["ShardIterator"]

    while True:
        for shard_id, shard_iter in list(iterators.items()):
            try:
                resp = kinesis_client.get_records(ShardIterator=shard_iter, Limit=100)
                iterators[shard_id] = resp["NextShardIterator"]

                for record in resp["Records"]:
                    payload = json.loads(record["Data"])
                    yield payload, shard_id, record["SequenceNumber"]

            except ClientError as exc:
                logger.error("Kinesis shard %s error: %s", shard_id, exc)

        time.sleep(POLL_INTERVAL)


# ── Enrichment ────────────────────────────────────────────────────────────────
def enrich(event: dict, redis_client: redis.Redis) -> dict:
    """Add derived fields — session count, user tier, etc."""
    user_id = event.get("user_id", "unknown")
    session_key = f"sessions:{user_id}"

    session_count = redis_client.incr(session_key)
    redis_client.expire(session_key, 86400)  # 24h TTL

    event["enriched"] = {
        "session_count": session_count,
        "user_tier": "gold" if session_count > 10 else "standard",
        "processed_at": datetime.now(timezone.utc).isoformat(),
    }
    return event


# ── S3 archive ────────────────────────────────────────────────────────────────
def archive_to_s3(s3_client: Any, event: dict) -> None:
    ts = datetime.now(timezone.utc)
    key = (
        f"year={ts.year}/month={ts.month:02d}/day={ts.day:02d}/"
        f"{event['event_type']}/{event['event_id']}.json"
    )
    s3_client.put_object(
        Bucket=S3_RAW_BUCKET,
        Key=key,
        Body=json.dumps(event).encode(),
        ContentType="application/json",
    )


# ── Main loop ─────────────────────────────────────────────────────────────────
def run() -> None:
    start_http_server(METRICS_PORT)
    logger.info("Metrics server running on :%d", METRICS_PORT)

    kinesis = boto3.client("kinesis", region_name=AWS_REGION)
    s3      = boto3.client("s3",      region_name=AWS_REGION)
    db_conn = get_db_conn()
    r       = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)

    ensure_schema(db_conn)
    logger.info("Consumer ready — stream=%s", STREAM_NAME)

    for event, shard_id, seq in iter_records(kinesis, STREAM_NAME):
        with processing_duration.time():
            try:
                enriched = enrich(event, r)
                insert_event(db_conn, enriched, shard_id, seq)
                archive_to_s3(s3, enriched)
                events_processed.labels(
                    event_type=event.get("event_type", "unknown"),
                    status="success",
                ).inc()
            except Exception as exc:  # noqa: BLE001
                logger.exception("Failed to process event %s: %s", event.get("event_id"), exc)
                events_processed.labels(
                    event_type=event.get("event_type", "unknown"),
                    status="error",
                ).inc()
                # Re-connect on DB failure
                try:
                    db_conn = get_db_conn()
                except Exception:
                    pass


if __name__ == "__main__":
    run()
