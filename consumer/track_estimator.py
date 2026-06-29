from __future__ import annotations

import math
import os
from collections import deque
from dataclasses import dataclass, field
from typing import Any


LAT_G_FIELD = os.getenv("TRACK_ESTIMATE_LAT_G_FIELD", "g_force_x")
LAT_G_SIGN = float(os.getenv("TRACK_ESTIMATE_LAT_G_SIGN", "-1"))
SMOOTH_WINDOW = int(os.getenv("TRACK_ESTIMATE_SMOOTH_WINDOW", "15"))
MIN_SPEED_KMH = float(os.getenv("TRACK_ESTIMATE_MIN_SPEED_KMH", "5"))
MIRROR_X = os.getenv("TRACK_ESTIMATE_MIRROR_X", "0") == "1"
MIRROR_Y = os.getenv("TRACK_ESTIMATE_MIRROR_Y", "0") == "1"


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def safe_int(value: Any, default: int = 0) -> int:
    try:
        if value is None:
            return default
        return int(value)
    except (TypeError, ValueError):
        return default


@dataclass
class TrackEstimateState:
    session_id: str | None = None
    lap: int | None = None
    last_ts_wall: float | None = None
    x: float = 0.0
    y: float = 0.0
    heading: float = 0.0
    lat_g_values: deque[float] = field(default_factory=lambda: deque(maxlen=SMOOTH_WINDOW))

    def reset(self, session_id: str | None, lap: int | None) -> None:
        self.session_id = session_id
        self.lap = lap
        self.last_ts_wall = None
        self.x = 0.0
        self.y = 0.0
        self.heading = 0.0
        self.lat_g_values.clear()

    def enrich(self, sample: dict[str, Any]) -> dict[str, Any]:
        session_id = sample.get("session_id")
        lap = safe_int(sample.get("lap"), 0)
        if session_id != self.session_id or lap != self.lap:
            self.reset(session_id, lap)

        ts_wall = safe_float(sample.get("ts_wall"), 0.0)
        speed_kmh = safe_float(sample.get("speed_kmh"), 0.0)
        speed_mps = max(speed_kmh / 3.6, MIN_SPEED_KMH / 3.6)

        if self.last_ts_wall is None:
            dt = 0.0
        else:
            dt = ts_wall - self.last_ts_wall
            if dt <= 0 or dt > 0.2:
                dt = 0.05

        raw_lat_g = safe_float(sample.get(LAT_G_FIELD), 0.0)
        self.lat_g_values.append(LAT_G_SIGN * raw_lat_g)
        lat_g = sum(self.lat_g_values) / len(self.lat_g_values)

        if dt > 0 and not sample.get("is_paused"):
            self.heading += ((lat_g * 9.81) / max(speed_mps, 0.1)) * dt
            self.x += speed_mps * math.cos(self.heading) * dt
            self.y += speed_mps * math.sin(self.heading) * dt

        self.last_ts_wall = ts_wall
        sample["est_track_x"] = -self.x if MIRROR_X else self.x
        sample["est_track_y"] = -self.y if MIRROR_Y else self.y
        sample["est_track_heading"] = self.heading
        return sample
