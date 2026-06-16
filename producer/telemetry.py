from __future__ import annotations

from datetime import datetime, timezone
import time
from typing import Any, Dict


TRACK_LENGTHS = {
    "monza": 5793,
}


def safe_str(value: Any) -> str:
    if value is None:
        return ""
    try:
        return str(value).strip()
    except Exception:
        return ""


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except Exception:
        return default


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return default


def vector3_to_dict(vec, prefix: str = "") -> Dict[str, float]:
    return {
        f"{prefix}x": safe_float(getattr(vec, "x", 0.0)),
        f"{prefix}y": safe_float(getattr(vec, "y", 0.0)),
        f"{prefix}z": safe_float(getattr(vec, "z", 0.0)),
    }


def vector3_or_zeros(vec, prefix: str) -> Dict[str, float]:
    if vec is None:
        return {f"{prefix}x": 0.0, f"{prefix}y": 0.0, f"{prefix}z": 0.0}
    return vector3_to_dict(vec, prefix)


def normalize_track_name(name: str) -> str:
    if not name:
        return ""
    return str(name).replace("\x00", "").strip().lower()


def get_track_length(track_name: str) -> float:
    key = normalize_track_name(track_name)
    return float(TRACK_LENGTHS.get(key, 0.0))


def build_sample_metrics(sm) -> Dict[str, Any]:
    phys = sm.Physics
    gra = sm.Graphics
    sta = sm.Static

    now_iso = datetime.now(timezone.utc).isoformat()
    ts_wall = time.time()

    raw_track = safe_str(getattr(sta, "track", ""))
    track = normalize_track_name(raw_track)

    sample: Dict[str, Any] = {
        "timestamp": now_iso,
        "ts_wall": ts_wall,
        "current_time_str": safe_str(getattr(gra, "current_time_str", "")),
        "car_model": safe_str(getattr(sta, "car_model", "")),
        "raw_track": raw_track,
        "track": track,
        "player_name": safe_str(getattr(sta, "player_name", "")),
        "session_type": safe_str(getattr(gra, "session_type", "")),
        "number_of_laps": safe_int(getattr(gra, "number_of_laps", 0)),
        "number_of_sessions": safe_int(getattr(sta, "number_of_sessions", getattr(gra, "number_of_sessions", 0))),
        "lap": safe_int(getattr(gra, "completed_lap", 0)),
        "sector_index": safe_int(getattr(gra, "current_sector_index", 0)),
        "normalized_car_position": safe_float(getattr(gra, "normalized_car_position", 0.0)),
        "position": safe_int(getattr(gra, "position", 0)),
        "is_valid_lap": bool(getattr(gra, "is_valid_lap", False)),
        "distance_traveled": safe_float(getattr(gra, "distance_traveled", 0.0)),
        "player_car_id": safe_int(getattr(gra, "player_car_id", 0)),
        "track_status": safe_str(getattr(gra, "track_status", "")),
        "track_grip_status": safe_str(getattr(gra, "track_grip_status", "")),
        "flag": safe_str(getattr(gra, "flag", "")),
        "penalty": safe_str(getattr(gra, "penalty", "")),
        "penalty_time": safe_float(getattr(gra, "penalty_time", 0.0)),
        "rain_intensity": safe_str(getattr(gra, "rain_intensity", "")),
        "rain_intensity_10min": safe_str(getattr(gra, "rain_intensity_in_10min", "")),
        "rain_intensity_30min": safe_str(getattr(gra, "rain_intensity_in_30min", "")),
        "wind_speed": safe_float(getattr(gra, "wind_speed", 0.0)),
        "wind_direction": safe_float(getattr(gra, "wind_direction", 0.0)),
        "session_time_left": safe_float(getattr(gra, "session_time_left", 0.0)),
        "driver_stint_time_left": safe_int(getattr(gra, "driver_stint_time_left", 0)),
        "driver_stint_total_time_left": safe_int(getattr(gra, "driver_stint_total_time_left", 0)),
        "gap_ahead_ms": safe_int(getattr(gra, "gap_ahead", 0)),
        "gap_behind_ms": safe_int(getattr(gra, "gap_behind", 0)),
        "current_lap_time_ms": safe_int(getattr(gra, "current_time", 0)),
        "last_lap_time_ms": safe_int(getattr(gra, "last_time", 0)),
        "best_lap_time_ms": safe_int(getattr(gra, "best_time", 0)),
        "delta_lap_time_ms": safe_int(getattr(gra, "delta_lap_time", 0)),
        "estimated_lap_time_ms": safe_int(getattr(gra, "estimated_lap_time", 0)),
        "air_temp": safe_float(getattr(phys, "air_temp", 0.0)),
        "road_temp": safe_float(getattr(phys, "road_temp", 0.0)),
        "speed_kmh": safe_float(getattr(phys, "speed_kmh", 0.0)),
        "rpm": safe_int(getattr(phys, "rpm", 0)),
        "gear": safe_int(getattr(phys, "gear", 0)),
        "throttle": safe_float(getattr(phys, "gas", 0.0)),
        "brake": safe_float(getattr(phys, "brake", 0.0)),
        "clutch": safe_float(getattr(phys, "clutch", 0.0)),
        "steer_angle": safe_float(getattr(phys, "steer_angle", 0.0)),
        "tc_physics": safe_float(getattr(phys, "tc", 0.0)),
        "abs_physics": safe_float(getattr(phys, "abs", 0.0)),
        "tc_level": safe_int(getattr(gra, "tc_level", 0)),
        "abs_level": safe_int(getattr(gra, "abs_level", 0)),
        "pit_limiter_on": bool(getattr(phys, "pit_limiter_on", False)),
        "is_in_pit_lane": bool(getattr(gra, "is_in_pit_lane", False)),
        "is_in_pit": bool(getattr(gra, "is_in_pit", False)),
        "mandatory_pit_done": bool(getattr(gra, "mandatory_pit_done", False)),
        "ignition_on": bool(getattr(phys, "ignition_on", False)),
        "starter_engine_on": bool(getattr(phys, "starter_engine_on", False)),
        "is_engine_running": bool(getattr(phys, "is_engine_running", False)),
    }

    sample.update(vector3_or_zeros(getattr(phys, "g_force", None), "g_force_"))
    sample.update(vector3_or_zeros(getattr(phys, "velocity", None), "velocity_"))
    sample.update(vector3_or_zeros(getattr(phys, "local_velocity", None), "local_velocity_"))
    # sample.update(player_world_position(gra))
    sample.update(
        {
            "heading": safe_float(getattr(phys, "heading", 0.0)),
            "pitch": safe_float(getattr(phys, "pitch", 0.0)),
            "roll": safe_float(getattr(phys, "roll", 0.0)),
            "fuel_level": safe_float(getattr(phys, "fuel", 0.0)),
            "fuel_per_lap": safe_float(getattr(gra, "fuel_per_lap", 0.0)),
            "fuel_estimated_laps": safe_float(getattr(gra, "fuel_estimated_laps", 0.0)),
            "max_fuel": safe_float(getattr(sta, "max_fuel", 0.0)),
        }
    )

    sample["track_length"] = get_track_length(sample["track"])
    sample["lap_distance_m"] = safe_float(sample["normalized_car_position"]) * safe_float(sample["track_length"])
    sample["car_position_distance"] = sample["lap_distance_m"]

    return sample


