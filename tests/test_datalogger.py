from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
import unittest

from sensor_nexus.datalogger import DataLogger

from tests.fake_smbus import StubSensor


class DataLoggerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.mkdtemp(prefix="sensor-nexus-test-")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_isolates_failing_and_disabled_sensors(self) -> None:
        good = StubSensor("good", values={"temperature_c": 20.5})
        bad = StubSensor("bad", error=RuntimeError("i2c offline"))
        disabled = StubSensor("disabled", log_enabled=False)
        path = os.path.join(self.tmpdir, "sub", "data.jsonl")
        import contextlib
        import io

        logger = DataLogger([good, bad, disabled], path, 3600.0)
        with contextlib.redirect_stderr(io.StringIO()):
            logger.start()
            try:
                written = logger.record_once()
            finally:
                logger.stop()

        self.assertEqual([w["sensor"] for w in written], ["good"])
        with open(path, encoding="utf-8") as f:
            lines = [json.loads(line) for line in f.read().splitlines() if line]
        # Background thread's immediate tick plus explicit record_once().
        self.assertGreaterEqual(len(lines), 2)
        self.assertTrue(all(line["sensor"] == "good" for line in lines))
        self.assertTrue(all(line["values"] == {"temperature_c": 20.5} for line in lines))

    def test_existing_file_without_trailing_newline_and_periodic_run(self) -> None:
        path = os.path.join(self.tmpdir, "data.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            f.write('{"old": 1}')  # no trailing newline

        logger = DataLogger([StubSensor("a")], path, interval_seconds=0.05)
        logger.start()
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            with open(path, encoding="utf-8") as f:
                if len(f.read().splitlines()) >= 3:
                    break
            time.sleep(0.01)
        logger.stop()

        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertGreaterEqual(len(lines), 3)
        self.assertEqual(json.loads(lines[0]), {"old": 1})
        for line in lines[1:]:
            self.assertEqual(json.loads(line)["sensor"], "a")

    def test_invalid_interval_rejected(self) -> None:
        with self.assertRaises(ValueError):
            DataLogger([], os.path.join(self.tmpdir, "x.jsonl"), interval_seconds=0)


if __name__ == "__main__":
    unittest.main()
