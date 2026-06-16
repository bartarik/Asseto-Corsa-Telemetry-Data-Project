# acc_metrics_collector.py
from __future__ import annotations

from datetime import datetime, timezone
import time
import math
import uuid
from typing import Any, Dict, Optional, Tuple

from pyaccsharedmemory import accSharedMemory


# Known track lengths in meters (extend later)
TRACK_LENGTHS = {
    "monza": 5793,
    "magione": 2057,
}


# -----------------------------
# Normalization / safe casting
# -----------------------------
def normalize_track_name(name: str) -> str:
    if not name:
        return ""
    # ACC shared memory strings may contain \x00 null bytes
    return str(name).replace("\x00", "").strip().lower()


def get_track_length(track_name: str) -> float:
    key = normalize_track_name(track_name)
    return float(TRACK_LENGTHS.get(key, 0.0))


def _safe_str(v: Any) -> str:
    if v is None:
        return ""
    try:
        return str(v).strip()
    except Exception:
        return ""


def _safe_int(v: Any, default: int = 0) -> int:
    try:
        return int(v)
    except Exception:
        return default


def _safe_float(v: Any, default: float = 0.0) -> float:
    try:
        return float(v)
    except Exception:
        return default


def wheels_to_dict(wheels, prefix: str = "") -> Dict[str, float]:
    return {
        f"{prefix}fl": _safe_float(getattr(wheels, "front_left", 0.0)),
        f"{prefix}fr": _safe_float(getattr(wheels, "front_right", 0.0)),
        f"{prefix}rl": _safe_float(getattr(wheels, "rear_left", 0.0)),
        f"{prefix}rr": _safe_float(getattr(wheels, "rear_right", 0.0)),
    }


def vector3_to_dict(vec, prefix: str = "") -> Dict[str, float]:
    return {
        f"{prefix}x": _safe_float(getattr(vec, "x", 0.0)),
        f"{prefix}y": _safe_float(getattr(vec, "y", 0.0)),
        f"{prefix}z": _safe_float(getattr(vec, "z", 0.0)),
    }


def vector3_or_zeros(vec, prefix: str) -> Dict[str, float]:
    if vec is None:
        return {f"{prefix}x": 0.0, f"{prefix}y": 0.0, f"{prefix}z": 0.0}
    return vector3_to_dict(vec, prefix)


