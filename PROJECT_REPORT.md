# ACC Telemetry Project Report

## 1. Project Overview

This project implements a local telemetry pipeline for Assetto Corsa Competizione (ACC). It reads live telemetry from ACC shared memory, publishes structured events to Kafka, consumes those events into PostgreSQL, and exposes the stored data for Grafana dashboards, SQL analysis, and notebook exploration.

The main goal is to create a reliable near real-time telemetry system that can be used for driving analysis. The system captures high-frequency car samples and lower-frequency lap summaries. The design separates live data collection, message transport, storage, and visualization.

Primary objectives:

- Collect live ACC telemetry at a practical dashboard rate.
- Preserve both raw payloads and typed database columns.
- Support per-session and per-lap analysis.
- Keep ingestion resilient to game pauses, restarts, and short data gaps.
- Use Kafka as a buffer between data collection and database writes.
- Use PostgreSQL as the durable analytical store.
- Use Grafana and SQL for visualization and exploration.

## 2. End-to-End Architecture

The current data flow is:

```text
Assetto Corsa Competizione
        |
        | ACC shared memory
        v
Python producer package
        |
        | Kafka topics: acc_samples, acc_laps
        v
Kafka broker
        |
        | Python consumer package
        v
PostgreSQL
        |
        v
Grafana / pgAdmin / SQL / notebooks
```

The runtime roles are:

| Component | Role |
|---|---|
| ACC game process | Writes telemetry into shared memory blocks |
| `producer/` | Reads shared memory, normalizes telemetry, detects sessions, publishes Kafka messages |
| Kafka | Buffers and transports telemetry events between producer and consumer |
| `consumer/` | Reads Kafka messages and writes them to PostgreSQL in batches |
| PostgreSQL | Stores high-frequency samples and lap summaries |
| Grafana | Visualizes driving traces and session summaries |
| pgAdmin / SQL | Database inspection and ad hoc analysis |

Architecture diagram:

![ACC Telemetry Pipeline Overview](docs/images/architecture-overview.png)

## 3. Producer

The producer is responsible for collecting data from ACC and publishing it to Kafka. It is implemented as the `producer/` package.

### 3.1 Producer Files

| File | Responsibility |
|---|---|
| `producer/main.py` | Entrypoint. Imports and runs `producer.runner.main`. Also supports direct script execution. |
| `producer/runner.py` | Main loop. Reads shared memory, builds samples, handles sessions, updates lap aggregation, publishes samples and laps. |
| `producer/telemetry.py` | Converts ACC shared-memory objects into normalized telemetry dictionaries. Contains safe conversions, vector helpers, track helpers, and `build_sample_metrics`. |
| `producer/state.py` | Runtime state logic. Contains session detection, pause/restart detection, `DistanceAccumulator`, and `LapAggregator`. |
| `producer/publishing.py` | Kafka publishing and JSON serialization. Creates Kafka producer, handles backpressure, removes NUL characters, encodes JSON bytes. |

This structure keeps the infinite runtime loop readable. Field extraction is kept in `telemetry.py`, stateful driving/session logic is kept in `state.py`, and transport-specific logic is kept in `publishing.py`.

### 3.2 Producer Runtime Configuration

Producer settings are currently read in `producer/runner.py` and `producer/publishing.py`.

Environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `KAFKA_BOOTSTRAP` | `localhost:9092` | Kafka broker endpoint used by the producer |
| `ACC_TOPIC_SAMPLES` | `acc_samples` | Kafka topic for high-frequency telemetry samples |
| `ACC_TOPIC_LAPS` | `acc_laps` | Kafka topic for per-lap summary events |
| `ACC_POLL_SLEEP_S` | `0.05` | Producer loop sleep time, approximately 20 Hz |
| `ACC_PRINT_INTERVAL_S` | `0` | Optional debug print interval, disabled by default |

`ACC_POLL_SLEEP_S=0.05` is a practical choice because it produces about 20 samples per second. This is detailed enough for driver inputs, speed traces, braking zones, throttle application, and lap analysis, while keeping Kafka and PostgreSQL load low enough for a local development machine.

### 3.3 Reading ACC Shared Memory

The producer uses `pyaccsharedmemory`:

```python
from pyaccsharedmemory import accSharedMemory

asm = accSharedMemory()
sm = asm.read_shared_memory()
```

ACC exposes telemetry through operating-system shared memory. The Python library maps those shared-memory blocks into the producer process and returns a snapshot object with three major sections:

| Shared-memory block | Data category |
|---|---|
| `sm.Physics` | Fast-changing vehicle dynamics, driver inputs, speed, RPM, fuel, g-force, velocity |
| `sm.Graphics` | Lap timing, session state, race position, pit state, weather, flags, car coordinates |
| `sm.Static` | Stable metadata such as track, car model, player name, max fuel |

The producer actively samples shared memory in a loop. The game does not push messages to the script. The loop rate is controlled by `ACC_POLL_SLEEP_S`.

