from __future__ import annotations

import json
import math
import os
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from sensor_nexus.history import downsample_lttb, parse_timestamp, read_history

BASE_DT = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
BASE_TS = BASE_DT.timestamp()


def iso_at(offset_seconds: float, tz_offset_hours: int = 0) -> str:
    tz = timezone(timedelta(hours=tz_offset_hours))
    return (BASE_DT.astimezone(tz) + timedelta(seconds=offset_seconds)).isoformat()


class ParseTimestampTests(unittest.TestCase):
    def test_iso_with_offsets_and_z(self) -> None:
        self.assertEqual(parse_timestamp("2026-01-01T12:00:00+00:00"), BASE_TS)
        self.assertEqual(parse_timestamp("2026-01-01T12:00:00Z"), BASE_TS)
        self.assertEqual(parse_timestamp("2026-01-01t12:00:00z"), BASE_TS)
        self.assertEqual(parse_timestamp(iso_at(0, tz_offset_hours=8)), BASE_TS)

    def test_epoch_numbers_and_numeric_strings(self) -> None:
        self.assertEqual(parse_timestamp(BASE_TS), BASE_TS)
        self.assertEqual(parse_timestamp(str(BASE_TS)), BASE_TS)
        self.assertEqual(parse_timestamp(0), 0.0)

    def test_naive_datetime_uses_local_timezone(self) -> None:
        dt = datetime(2026, 1, 1, 12, 0, 0)
        expected = dt.astimezone().timestamp()
        self.assertEqual(parse_timestamp("2026-01-01T12:00:00"), expected)

    def test_invalid_values_raise(self) -> None:
        for bad in ("", "not-a-time", "2026-13-99T99:99:99Z", float("nan"), float("inf"), True, None):
            with self.subTest(bad=bad):
                with self.assertRaises((ValueError, TypeError)):
                    parse_timestamp(bad)  # type: ignore[arg-type]


class DownsampleTests(unittest.TestCase):
    def _points(self, n: int) -> list[dict]:
        return [
            {"ts": BASE_TS + i * 60, "values": {"temperature_c": round(25.0 + math.sin(i / 5), 2), "humidity_percent": 50.0 + i}}
            for i in range(n)
        ]

    def test_lttb_reduces_and_preserves_endpoints(self) -> None:
        pts = self._points(500)
        out = downsample_lttb(pts, 60)
        self.assertEqual(len(out), 60)
        self.assertEqual(out[0], pts[0])
        self.assertEqual(out[-1], pts[-1])
        ts_list = [p["ts"] for p in out]
        self.assertEqual(ts_list, sorted(set(ts_list)))
        # Every sampled point is an exact original aligned sample.
        originals = {p["ts"]: p for p in pts}
        for p in out:
            self.assertEqual(p, originals[p["ts"]])

    def test_lttb_small_thresholds_and_noop(self) -> None:
        pts = self._points(10)
        self.assertEqual(downsample_lttb(pts, 20), pts)
        self.assertEqual(downsample_lttb(pts, 0), [])
        self.assertEqual(len(downsample_lttb(pts, 1)), 1)
        self.assertEqual(downsample_lttb(pts, 2), [pts[0], pts[-1]])
        for n in range(3, 25):
            out = downsample_lttb(self._points(n), 3)
            self.assertEqual(len(out), 3)


class ReadHistoryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = tempfile.mkdtemp(prefix="sensor-nexus-history-test-")
        self.path = os.path.join(self.tmpdir, "data.jsonl")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _write_lines(self, lines: list[str]) -> None:
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
            f.write("\n")

    @staticmethod
    def _rec(sensor: str, offset: float, temp: float, extra_values=None) -> str:
        values = {"temperature_c": temp, "pressure_hpa": 1013.25, "humidity_percent": 50.0}
        if extra_values:
            values.update(extra_values)
        return json.dumps(
            {
                "sensor": sensor,
                "driver": "bme280",
                "timestamp": iso_at(offset),
                "values": values,
            }
        )

    def test_disabled_and_missing_file(self) -> None:
        res = read_history(None, interval_seconds=300.0)
        self.assertFalse(res["enabled"])
        self.assertEqual(res["interval_seconds"], 300.0)
        self.assertEqual(res["series"], {})
        self.assertEqual(res["total_matched"], 0)

        res2 = read_history(os.path.join(self.tmpdir, "does-not-exist.jsonl"), end=BASE_TS, hours=1)
        self.assertTrue(res2["enabled"])
        self.assertEqual(res2["series"], {})
        self.assertFalse(res2["truncated"])

    def test_filters_by_window_and_sensor_and_sorts(self) -> None:
        self._write_lines(
            [
                self._rec("indoor", -7200, 20.0),  # outside default 1h window
                self._rec("indoor", -1200, 25.0),
                self._rec("outdoor", -1100, 15.0),
                self._rec("indoor", -600, 25.5),
                self._rec("indoor", 3600, 26.0),  # in future relative to end=BASE_TS
            ]
        )
        res = read_history(self.path, start=BASE_TS - 1800, end=BASE_TS)
        self.assertEqual(set(res["series"].keys()), {"indoor", "outdoor"})
        self.assertEqual([p["values"]["temperature_c"] for p in res["series"]["indoor"]], [25.0, 25.5])

        res_filtered = read_history(self.path, sensor="indoor", hours=0.25, end=BASE_TS)
        self.assertEqual(set(res_filtered["series"].keys()), {"indoor"})
        self.assertEqual(len(res_filtered["series"]["indoor"]), 1)
        self.assertEqual(res_filtered["series"]["indoor"][0]["ts"], BASE_TS - 600)

        # Unordered lines in the file are returned in ascending ts order.
        self._write_lines(
            [
                self._rec("a", -300, 24.0),
                self._rec("a", -900, 23.0),
                self._rec("a", -600, 23.5),
            ]
        )
        res_unsorted = read_history(self.path, end=BASE_TS, hours=1)
        ts_list = [p["ts"] for p in res_unsorted["series"]["a"]]
        self.assertEqual(ts_list, sorted(ts_list))

    def test_skips_malformed_lines_and_non_finite_values_and_dedupes(self) -> None:
        dup_ts = iso_at(-500)
        lines = [
            "not json at all",
            "{broken",
            "[1, 2, 3]",
            json.dumps({"old": 1}),
            self._rec("a", -1000, 24.0),
            self._rec("a", -500, 25.0),
            json.dumps(
                {
                    "sensor": "a",
                    "timestamp": dup_ts,
                    "values": {
                        "temperature_c": 26.5,
                        "humidity_percent": 50.0,
                        "bad_bool": True,
                        "bad_str": "oops",
                        "bad_nan": float("nan"),
                        "bad_inf": float("inf"),
                    },
                }
            ),
            json.dumps({"sensor": "a", "timestamp": iso_at(-400), "values": {"x": float("nan")}}),
            json.dumps({"sensor": "a", "timestamp": "invalid-date", "values": {"temperature_c": 20}}),
            json.dumps({"sensor": "", "timestamp": iso_at(-300), "values": {"temperature_c": 20}}),
        ]
        # Write raw allowing NaN literals like Python json.dumps emits.
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))  # deliberately no trailing newline

        res = read_history(self.path, sensor="a", start=BASE_TS - 3600, end=BASE_TS)
        pts = res["series"]["a"]
        self.assertEqual(len(pts), 2)
        # Duplicate timestamp keeps the later line in the file.
        self.assertEqual(pts[-1]["values"]["temperature_c"], 26.5)
        self.assertNotIn("bad_bool", pts[-1]["values"])
        self.assertNotIn("bad_nan", pts[-1]["values"])
        self.assertIn("humidity_percent", pts[-1]["values"])

    def test_partial_trailing_line_is_ignored(self) -> None:
        complete = self._rec("a", -100, 25.0)
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(complete + "\n" + '{"sensor": "a", "timestamp": "2026-01')
        res = read_history(self.path, end=BASE_TS, hours=1)
        self.assertEqual(len(res["series"]["a"]), 1)
        self.assertEqual(res["series"]["a"][0]["values"]["temperature_c"], 25.0)

    def test_chunk_boundary_reassembly_and_early_stop(self) -> None:
        lines = []
        for i in range(200):
            lines.append(self._rec("indoor", -200 * 60 + i * 60, 25.0 + i * 0.01))
            lines.append(self._rec("outdoor_longer_name", -200 * 60 + i * 60, 18.0 + i * 0.02))
        self._write_lines(lines)

        small_chunks = read_history(
            self.path,
            start=BASE_TS - 3600,
            end=BASE_TS,
            chunk_size=256,
        )
        big_chunks = read_history(
            self.path,
            start=BASE_TS - 3600,
            end=BASE_TS,
            chunk_size=65536,
        )
        self.assertEqual(small_chunks["series"], big_chunks["series"])
        self.assertFalse(small_chunks["truncated"])
        self.assertTrue(small_chunks["series"]["indoor"])

    def test_scan_caps_set_truncated_flag(self) -> None:
        lines = [self._rec("a", -10000 + i * 5, 25.0) for i in range(1000)]
        self._write_lines(lines)
        res = read_history(
            self.path,
            start=BASE_TS - 100000,
            end=BASE_TS,
            max_scan_bytes=2048,
            chunk_size=512,
        )
        self.assertTrue(res["truncated"])

        res2 = read_history(
            self.path,
            start=BASE_TS - 100000,
            end=BASE_TS,
            max_raw_records=10,
            chunk_size=1024,
        )
        self.assertTrue(res2["truncated"])

    def test_lttb_downsampling_via_read_history(self) -> None:
        lines = [self._rec("a", -50000 + i * 30, 25.0 + math.sin(i / 8)) for i in range(500)]
        self._write_lines(lines)
        res = read_history(self.path, sensor="a", start=BASE_TS - 60000, end=BASE_TS, limit=50)
        self.assertTrue(res["enabled"])
        self.assertEqual(res["total_matched"], 500)
        self.assertEqual(res["returned"], 50)
        self.assertEqual(len(res["series"]["a"]), 50)
        self.assertFalse(res["truncated"])

    def test_invalid_parameters_raise_value_error(self) -> None:
        for kwargs in (
            {"limit": 0},
            {"limit": 10001},
            {"hours": 0},
            {"hours": -1},
            {"hours": float("nan")},
            {"start": 200.0, "end": 100.0},
            {"start": float("inf")},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    read_history(self.path, **kwargs)


if __name__ == "__main__":
    unittest.main()