# -----------------------------
# Build one telemetry sample
# -----------------------------
def build_sample_metrics(sm) -> Dict[str, Any]:
    phys = sm.Physics
    gra = sm.Graphics
    sta = sm.Static

    now_iso = datetime.now(timezone.utc).isoformat()
    ts_wall = time.time()

    raw_track = _safe_str(getattr(sta, "track", ""))
    track = normalize_track_name(raw_track)

    sample: Dict[str, Any] = {
        # time
        "timestamp": now_iso,
        "ts_wall": ts_wall,
        "current_time_str": _safe_str(getattr(gra, "current_time_str", "")),

        # identity-ish
        "car_model": _safe_str(getattr(sta, "car_model", "")),
        "raw_track": raw_track,
        "track": track,
        "player_name": _safe_str(getattr(sta, "player_name", "")),

        # session-ish
        "session_type": _safe_str(getattr(gra, "session_type", "")),
        "number_of_laps": _safe_int(getattr(gra, "number_of_laps", 0)),
        "number_of_sessions": _safe_int(getattr(sta, "number_of_sessions", getattr(gra, "number_of_sessions", 0))),

        # lap / position
        "lap": _safe_int(getattr(gra, "completed_lap", 0)),
        "sector_index": _safe_int(getattr(gra, "current_sector_index", 0)),
        "normalized_car_position": _safe_float(getattr(gra, "normalized_car_position", 0.0)),
        "position": _safe_int(getattr(gra, "position", 0)),
        "is_valid_lap": bool(getattr(gra, "is_valid_lap", False)),
        "distance_traveled": _safe_float(getattr(gra, "distance_traveled", 0.0)),

        # race control
        "track_status": _safe_str(getattr(gra, "track_status", "")),
        "track_grip_status": _safe_str(getattr(gra, "track_grip_status", "")),
        "flag": _safe_str(getattr(gra, "flag", "")),
        "penalty": _safe_str(getattr(gra, "penalty", "")),
        "penalty_time": _safe_float(getattr(gra, "penalty_time", 0.0)),

        # weather
        "rain_intensity": _safe_str(getattr(gra, "rain_intensity", "")),
        "rain_intensity_10min": _safe_str(getattr(gra, "rain_intensity_in_10min", "")),
        "rain_intensity_30min": _safe_str(getattr(gra, "rain_intensity_in_30min", "")),
        "wind_speed": _safe_float(getattr(gra, "wind_speed", 0.0)),
        "wind_direction": _safe_float(getattr(gra, "wind_direction", 0.0)),

        # timing
        "session_time_left": _safe_float(getattr(gra, "session_time_left", 0.0)),
        "driver_stint_time_left": _safe_int(getattr(gra, "driver_stint_time_left", 0)),
        "driver_stint_total_time_left": _safe_int(getattr(gra, "driver_stint_total_time_left", 0)),
        "gap_ahead_ms": _safe_int(getattr(gra, "gap_ahead", 0)),
        "gap_behind_ms": _safe_int(getattr(gra, "gap_behind", 0)),
    }

    # lap time info (ms)
    sample.update(
        {
            "current_lap_time_ms": _safe_int(getattr(gra, "current_time", 0)),
            "last_lap_time_ms": _safe_int(getattr(gra, "last_time", 0)),
            "best_lap_time_ms": _safe_int(getattr(gra, "best_time", 0)),
            "delta_lap_time_ms": _safe_int(getattr(gra, "delta_lap_time", 0)),
            "estimated_lap_time_ms": _safe_int(getattr(gra, "estimated_lap_time", 0)),
        }
    )

    # environment
    sample.update(
        {
            "air_temp": _safe_float(getattr(phys, "air_temp", 0.0)),
            "road_temp": _safe_float(getattr(phys, "road_temp", 0.0)),
        }
    )

    # driver inputs / car state
    sample.update(
        {
            "speed_kmh": _safe_float(getattr(phys, "speed_kmh", 0.0)),
            "rpm": _safe_int(getattr(phys, "rpm", 0)),
            "gear": _safe_int(getattr(phys, "gear", 0)),
            "throttle": _safe_float(getattr(phys, "gas", 0.0)),
            "brake": _safe_float(getattr(phys, "brake", 0.0)),
            "clutch": _safe_float(getattr(phys, "clutch", 0.0)),
            "steer_angle": _safe_float(getattr(phys, "steer_angle", 0.0)),
            "tc_physics": _safe_float(getattr(phys, "tc", 0.0)),
            "abs_physics": _safe_float(getattr(phys, "abs", 0.0)),
            "tc_level": _safe_int(getattr(gra, "tc_level", 0)),
            "abs_level": _safe_int(getattr(gra, "abs_level", 0)),
            "pit_limiter_on": bool(getattr(phys, "pit_limiter_on", False)),
            "is_in_pit_lane": bool(getattr(gra, "is_in_pit_lane", False)),
            "is_in_pit": bool(getattr(gra, "is_in_pit", False)),
            "mandatory_pit_done": bool(getattr(gra, "mandatory_pit_done", False)),
            "ignition_on": bool(getattr(phys, "ignition_on", False)),
            "starter_engine_on": bool(getattr(phys, "starter_engine_on", False)),
            "is_engine_running": bool(getattr(phys, "is_engine_running", False)),
        }
    )

    # forces & motion
    sample.update(vector3_or_zeros(getattr(phys, "g_force", None), "g_force_"))
    sample.update(vector3_or_zeros(getattr(phys, "velocity", None), "velocity_"))
    sample.update(vector3_or_zeros(getattr(phys, "local_velocity", None), "local_velocity_"))
    sample.update(
        {
            "heading": _safe_float(getattr(phys, "heading", 0.0)),
            "pitch": _safe_float(getattr(phys, "pitch", 0.0)),
            "roll": _safe_float(getattr(phys, "roll", 0.0)),
        }
    )

    # fuel / strategy
    sample.update(
        {
            "fuel_level": _safe_float(getattr(phys, "fuel", 0.0)),
            "fuel_per_lap": _safe_float(getattr(gra, "fuel_per_lap", 0.0)),
            "fuel_estimated_laps": _safe_float(getattr(gra, "fuel_estimated_laps", 0.0)),
            "max_fuel": _safe_float(getattr(sta, "max_fuel", 0.0)),
        }
    )

    # derived distances
    sample["track_length"] = get_track_length(sample["track"])
    # distance within current lap (0..track_length, wraps each lap)
    sample["lap_distance_m"] = _safe_float(sample["normalized_car_position"]) * _safe_float(sample["track_length"])
    # keep backwards-compatible field name you already used
    sample["car_position_distance"] = sample["lap_distance_m"]

    return sample