If ACC is not running or shared memory is unavailable, `read_shared_memory()` can return `None`. The producer handles this by sleeping briefly and trying again.

### 3.4 Telemetry Sample Construction

`producer/runner.py` calls `build_sample_metrics(sm)` from `producer/telemetry.py`.

The function reads values from `Physics`, `Graphics`, and `Static`, then builds one normalized Python dictionary. The payload includes:

| Category | Example fields |
|---|---|
| Time | `timestamp`, `ts_wall`, `current_time_str` |
| Identity/context | `car_model`, `track`, `raw_track`, `player_name`, `session_type` |
| Lap/position | `lap`, `sector_index`, `normalized_car_position`, `position`, `is_valid_lap` |
| Race control | `track_status`, `track_grip_status`, `flag`, `penalty`, `penalty_time` |
| Weather | `rain_intensity`, `wind_speed`, `wind_direction` |
| Timing | `current_lap_time_ms`, `last_lap_time_ms`, `best_lap_time_ms`, `delta_lap_time_ms` |
| Driver input/car state | `speed_kmh`, `rpm`, `gear`, `throttle`, `brake`, `clutch`, `steer_angle` |
| Assists/pit state | `tc_level`, `abs_level`, `pit_limiter_on`, `is_in_pit_lane`, `is_in_pit` |
| Motion | `g_force_x/y/z`, `velocity_x/y/z`, `local_velocity_x/y/z`, `heading`, `pitch`, `roll` |
| Fuel | `fuel_level`, `fuel_per_lap`, `fuel_estimated_laps`, `max_fuel` |
| Derived distance | `track_length`, `lap_distance_m`, `car_position_distance` |

Safe conversion helpers such as `safe_int`, `safe_float`, and `safe_str` are used so missing or malformed shared-memory values do not crash the producer.

Strings from ACC shared memory can contain NUL characters because the game often uses fixed-size string buffers. Before Kafka serialization, `producer/publishing.py` recursively removes NUL characters from strings.

### 3.5 Derived Distance Fields

The producer derives distance fields so dashboards can plot driving traces by track position instead of only by time.

Important fields:

| Field | Meaning |
|---|---|
| `track` | Normalized lower-case track name |
| `track_length` | Known track length in meters, currently `monza = 5793` |
| `lap_distance_m` | `normalized_car_position * track_length` |
| `car_position_distance` | Compatibility alias for `lap_distance_m` |
| `total_distance_m` | Monotonic distance across the current generated session |

`DistanceAccumulator` in `producer/state.py` builds `total_distance_m`. It is wrap-aware, so when lap distance moves from near the track length back to zero at the start/finish line, it treats that as forward progress. It also ignores negative noise and very large jumps that look like teleports or resets.

### 3.6 Session Detection

The project does not rely on ACC `session_index` as the primary session key. Instead, the producer generates a UUID `session_id` when it starts and rotates it when the logical session appears to change.

The stable session context is:

```text
track
car_model
player_name
session_type
number_of_laps
```

Session rotation happens when:

- The stable context changes.
- A restart is detected from lap/time/distance rollback patterns.
- A data gap larger than the threshold occurs and it is not classified as a pause.

Pause detection is important because ACC can freeze lap time while wall-clock time continues. The producer compares wall-clock movement with in-game lap timer movement. If wall time advanced but lap time did not, the sample can be marked as paused. While paused, lap aggregation and distance accumulation do not advance.

Why generated `session_id` is used:

- It gives a stable surrogate key for grouping samples and lap summaries.
- It avoids mixing data after restarts or context changes.
- It is used as the Kafka message key.
- It supports PostgreSQL lap deduplication through `UNIQUE (session_id, lap)`.

### 3.7 Lap Aggregation

`LapAggregator` in `producer/state.py` collects samples for the current lap. When the lap number changes, the previous lap is finalized and published to the `acc_laps` topic.

Lap summary metrics include:

- Lap number and session context.
- Official lap time from ACC when available.
- Wall-clock lap duration.
- Valid lap flag and end position.
- Average and maximum speed.
- Average and maximum RPM.
- Average and maximum throttle.
- Average and maximum brake.
- Mean steering angle and steering standard deviation.
- Mean and maximum absolute steering.
- Maximum lateral and longitudinal g-force.
- Fuel at start, fuel at end, and fuel used.

Lap `0` is skipped by default. In ACC telemetry, lap `0` is often an out-lap, pit-lane fragment, menu/startup data, or otherwise not a clean completed lap.

### 3.8 Kafka Publishing From Producer

Kafka publishing is handled by `producer/publishing.py`.

The producer publishes:

| Topic | Message type | Frequency |
|---|---|---|
| `acc_samples` | One telemetry sample | Around 20 Hz by default |
| `acc_laps` | One lap summary | Once per lap change or best-effort on session rotation |

Both message types use `session_id` as the Kafka key. With the current single-partition topic setup, all messages are in one partition anyway. Using `session_id` as the key is still a good design because it keeps the system future-proof if topics are later increased to multiple partitions.

