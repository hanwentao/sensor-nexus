"""Read historical sensor records from the JSONL log file for the Web dashboard."""

from __future__ import annotations

import json
import math
import os
import time
from datetime import datetime
from typing import Any

DEFAULT_HISTORY_HOURS = 24.0
DEFAULT_LIMIT = 1200
MAX_LIMIT = 10000
MAX_HOURS = 24.0 * 366.0
DEFAULT_CHUNK_SIZE = 64 * 1024
DEFAULT_MAX_SCAN_BYTES = 64 * 1024 * 1024
DEFAULT_MAX_RAW_RECORDS = 200_000


def parse_timestamp(value: str | int | float) -> float:
    """Parse an ISO 8601 string or epoch seconds into epoch seconds (UTC float).

    Accepts a trailing ``Z`` on Python 3.10 (where ``fromisoformat`` does not).
    Naive ISO timestamps are interpreted in the local timezone.
    """
    if isinstance(value, bool):
        raise ValueError("invalid timestamp")
    if isinstance(value, (int, float)):
        ts = float(value)
        if not math.isfinite(ts):
            raise ValueError("timestamp must be finite")
        return ts
    if not isinstance(value, str):
        raise ValueError("invalid timestamp")
    text = value.strip()
    if not text:
        raise ValueError("empty timestamp")
    try:
        numeric = float(text)
    except ValueError:
        numeric = None
    if numeric is not None:
        if not math.isfinite(numeric):
            raise ValueError("timestamp must be finite")
        return numeric

    iso = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError as exc:
        raise ValueError(f"invalid timestamp: {value!r}") from exc
    if dt.tzinfo is None:
        dt = dt.astimezone()
    ts = dt.timestamp()
    if not math.isfinite(ts):
        raise ValueError("timestamp must be finite")
    return ts


def _sanitize_values(raw_values: Any) -> dict[str, float | int]:
    if not isinstance(raw_values, dict):
        return {}
    clean: dict[str, float | int] = {}
    for key, val in raw_values.items():
        if not isinstance(key, str):
            continue
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            continue
        if not math.isfinite(val):
            continue
        clean[key] = val
    return clean