# Used to extract world coordinates. Not sampled currently.
def player_world_position(gra) -> Dict[str, float | None]:
    coords = getattr(gra, "car_coordinates", None) or []
    player_id = safe_int(getattr(gra, "player_car_id", 0), 0)
    car_ids = list(getattr(gra, "car_id", None) or [])
    coord = None

    # ACC exposes player_car_id as a car id. Prefer matching it through car_id[].
    if player_id in car_ids:
        coord_index = car_ids.index(player_id)
        if 0 <= coord_index < len(coords):
            coord = coords[coord_index]
    elif 0 <= player_id < len(coords):
        coord = coords[player_id]
    elif coords:
        coord = coords[0]

    if coord is not None and all(abs(safe_float(getattr(coord, axis, 0.0))) < 0.0001 for axis in ("x", "y", "z")):
        coord = next(
            (
                candidate for candidate in coords
                if any(abs(safe_float(getattr(candidate, axis, 0.0))) > 0.0001 for axis in ("x", "y", "z"))
            ),
            coord,
        )

    if coord is None:
        return {"world_x": None, "world_y": None, "world_z": None}
    return {
        "world_x": safe_float(getattr(coord, "x", 0.0)),
        "world_y": safe_float(getattr(coord, "y", 0.0)),
        "world_z": safe_float(getattr(coord, "z", 0.0)),
    }