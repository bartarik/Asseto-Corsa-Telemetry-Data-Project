from __future__ import annotations

import json
import os
from typing import Any, Dict, Optional

from confluent_kafka import Producer


KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP", "localhost:9092")
TOPIC_SAMPLES = os.getenv("ACC_TOPIC_SAMPLES", "acc_samples")
TOPIC_LAPS = os.getenv("ACC_TOPIC_LAPS", "acc_laps")

def create_producer() -> Producer:
    conf = {
        "bootstrap.servers": KAFKA_BOOTSTRAP,
        "client.id": "acc_to_kafka",
        "linger.ms": 25,  # Wait up to 25ms before sending a batch of messages
        "batch.num.messages": 10000,
        "queue.buffering.max.messages": 200000,
    }
    return Producer(conf)


def produce_retry(producer: Producer, topic: str, value: bytes, key: Optional[str] = None) -> None:
    """Produce with basic backpressure handling."""
    while True:
        try:
            producer.produce(topic, value=value, key=key)
            return
        except BufferError:
            # Local queue is full; serve delivery callbacks and wait briefly.
            producer.poll(0.25)


def remove_nuls(obj: Any) -> Any:
    """Remove NUL chars from strings inside nested dict/list structures."""
    if isinstance(obj, str):
        return obj.replace("\x00", "")
    if isinstance(obj, dict):
        return {key: remove_nuls(value) for key, value in obj.items()}
    if isinstance(obj, list):
        return [remove_nuls(value) for value in obj]
    if isinstance(obj, tuple):
        return tuple(remove_nuls(value) for value in obj)
    return obj


def json_bytes(payload: Dict[str, Any]) -> bytes:
    payload = remove_nuls(payload)
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