Current Kafka producer configuration:

```python
conf = {
    "bootstrap.servers": KAFKA_BOOTSTRAP,
    "client.id": "acc_to_kafka",
    "linger.ms": 25,
    "batch.num.messages": 10000,
    "queue.buffering.max.messages": 200000,
}
```

Technical meaning:

| Parameter | Meaning | Reason in this project |
|---|---|---|
| `bootstrap.servers` | Initial broker address | Connects producer to local Kafka at `localhost:9092` |
| `client.id` | Human-readable producer name | Useful in logs and diagnostics |
| `linger.ms=25` | Wait up to 25 ms before sending a batch | Allows small batching without meaningful dashboard delay |
| `batch.num.messages=10000` | Upper message count per batch | High ceiling; normally not reached at 20 Hz |
| `queue.buffering.max.messages=200000` | Max unsent local queue messages | Large buffer that prevents short broker interruptions from immediately failing the producer |

At 20 Hz, the producer creates about 20 messages per second for samples. Because `linger.ms` is only 25 ms, Kafka usually sends quickly and does not wait for 10000 messages. The large queue size is conservative and can absorb backlog, but it can also hide Kafka availability issues for longer than necessary.

Backpressure behavior:

```python
def produce_retry(producer, topic, value, key=None):
    while True:
        try:
            producer.produce(topic, value=value, key=key)
            return
        except BufferError:
            producer.poll(0.25)
```

`produce()` enqueues messages into the local Kafka producer queue. It does not synchronously send every message over the network. `poll()` gives kafka time to process delivery callbacks and drain the queue. On shutdown, `producer.flush(5.0)` attempts to deliver remaining queued messages.

## 4. Consumer Package

The consumer is responsible for reading Kafka topics and writing records to PostgreSQL. It is implemented as the `consumer/` package.

### 5.1 Consumer Files

| File | Responsibility |
|---|---|
| `consumer/sink.py` | Entrypoint. Imports and runs `consumer.runner.main`. Supports direct script execution. |
| `consumer/runner.py` | Kafka consumer loop, message decoding, topic routing, validation, batching, timed flush, shutdown cleanup. |
| `consumer/db.py` | PostgreSQL DSN, SQL insert statements, row mapping, database connection, batch flush functions. |

This compact structure keeps the loop separate from the large SQL statements and row mapping logic.

### 5.2 Consumer Runtime Configuration

Consumer constants are currently defined directly in `consumer/runner.py` and `consumer/db.py`.

| Setting | Current value | Meaning |
|---|---|---|
| `KAFKA_BOOTSTRAP` | `localhost:9092` | Kafka broker endpoint |
| `TOPICS` | `['acc_samples', 'acc_laps']` | Topics consumed by the sink |
| `CONSUMER_GROUP` | `acc_pg_sink_v3` | Kafka consumer group id |
| `PG_DSN` | `dbname=acc_dashboard_database_new user=root password=root host=localhost port=5432` | PostgreSQL connection string |
| `SAMPLES_BATCH_SIZE` | `200` | Max sample rows before size-based flush |
| `SAMPLES_BATCH_MAX_WAIT_S` | `1.0` | Max seconds before sample time-based flush |
| `LAPS_BATCH_SIZE` | `20` | Max lap rows before size-based flush |
| `LAPS_BATCH_MAX_WAIT_S` | `2.0` | Max seconds before lap time-based flush |

The consumer uses `confluent_kafka.Consumer` with:

```python
conf = {
    "bootstrap.servers": KAFKA_BOOTSTRAP,
    "group.id": CONSUMER_GROUP,
    "auto.offset.reset": "earliest",
    "enable.auto.commit": True,
}
```

`auto.offset.reset=earliest` means a new consumer group starts reading from the earliest retained messages. Existing consumer groups continue from committed offsets.

`enable.auto.commit=True` keeps the consumer implementation simple. It is practical for this local project, but it is less strict than a manual commit design where offsets are committed only after a database transaction succeeds.

### 5.3 Consumer Loop

The consumer loop does the following:

1. Poll Kafka with `consumer.poll(1.0)`.
2. Check whether buffered rows need time-based flushing.
3. Decode JSON payloads from Kafka messages.
4. Remove NUL characters from nested strings.
5. Route by topic name.
6. Validate the minimum required fields.
7. Convert payloads into PostgreSQL row tuples.
8. Flush rows when size thresholds are reached.
9. Flush remaining rows during shutdown.

Topic routing:

| Topic | Required fields | Row mapper | Flush target |
|---|---|---|---|
| `acc_samples` | `timestamp` | `sample_row` | `acc_samples` table |
| `acc_laps` | `session_id`, `lap` | `lap_row` | `acc_laps` table |

### 5.4 PostgreSQL Batch Writes

The consumer uses `psycopg2.extras.execute_values` for efficient multi-row inserts:

```python
execute_values(cur, SAMPLES_INSERT_SQL, rows, page_size=500)
conn.commit()
```

