from __future__ import annotations

import math
from typing import Any, Dict, Optional, Tuple

from producer.telemetry import safe_float, safe_int


def session_ctx_key(sample: Dict[str, Any]) -> Tuple[Any, ...]:
    """Return stable fields used to decide when a session changed."""
    return (
        sample.get("track"),
        sample.get("car_model"),
        sample.get("player_name"),
        sample.get("session_type"),
    )


def detect_data_gap(prev: Dict[str, Any], cur: Dict[str, Any], gap_s: float = 3.0) -> bool:
    return (cur["ts_wall"] - prev["ts_wall"]) > gap_s


def is_pause_gap(prev: Dict[str, Any], cur: Dict[str, Any], jitter_ms: int = 30) -> bool:
    prev_ms = safe_int(prev.get("current_lap_time_ms", 0))
    cur_ms = safe_int(cur.get("current_lap_time_ms", 0))
    return abs(cur_ms - prev_ms) <= jitter_ms


def is_pause_sample(prev: Dict[str, Any], cur: Dict[str, Any], jitter_ms: int = 30, min_wall_gap_s: float = 0.2) -> bool:
    if not prev:
        return False
    wall_delta = safe_float(cur.get("ts_wall", 0.0)) - safe_float(prev.get("ts_wall", 0.0))
    if wall_delta <= min_wall_gap_s:
        return False
    if safe_int(cur.get("lap", 0)) != safe_int(prev.get("lap", 0)):
        return False
    return is_pause_gap(prev, cur, jitter_ms=jitter_ms)


def detect_restart(prev: Dict[str, Any], cur: Dict[str, Any]) -> bool:
    prev_lap = safe_int(prev.get("lap", 0))
    cur_lap = safe_int(cur.get("lap", 0))
    prev_time = safe_int(prev.get("current_lap_time_ms", 0))
    cur_time = safe_int(cur.get("current_lap_time_ms", 0))
    prev_dist = safe_float(prev.get("lap_distance_m", prev.get("car_position_distance", 0.0)))
    cur_dist = safe_float(cur.get("lap_distance_m", cur.get("car_position_distance", 0.0)))
    track_len = safe_float(cur.get("track_length", prev.get("track_length", 0.0)))

    if cur_lap < prev_lap:
        return True

    crossed_start_finish = track_len > 1.0 and prev_dist > track_len * 0.85 and cur_dist < track_len * 0.15
    if crossed_start_finish and cur_lap >= prev_lap:
        return False

    time_backwards = (cur_time + 2000 < prev_time) and (cur_lap == prev_lap)
    dist_backwards = cur_dist + 50.0 < prev_dist
    in_pit = bool(cur.get("is_in_pit", False)) or bool(cur.get("is_in_pit_lane", False))

    return (time_backwards and dist_backwards) or (dist_backwards and in_pit) or (time_backwards and in_pit)


def is_continuing_drive(prev: Dict[str, Any], cur: Dict[str, Any]) -> bool:
    """Return true when telemetry resumes from the same running drive after a gap."""
    prev_lap = safe_int(prev.get("lap", 0))
    cur_lap = safe_int(cur.get("lap", 0))
    prev_time = safe_int(prev.get("current_lap_time_ms", 0))
    cur_time = safe_int(cur.get("current_lap_time_ms", 0))
    prev_dist = safe_float(prev.get("lap_distance_m", prev.get("car_position_distance", 0.0)))
    cur_dist = safe_float(cur.get("lap_distance_m", cur.get("car_position_distance", 0.0)))
    track_len = safe_float(cur.get("track_length", 0.0))

    if cur_lap < prev_lap:
        return False
    if cur_lap > prev_lap:
        return True
    if cur_time + 2000 < prev_time:
        return False

    if track_len > 1 and prev_dist > track_len * 0.85 and cur_dist < track_len * 0.15:
        return True
    return cur_dist + 50.0 >= prev_dist


class DistanceAccumulator:
    """Build a monotonic total distance from lap distance, resetting per session."""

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
        if delta < -0.5 * track_len:
            delta += track_len

        if delta < 0 or delta > 0.5 * track_len:
            delta = 0.0

        self.total_m += delta
        self.prev_lap_m = lap_m
        return self.total_m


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
            self.fuel_start = safe_float(sample.get("fuel_level", 0.0))
            self.t_start = sample.get("ts_wall")

        self.last_sample = sample
        self.fuel_end = safe_float(sample.get("fuel_level", 0.0))
        self.t_end = sample.get("ts_wall")

        speed = safe_float(sample.get("speed_kmh", 0.0))
        rpm = safe_int(sample.get("rpm", 0))
        throttle = safe_float(sample.get("throttle", 0.0))
        brake = safe_float(sample.get("brake", 0.0))
        steer = safe_float(sample.get("steer_angle", 0.0))

        self.sum_speed += speed
        self.max_speed = max(self.max_speed, speed)
        self.sum_rpm += rpm
        self.max_rpm = max(self.max_rpm, rpm)
        self.sum_throttle += throttle
        self.max_throttle = max(self.max_throttle, throttle)
        self.sum_brake += brake
        self.max_brake = max(self.max_brake, brake)

        abs_steer = abs(steer)
        self.sum_steer += steer
        self.sum_abs_steer += abs_steer
        self.max_abs_steer = max(self.max_abs_steer, abs_steer)
        self.sum_steer_sq += steer * steer
        self.max_lat_g = max(self.max_lat_g, abs(safe_float(sample.get("g_force_y", 0.0))))
        self.max_long_g = max(self.max_long_g, abs(safe_float(sample.get("g_force_x", 0.0))))

    def finalize(self, closing_sample: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        if self.count == 0 or self.first_sample is None or self.last_sample is None:
            return None

        mean_steer = self.sum_steer / self.count
        var_steer = (self.sum_steer_sq / self.count - mean_steer * mean_steer) if self.count > 1 else 0.0
        lap_time_ms: Optional[int] = None
        if closing_sample is not None:
            value = safe_int(closing_sample.get("last_lap_time_ms", 0))
            lap_time_ms = value if value > 0 else None

        lap_time_s_wall: Optional[float] = None
        if self.t_start is not None and self.t_end is not None and self.t_end >= self.t_start:
            lap_time_s_wall = self.t_end - self.t_start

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
            "is_valid_lap": bool(self.last_sample.get("is_valid_lap", False)),
            "position_end": self.last_sample.get("position"),
            "avg_speed_kmh": self.sum_speed / self.count,
            "max_speed_kmh": self.max_speed,
            "avg_rpm": self.sum_rpm / self.count,
            "max_rpm": self.max_rpm,
            "avg_throttle": self.sum_throttle / self.count,
            "max_throttle": self.max_throttle,
            "avg_brake": self.sum_brake / self.count,
            "max_brake": self.max_brake,
            "mean_steer_angle": mean_steer,
            "std_steer_angle": math.sqrt(max(var_steer, 0.0)),
            "mean_abs_steer": self.sum_abs_steer / self.count,
            "max_abs_steer": self.max_abs_steer,
            "max_lat_g": self.max_lat_g,
            "max_long_g": self.max_long_g,
            "fuel_used": fuel_used,
            "fuel_start": self.fuel_start,
            "fuel_end": self.fuel_end,
        }
