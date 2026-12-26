"""HTTP server exposing sensor readings as a JSON REST API."""

from __future__ import annotations

import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import unquote, urlsplit

from . import __version__
from .sensors.base import Sensor


class SensorNexusHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 128

    def __init__(
        self,
        server_address: tuple[str, int],
        sensors: list[Sensor],
        *,
        access_log: bool = True,
        handler_class: type[BaseHTTPRequestHandler] | None = None,
    ) -> None:
        self.sensors: dict[str, Sensor] = {s.id: s for s in sensors}
        self.access_log = access_log
        self.started_at = time.monotonic()
        super().__init__(server_address, handler_class or SensorNexusRequestHandler)


class SensorNexusRequestHandler(BaseHTTPRequestHandler):
    server_version = f"SensorNexus/{__version__}"
    protocol_version = "HTTP/1.1"

    @property
    def _server(self) -> SensorNexusHTTPServer:
        return self.server  # type: ignore[return-value]

    def _send_json(self, status: int, payload: Any, extra_headers: dict[str, str] | None = None) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_OPTIONS(self) -> None:
        self._send_json(
            200,
            {},
            {"Access-Control-Allow-Methods": "GET, OPTIONS"},
        )

    def do_GET(self) -> None:
        path = urlsplit(self.path).path.rstrip("/") or "/"
        sensors = self._server.sensors

        if path == "/api/v1/health":
            self._send_json(
                200,
                {
                    "status": "ok",
                    "version": __version__,
                    "uptime_seconds": round(time.monotonic() - self._server.started_at, 3),
                },
            )
            return

        if path == "/api/v1/sensors":
            self._send_json(200, {"sensors": [s.describe() for s in sensors.values()]})
            return

        if path == "/api/v1/readings":
            readings: list[dict[str, Any]] = []
            errors: list[dict[str, str]] = []
            for sensor in sensors.values():
                try:
                    readings.append(sensor.read())
                except Exception as exc:
                    errors.append({"sensor": sensor.id, "error": str(exc)})
            status = 503 if not readings and errors else 200
            self._send_json(status, {"readings": readings, "errors": errors})
            return

        prefix = "/api/v1/sensors/"
        if path.startswith(prefix):
            sensor_id = unquote(path[len(prefix):])
            if not sensor_id or "/" in sensor_id:
                self._send_json(404, {"error": "not found"})
                return
            sensor = sensors.get(sensor_id)
            if sensor is None:
                self._send_json(404, {"error": f"sensor '{sensor_id}' not found"})
                return
            try:
                self._send_json(200, sensor.read())
            except Exception as exc:
                self._send_json(
                    503,
                    {"error": f"failed to read sensor '{sensor_id}': {exc}", "sensor": sensor_id},
                )
            return

        self._send_json(404, {"error": "not found"})

    def _method_not_allowed(self) -> None:
        self._send_json(
            405,
            {"error": "method not allowed"},
            {"Allow": "GET, OPTIONS"},
        )

    do_POST = _method_not_allowed
    do_PUT = _method_not_allowed
    do_DELETE = _method_not_allowed
    do_PATCH = _method_not_allowed

    def log_message(self, fmt: str, *args: Any) -> None:
        if not self._server.access_log:
            return
        sys.stderr.write(
            "%s - - [%s] %s\n"
            % (self.client_address[0], self.log_date_time_string(), fmt % args)
        )