The database connection uses `autocommit = False`, so each flush is committed as a batch transaction.

Sample flush policy:

```text
flush at 200 rows OR after 1.0 second
```

Lap flush policy:

```text
flush at 20 rows OR after 2.0 seconds
```

At the default 20 Hz sample rate, 200 samples would take about 10 seconds to accumulate. The 1-second timer is therefore the normal path during live driving, keeping dashboard latency low.

### 5.5 Insert Mapping Notes

`consumer/db.py` maps telemetry payloads into typed PostgreSQL columns and also stores the full payload as compact JSON in the `data` column.

For samples:

- `timestamp` is parsed into PostgreSQL `TIMESTAMPTZ` column `ts`.
- `normalized_car_position` maps to `norm_pos`.
- `car_position_distance` maps to `car_pos_m`, with fallback to `lap_distance_m`.
- `track_length` maps to `track_length_m`.
- `local_velocity_x/y/z` maps to `local_vel_x/y/z`.
- Full sample payload is stored in `data`.

The database schema contains `world_x`, `world_y`, and `world_z` columns. The producer creates those fields in the payload. The current consumer SQL does not explicitly insert those columns, so the values remain available in `data` and the explicit typed columns remain `NULL` unless the insert mapping is extended.

For laps:

- Context fields map directly from the lap summary.
- Aggregate metrics map to typed columns.
- Full lap summary is stored in `data`.

`acc_laps` uses:

```sql
ON CONFLICT (session_id, lap) DO NOTHING
```

This prevents duplicate lap summary rows if the consumer restarts and replays Kafka messages.

## 6. Kafka Design and Setup

Kafka is used as the transport layer between live telemetry collection and durable database writes.

### 6.1 Why Kafka Is Used

Kafka provides a durable buffer and decouples the producer from the database sink.

Benefits:

- The producer does not write directly to PostgreSQL during the real-time telemetry loop.
- The consumer can be restarted independently from the producer.
- Kafka offsets allow replay for a new consumer group.
- Separate topics make high-frequency samples and low-frequency lap summaries easier to manage.
- The design can be extended later with additional consumers, such as a live WebSocket API or an analytics service.

### 6.2 Kafka Topics

The project uses two topics:

| Topic | Purpose | Message volume |
|---|---|---|
| `acc_samples` | High-frequency telemetry snapshots | Around 20 messages per second |
| `acc_laps` | Per-lap aggregate summaries | Around one message per completed lap |

The topics are created by the `kafka-init-topics` container in `docker-compose.yml`:

```bash
kafka-topics --bootstrap-server kafka:29092 --create --if-not-exists --topic acc_laps --partitions 1 --replication-factor 1
kafka-topics --bootstrap-server kafka:29092 --create --if-not-exists --topic acc_samples --partitions 1 --replication-factor 1
```

Both topics use one partition and replication factor one.

One partition is appropriate for the local version of this project because there is a single producer and single consumer. It also preserves simple ordering within each topic. Replication factor one is required because the Docker Compose setup runs only one Kafka broker.

### 6.3 Kafka Keys and Ordering

The producer uses `session_id` as the Kafka message key for both samples and lap summaries.

In Kafka, a key controls partition selection when a topic has multiple partitions. With one partition, all records go to the same partition. Using `session_id` is still a good design choice because if more partitions are added later, records for the same session will tend to stay in the same partition.

This is useful for ordering and for future scaling.

### 6.4 Consumer Group

The sink uses consumer group:

```text
acc_pg_sink_v3
```

Kafka tracks offsets per consumer group. This means:

- Restarting the same sink group continues near the last committed offset.
- Creating a new group can replay old topic data from the beginning because `auto.offset.reset=earliest`.
- Consumer group identity is part of the ingestion behavior, not just a label.

### 6.5 Kafka Delivery Semantics in This Project

The project is practical and local-development oriented.

Producer side:

- `produce()` enqueues messages locally.
- `poll()` is called to serve callbacks and move messages through librdkafka.
- `flush(5.0)` is called on shutdown.

Consumer side:

- `enable.auto.commit=True` means offsets can be committed automatically.
- Database writes happen in batches.
- `acc_laps` is protected from duplicates by `UNIQUE (session_id, lap)`.
- `acc_samples` currently has no unique event key, so replaying sample messages can insert duplicates.

For a stricter production design, the consumer could disable auto-commit and commit Kafka offsets only after a successful PostgreSQL transaction.

## 7. Docker Compose Infrastructure

The infrastructure is defined in `docker-compose.yml` and contains:

| Service | Purpose | Exposed port |
|---|---|---|
| `kafka` | Kafka broker and KRaft controller | `9092` |
| `kafka-init-topics` | One-shot topic creation job | none |
| `pgdatabase` | PostgreSQL database | `5432` |
| `pgadmin` | Browser-based PostgreSQL admin UI | `8080` |
| `grafana` | Dashboard UI | `3000` |

Start services:

```powershell
docker compose up -d
```

Stop services without deleting data:

