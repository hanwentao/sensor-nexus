from __future__ import annotations

import json
import threading
import unittest
import urllib.error
import urllib.request

from sensor_nexus import __version__
from sensor_nexus.http_server import SensorNexusHTTPServer
from sensor_nexus.sensors.base import SensorError

from tests.fake_smbus import StubSensor


class HTTPServerTests(unittest.TestCase):
    def _start_server(self, sensors) -> SensorNexusHTTPServer:
        server = SensorNexusHTTPServer(("127.0.0.1", 0), sensors, access_log=False)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def _stop() -> None:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3.0)

        self.addCleanup(_stop)
        return server

    def _request(self, server, path: str, method: str = "GET"):
        host, port = server.server_address[:2]
        url = f"http://{host}:{port}{path}"
        req = urllib.request.Request(url, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                body = json.loads(resp.read().decode("utf-8"))
                return resp.status, body, dict(resp.headers)
        except urllib.error.HTTPError as exc:
            try:
                body = json.loads(exc.read().decode("utf-8"))
                return exc.code, body, dict(exc.headers)
            finally:
                exc.close()

    def setUp(self) -> None:
        self.good = StubSensor("living_room", driver="bme280", values={"temperature_c": 25.3, "pressure_hpa": 1013.25})
        self.bad = StubSensor("broken", driver="bme280", error=SensorError("i2c bus error"))
        self.server = self._start_server([self.good, self.bad])

    def test_health_endpoint(self) -> None:
        status, body, headers = self._request(self.server, "/api/v1/health")
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["version"], __version__)
        self.assertIn("uptime_seconds", body)
        self.assertEqual(headers.get("Cache-Control"), "no-store")
        self.assertEqual(headers.get("Access-Control-Allow-Origin"), "*")
        self.assertTrue(headers.get("Content-Type", "").startswith("application/json"))

    def test_list_sensors(self) -> None:
        status, body, _ = self._request(self.server, "/api/v1/sensors")
        self.assertEqual(status, 200)
        self.assertEqual([s["id"] for s in body["sensors"]], ["living_room", "broken"])

    def test_get_single_sensor(self) -> None:
        status, body, _ = self._request(self.server, "/api/v1/sensors/living_room")
        self.assertEqual(status, 200)
        self.assertEqual(body["sensor"], "living_room")
        self.assertEqual(body["driver"], "bme280")
        self.assertEqual(body["values"]["temperature_c"], 25.3)
        self.assertIn("timestamp", body)

    def test_get_single_sensor_failure_and_unknown(self) -> None:
        status, body, _ = self._request(self.server, "/api/v1/sensors/broken")
        self.assertEqual(status, 503)
        self.assertIn("i2c bus error", body["error"])
        self.assertEqual(body["sensor"], "broken")

        status, body, _ = self._request(self.server, "/api/v1/sensors/missing")
        self.assertEqual(status, 404)
        self.assertIn("error", body)

        status, _, _ = self._request(self.server, "/api/v1/sensors/a/b")
        self.assertEqual(status, 404)

    def test_batch_readings_partial_and_total_failure(self) -> None:
        status, body, _ = self._request(self.server, "/api/v1/readings")
        self.assertEqual(status, 200)
        self.assertEqual(len(body["readings"]), 1)
        self.assertEqual(body["readings"][0]["sensor"], "living_room")
        self.assertEqual(len(body["errors"]), 1)
        self.assertEqual(body["errors"][0]["sensor"], "broken")

        only_bad = self._start_server([StubSensor("x", error=RuntimeError("down"))])
        status, body, _ = self._request(only_bad, "/api/v1/readings")
        self.assertEqual(status, 503)
        self.assertEqual(body["readings"], [])
        self.assertEqual(len(body["errors"]), 1)

    def test_mixed_bme280_and_dht11_batch_and_single_readings(self) -> None:
        bme = StubSensor(
            "bme_indoor",
            driver="bme280",
            values={"temperature_c": 25.0, "humidity_percent": 50.0, "pressure_hpa": 1013.25},
        )
        dht = StubSensor(
            "dht_indoor",
            driver="dht11",
            values={"temperature_c": 24.0, "humidity_percent": 48.0},
        )
        server = self._start_server([bme, dht])
        status, body, _ = self._request(server, "/api/v1/readings")
        self.assertEqual(status, 200)
        self.assertEqual(body["errors"], [])
        by_id = {r["sensor"]: r for r in body["readings"]}
        self.assertEqual(
            by_id["dht_indoor"]["values"],
            {"temperature_c": 24.0, "humidity_percent": 48.0},
        )
        self.assertNotIn("pressure_hpa", by_id["dht_indoor"]["values"])
        self.assertIn("pressure_hpa", by_id["bme_indoor"]["values"])

        status, body, _ = self._request(server, "/api/v1/sensors/dht_indoor")
        self.assertEqual(status, 200)
        self.assertEqual(body["driver"], "dht11")
        self.assertEqual(set(body["values"]), {"temperature_c", "humidity_percent"})

    def test_non_api_paths_not_found(self) -> None:
        # "/" serves the Web dashboard; other non-API paths remain 404.
        for path in ("/unknown", "/api/v2/readings"):
            status, _, _ = self._request(self.server, path)
            self.assertEqual(status, 404)

    def test_method_not_allowed_and_options(self) -> None:
        status, body, headers = self._request(self.server, "/api/v1/health", method="POST")
        self.assertEqual(status, 405)
        self.assertEqual(body["error"], "method not allowed")
        self.assertIn("GET", headers.get("Allow", ""))

        status, _, headers = self._request(self.server, "/api/v1/sensors", method="OPTIONS")
        self.assertEqual(status, 200)
        self.assertIn("GET", headers.get("Access-Control-Allow-Methods", ""))


if __name__ == "__main__":
    unittest.main()
