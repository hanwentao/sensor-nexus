from __future__ import annotations

import contextlib
import http.client
import io
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from unittest import mock

from sensor_nexus.cli import main as cli_main
from sensor_nexus.config import load_config
from sensor_nexus.datalogger import DataLogger
from sensor_nexus.http_server import SensorNexusHTTPServer

from tests.fake_smbus import StubSensor

UTC = timezone.utc


class WebAndHistoryHTTPTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.mkdtemp(prefix="sensor-nexus-web-test-")
        self.log_path = os.path.join(self.tmpdir, "data.jsonl")
        self.t0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
        self.t0_epoch = self.t0.timestamp()
        self._servers: list[SensorNexusHTTPServer] = []

        lines = []
        for i in range(120):
            ts = self.t0_epoch - 3600 + i * 30
            iso = datetime.fromtimestamp(ts, tz=UTC).isoformat()
            lines.append(
                json.dumps(
                    {
                        "sensor": "indoor",
                        "driver": "bme280",
                        "timestamp": iso,
                        "values": {
                            "temperature_c": 25.0 + i * 0.01,
                            "humidity_percent": 50.0,
                            "pressure_hpa": 1013.25,
                        },
                    }
                )
            )
            lines.append(
                json.dumps(
                    {
                        "sensor": "outdoor",
                        "driver": "bme280",
                        "timestamp": iso,
                        "values": {"temperature_c": 18.0 + i * 0.01, "humidity_percent": 60.0},
                    }
                )
            )
        lines.append("{not valid json")
        with open(self.log_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

    def tearDown(self) -> None:
        for server in self._servers:
            server.shutdown()
            server.server_close()
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _start_server(self, sensors=None, log_file="DEFAULT", log_interval=60.0) -> SensorNexusHTTPServer:
        if sensors is None:
            sensors = [
                StubSensor("indoor", values={"temperature_c": 25.0, "humidity_percent": 50.0}),
                StubSensor("outdoor", values={"temperature_c": 18.0, "humidity_percent": 60.0}),
            ]
        resolved_log = self.log_path if log_file == "DEFAULT" else log_file
        server = SensorNexusHTTPServer(
            ("127.0.0.1", 0),
            sensors,
            access_log=False,
            log_file=resolved_log,
            log_interval=log_interval,
        )
        self._servers.append(server)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server

    def _request(self, server, path: str, method: str = "GET"):
        host, port = server.server_address[:2]
        url = f"http://{host}:{port}{path}"
        req = urllib.request.Request(url, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                raw = resp.read()
                return resp.status, raw, dict(resp.headers)
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, exc.read(), dict(exc.headers)
            finally:
                exc.close()

    def test_ui_html_and_assets_served_at_root_with_content_length(self) -> None:
        server = self._start_server()
        status, body, headers = self._request(server, "/")
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("text/html"))
        self.assertEqual(int(headers["Content-Length"]), len(body))
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
        self.assertIn("default-src 'self'", headers.get("Content-Security-Policy", ""))
        html = body.decode("utf-8")
        self.assertIn('id="current-grid"', html)
        self.assertIn('id="live-charts"', html)
        self.assertIn('id="history-charts"', html)
        self.assertIn('src="/app.js"', html)
        self.assertIn('href="/style.css"', html)

        status_js, body_js, headers_js = self._request(server, "/app.js")
        self.assertEqual(status_js, 200)
        self.assertIn("javascript", headers_js["Content-Type"])
        self.assertEqual(int(headers_js["Content-Length"]), len(body_js))
        self.assertIn(b"/api/v1/history", body_js)

        status_css, body_css, headers_css = self._request(server, "/style.css")
        self.assertEqual(status_css, 200)
        self.assertIn("text/css", headers_css["Content-Type"])
        self.assertEqual(int(headers_css["Content-Length"]), len(body_css))
        self.assertIn(b'data-theme="dark"', body_css)

    def test_non_api_paths_still_return_404(self) -> None:
        server = self._start_server()
        for path in (
            "/index.html",
            "/ui",
            "/favicon.ico",
            "/unknown",
            "/non-api-path",
            "/api/v2/readings",
            "/api/v1/ui",
            "/api/v1/ui/",
            "/api/v1/ui/style.css",
        ):
            status, body, headers = self._request(server, path)
            self.assertEqual(status, 404, path)
            self.assertTrue(headers["Content-Type"].startswith("application/json"))
            self.assertIn("error", json.loads(body.decode("utf-8")))

    def test_methods_and_options_unchanged(self) -> None:
        server = self._start_server()
        for path in ("/", "/api/v1/history"):
            status, _, headers = self._request(server, path, method="POST")
            self.assertEqual(status, 405)
            self.assertIn("GET", headers.get("Allow", ""))

        req = urllib.request.Request(
            f"http://{server.server_address[0]}:{server.server_address[1]}/",
            method="OPTIONS",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("GET", resp.headers.get("Access-Control-Allow-Methods", ""))

    def test_http11_keep_alive_multiple_requests_on_one_connection(self) -> None:
        server = self._start_server()
        host, port = server.server_address[:2]
        conn = http.client.HTTPConnection(host, port, timeout=5)
        try:
            paths = [
                "/",
                "/app.js",
                "/style.css",
                "/api/v1/history?sensor=indoor&hours=1",
                "/api/v1/readings",
                "/",
            ]
            for path in paths:
                conn.request("GET", path)
                resp = conn.getresponse()
                body = resp.read()
                self.assertEqual(resp.status, 200, path)
                self.assertIsNotNone(resp.getheader("Content-Length"), path)
                self.assertEqual(int(resp.getheader("Content-Length")), len(body))
                self.assertFalse(resp.will_close)
        finally:
            conn.close()

    def test_history_endpoint_reads_configured_log(self) -> None:
        server = self._start_server()
        status, body, headers = self._request(server, "/api/v1/history?sensor=indoor&hours=2")
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("application/json"))
        data = json.loads(body.decode("utf-8"))
        self.assertTrue(data["enabled"])
        self.assertEqual(data["interval_seconds"], 60.0)
        # Default end is now (after synthetic timestamps), so only window-bounded query includes them:
        self.assertEqual(data["series"], {})

        # Use explicit start/end around synthetic timestamps.
        start = self.t0_epoch - 3700
        end = self.t0_epoch + 10
        qs = urllib.parse.urlencode({"sensor": "indoor", "start": start, "end": end, "limit": 50})
        status, body, _ = self._request(server, "/api/v1/history?" + qs)
        self.assertEqual(status, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertEqual(set(data["series"].keys()), {"indoor"})
        self.assertEqual(len(data["series"]["indoor"]), 50)
        self.assertEqual(data["total_matched"], 120)
        self.assertEqual(data["returned"], 50)
        self.assertFalse(data["truncated"])

        # All sensors when sensor param omitted.
        qs_all = urllib.parse.urlencode({"start": start, "end": end})
        _, body_all, _ = self._request(server, "/api/v1/history?" + qs_all)
        data_all = json.loads(body_all.decode("utf-8"))
        self.assertEqual(set(data_all["series"].keys()), {"indoor", "outdoor"})

        # ISO timestamps with Z (no '+' in query strings).
        start_z = "2026-01-01T10:55:00Z"
        end_z = "2026-01-01T12:00:10Z"
        qs_iso = urllib.parse.urlencode({"sensor": "outdoor", "start": start_z, "end": end_z})
        _, body_iso, _ = self._request(server, "/api/v1/history?" + qs_iso)
        data_iso = json.loads(body_iso.decode("utf-8"))
        self.assertEqual(len(data_iso["series"]["outdoor"]), 120)

    def test_history_endpoint_disabled_and_errors(self) -> None:
        server_no_log = self._start_server(log_file=None)
        status, body, _ = self._request(server_no_log, "/api/v1/history")
        self.assertEqual(status, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertFalse(data["enabled"])
        self.assertEqual(data["series"], {})

        server = self._start_server()
        bad_queries = [
            "limit=0",
            "limit=-1",
            "limit=999999",
            "limit=abc",
            "limit=10.5",
            "hours=0",
            "hours=-5",
            "hours=abc",
            "hours=nan",
            "hours=inf",
            "sensor=",
            "start=not-a-time",
            "start=200&end=100",
            "&".join(f"k{i}={i}" for i in range(25)),
        ]
        for qs in bad_queries:
            status, body, _ = self._request(server, "/api/v1/history?" + qs)
            self.assertEqual(status, 400, qs)
            self.assertIn("error", json.loads(body.decode("utf-8")))

        # Directory path instead of file -> OSError -> 503, still valid JSON with Content-Length.
        server_dir = self._start_server(log_file=self.tmpdir)
        status, body, headers = self._request(server_dir, "/api/v1/history")
        self.assertEqual(status, 503)
        self.assertEqual(int(headers["Content-Length"]), len(body))
        self.assertIn("error", json.loads(body.decode("utf-8")))

    def test_history_matches_datalogger_output_end_to_end(self) -> None:
        path = os.path.join(self.tmpdir, "live-log.jsonl")
        good = StubSensor("indoor", driver="bme280", values={"temperature_c": 25.0, "pressure_hpa": 1013.25})
        disabled = StubSensor("excluded", log_enabled=False)
        logger = DataLogger([good, disabled], path, interval_seconds=3600)
        logger.start()
        try:
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                if os.path.exists(path) and os.path.getsize(path) > 0:
                    break
                time.sleep(0.02)
        finally:
            logger.stop()

        server = self._start_server(log_file=path, log_interval=3600)
        status, body, _ = self._request(server, "/api/v1/history?start=1700000000&end=2000000000")
        self.assertEqual(status, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertTrue(data["enabled"])
        self.assertIn("indoor", data["series"])
        self.assertNotIn("excluded", data["series"])
        self.assertGreaterEqual(len(data["series"]["indoor"]), 1)
        point = data["series"]["indoor"][0]
        self.assertIn("ts", point)
        self.assertEqual(point["values"]["temperature_c"], 25.0)

    def test_dht11_datalogger_and_history_end_to_end_without_pressure(self) -> None:
        path = os.path.join(self.tmpdir, "dht.jsonl")
        dht = StubSensor(
            "dht_room",
            driver="dht11",
            values={"temperature_c": 24.5, "humidity_percent": 55.0},
        )
        logger = DataLogger([dht], path, interval_seconds=3600)
        logger.start()
        try:
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                if os.path.exists(path) and os.path.getsize(path) > 0:
                    break
                time.sleep(0.02)
        finally:
            logger.stop()

        server = self._start_server(sensors=[dht], log_file=path, log_interval=3600)
        status, body, _ = self._request(
            server, "/api/v1/history?sensor=dht_room&start=1700000000&end=2000000000"
        )
        self.assertEqual(status, 200)
        data = json.loads(body.decode("utf-8"))
        self.assertIn("dht_room", data["series"])
        values = data["series"]["dht_room"][0]["values"]
        self.assertEqual(values, {"temperature_c": 24.5, "humidity_percent": 55.0})

    def test_app_js_supports_gpio_metadata_and_dht11_default_metrics(self) -> None:
        from pathlib import Path

        js = (Path(__file__).resolve().parents[1] / "sensor_nexus" / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn('info.interface === "gpio"', js)
        self.assertIn('info.driver === "dht11"', js)
        self.assertIn('parts.push("GPIO "', js)

    def test_app_js_supports_w1_metadata_and_ds18b20_default_metrics(self) -> None:
        from pathlib import Path

        js = (Path(__file__).resolve().parents[1] / "sensor_nexus" / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn('info.interface === "w1"', js)
        self.assertIn('info.driver === "ds18b20"', js)
        self.assertIn('parts.push("1-Wire")', js)


class CLIWebIntegrationTests(unittest.TestCase):
    def test_cli_passes_logging_config_and_prints_web_ui_url(self) -> None:
        tmpdir = tempfile.mkdtemp(prefix="sensor-nexus-cli-web-test-")
        try:
            log_path = os.path.join(tmpdir, "cli.jsonl")
            cfg_path = os.path.join(tmpdir, "config.json")
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "server": {"host": "127.0.0.1", "port": 12345},
                        "logging": {"file": log_path, "interval_seconds": 45},
                        "sensors": [{"id": "indoor", "driver": "bme280"}],
                    },
                    f,
                )

            stub = StubSensor("indoor", values={"temperature_c": 25.0})
            fake_server = mock.MagicMock()
            fake_server.server_address = ("127.0.0.1", 12345)
            fake_server.serve_forever.return_value = None

            stderr_buf = io.StringIO()
            argv = ["sensor-nexus", "--config", cfg_path]
            with mock.patch("sys.argv", argv), mock.patch(
                "sensor_nexus.cli.create_sensor", return_value=stub
            ), mock.patch(
                "sensor_nexus.cli.SensorNexusHTTPServer", return_value=fake_server
            ) as server_cls, mock.patch(
                "signal.signal"
            ), contextlib.redirect_stderr(stderr_buf):
                cli_main()

            _, kwargs = server_cls.call_args
            self.assertEqual(kwargs.get("log_file"), log_path)
            self.assertEqual(kwargs.get("log_interval"), 45.0)
            self.assertIn("Web UI: http://127.0.0.1:12345/", stderr_buf.getvalue())
            self.assertTrue(stub.closed)
            fake_server.server_close.assert_called_once()
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    def test_config_load_defaults_keep_logging_optional(self) -> None:
        cfg = load_config()
        self.assertIsNone(cfg.logging.file)


class WebAssetConsistencyTests(unittest.TestCase):
    def test_i18n_keys_match_between_zh_en_and_html(self) -> None:
        import re
        from pathlib import Path

        web_dir = Path(__file__).resolve().parents[1] / "sensor_nexus" / "web"
        html = (web_dir / "index.html").read_text(encoding="utf-8")
        js = (web_dir / "app.js").read_text(encoding="utf-8")

        html_keys = set(re.findall(r'data-i18n="([^"]+)"', html))
        self.assertIn("historyTitle", html_keys)

        zh_part = js.split("\n    zh: {\n", 1)[1]
        zh_block, rest = zh_part.split("\n    },\n    en: {\n", 1)
        en_block = rest.split("\n    },\n  };", 1)[0]
        zh_keys = set(re.findall(r"^      ([A-Za-z0-9_]+):", zh_block, re.M))
        en_keys = set(re.findall(r"^      ([A-Za-z0-9_]+):", en_block, re.M))

        self.assertEqual(zh_keys, en_keys)
        self.assertTrue(html_keys.issubset(zh_keys), f"missing i18n keys: {sorted(html_keys - zh_keys)}")


if __name__ == "__main__":
    unittest.main()