```powershell
docker compose down
```

Stop services and delete persisted volumes:

```powershell
docker compose down -v
```

### 7.1 Kafka Container

Kafka image:

```text
confluentinc/cp-kafka:7.8.3
```

The project uses Kafka in KRaft mode. KRaft means Kafka manages metadata internally and no ZooKeeper container is needed.

Important KRaft settings:

| Setting | Meaning |
|---|---|
| `KAFKA_KRAFT_MODE=true` | Enables KRaft mode |
| `CLUSTER_ID` | Kafka cluster identifier for metadata storage |
| `KAFKA_NODE_ID=1` | Numeric node id of this Kafka process |
| `KAFKA_PROCESS_ROLES=broker,controller` | Single container acts as broker and controller |
| `KAFKA_CONTROLLER_QUORUM_VOTERS=1@kafka:9093` | Controller quorum endpoint for the single node |

Kafka data is stored in the Docker named volume:

```text
kafka_kraft
```

Inside the container, Kafka stores logs in:

```text
/var/lib/kafka/data
```

### 7.2 Kafka Listener Configuration

The listener configuration is one of the most important parts of the Kafka Docker setup.

```yaml
KAFKA_LISTENERS: "PLAINTEXT://0.0.0.0:29092,PLAINTEXT_HOST://0.0.0.0:9092,CONTROLLER://0.0.0.0:9093"
KAFKA_ADVERTISED_LISTENERS: "PLAINTEXT://kafka:29092,PLAINTEXT_HOST://localhost:9092"
KAFKA_LISTENER_SECURITY_PROTOCOL_MAP: "PLAINTEXT:PLAINTEXT,PLAINTEXT_HOST:PLAINTEXT,CONTROLLER:PLAINTEXT"
KAFKA_INTER_BROKER_LISTENER_NAME: "PLAINTEXT"
KAFKA_CONTROLLER_LISTENER_NAMES: "CONTROLLER"
```

The project needs two client-facing listener addresses because there are two networking contexts.

| Listener | Address | Used by |
|---|---|---|
| `PLAINTEXT` | `kafka:29092` | Other Docker containers on the Compose network |
| `PLAINTEXT_HOST` | `localhost:9092` | Python producer and consumer running on the host machine |
| `CONTROLLER` | `kafka:9093` internally | Kafka KRaft controller traffic |

The host port mapping is:

```yaml
ports:
  - "9092:9092"
```

This is why the Python code uses:

```text
localhost:9092
```

The topic initialization container uses:

```text
kafka:29092
```

because it runs inside the Docker Compose network.

### 7.3 Kafka Topic Initialization Container

The `kafka-init-topics` service is a one-shot setup container. It waits for Kafka to become ready and then creates the topics if they do not already exist.

Readiness check:

```bash
cub kafka-ready -b kafka:29092 1 40
```

Topic creation:

```bash
kafka-topics --bootstrap-server kafka:29092 --create --if-not-exists --topic acc_laps --partitions 1 --replication-factor 1
kafka-topics --bootstrap-server kafka:29092 --create --if-not-exists --topic acc_samples --partitions 1 --replication-factor 1
```

Using `--if-not-exists` makes the command safe to run multiple times.

### 7.4 PostgreSQL Container

PostgreSQL image:

```text
postgres:13
```

Database configuration:

```text
POSTGRES_USER=root
POSTGRES_PASSWORD=root
POSTGRES_DB=acc_dashboard_database_new
```

Host connection string used by the Python consumer:

```text
dbname=acc_dashboard_database_new user=root password=root host=localhost port=5432
```

The database schema is mounted into the container:

```yaml
./postgres/init.sql:/docker-entrypoint-initdb.d/init.sql:ro
```

PostgreSQL runs initialization scripts only when the data directory is first created. If the `pgdata` volume already exists, changes to `postgres/init.sql` will not automatically apply.

To recreate the database from the current schema:

```powershell
docker compose down -v
docker compose up -d
```

Warning: this deletes persisted PostgreSQL, Kafka, Grafana, and pgAdmin volume data.

### 7.5 pgAdmin Container

pgAdmin is exposed at:

```text
http://localhost:8080
```

Login:

```text
email: admin@admin.com
password: root
```

When connecting pgAdmin to PostgreSQL from inside Docker, use:

```text
host: pgdatabase
port: 5432
database: acc_dashboard_database_new
user: root
password: root
```

### 7.6 Grafana Container

Grafana is exposed at:

```text
http://localhost:3000
```

Login:

```text
username: admin
password: admin
```

Grafana should connect to PostgreSQL using the Docker service name:

```text
host: pgdatabase:5432
database: acc_dashboard_database_new
user: root
password: root
TLS/SSL mode: disable
```

Grafana query examples are maintained in `grafana/queries.sql`.

## 8. PostgreSQL Data Model

The schema is defined in `postgres/init.sql`. It uses a hybrid relational and JSONB design.

Typed columns are used for common dashboard and analysis queries. Full payloads are stored in `JSONB data` for flexibility and future fields.

