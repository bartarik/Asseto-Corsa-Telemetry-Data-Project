-- Exploration queries for ACC telemetry tables

-- Quick peek
SELECT * FROM acc_samples LIMIT 20;
SELECT * FROM acc_laps LIMIT 20;
SELECT COUNT(*) FROM acc_samples;
SELECT COUNT(*) FROM acc_laps;

-- Latest data
SELECT * FROM acc_samples ORDER BY ts DESC LIMIT 20;
SELECT * FROM acc_laps ORDER BY id DESC LIMIT 20;
SELECT DISTINCT session_id FROM acc_samples ORDER BY session_id DESC LIMIT 20;

-- Schema discovery
SELECT column_name, data_type
FROM information_schema.columns
WHERE table_name = 'acc_samples'
ORDER BY ordinal_position;

SELECT column_name, data_type
FROM information_schema.columns
WHERE table_name = 'acc_laps'
ORDER BY ordinal_position;

-- Basic stats
SELECT MIN(ts), MAX(ts), COUNT(*) FROM acc_samples;

SELECT track, car_model, session_type, COUNT(*)
FROM acc_samples
GROUP BY track, car_model, session_type
ORDER BY COUNT(*) DESC;

SELECT session_id, COUNT(*) AS sample_count
FROM acc_samples
GROUP BY session_id
ORDER BY sample_count DESC
LIMIT 20;

-- Per-lap exploration
SELECT session_id, lap, AVG(speed_kmh) AS avg_speed, MAX(speed_kmh) AS max_speed
FROM acc_samples
GROUP BY session_id, lap
ORDER BY session_id, lap;

SELECT *
FROM acc_laps
WHERE is_valid_lap = true
ORDER BY lap_time_ms ASC
LIMIT 20;

SELECT session_id, COUNT(*) AS laps, MIN(lap_time_ms) AS best_ms
FROM acc_laps
GROUP BY session_id
ORDER BY laps DESC;

-- Time-window checks
SELECT *
FROM acc_samples
WHERE ts > now() - interval '5 minutes'
ORDER BY ts DESC
LIMIT 100;

SELECT date_trunc('minute', ts) AS minute, COUNT(*)
FROM acc_samples
GROUP BY 1
ORDER BY 1 DESC
LIMIT 30;

-- JSON field exploration (data jsonb)
SELECT
  data->>'session_id' AS session_id,
  data->>'lap' AS lap,
  data->>'speed_kmh' AS speed
FROM acc_samples
ORDER BY ts DESC
LIMIT 20;

SELECT
  ts,
  (data->>'total_distance_m')::double precision AS total_distance_m
FROM acc_samples
WHERE data ? 'total_distance_m'
ORDER BY ts DESC
LIMIT 50;

-- Data quality checks
SELECT
  COUNT(*) FILTER (WHERE speed_kmh IS NULL) AS speed_nulls,
  COUNT(*) FILTER (WHERE rpm IS NULL) AS rpm_nulls,
  COUNT(*) AS total
FROM acc_samples;

SELECT
  COUNT(*) FILTER (WHERE lap_time_ms IS NULL) AS lap_time_nulls,
  COUNT(*) AS total
FROM acc_laps;
