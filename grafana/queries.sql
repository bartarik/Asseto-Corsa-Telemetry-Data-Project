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
  car_pos_m AS distance_m,
  throttle::double precision AS throttle
FROM acc_samples
WHERE session_id = '$session_id'
  AND lap = $lap
  AND $__timeFilter(ts)
ORDER BY ts;


-- Speed
SELECT
  car_pos_m AS distance_m,
  speed_kmh::double precision AS speed_kmh
FROM acc_samples
WHERE session_id = '$session_id'
  AND lap = $lap
  AND $__timeFilter(ts)
ORDER BY ts;


-- Break
SELECT
  car_pos_m AS distance_m,
  brake::double precision AS brake
FROM acc_samples
WHERE session_id = '$session_id'
  AND lap = $lap
  AND $__timeFilter(ts)
ORDER BY ts;

-- Gear
SELECT
  car_pos_m AS distance_m,
  gear::double precision AS gear
FROM acc_samples
WHERE session_id = '$session_id'
  AND lap = $lap
  AND $__timeFilter(ts)
ORDER BY ts;

-- RPM
SELECT
  car_pos_m AS distance_m,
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

-- XY Chart panel: drift-corrected estimated track map for a completed/selected lap.
-- This matches the notebook correction: remove linear end-point drift, then close to start.
WITH points AS (
  SELECT
    id,
    est_track_x AS x,
    est_track_y AS y,
    speed_kmh,
    brake,
    throttle,
    car_pos_m AS distance_m
  FROM acc_samples
  WHERE session_id = $session_id
    AND lap = $lap
    AND est_track_x IS NOT NULL
    AND est_track_y IS NOT NULL
), corrected AS (
  SELECT
    id,
    x - (LAST_VALUE(x) OVER w - FIRST_VALUE(x) OVER w)
      * ((ROW_NUMBER() OVER w - 1)::double precision / GREATEST(COUNT(*) OVER w - 1, 1)) AS x,
    y - (LAST_VALUE(y) OVER w - FIRST_VALUE(y) OVER w)
      * ((ROW_NUMBER() OVER w - 1)::double precision / GREATEST(COUNT(*) OVER w - 1, 1)) AS y,
    speed_kmh,
    brake,
    throttle,
    distance_m
  FROM points
  WINDOW w AS (ORDER BY id ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING)
), first_point AS (
  SELECT
    (SELECT MAX(id) + 1 FROM corrected) AS id,
    x,
    y,
    speed_kmh,
    brake,
    throttle,
    distance_m
  FROM corrected
  ORDER BY id
  LIMIT 1
)
SELECT x, y, speed_kmh, brake, throttle, distance_m
FROM (
  SELECT * FROM corrected
  UNION ALL
  SELECT * FROM first_point
) closed
ORDER BY id;

-- Live-in-progress XY Chart panel: raw track map without forced closure.
-- Use this while driving; use the drift-corrected query above for completed laps.
SELECT
  est_track_x AS x,
  est_track_y AS y,
  speed_kmh,
  brake,
  throttle,
  car_pos_m AS distance_m
FROM acc_samples
WHERE session_id = $session_id
  AND lap = $live_lap
  AND est_track_x IS NOT NULL
  AND est_track_y IS NOT NULL
ORDER BY id;