### 8.1 `acc_samples`

`acc_samples` stores high-frequency telemetry points.

Main column groups:

| Group | Columns |
|---|---|
| Identity/time | `id`, `ts`, `ts_wall`, `session_id`, `session_started_ts_wall` |
| Context | `player_name`, `track`, `car_model`, `session_type` |
| Lap/position | `lap`, `sector_index`, `norm_pos`, `car_pos_m`, `track_length_m`, `position`, `is_valid_lap` |
| World position | `world_x`, `world_y`, `world_z` |
| Driver input/state | `speed_kmh`, `rpm`, `gear`, `throttle`, `brake`, `clutch`, `steer_angle` |
| Assists/pit | `tc_level`, `abs_level`, `pit_limiter_on`, `is_in_pit_lane`, `is_in_pit` |
| Dynamics | `g_force_x`, `g_force_y`, `g_force_z`, `local_vel_x`, `local_vel_y`, `local_vel_z` |
| Timing/fuel | `current_lap_time_ms`, `delta_lap_time_ms`, `fuel_level` |
| Raw payload | `data JSONB NOT NULL` |

Indexes:

```sql
CREATE INDEX IF NOT EXISTS idx_acc_samples_ts ON acc_samples (ts);
CREATE INDEX IF NOT EXISTS idx_acc_samples_session_ts_wall ON acc_samples (session_id, ts_wall);
CREATE INDEX IF NOT EXISTS idx_acc_samples_session_lap_ts_wall ON acc_samples (session_id, lap, ts_wall);
CREATE INDEX IF NOT EXISTS idx_acc_samples_ctx_ts ON acc_samples (player_name, track, car_model, session_type, ts);
```

These indexes support time-series queries, session filtering, lap filtering, and context filtering.

### 8.2 `acc_laps`

`acc_laps` stores one aggregate row per lap per session.

Main column groups:

| Group | Columns |
|---|---|
| Identity/time | `id`, `ts_inserted`, `session_id`, `lap` |
| Context | `player_name`, `track`, `car_model`, `session_type` |
| Timing/validity | `lap_time_ms`, `lap_time_s_wall`, `is_valid_lap`, `position_end` |
| Performance | `avg_speed_kmh`, `max_speed_kmh`, `avg_rpm`, `max_rpm` |
| Inputs | `avg_throttle`, `max_throttle`, `avg_brake`, `max_brake` |
| Steering | `mean_steer_angle`, `std_steer_angle`, `mean_abs_steer`, `max_abs_steer` |
| Forces/fuel | `max_lat_g`, `max_long_g`, `fuel_used`, `fuel_start`, `fuel_end` |
| Optional temperatures | `tyre_core_temp_*`, `brake_temp_*` |
| Raw payload | `data JSONB NOT NULL` |

Constraint:

```sql
UNIQUE (session_id, lap)
```

`JSONB` stores JSON in a binary, queryable PostgreSQL format.

Reasons for using JSONB alongside typed columns:

- New telemetry fields can be retained before the schema is updated.
- Historical records keep the complete Kafka payload.
- Debugging is easier because the original ingested data is available.
- Future metrics can be backfilled from stored JSONB.

Typed columns are still needed because dashboards and SQL aggregations are simpler and faster on stable numeric columns such as `speed_kmh`, `lap_time_ms`, `ts`, and `fuel_level`.

## 9. Grafana Dashboards

Grafana reads PostgreSQL and visualizes telemetry. Query definitions are stored in `grafana/queries.sql`.

Current dashboard focus:

- Speed over distance.
- Throttle over distance.
- Brake over distance.
- Gear over distance.
- RPM over distance.
- Last sessions overview.

Distance-based dashboards are especially useful because they align driving behavior to track locations. This makes braking points, throttle application, apex speed, and exit speed easier to compare between laps.

Example distance expression:

```sql
COALESCE(car_pos_m, (data::jsonb->>'lap_distance_m')::double precision) AS distance_m
```

The last sessions dashboard groups samples by `session_id` and shows recent session windows, sample counts, track, car, player, and session type.

Dashboard screenshots:

![Big 5 telemetry throttle speed brake](docs/images/grafana-big5-throttle-speed-brake.png.png)

![Big 5 telemetry gear rpm](docs/images/grafana-big5-gear-rpm.png.png)

![Last 3 sessions dashboard](docs/images/grafana-last-3-sessions.png.png)

## 10. Track Plotting From G-Force in `plot.ipynb`

The track image in this project was produced from the notebook `plot.ipynb`. This notebook does not use ACC world coordinates to draw the circuit. Instead, it estimates the 2D track shape from telemetry by integrating speed and lateral g-force over time.

The notebook reads a CSV file containing lap telemetry:

```python
df = pd.read_csv("lap_gforce_lambo.csv")
```

The important columns used for the track reconstruction are:

