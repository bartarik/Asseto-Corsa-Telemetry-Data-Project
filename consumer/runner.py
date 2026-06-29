import json
import time

from confluent_kafka import Consumer, KafkaException
from consumer.db import create_pg_conn, flush_laps, flush_samples, lap_row, sample_row
from consumer.track_estimator import TrackEstimateState

KAFKA_BOOTSTRAP = "localhost:9092"
TOPICS = ["acc_samples", "acc_laps"]
CONSUMER_GROUP = "acc_pg_sink_v3"


SAMPLES_BATCH_SIZE = 200
SAMPLES_BATCH_MAX_WAIT_S = 1.0

LAPS_BATCH_SIZE = 20
LAPS_BATCH_MAX_WAIT_S = 2.0


def remove_nuls(obj):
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


def create_consumer() -> Consumer:
    conf = {
        "bootstrap.servers": KAFKA_BOOTSTRAP,
        "group.id": CONSUMER_GROUP,
        "auto.offset.reset": "earliest",
        "enable.auto.commit": True,
    }
    consumer = Consumer(conf)
    consumer.subscribe(TOPICS)
    return consumer


def decode_payload(msg):
    return remove_nuls(json.loads(msg.value().decode("utf-8")))


def flush_due(cur, conn, sample_rows, lap_rows, now, last_samples_flush, last_laps_flush):
    if (now - last_samples_flush) >= SAMPLES_BATCH_MAX_WAIT_S and sample_rows:
        flush_samples(cur, conn, sample_rows)
        sample_rows.clear()
        last_samples_flush = now

    if (now - last_laps_flush) >= LAPS_BATCH_MAX_WAIT_S and lap_rows:
        flush_laps(cur, conn, lap_rows)
        lap_rows.clear()
        last_laps_flush = now

    return last_samples_flush, last_laps_flush


def handle_sample(payload, sample_rows, track_estimator):
    if "timestamp" not in payload:
        print("Bad sample payload (missing timestamp) - skipping")
        return False
    if "session_id" not in payload:
        print("WARN: sample missing session_id (producer not updated?)")

    try:
        track_estimator.enrich(payload)
        sample_rows.append(sample_row(payload))
        return True
    except Exception as exc:
        print(f"Bad sample payload (skipping): {exc} | keys={list(payload.keys())[:15]}")
        return False


def handle_lap(payload, lap_rows):
    if "session_id" not in payload or "lap" not in payload:
        print("Bad lap payload (missing session_id/lap) - skipping")
        return False

    try:
        lap_rows.append(lap_row(payload))
        return True
    except Exception as exc:
        print(f"Bad lap payload (skipping): {exc} | keys={list(payload.keys())[:15]}")
        return False


def main():
    consumer = create_consumer()
    conn = create_pg_conn()
    cur = conn.cursor()
    sample_rows = []
    lap_rows = []
    track_estimator = TrackEstimateState()
    last_samples_flush = time.time()
    last_laps_flush = time.time()

    print("Starting Kafka -> Postgres sink (v3: session_id-based, with estimated track x/y)...")

    try:
        while True:
            msg = consumer.poll(1.0)
            now = time.time()
            last_samples_flush, last_laps_flush = flush_due(
                cur, conn, sample_rows, lap_rows, now, last_samples_flush, last_laps_flush
            )

            if msg is None:
                continue
            if msg.error():
                print(f"Consumer error: {msg.error()}")
                continue

            topic = msg.topic()
            try:
                payload = decode_payload(msg)
            except json.JSONDecodeError as exc:
                print(f"Failed JSON decode on topic={topic}: {exc}")
                continue

            if topic == "acc_samples":
                if handle_sample(payload, sample_rows, track_estimator) and len(sample_rows) >= SAMPLES_BATCH_SIZE:
                    flush_samples(cur, conn, sample_rows)
                    sample_rows.clear()
                    last_samples_flush = now
            elif topic == "acc_laps":
                if handle_lap(payload, lap_rows) and len(lap_rows) >= LAPS_BATCH_SIZE:
                    flush_laps(cur, conn, lap_rows)
                    lap_rows.clear()
                    last_laps_flush = now

    except KeyboardInterrupt:
        print("Stopping sink...")
    except KafkaException as exc:
        print(f"Kafka exception: {exc}")
    finally:
        try:
            flush_samples(cur, conn, sample_rows)
            flush_laps(cur, conn, lap_rows)
        except Exception as exc:
            print(f"Final flush error: {exc}")

        try:
            consumer.close()
        except Exception:
            pass

        try:
            cur.close()
            conn.close()
        except Exception:
            pass
