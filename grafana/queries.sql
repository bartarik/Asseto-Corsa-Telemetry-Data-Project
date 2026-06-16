-- Variables
-- On time range change
-- session_id
SELECT session_id
FROM acc_samples
GROUP BY session_id
ORDER BY MAX(ts) DESC
LIMIT 3;

-- lap
SELECT DISTINCT lap
FROM acc_samples
WHERE session_id = '$session_id'
ORDER BY lap;

-- Throttle
SELECT
  COALESCE(car_pos_m, (data::jsonb->>'lap_distance_m')::double precision) AS distance_m,
  throttle::double precision AS throttle
FROM acc_samples
WHERE session_id = '$session_id'
  AND lap = $lap
  AND $__timeFilter(ts)
ORDER BY ts;


-- Speed
SELECT
  COALESCE(car_pos_m, (data::jsonb->>'lap_distance_m')::double precision) AS distance_m,
  speed_kmh::double precision AS speed_kmh
FROM acc_samples
WHERE session_id = '$session_id'
  AND lap = $lap
  AND $__timeFilter(ts)
ORDER BY ts;


-- Break
SELECT
  COALESCE(car_pos_m, (data::jsonb->>'lap_distance_m')::double precision) AS distance_m,
  brake::double precision AS brake
FROM acc_samples
WHERE session_id = '$session_id'
  AND lap = $lap
  AND $__timeFilter(ts)
ORDER BY ts;

-- Gear
SELECT
  COALESCE(car_pos_m, (data::jsonb->>'lap_distance_m')::double precision) AS distance_m,
  gear::double precision AS gear
FROM acc_samples
WHERE session_id = '$session_id'
  AND lap = $lap
  AND $__timeFilter(ts)
ORDER BY ts;

-- RPM
SELECT
  COALESCE(car_pos_m, (data::jsonb->>'lap_distance_m')::double precision) AS distance_m,
  rpm::double precision AS rpm
FROM acc_samples
WHERE session_id = '$session_id'
  AND lap = $lap
  AND $__timeFilter(ts)
ORDER BY ts;

-- Sessions
SELECT
  session_id,
  MIN(ts) AS session_start,
  MAX(ts) AS session_end,
  COUNT(*) AS samples,
  MAX(track) AS track,
  MAX(car_model) AS car_model,
  MAX(player_name) AS player_name,
  MAX(session_type) AS session_type
FROM acc_samples
GROUP BY session_id
ORDER BY session_end DESC
LIMIT 3;