# -----------------------------
# Session / restart / pause
# -----------------------------
def session_ctx_key(s: Dict[str, Any]) -> Tuple[Any, ...]:
    """
    Use only stable-ish fields. We explicitly DO NOT use session_index.
    If any of these change, we rotate to a new session_id.
    """
    return (
        s.get("track"),
        s.get("car_model"),
        s.get("player_name"),
        s.get("session_type"),
        s.get("number_of_laps"),
    )


def detect_data_gap(prev: Dict[str, Any], cur: Dict[str, Any], gap_s: float = 3.0) -> bool:
    """
    Detect a wall-clock interruption between two samples.

    We compare `ts_wall` (real time) instead of game lap time, because the
    game clock can pause/freeze in menus. A gap larger than `gap_s` means we
    likely missed telemetry frames (alt-tab, loading, process stall, etc.).
    """
    return (cur["ts_wall"] - prev["ts_wall"]) > gap_s


def is_pause_gap(prev: Dict[str, Any], cur: Dict[str, Any], jitter_ms: int = 30) -> bool:
    """
    If wall time jumped, but game lap time did NOT advance -> this is pause/menu.
    current_lap_time_ms freezes when paused.
    """
    prev_ms = _safe_int(prev.get("current_lap_time_ms", 0))
    cur_ms = _safe_int(cur.get("current_lap_time_ms", 0))
    return abs(cur_ms - prev_ms) <= jitter_ms


def detect_restart(prev: Dict[str, Any], cur: Dict[str, Any]) -> bool:
    """
    Detect a session/game reset:
    - lap counter going backwards OR
    - lap_time jumps back without lap increment AND distance drops / pit context
    """
    prev_lap = _safe_int(prev.get("lap", 0))
    cur_lap = _safe_int(cur.get("lap", 0))

    prev_time = _safe_int(prev.get("current_lap_time_ms", 0))
    cur_time = _safe_int(cur.get("current_lap_time_ms", 0))

    prev_dist = _safe_float(prev.get("distance_traveled", 0.0))
    cur_dist = _safe_float(cur.get("distance_traveled", 0.0))

    # Strong: lap decreased
    if cur_lap < prev_lap:
        return True

    # Time jumped backwards without lap changing
    time_backwards = (cur_time + 2000 < prev_time) and (cur_lap == prev_lap)

    # Distance dropped a lot (teleport/reset)
    dist_backwards = (cur_dist + 50.0 < prev_dist)

    in_pit = bool(cur.get("is_in_pit", False)) or bool(cur.get("is_in_pit_lane", False))

    return (time_backwards and dist_backwards) or (dist_backwards and in_pit) or (time_backwards and in_pit)


class DistanceAccumulator:
    """
    Build a monotonic total distance from lap distance (wrap-aware).
    Resets per session.
    """
    def __init__(self):
        self.reset()

    def reset(self):
        self.total_m = 0.0
        self.prev_lap_m: Optional[float] = None

    def update(self, lap_m: float, track_len: float) -> float:
        lap_m = float(lap_m or 0.0)
        track_len = float(track_len or 0.0)

        if track_len <= 1.0:
            self.prev_lap_m = lap_m
            return self.total_m

        if self.prev_lap_m is None:
            self.prev_lap_m = lap_m
            return self.total_m

        delta = lap_m - self.prev_lap_m

        # wrap around start/finish
        if delta < -0.5 * track_len:
            delta += track_len

        # ignore negative noise / teleports
        if delta < 0:
            delta = 0.0
        elif delta > 0.5 * track_len:
            delta = 0.0

        self.total_m += delta
        self.prev_lap_m = lap_m
        return self.total_m


