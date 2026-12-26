"""Periodic JSON Lines data logger."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from typing import Any

from .sensors.base import Sensor


class DataLogger:
    """Append sensor readings to a JSONL file at a fixed interval.

    Each line is the same JSON object returned by ``GET /api/v1/sensors/{id}``.
    Recording starts immediately on ``start()`` and repeats every
    ``interval_seconds``. One failing sensor does not block others.
    """

    def __init__(
        self,
        sensors: list[Sensor],
        file_path: str,
        interval_seconds: float = 300.0,
    ) -> None:
        self.sensors = [s for s in sensors if s.log_enabled]
        self.file_path = os.path.abspath(os.path.expanduser(file_path))
        self.interval_seconds = float(interval_seconds)
        if self.interval_seconds <= 0:
            raise ValueError("interval_seconds must be greater than 0")
        self._stop_event = threading.Event()
        self._write_lock = threading.Lock()
        self._file = None
        self._thread = threading.Thread(
            target=self._run, name="sensor-nexus-logger", daemon=True
        )

    def start(self) -> None:
        parent = os.path.dirname(self.file_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        needs_newline = False
        if os.path.exists(self.file_path) and os.path.getsize(self.file_path) > 0:
            with open(self.file_path, "rb") as f:
                f.seek(-1, os.SEEK_END)
                needs_newline = f.read(1) != b"\n"
        self._file = open(self.file_path, "a", encoding="utf-8")
        if needs_newline:
            self._file.write("\n")
            self._file.flush()
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=2.0)
        if self._file is not None:
            try:
                self._file.close()
            except OSError:
                pass
            self._file = None

    def record_once(self) -> list[dict[str, Any]]:
        with self._write_lock:
            if self._file is None:
                raise RuntimeError("DataLogger is not started")
            written: list[dict[str, Any]] = []
            for sensor in self.sensors:
                try:
                    payload = sensor.read()
                except Exception as exc:
                    print(
                        f"DataLogger: failed to read sensor '{sensor.id}': {exc}",
                        file=sys.stderr,
                        flush=True,
                    )
                    continue
                line = json.dumps(payload, ensure_ascii=False) + "\n"
                self._file.write(line)
                self._file.flush()
                written.append(payload)
            return written

    def _run(self) -> None:
        next_run = time.monotonic()
        while not self._stop_event.is_set():
            delay = next_run - time.monotonic()
            if delay > 0:
                self._stop_event.wait(delay)
                continue
            try:
                self.record_once()
            except Exception as exc:
                print(
                    f"DataLogger: failed to write record: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
            next_run += self.interval_seconds
            if next_run <= time.monotonic():
                next_run = time.monotonic() + self.interval_seconds