| Column | Meaning |
|---|---|
| `ts_wall` | Wall-clock timestamp for each sample |
| `speed_kmh` | Car speed in kilometers per hour |
| `g_force_x` | ACC g-force channel used as lateral g-force input |
| `brake` | Brake value, used later for coloring one plot |

The resulting track plot is included here:

![Track plot](docs/images/track.png)

### 10.1 Data Cleaning Before Plotting

The notebook first converts the required columns to numeric values:

```python
for col in ["ts_wall", "speed_kmh", "g_force_x"]:
    df[col] = pd.to_numeric(df[col], errors="coerce")
```

Invalid rows are removed:

```python
df = df.dropna(subset=["ts_wall", "speed_kmh", "g_force_x"])
```

The samples are sorted by time:

```python
df = df.sort_values("ts_wall")
```

This is necessary because the reconstruction integrates values sample-by-sample. If samples are out of order, the integration would produce an incorrect path.

### 10.2 Lateral G-Force Sign Convention

The notebook derives lateral g-force as:

```python
df["lat_g"] = -df["g_force_x"]
```

The negative sign is a sign-convention correction. Depending on the coordinate system used by ACC and the desired orientation of the final plot, the raw `g_force_x` direction can be opposite to the plotted turn direction. Multiplying by `-1` flips the lateral acceleration so the estimated path bends in the intended direction.

The notebook also contains a commented smoothing option:

```python
# .rolling(15, center=True, min_periods=1).mean()
```

This would smooth the g-force signal with a centered rolling average over 15 samples. Smoothing can reduce noise, but it also softens quick transitions, so the current notebook leaves the raw sign-corrected value active.

### 10.3 Speed Conversion

The telemetry speed is stored in kilometers per hour. For physics integration, it is converted to meters per second:

```python
speed = df["speed_kmh"].to_numpy() / 3.6
```

Formula:

```text
v_mps = speed_kmh / 3.6
```

Example:

```text
180 km/h / 3.6 = 50 m/s
```

### 10.4 Lateral Acceleration Formula

The g-force value is converted to physical acceleration using standard gravity:

```python
lat_accel = df["lat_g"].to_numpy() * 9.81
```

Formula:

```text
a_lat = lat_g * 9.81
```

Where:

```text
a_lat = lateral acceleration in m/s^2
lat_g = lateral acceleration in g units
9.81 = standard gravity in m/s^2
```

Example:

```text
lat_g = 1.5
a_lat = 1.5 * 9.81 = 14.715 m/s^2
```

### 10.5 Heading Estimation From Lateral Acceleration

The notebook estimates track direction by integrating heading angle. In vehicle motion, lateral acceleration is related to speed and yaw rate by:

```text
a_lat = v * omega
```

Where:

```text
a_lat = lateral acceleration
v = speed
omega = yaw rate / heading rate in radians per second
```

Rearranging gives:

```text
omega = a_lat / v
```

The notebook updates heading each sample with:

```python
heading += (lat_accel[i] / v) * dt
```

Formula:

```text
heading_i = heading_(i-1) + (a_lat_i / v_i) * dt_i
```

This is numerical integration using the previous heading and the current sample's estimated turn rate.

### 10.6 Time Delta Handling

For each sample, the notebook calculates elapsed time:

```python
dt = t[i] - t[i - 1]
```

If `dt` is invalid or too large, it is replaced with the expected sample interval:

```python
if dt <= 0 or dt > 0.2:
    dt = 0.05
```

This protects the reconstruction from duplicate timestamps, out-of-order samples, pauses, and large gaps. The fallback `0.05` seconds matches the producer's default sampling interval of approximately 20 Hz.

### 10.7 Minimum Speed Clamp

The notebook clamps speed to at least 5 m/s:

```python
v = max(speed[i], 5.0)
```

This avoids division by very small speed values in:

```text
omega = a_lat / v
```

Without the clamp, very low speeds could produce unrealistically large heading changes from small g-force values.

### 10.8 Position Integration

The notebook starts the estimated path at the origin:

```python
x = [0.0]
y = [0.0]
heading = 0.0
```

For each sample, it advances the estimated position using speed, heading, and elapsed time:

```python
x.append(x[-1] + v * np.cos(heading) * dt)
y.append(y[-1] + v * np.sin(heading) * dt)
```

Mathematical form:

```text
x_i = x_(i-1) + v_i * cos(heading_i) * dt_i
y_i = y_(i-1) + v_i * sin(heading_i) * dt_i
```

This is dead reckoning. Each new point is estimated from the previous point plus a small movement vector. The movement direction comes from `heading`, and the movement length is approximately:

```text
distance_step_i = v_i * dt_i
```

### 10.9 Lap Closure and Drift Removal

Because this method integrates noisy telemetry, small errors accumulate. Even if the car completed a closed lap, the estimated final point may not return exactly to the starting point.

The notebook forces lap closure by subtracting a linear drift from the whole path:

```python
x -= np.linspace(0, x[-1] - x[0], len(x))
y -= np.linspace(0, y[-1] - y[0], len(y))
```

The drift in x is:

