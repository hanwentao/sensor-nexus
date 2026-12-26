"""Base abstractions for sensors."""

from __future__ import annotations

import abc
import threading
from datetime import datetime
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..config import SensorConfig


class SensorError(RuntimeError):
    """Raised when a sensor cannot be initialized or read."""


class Sensor(abc.ABC):
    """Thread-safe sensor base class.

    Subclasses implement ``_read_values()`` (called under ``self._lock``) and
    ``_describe_hardware()``. ``read()`` wraps values in a unified envelope.
    """

    driver: str = "unknown"

    def __init__(self, config: SensorConfig) -> None:
        self.id = config.id
        self.log_enabled = config.log_enabled
        self._lock = threading.Lock()
        self._last_error: str | None = None
        self._last_read_at: str | None = None

    @abc.abstractmethod
    def _read_values(self) -> dict[str, float]:
        """Read calibrated values. Called with ``self._lock`` held."""

    @abc.abstractmethod
    def _describe_hardware(self) -> dict[str, Any]:
        """Return hardware metadata without performing I/O."""

    def _describe_calibration(self) -> dict[str, Any]:
        return {}

    def read(self) -> dict[str, Any]:
        """Perform a fresh reading and return the unified reading envelope."""
        with self._lock:
            try:
                values = self._read_values()
            except Exception as exc:
                self._last_error = str(exc)
                raise
            timestamp = datetime.now().astimezone().isoformat(timespec="seconds")
            self._last_error = None
            self._last_read_at = timestamp
            return {
                "sensor": self.id,
                "driver": self.driver,
                "timestamp": timestamp,
                "values": values,
            }

    def describe(self) -> dict[str, Any]:
        with self._lock:
            return {
                "id": self.id,
                "driver": self.driver,
                "log_enabled": self.log_enabled,
                "available": self._last_error is None,
                "last_error": self._last_error,
                "last_read_at": self._last_read_at,
                **self._describe_hardware(),
                "calibration": self._describe_calibration(),
            }

    def close(self) -> None:
        """Release underlying hardware resources (default: no-op)."""
