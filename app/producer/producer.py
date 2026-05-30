"""
StreamFlow Event Producer
Generates synthetic user events and publishes them to Kinesis.
In production this would be replaced by real application instrumentation.
"""

import json
import logging
import os
import random
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

import boto3
from botocore.exceptions import ClientError

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("streamflow.producer")

# ── Config from environment ───────────────────────────────────────────────────
STREAM_NAME   = os.environ["KINESIS_STREAM_NAME"]
AWS_REGION    = os.environ.get("AWS_REGION", "us-east-1")
BATCH_SIZE    = int(os.environ.get("PRODUCER_BATCH_SIZE", "10"))
INTERVAL_SEC  = float(os.environ.get("PRODUCER_INTERVAL_SEC", "1.0"))


@dataclass
class Event:
    event_id:   str = field(default_factory=lambda: str(uuid.uuid4()))
    event_type: str = "page_view"
    user_id:    str = ""
    session_id: str = ""
    timestamp:  str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    properties: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps(asdict(self))


EVENT_TYPES = ["page_view", "click", "purchase", "search", "login", "logout"]
PAGES       = ["/home", "/products", "/cart", "/checkout", "/profile", "/search"]


def generate_event() -> Event:
    event_type = random.choice(EVENT_TYPES)
    props: dict[str, Any] = {"page": random.choice(PAGES)}

    if event_type == "purchase":
        props["amount"]   = round(random.uniform(5.0, 500.0), 2)
        props["currency"] = "USD"
        props["items"]    = random.randint(1, 5)
    elif event_type == "search":
        props["query"]        = random.choice(["laptop", "phone", "shoes", "book"])
        props["results_count"] = random.randint(0, 200)

    return Event(
        event_type=event_type,
        user_id=f"user_{random.randint(1, 10_000):05d}",
        session_id=str(uuid.uuid4()),
        properties=props,
    )


def put_records_batch(
    client: Any,
    stream_name: str,
    events: list[Event],
) -> dict:
    """Send a batch of events to Kinesis using PutRecords (max 500 records)."""
    records = [
        {"Data": e.to_json().encode(), "PartitionKey": e.user_id}
        for e in events
    ]
    return client.put_records(StreamName=stream_name, Records=records)


def run() -> None:
    kinesis = boto3.client("kinesis", region_name=AWS_REGION)
    logger.info(
        "Producer starting | stream=%s batch_size=%d interval=%.1fs",
        STREAM_NAME, BATCH_SIZE, INTERVAL_SEC,
    )

    total_sent   = 0
    total_failed = 0

    while True:
        try:
            batch = [generate_event() for _ in range(BATCH_SIZE)]
            response = put_records_batch(kinesis, STREAM_NAME, batch)

            failed = response.get("FailedRecordCount", 0)
            sent   = len(batch) - failed
            total_sent   += sent
            total_failed += failed

            if failed:
                logger.warning("Partial batch failure: %d/%d records failed", failed, len(batch))
            else:
                logger.info("Sent %d events (total=%d)", sent, total_sent)

        except ClientError as exc:
            logger.error("Kinesis error: %s", exc)

        time.sleep(INTERVAL_SEC)


if __name__ == "__main__":
    run()