```text
drift_x = x_last - x_first
```

The drift in y is:

```text
drift_y = y_last - y_first
```

For point `i` out of `N` points, the correction is approximately:

```text
x_i_corrected = x_i - (i / (N - 1)) * drift_x
y_i_corrected = y_i - (i / (N - 1)) * drift_y
```

This distributes the closure error gradually across the entire lap instead of applying it only at the end.

### 10.10 Basic Track Plot

The first plot draws the estimated path as a simple line:

```python
x, y = estimate_track(df)

plt.figure(figsize=(8, 8))
plt.plot(x, y)
plt.axis("equal")
plt.grid(True, alpha=0.3)
plt.title("Estimated Track from -g_force_x")
plt.xlabel("x m")
plt.ylabel("y m")
plt.show()
```

The important plotting choice is:

```python
plt.axis("equal")
```

This forces equal scale on both axes. Without it, the circuit shape could be stretched or compressed visually.

### 10.11 Track Colored by Speed

The notebook also plots the estimated track as points colored by speed:

```python
sc = plt.scatter(x, y, c=df["speed_kmh"], s=8, cmap="turbo")
plt.plot(x, y, alpha=0.25)
plt.axis("equal")
plt.colorbar(sc, label="Speed km/h")
```

Here:

```text
x, y = estimated track position
c = speed_kmh
s = 8 point size
cmap = turbo color map
```

Mathematically, each plotted point is:

```text
P_i = (x_i, y_i, speed_i)
```

The visual color is assigned from speed:

```text
color_i = colormap(speed_kmh_i)
```

This makes high-speed and low-speed parts of the lap visible directly on the track shape.

### 10.12 Track Colored by Brake

The same method is used to color the estimated track by brake input:

```python
sc = plt.scatter(x, y, c=df["brake"], s=8, cmap="turbo")
plt.plot(x, y, alpha=0.25)
plt.axis("equal")
plt.colorbar(sc, label="Brake")
```

Each point becomes:

```text
P_i = (x_i, y_i, brake_i)
```

The visual color is assigned from brake input:

```text
color_i = colormap(brake_i)
```

This makes braking zones visible on the estimated circuit. Strong braking areas appear with different colors than coasting or throttle zones.


### 10.14 Limitations of the G-Force Track Estimate

This method is an estimate, not a GPS-accurate map.

Important limitations:

- It depends on accurate speed and g-force samples.
- Small errors accumulate because the method integrates over time.
- The lap closure correction distributes accumulated drift but does not prove the path is geometrically exact.
- The sign of `g_force_x` may need to be flipped depending on coordinate convention.
- The final mirror and rotation are visual orientation corrections, not new telemetry measurements.

The method is still useful because it can reconstruct a recognizable circuit-like path even without reliable world-coordinate data. It also allows telemetry channels such as speed and brake to be visualized directly on the estimated track shape.


## 11. Timing and Latency

The current ingestion path is designed for near real-time local analysis.

Important timing points:

| Stage | Current behavior |
|---|---|
| ACC shared memory sampling | Producer loop sleeps `0.05` seconds, approximately 20 Hz |
| Kafka producer batching | `linger.ms=25`, so producer-side batching delay is usually 0-25 ms |
| Kafka consumer polling | `consumer.poll(1.0)`, returns earlier when messages are available |
| Sample DB flush | 200 rows or 1 second |
| Lap DB flush | 20 rows or 2 seconds |

At 20 Hz, 200 sample rows represent about 10 seconds of data. During live driving, the 1-second time-based flush usually commits samples before the size threshold is reached.

Approximate sample-count conversion:

```text
sample_count / 20 = seconds
```

Examples:

```text
2000 samples ~= 100 seconds
3000 samples ~= 150 seconds
60 samples   ~= 3 seconds
```

For lap dashboards, lap `0` should usually be filtered out because it often represents out-lap or session-fragment data.


## 12. Setup and Run Procedure

Install Python dependencies:

```powershell
pip install -r requirements.txt
```

Start infrastructure:

```powershell
docker compose up -d
```

Start ACC and enter a session where shared-memory telemetry is available.

Run the producer:

```powershell
python -m producer.main
```

Run the consumer in another terminal:

```powershell
python consumer/sink.py
```

Open pgAdmin:

```text
http://localhost:8080
```

Open Grafana:

```text
http://localhost:3000
```

## 13. Summary

The project now has a clear telemetry pipeline with compact producer and consumer packages. ACC shared memory is sampled by the producer, converted into structured JSON payloads, and sent to Kafka. Kafka separates real-time collection from database persistence. The consumer batches Kafka messages into PostgreSQL, where typed columns support fast dashboard queries and JSONB preserves full payloads for future analysis.

The Docker Compose setup provides all supporting infrastructure locally: Kafka in KRaft mode, automatic topic initialization, PostgreSQL, pgAdmin, and Grafana. The design is practical for local racing telemetry analysis and can be extended toward stricter delivery guarantees, richer schema mapping, additional consumers, and broader track support.