# -----------------------------
# Lap aggregation
# -----------------------------
class LapAggregator:
    def __init__(self, lap_number: int, session_id: str):
        self.lap = lap_number
        self.session_id = session_id
        self.reset()

    def reset(self):
        self.count = 0
        self.first_sample: Optional[Dict[str, Any]] = None
        self.last_sample: Optional[Dict[str, Any]] = None

        self.t_start: Optional[float] = None
        self.t_end: Optional[float] = None

        self.sum_speed = 0.0
        self.max_speed = 0.0

        self.sum_rpm = 0.0
        self.max_rpm = 0

        self.sum_throttle = 0.0
        self.max_throttle = 0.0

        self.sum_brake = 0.0
        self.max_brake = 0.0

        self.sum_steer = 0.0
        self.sum_abs_steer = 0.0
        self.max_abs_steer = 0.0
        self.sum_steer_sq = 0.0

        self.max_lat_g = 0.0
        self.max_long_g = 0.0

        self.fuel_start: Optional[float] = None
        self.fuel_end: Optional[float] = None

    def update(self, sample: Dict[str, Any]):
        self.count += 1
        if self.first_sample is None:
            self.first_sample = sample
            self.fuel_start = _safe_float(sample.get("fuel_level", 0.0))
            self.t_start = sample.get("ts_wall")

        self.last_sample = sample
        self.fuel_end = _safe_float(sample.get("fuel_level", 0.0))
        self.t_end = sample.get("ts_wall")

        speed = _safe_float(sample.get("speed_kmh", 0.0))
        rpm = _safe_int(sample.get("rpm", 0))
        thr = _safe_float(sample.get("throttle", 0.0))
        brk = _safe_float(sample.get("brake", 0.0))
        steer = _safe_float(sample.get("steer_angle", 0.0))

        lat_g = abs(_safe_float(sample.get("g_force_y", 0.0)))
        long_g = abs(_safe_float(sample.get("g_force_x", 0.0)))

        self.sum_speed += speed
        self.max_speed = max(self.max_speed, speed)

        self.sum_rpm += rpm
        self.max_rpm = max(self.max_rpm, rpm)

        self.sum_throttle += thr
        self.max_throttle = max(self.max_throttle, thr)

        self.sum_brake += brk
        self.max_brake = max(self.max_brake, brk)

        self.sum_steer += steer
        abs_steer = abs(steer)
        self.sum_abs_steer += abs_steer
        self.max_abs_steer = max(self.max_abs_steer, abs_steer)
        self.sum_steer_sq += steer * steer

        self.max_lat_g = max(self.max_lat_g, lat_g)
        self.max_long_g = max(self.max_long_g, long_g)

    def finalize(self, closing_sample: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        if self.count == 0 or self.first_sample is None or self.last_sample is None:
            return None

        avg_speed = self.sum_speed / self.count
        avg_rpm = self.sum_rpm / self.count
        avg_throttle = self.sum_throttle / self.count
        avg_brake = self.sum_brake / self.count

        mean_steer = self.sum_steer / self.count
        var_steer = (self.sum_steer_sq / self.count - mean_steer * mean_steer) if self.count > 1 else 0.0
        std_steer = math.sqrt(max(var_steer, 0.0))

        lap_time_ms: Optional[int] = None
        if closing_sample is not None:
            v = _safe_int(closing_sample.get("last_lap_time_ms", 0))
            lap_time_ms = v if v > 0 else None

        lap_time_s_wall: Optional[float] = None
        if self.t_start is not None and self.t_end is not None and self.t_end >= self.t_start:
            lap_time_s_wall = self.t_end - self.t_start

        valid_lap = bool(self.last_sample.get("is_valid_lap", False))

        fuel_used: Optional[float] = None
        if self.fuel_start is not None and self.fuel_end is not None:
            fuel_used = self.fuel_start - self.fuel_end

        return {
            "session_id": self.session_id,
            "lap": self.lap,

            "track": self.last_sample.get("track"),
            "car_model": self.last_sample.get("car_model"),
            "player_name": self.last_sample.get("player_name"),
            "session_type": self.last_sample.get("session_type"),

            "lap_time_ms": lap_time_ms,
            "lap_time_s_wall": lap_time_s_wall,

            "is_valid_lap": valid_lap,
            "position_end": self.last_sample.get("position"),

            "avg_speed_kmh": avg_speed,
            "max_speed_kmh": self.max_speed,

            "avg_rpm": avg_rpm,
            "max_rpm": self.max_rpm,

            "avg_throttle": avg_throttle,
            "max_throttle": self.max_throttle,

            "avg_brake": avg_brake,
            "max_brake": self.max_brake,

            "mean_steer_angle": mean_steer,
            "std_steer_angle": std_steer,

            "max_lat_g": self.max_lat_g,
            "max_long_g": self.max_long_g,

            "fuel_used": fuel_used,
            "fuel_start": self.fuel_start,
            "fuel_end": self.fuel_end,
        }


# -----------------------------
# Main loop
# -----------------------------
def main():
    asm = accSharedMemory()

    prev_sample: Optional[Dict[str, Any]] = None
    last_ctx: Optional[Tuple[Any, ...]] = None

    current_session_id: str = str(uuid.uuid4())
    session_started_ts_wall: float = time.time()

    last_lap: Optional[int] = None
    lap_agg: Optional[LapAggregator] = None

    dist_acc = DistanceAccumulator()

    # printing throttle
    last_print_t = 0.0
    print_interval_s = 1.0

    # skip lap 0 summary (out-lap)
    skip_lap_zero = True

    def rotate_session(reason: str, cur_sample: Dict[str, Any]):
        nonlocal current_session_id, session_started_ts_wall, last_lap, lap_agg, dist_acc

        print(f"\n=== SESSION ROTATE ({reason}) ===")
        print(f"old_session_id={current_session_id}")
        print(f"track={cur_sample.get('track')} car={cur_sample.get('car_model')} player={cur_sample.get('player_name')} type={cur_sample.get('session_type')}\n")

        # finalize current lap best-effort
        if lap_agg is not None:
            lap_summary = lap_agg.finalize(closing_sample=None)
            if lap_summary and (not skip_lap_zero or lap_summary.get("lap", 0) != 0):
                print("=== LAP SUMMARY (ON SESSION ROTATE) ===")
                for k, v in lap_summary.items():
                    print(f"{k}: {v}")
                print("======================================\n")

        current_session_id = str(uuid.uuid4())
        session_started_ts_wall = cur_sample["ts_wall"]
        last_lap = None
        lap_agg = None
        dist_acc.reset()

        print(f"new_session_id={current_session_id}")
        print("================================\n")

    try:
        while True:
            sm = asm.read_shared_memory()
            if sm is None:
                time.sleep(0.02)
                continue

            sample = build_sample_metrics(sm)

            # compute ctx (no session_index)
            ctx = session_ctx_key(sample)
            if last_ctx is None:
                last_ctx = ctx

            # Decide if we should rotate session_id
            rotate_reason: Optional[str] = None
            if ctx != last_ctx:
                rotate_reason = "CONTEXT_CHANGED"
            elif prev_sample and detect_restart(prev_sample, sample):
                rotate_reason = "RESTART_DETECTED"
            elif prev_sample and detect_data_gap(prev_sample, sample, gap_s=3.0):
                # if game time did NOT advance => pause/menu => NOT a new session
                if is_pause_gap(prev_sample, sample, jitter_ms=30):
                    rotate_reason = None
                    sample["is_paused"] = True
                else:
                    rotate_reason = "DATA_GAP"

            if rotate_reason is not None:
                rotate_session(rotate_reason, sample)
                last_ctx = ctx  # update ctx after rotation

            # stamp session fields into sample
            sample["session_id"] = current_session_id
            sample["session_started_ts_wall"] = session_started_ts_wall

            # paused flag even without big gaps
            if prev_sample and is_pause_gap(prev_sample, sample, jitter_ms=30) and (sample["ts_wall"] - prev_sample["ts_wall"] > 0.2):
                sample["is_paused"] = True
            else:
                sample["is_paused"] = False

            # total distance (monotonic across session)
            lap_m = _safe_float(sample.get("lap_distance_m", 0.0))
            track_len = _safe_float(sample.get("track_length", 0.0))
            if not sample["is_paused"]:
                sample["total_distance_m"] = dist_acc.update(lap_m, track_len)
            else:
                sample["total_distance_m"] = dist_acc.total_m

            # Lap grouping
            current_lap = _safe_int(sample.get("lap", 0))

            if last_lap is None:
                last_lap = current_lap
                lap_agg = LapAggregator(current_lap, current_session_id)

            # lap change => finalize previous lap and start new
            if current_lap != last_lap:
                if lap_agg is not None:
                    lap_summary = lap_agg.finalize(closing_sample=sample)
                    if lap_summary and (not skip_lap_zero or lap_summary.get("lap", 0) != 0):
                        print("\n=== LAP SUMMARY ===")
                        for k, v in lap_summary.items():
                            print(f"{k}: {v}")
                        print("===================\n")

                last_lap = current_lap
                lap_agg = LapAggregator(current_lap, current_session_id)

            # IMPORTANT: do not update lap aggregator while paused
            if lap_agg is not None and not sample["is_paused"]:
                lap_agg.update(sample)

            # throttled quick view
            now = sample["ts_wall"]
            if now - last_print_t >= print_interval_s:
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
                print(
                    f"DBG: lap={sample.get('lap')} cur_ms={sample.get('current_lap_time_ms')} "
                    f"dist_trav={sample.get('distance_traveled', 0.0):.1f} "
                    f"in_pit={sample.get('is_in_pit')} "
                    f"ctx={ctx}"
                )

            prev_sample = sample
            time.sleep(0.05)

    except KeyboardInterrupt:
        print("Stopping metrics collector...")

    finally:
        asm.close()


if __name__ == "__main__":
    main()