def _parse_log_line(raw_line: bytes) -> tuple[float, str, dict[str, float | int]] | None:
    try:
        obj = json.loads(raw_line.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(obj, dict):
        return None
    sensor_id = obj.get("sensor")
    if not isinstance(sensor_id, str) or not sensor_id:
        return None
    values = _sanitize_values(obj.get("values"))
    if not values:
        return None
    raw_ts = obj.get("timestamp")
    if raw_ts is None and "ts" in obj:
        raw_ts = obj["ts"]
    try:
        ts = parse_timestamp(raw_ts)
    except (ValueError, TypeError, OverflowError):
        return None
    return ts, sensor_id, values


def _metric_y(point: dict[str, Any], metric: str) -> float:
    val = point["values"].get(metric)
    return float(val) if isinstance(val, (int, float)) else 0.0


def _pick_primary_metric(points: list[dict[str, Any]]) -> str:
    keys: dict[str, int] = {}
    for point in points[: min(len(points), 200)]:
        for key in point["values"]:
            keys[key] = keys.get(key, 0) + 1
    if "temperature_c" in keys:
        return "temperature_c"
    if not keys:
        return ""
    return max(sorted(keys), key=lambda k: keys[k])


def downsample_lttb(points: list[dict[str, Any]], threshold: int) -> list[dict[str, Any]]:
    """Largest-Triangle-Three-Buckets downsampling preserving real aligned samples.

    ``points`` must be sorted by ``ts`` ascending. Because whole sample objects are
    selected, every metric in ``values`` keeps the exact same timestamps.
    """
    n = len(points)
    if threshold >= n:
        return list(points)
    if threshold <= 0:
        return []
    if threshold == 1:
        return [points[n // 2]]
    if threshold == 2:
        return [points[0], points[-1]]

    metric = _pick_primary_metric(points)
    sampled: list[dict[str, Any]] = [points[0]]
    every = (n - 2) / (threshold - 2)
    a = 0

    for i in range(threshold - 2):
        avg_range_start = int(math.floor((i + 1) * every)) + 1
        avg_range_end = min(int(math.floor((i + 2) * every)) + 1, n)
        avg_x = 0.0
        avg_y = 0.0
        avg_count = 0
        for idx in range(avg_range_start, avg_range_end):
            avg_x += points[idx]["ts"]
            avg_y += _metric_y(points[idx], metric)
            avg_count += 1
        if avg_count > 0:
            avg_x /= avg_count
            avg_y /= avg_count
        else:
            avg_x = points[-1]["ts"]
            avg_y = _metric_y(points[-1], metric)

        range_offs = int(math.floor(i * every)) + 1
        range_to = min(int(math.floor((i + 1) * every)) + 1, n - 1)
        ax = points[a]["ts"]
        ay = _metric_y(points[a], metric)
        max_area = -1.0
        next_a = min(range_offs, n - 2)
        for idx in range(range_offs, max(range_offs, range_to)):
            area = abs(
                (ax - avg_x) * (_metric_y(points[idx], metric) - ay)
                - (ax - points[idx]["ts"]) * (avg_y - ay)
            )
            if area > max_area:
                max_area = area
                next_a = idx
        sampled.append(points[next_a])
        a = next_a

    sampled.append(points[-1])
    return sampled


def read_history(
    file_path: str | None,
    *,
    sensor: str | None = None,
    start: float | None = None,
    end: float | None = None,
    hours: float | None = None,
    limit: int = DEFAULT_LIMIT,
    interval_seconds: float | None = None,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    max_scan_bytes: int = DEFAULT_MAX_SCAN_BYTES,
    max_raw_records: int = DEFAULT_MAX_RAW_RECORDS,
) -> dict[str, Any]:
    """Read JSONL records in ``[start, end]`` grouped by sensor id.

    Scans backwards from the end of the file in chunks so large logs on small
    devices are never loaded into memory all at once. Only ``file_path`` from the
    server configuration is read; callers must never pass user-supplied paths.
    """
    limit = int(limit)
    if limit < 1 or limit > MAX_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_LIMIT}")

    resolved_end = time.time() if end is None else float(end)
    if hours is not None:
        hours_val = float(hours)
        if not math.isfinite(hours_val) or hours_val <= 0 or hours_val > MAX_HOURS:
            raise ValueError(f"hours must be greater than 0 and at most {MAX_HOURS:g}")
    else:
        hours_val = DEFAULT_HISTORY_HOURS

    if start is not None:
        resolved_start = float(start)
    elif end is not None and hours is None:
        resolved_start = resolved_end - DEFAULT_HISTORY_HOURS * 3600.0
    else:
        resolved_start = resolved_end - hours_val * 3600.0

    if not math.isfinite(resolved_start) or not math.isfinite(resolved_end):
        raise ValueError("start and end must be finite")
    if resolved_start > resolved_end:
        raise ValueError("start must be less than or equal to end")

    base: dict[str, Any] = {
        "enabled": file_path is not None,
        "interval_seconds": interval_seconds,
        "start": resolved_start,
        "end": resolved_end,
        "sensor": sensor,
        "limit": limit,
        "total_matched": 0,
        "returned": 0,
        "truncated": False,
        "series": {},
    }
    if file_path is None:
        return base

    chunk_size = max(256, int(chunk_size))
    sensor_bytes = sensor.encode("utf-8") if sensor is not None else None

    # Per sensor: map epoch ts -> point so newer lines win when scanning backwards
    # and duplicate timestamps collapse into one point per sensor.
    buckets: dict[str, dict[float, dict[str, Any]]] = {}
    raw_records_seen = 0
    reached_window_start = False
    pos = 0

    try:
        f = open(file_path, "rb")
    except FileNotFoundError:
        f = None

    if f is not None:
        with f:
            f.seek(0, os.SEEK_END)
            pos = f.tell()
            remainder = b""
            scanned_bytes = 0

            while pos > 0:
                if scanned_bytes >= max_scan_bytes or raw_records_seen >= max_raw_records:
                    break
                read_size = min(chunk_size, pos, max(1, max_scan_bytes - scanned_bytes))
                pos -= read_size
                f.seek(pos)
                chunk = f.read(read_size)
                scanned_bytes += len(chunk)
                if not chunk:
                    break

                data = chunk + remainder
                parts = data.split(b"\n")
                remainder = parts[0]
                batch = parts[1:]
                if pos == 0 and remainder:
                    batch.append(remainder)
                    remainder = b""

                batch_min_ts: float | None = None
                for raw_line in reversed(batch):
                    stripped = raw_line.strip()
                    if not stripped:
                        continue
                    if sensor_bytes is not None and sensor_bytes not in stripped:
                        continue
                    parsed = _parse_log_line(stripped)
                    if parsed is None:
                        continue
                    ts, sensor_id, values = parsed
                    if batch_min_ts is None or ts < batch_min_ts:
                        batch_min_ts = ts
                    if ts < resolved_start or ts > resolved_end:
                        continue
                    if sensor is not None and sensor_id != sensor:
                        continue
                    raw_records_seen += 1
                    bucket = buckets.setdefault(sensor_id, {})
                    if ts not in bucket:
                        bucket[ts] = {"ts": round(ts, 3), "values": values}

                if batch_min_ts is not None and batch_min_ts < resolved_start:
                    reached_window_start = True
                    break

    base["truncated"] = pos > 0 and not reached_window_start

    total_matched = 0
    returned = 0
    series: dict[str, list[dict[str, Any]]] = {}
    for sensor_id in sorted(buckets):
        ordered = [buckets[sensor_id][ts] for ts in sorted(buckets[sensor_id])]
        total_matched += len(ordered)
        downsampled = downsample_lttb(ordered, limit) if len(ordered) > limit else ordered
        if downsampled:
            series[sensor_id] = downsampled
            returned += len(downsampled)

    base["total_matched"] = total_matched
    base["returned"] = returned
    base["series"] = series
    return base
