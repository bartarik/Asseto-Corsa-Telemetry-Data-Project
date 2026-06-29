-- init.sql (NEW session_id-based model)
-- ACC telemetry schema for:
--   - acc_samples (high frequency ~20Hz)
--   - acc_laps    (low frequency ~1/lap)
--
-- Key change:
--   - session_index is removed (unreliable)
--   - session_id (TEXT) is the surrogate session key
--   - lap identity is (session_id, lap)
--
-- Recommended: run this on a fresh DB.
-- If migrating, adjust with ALTER TABLE statements instead.

-- --------------------------------------------
-- ACC telemetry: slim samples (high frequency)
-- --------------------------------------------
CREATE TABLE IF NOT EXISTS acc_samples (
  id            BIGSERIAL PRIMARY KEY,

  -- time
  ts            TIMESTAMPTZ NOT NULL,          -- from "timestamp" in sample (ISO)
  ts_wall       DOUBLE PRECISION,             -- from "ts_wall"

  -- session surrogate identity
  session_id              TEXT NOT NULL,      -- generated UUID (string)
  session_started_ts_wall DOUBLE PRECISION,   -- when this session_id began

  -- context
  player_name   TEXT,
  track         TEXT,
  car_model     TEXT,
  session_type  TEXT,

  -- lap / position
  lap           INTEGER,
  sector_index  INTEGER,
  norm_pos      DOUBLE PRECISION,             -- normalized_car_position
  car_pos_m     DOUBLE PRECISION,             -- car_position_distance (meters around lap)
  track_length_m DOUBLE PRECISION,            -- track_length (meters)

  -- "fast query" numeric columns for dashboards
  position      INTEGER,
  is_valid_lap  BOOLEAN,

  -- player car world coordinates from ACC shared memory
  -- ACC commonly uses X/Y for the top-down racing line while Z can stay 0.
  world_x       DOUBLE PRECISION,
  world_y       DOUBLE PRECISION,
  world_z       DOUBLE PRECISION,

  -- driver inputs / state
  speed_kmh     DOUBLE PRECISION,
  rpm           INTEGER,
  gear          INTEGER,
  throttle      DOUBLE PRECISION,
  brake         DOUBLE PRECISION,
  clutch        DOUBLE PRECISION,
  steer_angle   DOUBLE PRECISION,

  tc_level      INTEGER,
  abs_level     INTEGER,

  pit_limiter_on BOOLEAN,
  is_in_pit_lane BOOLEAN,
  is_in_pit      BOOLEAN,

  -- dynamics
  g_force_x     DOUBLE PRECISION,
  g_force_y     DOUBLE PRECISION,
  g_force_z     DOUBLE PRECISION,

  -- live estimated track reconstruction from speed + g-force
  est_track_x       DOUBLE PRECISION,
  est_track_y       DOUBLE PRECISION,
  est_track_heading DOUBLE PRECISION,

  local_vel_x   DOUBLE PRECISION,
  local_vel_y   DOUBLE PRECISION,
  local_vel_z   DOUBLE PRECISION,

  -- lap timing
  current_lap_time_ms INTEGER,
  delta_lap_time_ms   INTEGER,

  -- fuel
  fuel_level   DOUBLE PRECISION,

  -- keep original slim JSON too (future-proof)
  data         JSONB NOT NULL
);

-- Time-series indexes
CREATE INDEX IF NOT EXISTS idx_acc_samples_ts
  ON acc_samples (ts);

CREATE INDEX IF NOT EXISTS idx_acc_samples_session_ts_wall
  ON acc_samples (session_id, ts_wall);

CREATE INDEX IF NOT EXISTS idx_acc_samples_session_lap_ts_wall
  ON acc_samples (session_id, lap, ts_wall);

-- Optional: useful for filtering by context fast
CREATE INDEX IF NOT EXISTS idx_acc_samples_ctx_ts
  ON acc_samples (player_name, track, car_model, session_type, ts);


-- --------------------------------------------
-- ACC telemetry: lap summaries (low frequency)
-- --------------------------------------------
CREATE TABLE IF NOT EXISTS acc_laps (
  id            BIGSERIAL PRIMARY KEY,
  ts_inserted   TIMESTAMPTZ NOT NULL DEFAULT now(), -- when we wrote it

  -- session surrogate identity
  session_id    TEXT NOT NULL,                -- generated UUID (string)

  -- context
  player_name   TEXT,
  track         TEXT,
  car_model     TEXT,
  session_type  TEXT,

  -- lap number inside session
  lap           INTEGER NOT NULL,

  -- timing
  lap_time_ms       INTEGER,
  lap_time_s_wall   DOUBLE PRECISION,

  -- validity / end state
  is_valid_lap      BOOLEAN,
  position_end      INTEGER,

  -- aggregated metrics
  avg_speed_kmh     DOUBLE PRECISION,
  max_speed_kmh     DOUBLE PRECISION,

  avg_rpm           DOUBLE PRECISION,
  max_rpm           INTEGER,

  avg_throttle      DOUBLE PRECISION,
  max_throttle      DOUBLE PRECISION,

  avg_brake         DOUBLE PRECISION,
  max_brake         DOUBLE PRECISION,

  mean_steer_angle  DOUBLE PRECISION,
  std_steer_angle   DOUBLE PRECISION,
  mean_abs_steer    DOUBLE PRECISION,
  max_abs_steer     DOUBLE PRECISION,

  max_lat_g         DOUBLE PRECISION,
  max_long_g        DOUBLE PRECISION,

  fuel_used         DOUBLE PRECISION,
  fuel_start        DOUBLE PRECISION,
  fuel_end          DOUBLE PRECISION,

  tyre_core_temp_fl DOUBLE PRECISION,
  tyre_core_temp_fr DOUBLE PRECISION,
  tyre_core_temp_rl DOUBLE PRECISION,
  tyre_core_temp_rr DOUBLE PRECISION,

  brake_temp_fl     DOUBLE PRECISION,
  brake_temp_fr     DOUBLE PRECISION,
  brake_temp_rl     DOUBLE PRECISION,
  brake_temp_rr     DOUBLE PRECISION,

  -- store the full lap summary as JSON too
  data         JSONB NOT NULL,

  -- avoid duplicates if sink restarts and replays
  UNIQUE (session_id, lap)
);

-- Helpful indexes
CREATE INDEX IF NOT EXISTS idx_acc_laps_session
  ON acc_laps (session_id);

CREATE INDEX IF NOT EXISTS idx_acc_laps_session_lap
  ON acc_laps (session_id, lap);

CREATE INDEX IF NOT EXISTS idx_acc_laps_lap_time
  ON acc_laps (lap_time_ms);

-- Optional: query by context quickly
CREATE INDEX IF NOT EXISTS idx_acc_laps_ctx
  ON acc_laps (player_name, track, car_model, session_type);
