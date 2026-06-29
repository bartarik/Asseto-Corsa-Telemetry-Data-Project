import json
from datetime import datetime

import psycopg2
from psycopg2.extras import execute_values

PG_DSN = "dbname=acc_dashboard_database_new user=root password=root host=localhost port=5432"

SAMPLES_INSERT_SQL = """
INSERT INTO acc_samples (
  ts, ts_wall,
  session_id, session_started_ts_wall,
  player_name, track, car_model, session_type,
  lap, sector_index, norm_pos, car_pos_m, track_length_m, position, is_valid_lap,
  speed_kmh, rpm, gear, throttle, brake, clutch, steer_angle,
  tc_level, abs_level, pit_limiter_on, is_in_pit_lane, is_in_pit,
  g_force_x, g_force_y, g_force_z,
  est_track_x, est_track_y, est_track_heading,
  local_vel_x, local_vel_y, local_vel_z,
  current_lap_time_ms, delta_lap_time_ms,
  fuel_level,
  data
) VALUES %s
"""
# world_x, world_y, world_z,


LAPS_INSERT_SQL = """
INSERT INTO acc_laps (
  session_id,
  player_name, track, car_model, session_type,
  lap,
  lap_time_ms, lap_time_s_wall, is_valid_lap, position_end,
  avg_speed_kmh, max_speed_kmh,
  avg_rpm, max_rpm,
  avg_throttle, max_throttle,
  avg_brake, max_brake,
  mean_steer_angle, std_steer_angle, mean_abs_steer, max_abs_steer,
  max_lat_g, max_long_g,
  fuel_used, fuel_start, fuel_end,
  tyre_core_temp_fl, tyre_core_temp_fr, tyre_core_temp_rl, tyre_core_temp_rr,
  brake_temp_fl, brake_temp_fr, brake_temp_rl, brake_temp_rr,
  data
) VALUES %s
ON CONFLICT (session_id, lap) DO NOTHING
"""


def create_pg_conn():
    conn = psycopg2.connect(PG_DSN)
    conn.autocommit = False
    return conn


def parse_iso_ts(value: str) -> datetime:
    return datetime.fromisoformat(value)


def sample_row(sample: dict):
    return (
        parse_iso_ts(sample["timestamp"]),
        sample.get("ts_wall"),
        sample.get("session_id"),
        sample.get("session_started_ts_wall"),
        sample.get("player_name"),
        sample.get("track"),
        sample.get("car_model"),
        sample.get("session_type"),
        sample.get("lap"),
        sample.get("sector_index"),
        sample.get("normalized_car_position"),
        sample.get("car_position_distance", sample.get("lap_distance_m")),
        sample.get("track_length"),
        sample.get("position"),
        sample.get("is_valid_lap"),
        # sample.get("world_x"),
        # sample.get("world_y"),
        # sample.get("world_z"),
        sample.get("speed_kmh"),
        sample.get("rpm"),
        sample.get("gear"),
        sample.get("throttle"),
        sample.get("brake"),
        sample.get("clutch"),
        sample.get("steer_angle"),
        sample.get("tc_level"),
        sample.get("abs_level"),
        sample.get("pit_limiter_on"),
        sample.get("is_in_pit_lane"),
        sample.get("is_in_pit"),
        sample.get("g_force_x"),
        sample.get("g_force_y"),
        sample.get("g_force_z"),
        sample.get("est_track_x"),
        sample.get("est_track_y"),
        sample.get("est_track_heading"),
        sample.get("local_velocity_x", sample.get("local_vel_x")),
        sample.get("local_velocity_y", sample.get("local_vel_y")),
        sample.get("local_velocity_z", sample.get("local_vel_z")),
        sample.get("current_lap_time_ms"),
        sample.get("delta_lap_time_ms"),
        sample.get("fuel_level"),
        json.dumps(sample, separators=(",", ":")),
    )


def lap_row(lap: dict):
    return (
        lap.get("session_id"),
        lap.get("player_name"),
        lap.get("track"),
        lap.get("car_model"),
        lap.get("session_type"),
        lap.get("lap"),
        lap.get("lap_time_ms"),
        lap.get("lap_time_s_wall"),
        lap.get("is_valid_lap"),
        lap.get("position_end"),
        lap.get("avg_speed_kmh"),
        lap.get("max_speed_kmh"),
        lap.get("avg_rpm"),
        lap.get("max_rpm"),
        lap.get("avg_throttle"),
        lap.get("max_throttle"),
        lap.get("avg_brake"),
        lap.get("max_brake"),
        lap.get("mean_steer_angle"),
        lap.get("std_steer_angle"),
        lap.get("mean_abs_steer"),
        lap.get("max_abs_steer"),
        lap.get("max_lat_g"),
        lap.get("max_long_g"),
        lap.get("fuel_used"),
        lap.get("fuel_start"),
        lap.get("fuel_end"),
        lap.get("tyre_core_temp_fl"),
        lap.get("tyre_core_temp_fr"),
        lap.get("tyre_core_temp_rl"),
        lap.get("tyre_core_temp_rr"),
        lap.get("brake_temp_fl"),
        lap.get("brake_temp_fr"),
        lap.get("brake_temp_rl"),
        lap.get("brake_temp_rr"),
        json.dumps(lap, separators=(",", ":")),
    )


def flush_samples(cur, conn, rows):
    if not rows:
        return
    execute_values(cur, SAMPLES_INSERT_SQL, rows, page_size=500)
    conn.commit()


def flush_laps(cur, conn, rows):
    if not rows:
        return
    execute_values(cur, LAPS_INSERT_SQL, rows, page_size=200)
    conn.commit()
