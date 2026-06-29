from __future__ import annotations

import time
import uuid
import os
from typing import Any, Dict, Optional, Tuple

from pyaccsharedmemory import accSharedMemory

from producer.publishing import create_producer, json_bytes, produce_retry, TOPIC_LAPS, TOPIC_SAMPLES
from producer.state import (
    DistanceAccumulator,
    LapAggregator,
    detect_data_gap,
    detect_restart,
    is_continuing_drive,
    is_pause_sample,
    session_ctx_key,
)

from producer.telemetry import build_sample_metrics, safe_float, safe_int

# Loop timing.
SLEEP_S = float(os.getenv("ACC_POLL_SLEEP_S", "0.05"))
# Optional local debug printing. Set to 0 to disable periodic sample output.
PRINT_INTERVAL_S = float(os.getenv("ACC_PRINT_INTERVAL_S", "0"))


def print_lap_summary(title: str, lap_summary: Dict[str, Any]) -> None:
    print(f"\n=== {title} ===")
    for key, value in lap_summary.items():
        print(f"{key}: {value}")
    print("===================\n")


def main():
    print("Start")
    asm = accSharedMemory()
    producer = create_producer()

    prev_sample: Optional[Dict[str, Any]] = None
    last_ctx: Optional[Tuple[Any, ...]] = None
    current_session_id = str(uuid.uuid4())
    session_started_ts_wall = time.time()
    last_lap: Optional[int] = None
    lap_agg: Optional[LapAggregator] = None
    dist_acc = DistanceAccumulator()
    last_print_t = 0.0
    skip_lap_zero = True
    print("===== ACC TO KAFKA STARTED =====")
    print(f"Initial session_id={current_session_id}")

    def publish_lap_summary(lap_summary: Dict[str, Any]) -> None:
        produce_retry(
            producer,
            TOPIC_LAPS,
            value=json_bytes(lap_summary),
            key=str(lap_summary.get("session_id") or ""),
        )
        producer.poll(0)

    def rotate_session(reason: str, cur_sample: Dict[str, Any]):
        nonlocal current_session_id, session_started_ts_wall, last_lap, lap_agg

        if PRINT_INTERVAL_S >= 0:
            print(f"\n=== SESSION ROTATE ({reason}) ===")
            print(f"old_session_id={current_session_id}")
            print(
                f"track={cur_sample.get('track')} car={cur_sample.get('car_model')} "
                f"player={cur_sample.get('player_name')} type={cur_sample.get('session_type')}\n"
            )

        if lap_agg is not None:
            lap_summary = lap_agg.finalize(closing_sample=None)
            if lap_summary and (not skip_lap_zero or lap_summary.get("lap", 0) != 0):
                publish_lap_summary(lap_summary)
                if PRINT_INTERVAL_S >= 0:
                    print_lap_summary("LAP SUMMARY (ON SESSION ROTATE)", lap_summary)

        current_session_id = str(uuid.uuid4())
        session_started_ts_wall = cur_sample["ts_wall"]
        last_lap = None
        lap_agg = None
        dist_acc.reset()

        if PRINT_INTERVAL_S >= 0:
            print(f"new_session_id={current_session_id}")
            print("================================\n")

    try:
        while True:
            sm = asm.read_shared_memory()
            if sm is None:
                time.sleep(0.02)
                continue

            sample = build_sample_metrics(sm)
            ctx = session_ctx_key(sample)
            if last_ctx is None:
                last_ctx = ctx

            paused_sample = bool(prev_sample and is_pause_sample(prev_sample, sample, jitter_ms=30))
            rotate_reason: Optional[str] = None
            if ctx != last_ctx and not paused_sample:
                if prev_sample and is_continuing_drive(prev_sample, sample):
                    sample["had_context_change"] = True
                    last_ctx = ctx
                else:
                    rotate_reason = "CONTEXT_CHANGED"
            elif prev_sample and not paused_sample and detect_restart(prev_sample, sample):
                rotate_reason = "RESTART_DETECTED"
            elif prev_sample and detect_data_gap(prev_sample, sample, gap_s=3.0):
                if paused_sample:
                    sample["is_paused"] = True
                sample["had_data_gap"] = True

            if rotate_reason is not None:
                rotate_session(rotate_reason, sample)
                last_ctx = ctx

            sample["session_id"] = current_session_id
            sample["session_started_ts_wall"] = session_started_ts_wall
            sample["is_paused"] = paused_sample

            lap_m = safe_float(sample.get("lap_distance_m", 0.0))
            track_len = safe_float(sample.get("track_length", 0.0))
            
            if sample["is_paused"]:
                sample["total_distance_m"] = dist_acc.total_m
            else:
                sample["total_distance_m"] = dist_acc.update(lap_m, track_len)

            current_lap = safe_int(sample.get("lap", 0))
            if last_lap is None:
                last_lap = current_lap
                lap_agg = LapAggregator(current_lap, current_session_id)

            if current_lap != last_lap:
                if lap_agg is not None:
                    lap_summary = lap_agg.finalize(closing_sample=sample)
                    if lap_summary and (not skip_lap_zero or lap_summary.get("lap", 0) != 0):
                        publish_lap_summary(lap_summary)
                        if PRINT_INTERVAL_S > 0:
                            print_lap_summary("LAP SUMMARY", lap_summary)

                last_lap = current_lap
                lap_agg = LapAggregator(current_lap, current_session_id)

            if lap_agg is not None and not sample["is_paused"]:
                lap_agg.update(sample)

            produce_retry(
                producer,
                TOPIC_SAMPLES,
                value=json_bytes(sample),
                key=str(sample.get("session_id") or ""),
            )
            producer.poll(0)

            if PRINT_INTERVAL_S > 0:
                now = sample["ts_wall"]
                if now - last_print_t >= PRINT_INTERVAL_S:
                    last_print_t = now
                    paused = " PAUSED" if sample.get("is_paused") else ""
                    print(
                        f"[{sample['timestamp']}] "
                        f"session_id={sample['session_id'][:8]}{paused} "
                        f"Lap {sample.get('lap')} Pos {sample.get('position')} | "
                        f"Speed {sample.get('speed_kmh', 0.0):.1f} km/h | Gear {sample.get('gear')} | "
                        f"Thr {sample.get('throttle', 0.0):.2f} Brk {sample.get('brake', 0.0):.2f} | "
                        f"Fuel {sample.get('fuel_level', 0.0):.1f} L | "
                        f"LapDist {sample.get('lap_distance_m', 0.0):.1f} m / {sample.get('track_length', 0.0):.1f} m | "
                        f"TotalDist {sample.get('total_distance_m', 0.0):.1f} m"
                    )

            prev_sample = sample
            time.sleep(SLEEP_S)

    except KeyboardInterrupt:
        if PRINT_INTERVAL_S > 0:
            print("Stopping acc_to_kafka...")
    finally:
        try:
            producer.flush(5.0)
        except Exception:
            pass
        asm.close()
