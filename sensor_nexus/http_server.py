"""HTTP server exposing sensor readings as a JSON REST API and Web dashboard."""

from __future__ import annotations

import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from . import __version__
from .history import parse_timestamp, read_history
from .sensors.base import Sensor

_WEB_DIR = Path(__file__).resolve().parent / "web"
_ASSET_CACHE: dict[str, bytes] = {}

_UI_ASSETS: dict[str, tuple[str, str]] = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
}

_UI_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; "
    "img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'"
)


def _load_asset(filename: str) -> bytes:
    cached = _ASSET_CACHE.get(filename)
    if cached is None:
        cached = (_WEB_DIR / filename).read_bytes()
        _ASSET_CACHE[filename] = cached
    return cached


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
        log_file: str | None = None,
        log_interval: float | None = None,
    ) -> None:
        self.sensors: dict[str, Sensor] = {s.id: s for s in sensors}
        self.access_log = access_log
        self.log_file = log_file
        self.log_interval = log_interval
        self.started_at = time.monotonic()
        super().__init__(server_address, handler_class or SensorNexusRequestHandler)


class SensorNexusRequestHandler(BaseHTTPRequestHandler):
    server_version = f"SensorNexus/{__version__}"
    protocol_version = "HTTP/1.1"

    @property
    def _server(self) -> SensorNexusHTTPServer:
        return self.server  # type: ignore[return-value]

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("X-Content-Type-Options", "nosniff")
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send_json(self, status: int, payload: Any, extra_headers: dict[str, str] | None = None) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8", extra_headers)

    def do_OPTIONS(self) -> None:
        self._send_json(
            200,
            {},
            {"Access-Control-Allow-Methods": "GET, OPTIONS"},
        )

    def _handle_history(self, query_string: str) -> None:
        try:
            params = parse_qs(query_string, keep_blank_values=True, max_num_fields=20)
        except ValueError as exc:
            self._send_json(400, {"error": f"invalid query string: {exc}"})
            return

        kwargs: dict[str, Any] = {
            "interval_seconds": self._server.log_interval,
        }
        try:
            if "sensor" in params:
                sensor = params["sensor"][-1].strip()
                if not sensor or len(sensor) > 128:
                    raise ValueError("sensor must be a non-empty string of at most 128 characters")
                kwargs["sensor"] = sensor
            if "hours" in params:
                try:
                    kwargs["hours"] = float(params["hours"][-1])
                except ValueError as exc:
                    raise ValueError("hours must be a number") from exc
            if "start" in params:
                kwargs["start"] = parse_timestamp(params["start"][-1])
            if "end" in params:
                kwargs["end"] = parse_timestamp(params["end"][-1])
            if "limit" in params:
                raw_limit = params["limit"][-1].strip()
                try:
                    kwargs["limit"] = int(raw_limit, 10)
                except ValueError as exc:
                    raise ValueError("limit must be an integer") from exc
        except ValueError as exc:
            self._send_json(400, {"error": str(exc)})
            return

        try:
            payload = read_history(self._server.log_file, **kwargs)
        except ValueError as exc:
            self._send_json(400, {"error": str(exc)})
            return
        except OSError as exc:
            self._send_json(503, {"error": f"failed to read history log: {exc}"})
            return
        self._send_json(200, payload)

    def _handle_ui_asset(self, path: str) -> None:
        filename, content_type = _UI_ASSETS[path]
        try:
            body = _load_asset(filename)
        except OSError as exc:
            self._send_json(500, {"error": f"failed to load web asset: {exc}"})
            return
        extra = {"Content-Security-Policy": _UI_CSP} if content_type.startswith("text/html") else None
        self._send_bytes(200, body, content_type, extra)

    def do_GET(self) -> None:
        split = urlsplit(self.path)
        path = split.path.rstrip("/") or "/"
        sensors = self._server.sensors

        if path in _UI_ASSETS:
            self._handle_ui_asset(path)
            return

        if path == "/api/v1/history":
            self._handle_history(split.query)
            return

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
