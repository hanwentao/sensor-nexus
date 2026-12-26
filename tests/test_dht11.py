from __future__ import annotations

import builtins
import unittest
from unittest import mock

from sensor_nexus.config import SensorConfig
from sensor_nexus.sensors import DRIVERS, create_sensor
from sensor_nexus.sensors.base import SensorError
from sensor_nexus.sensors.dht11 import (
    DHT11,
    DHT11Sensor,
    _GpiodLineV1,
    _GpiodLineV2,
    _default_gpio_factory,
    _load_gpiod,
    decode_dht11_edges,
)
from tests.fake_gpiod import (
    FakeClockSource,
    FakeDirection,
    FakeEdge,
    FakeBias,
    FakeGpiodV1Module,
    FakeGpiodV2Module,
    FakeValue,
    ScriptedGpioHandle,
    build_dht11_edges,
    make_frame_bytes,
)


class DecodeDHT11EdgesTests(unittest.TestCase):
    def test_integer_values_and_output_keys(self) -> None:
        edges = build_dht11_edges(make_frame_bytes(50, 0, 25, 0))
        out = decode_dht11_edges(edges)
        self.assertEqual(out, {"temperature_c": 25.0, "humidity_percent": 50.0})
        self.assertEqual(set(out), {"temperature_c", "humidity_percent"})

    def test_decimal_humidity_and_temperature(self) -> None:
        edges = build_dht11_edges(make_frame_bytes(53, 4, 26, 7))
        out = decode_dht11_edges(edges)
        self.assertAlmostEqual(out["temperature_c"], 26.7, places=2)
        self.assertAlmostEqual(out["humidity_percent"], 53.4, places=2)

    def test_negative_temperature_sign_bit(self) -> None:
        edges = build_dht11_edges(
            make_frame_bytes(45, 0, 5, 2, negative_temp=True)
        )
        out = decode_dht11_edges(edges)
        self.assertAlmostEqual(out["temperature_c"], -5.2, places=2)
        self.assertEqual(out["humidity_percent"], 45.0)

    def test_missing_release_and_response_falling_edges_still_decodes(self) -> None:
        # Canonical indices: 0=R0, 1=F1, 2=R1, 3=F2. Dropping 0 and 1 leaves R1 first.
        edges = build_dht11_edges(drop_indices={0, 1})
        out = decode_dht11_edges(edges)
        self.assertEqual(out, {"temperature_c": 25.0, "humidity_percent": 50.0})

        # Missing only F1 leaves non-alternating R0, R1 before F2; sync still works.
        edges_no_f1 = build_dht11_edges(drop_indices={1})
        out2 = decode_dht11_edges(edges_no_f1)
        self.assertEqual(out2, {"temperature_c": 25.0, "humidity_percent": 50.0})

    def test_small_jitter_tolerated(self) -> None:
        edges = build_dht11_edges(
            make_frame_bytes(48, 0, 24, 0), jitter_ns=2500, seed=7
        )
        out = decode_dht11_edges(edges)
        self.assertEqual(out["temperature_c"], 24.0)
        self.assertEqual(out["humidity_percent"], 48.0)

    def test_bad_checksum_rejected(self) -> None:
        edges = build_dht11_edges(make_frame_bytes(checksum_override=0x12))
        with self.assertRaisesRegex(RuntimeError, "checksum"):
            decode_dht11_edges(edges)

    def test_out_of_range_values_rejected_despite_valid_checksum(self) -> None:
        for bad_data in (
            make_frame_bytes(120, 0, 25, 0),  # humidity 120%
            make_frame_bytes(50, 0, 90, 0),   # temperature 90 C
        ):
            edges = build_dht11_edges(bad_data)
            with self.subTest(bad_data=bad_data):
                with self.assertRaisesRegex(RuntimeError, "out of range"):
                    decode_dht11_edges(edges)

    def test_dropped_bit_edges_and_noise_rejected(self) -> None:
        edges = build_dht11_edges(drop_indices={10, 11, 30})
        with self.assertRaises(RuntimeError):
            decode_dht11_edges(edges)

        noise = [(1_000_000 * i, i % 2 == 0) for i in range(100)]
        with self.assertRaises(RuntimeError):
            decode_dht11_edges(noise)

    def test_non_monotonic_timestamps_rejected(self) -> None:
        edges = build_dht11_edges()
        edges[10] = (edges[9][0] - 1, edges[10][1])
        with self.assertRaisesRegex(RuntimeError, "not monotonic"):
            decode_dht11_edges(edges)

    def test_valid_frame_found_after_false_preamble_candidate(self) -> None:
        # A bogus 80 us high pulse at the start followed by wrong bit timings.
        bogus = [(500_000_000, True), (500_080_000, False), (500_400_000, True)]
        real = build_dht11_edges(base_ts_ns=600_000_000)
        out = decode_dht11_edges(bogus + real)
        self.assertEqual(out, {"temperature_c": 25.0, "humidity_percent": 50.0})


class DHT11ReaderTests(unittest.TestCase):
    def _factory_for(self, handles: list[ScriptedGpioHandle]):
        calls: list[tuple[int, int]] = []

        def factory(gpio_chip: int, pin: int) -> ScriptedGpioHandle:
            calls.append((gpio_chip, pin))
            return handles.pop(0) if len(handles) > 1 else handles[0]

        return factory, calls

    def test_read_raw_and_handle_reuse(self) -> None:
        edges = build_dht11_edges()
        handle = ScriptedGpioHandle([edges, edges])
        factory, calls = self._factory_for([handle])
        clock = FakeClockSource()
        dht = DHT11(
            pin=4,
            gpio_chip=0,
            gpio_factory=factory,
            sleep=clock.sleep,
            clock=clock,
        )
        try:
            r1 = dht.read_raw()
            r2 = dht.read_raw()
        finally:
            dht.close()
        self.assertEqual(r1, {"temperature_c": 25.0, "humidity_percent": 50.0})
        self.assertEqual(r2, r1)
        self.assertEqual(calls, [(0, 4)])  # opened once, reused for second read
        self.assertEqual(handle.calls.count("drive_low"), 2)
        self.assertTrue(handle.closed)

    def test_start_low_duration_and_min_interval_between_reads(self) -> None:
        clock = FakeClockSource(100.0)
        start_times: list[float] = []
        edges = build_dht11_edges()
        handle = ScriptedGpioHandle(
            [edges, edges],
            on_drive_low=lambda: start_times.append(clock()),
        )
        factory, _ = self._factory_for([handle])
        dht = DHT11(
            pin=4,
            min_interval_s=1.1,
            gpio_factory=factory,
            sleep=clock.sleep,
            clock=clock,
        )
        try:
            dht.read_raw()
            dht.read_raw()
        finally:
            dht.close()

        self.assertEqual(handle.calls.count("drive_low"), 2)
        self.assertAlmostEqual(clock.sleeps[0], 0.018, places=6)
        self.assertEqual(len(start_times), 2)
        self.assertGreaterEqual(start_times[1] - start_times[0], 1.1 - 1e-9)

    def test_retry_on_bad_frame_reopens_handle_and_paces(self) -> None:
        clock = FakeClockSource(50.0)
        start_times: list[float] = []
        h1 = ScriptedGpioHandle(
            [build_dht11_edges(make_frame_bytes(checksum_override=1))],
            on_drive_low=lambda: start_times.append(clock()),
        )
        h2 = ScriptedGpioHandle(
            [build_dht11_edges()],
            on_drive_low=lambda: start_times.append(clock()),
        )
        factory, calls = self._factory_for([h1, h2])
        dht = DHT11(
            pin=17,
            gpio_chip=1,
            min_interval_s=1.1,
            max_attempts=3,
            gpio_factory=factory,
            sleep=clock.sleep,
            clock=clock,
        )
        try:
            out = dht.read_raw()
            self.assertEqual(out["temperature_c"], 25.0)
        finally:
            dht.close()

        self.assertTrue(h1.closed)
        self.assertFalse(h1 is h2)
        self.assertEqual(calls, [(1, 17), (1, 17)])
        self.assertEqual(len(start_times), 2)
        self.assertGreaterEqual(start_times[1] - start_times[0], 1.1 - 1e-9)

    def test_persistent_checksum_failure_raises_sensor_error(self) -> None:
        bad = build_dht11_edges(make_frame_bytes(checksum_override=0xFF))
        handles = [ScriptedGpioHandle([bad]) for _ in range(4)]
        factory, _ = self._factory_for(handles)
        dht = DHT11(
            pin=4,
            max_attempts=4,
            gpio_factory=factory,
            sleep=lambda s: None,
            clock=lambda: 0.0,
        )
        try:
            with self.assertRaises(SensorError) as ctx:
                dht.read_raw()
        finally:
            dht.close()
        self.assertIn("checksum", str(ctx.exception))
        self.assertIn("/dev/gpiochip0", str(ctx.exception))
        self.assertIn("pin 4", str(ctx.exception))
        self.assertTrue(all(h.closed for h in handles))

    def test_timeout_without_events_raises_sensor_error(self) -> None:
        handle = ScriptedGpioHandle([[], []])
        factory, _ = self._factory_for([handle])
        dht = DHT11(
            pin=4,
            max_attempts=2,
            min_interval_s=0.0,
            capture_timeout_s=0.05,
            gpio_factory=factory,
        )
        try:
            with self.assertRaises(SensorError) as ctx:
                dht.read_raw()
        finally:
            dht.close()
        self.assertIn("timed out", str(ctx.exception))
        self.assertTrue(all(t > 0 and t <= 0.05 + 1e-9 for t in handle.wait_timeouts))

    def test_continuous_noise_capped_by_max_events(self) -> None:
        class NoisyHandle(ScriptedGpioHandle):
            def wait_events(self, timeout_s: float) -> bool:
                return True

            def read_events(self) -> list[tuple[int, bool]]:
                # Return 16 noise edges every time without ever advancing a clock.
                base = self._noise_t
                self._noise_t += 160_000
                return [
                    (base + i * 10_000, i % 2 == 0) for i in range(16)
                ]

            def start_capture(self) -> None:
                self._noise_t = 1_000_000_000

        handle = NoisyHandle([])
        handle._noise_t = 1_000_000_000
        factory, _ = self._factory_for([handle])
        dht = DHT11(
            pin=4,
            max_attempts=1,
            min_interval_s=0.0,
            capture_timeout_s=10.0,
            gpio_factory=factory,
        )
        try:
            with self.assertRaises(SensorError):
                dht.read_raw()
        finally:
            dht.close()

    def test_factory_open_error_fails_without_min_interval_sleep(self) -> None:
        calls = []

        def factory(gpio_chip: int, pin: int):
            calls.append((gpio_chip, pin))
            raise OSError(2, "No such file or directory")

        sleeps: list[float] = []
        dht = DHT11(
            pin=4,
            max_attempts=3,
            gpio_factory=factory,
            sleep=lambda s: sleeps.append(s),
        )
        with self.assertRaises(SensorError) as ctx:
            dht.read_raw()
        self.assertIn("No such file or directory", str(ctx.exception))
        self.assertEqual(len(calls), 3)
        self.assertEqual(sleeps, [])

    def test_invalid_constructor_arguments_rejected(self) -> None:
        bad_kwargs = [
            {"pin": True},
            {"pin": -1},
            {"pin": 1024},
            {"pin": 4.5},
            {"pin": 4, "gpio_chip": -1},
            {"pin": 4, "gpio_chip": True},
            {"pin": 4, "max_attempts": 0},
            {"pin": 4, "max_attempts": True},
            {"pin": 4, "start_low_s": 0},
            {"pin": 4, "capture_timeout_s": 0},
            {"pin": 4, "min_interval_s": -0.1},
        ]
        for kwargs in bad_kwargs:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    DHT11(**kwargs)  # type: ignore[arg-type]


class GpiodV1AdapterTests(unittest.TestCase):
    def test_open_by_path_and_drive_low(self) -> None:
        fake = FakeGpiodV1Module()
        adapter = _GpiodLineV1(fake, 2, 4)
        try:
            self.assertEqual(fake.chips[0].descr, "/dev/gpiochip2")
            self.assertEqual(fake.chips[0].how, fake.OPEN_BY_PATH)
            adapter.drive_low()
            line = fake.chips[0].lines[4]
            self.assertTrue(line.is_requested())
            self.assertEqual(line.requests[-1]["type"], fake.LINE_REQ_DIR_OUT)
            self.assertEqual(line.requests[-1]["default_val"], 0)
            self.assertEqual(line.requests[-1]["flags"], 0)
            # Second drive_low releases previous handle first.
            adapter.drive_low()
            self.assertEqual(
                line.op_log,
                [
                    f"request:{fake.LINE_REQ_DIR_OUT}",
                    "release",
                    f"request:{fake.LINE_REQ_DIR_OUT}",
                ],
            )
        finally:
            adapter.close()

    def test_start_capture_releases_then_immediately_requests_edges(self) -> None:
        fake = FakeGpiodV1Module()
        adapter = _GpiodLineV1(fake, 0, 4)
        try:
            adapter.drive_low()
            line = fake.chips[0].lines[4]
            adapter.start_capture()
            self.assertEqual(
                line.op_log[-2:],
                ["release", f"request:{fake.LINE_REQ_EV_BOTH_EDGES}"],
            )
            last_req = line.requests[-1]
            self.assertEqual(last_req["flags"], fake.LINE_REQ_FLAG_BIAS_PULL_UP)
            self.assertIsNone(last_req["default_val"])
        finally:
            adapter.close()

    def test_wait_timeout_split_and_event_conversion(self) -> None:
        fake = FakeGpiodV1Module()
        adapter = _GpiodLineV1(fake, 0, 4)
        try:
            adapter.drive_low()
            adapter.start_capture()
            line = fake.chips[0].lines[4]

            self.assertFalse(adapter.wait_events(0.01))
            self.assertEqual(line.wait_calls[-1], (0, 10_000_000))

            ts1 = 12_345_000_000
            ts2 = ts1 + 80_000_000
            line.events.extend(
                [
                    fake.LineEvent(fake.LineEvent.RISING_EDGE, ts1),
                    fake.LineEvent(fake.LineEvent.FALLING_EDGE, ts2),
                ]
            )
            self.assertTrue(adapter.wait_events(0.05))
            self.assertEqual(line.wait_calls[-1], (0, 50_000_000))
            out = adapter.read_events()
            self.assertEqual(out, [(ts1, True), (ts2, False)])
            self.assertFalse(adapter.wait_events(1.25))
            self.assertEqual(line.wait_calls[-1], (1, 250_000_000))
        finally:
            adapter.close()

    def test_pull_up_fallback_and_non_bias_error_propagation(self) -> None:
        fake = FakeGpiodV1Module()
        fake.fail_bias_requests = True
        adapter = _GpiodLineV1(fake, 0, 4)
        try:
            adapter.drive_low()
            adapter.start_capture()
            line = fake.chips[0].lines[4]
            ev_reqs = [
                r for r in line.requests if r["type"] == fake.LINE_REQ_EV_BOTH_EDGES
            ]
            self.assertEqual(len(ev_reqs), 2)
            self.assertEqual(ev_reqs[0]["flags"], fake.LINE_REQ_FLAG_BIAS_PULL_UP)
            self.assertEqual(ev_reqs[1]["flags"], 0)
            # Second cycle remembers bias is unsupported and requests flags=0 once.
            adapter.drive_low()
            adapter.start_capture()
            ev_reqs = [
                r for r in line.requests if r["type"] == fake.LINE_REQ_EV_BOTH_EDGES
            ]
            self.assertEqual(len(ev_reqs), 3)
            self.assertEqual(ev_reqs[-1]["flags"], 0)
        finally:
            adapter.close()

        fake2 = FakeGpiodV1Module()
        adapter2 = _GpiodLineV1(fake2, 0, 4)
        try:
            adapter2.drive_low()
            fake2.request_failures.append(OSError(16, "Device or resource busy"))
            with self.assertRaises(OSError) as ctx:
                adapter2.start_capture()
            self.assertEqual(ctx.exception.errno, 16)
        finally:
            adapter2.close()

    def test_end_to_end_reader_with_fake_v1_module_two_cycles(self) -> None:
        fake = FakeGpiodV1Module()
        edges = build_dht11_edges()

        def on_request(line, params):
            if params["type"] == fake.LINE_REQ_EV_BOTH_EDGES:
                line.events = [fake.LineEvent(
                    fake.LineEvent.RISING_EDGE if rising else fake.LineEvent.FALLING_EDGE,
                    ts_ns,
                    line,
                ) for ts_ns, rising in edges]

        fake.on_request = on_request
        dht = DHT11(
            pin=4,
            min_interval_s=0.0,
            sleep=lambda s: None,
            gpio_factory=lambda chip_id, pin: _GpiodLineV1(fake, chip_id, pin),
        )
        try:
            for _ in range(2):
                self.assertEqual(
                    dht.read_raw(),
                    {"temperature_c": 25.0, "humidity_percent": 50.0},
                )
        finally:
            dht.close()
        chip = fake.chips[0]
        self.assertTrue(chip.closed)
        self.assertFalse(chip.lines[4].is_requested())

    def test_close_idempotent_and_closes_chip(self) -> None:
        fake = FakeGpiodV1Module()
        adapter = _GpiodLineV1(fake, 0, 4)
        adapter.drive_low()
        adapter.close()
        adapter.close()
        self.assertTrue(fake.chips[0].closed)
        self.assertFalse(fake.chips[0].lines[4].is_requested())


class GpiodV2AdapterTests(unittest.TestCase):
    def test_initial_request_and_reconfigure_modes(self) -> None:
        fake = FakeGpiodV2Module()
        adapter = _GpiodLineV2(fake, 1, 17)
        try:
            chip = fake.chips[0]
            self.assertEqual(chip.path, "/dev/gpiochip1")
            rl = chip.request_lines_calls[0]
            self.assertIn(17, rl["config"])
            self.assertEqual(rl["consumer"], "sensor-nexus-dht11")
            self.assertEqual(rl["event_buffer_size"], 128)
            self.assertEqual(rl["config"][17].direction, FakeDirection.INPUT)
            self.assertEqual(rl["config"][17].edge_detection, FakeEdge.BOTH)

            adapter.drive_low()
            req = chip.requests[0]
            out_s = req.reconfigure_calls[-1][17]
            self.assertEqual(out_s.direction, FakeDirection.OUTPUT)
            self.assertEqual(out_s.edge_detection, FakeEdge.NONE)
            self.assertEqual(out_s.output_value, FakeValue.INACTIVE)

            adapter.start_capture()
            in_s = req.reconfigure_calls[-1][17]
            self.assertEqual(in_s.direction, FakeDirection.INPUT)
            self.assertEqual(in_s.edge_detection, FakeEdge.BOTH)
        finally:
            adapter.close()

    def test_end_to_end_reader_with_fake_v2_module_two_cycles(self) -> None:
        fake = FakeGpiodV2Module()
        edges = build_dht11_edges()

        def on_reconfigure(req, config):
            for settings in config.values():
                if settings.direction == FakeDirection.INPUT and settings.edge_detection == FakeEdge.BOTH:
                    req.enqueue_edges(edges, pin=4)

        fake.on_reconfigure = on_reconfigure
        dht = DHT11(
            pin=4,
            gpio_chip=0,
            min_interval_s=0.0,
            gpio_factory=lambda chip_id, pin: _GpiodLineV2(fake, chip_id, pin),
        )
        try:
            self.assertEqual(
                dht.read_raw(),
                {"temperature_c": 25.0, "humidity_percent": 50.0},
            )
            # Second cycle drains leftover trailing edge and continues line_seqno.
            self.assertEqual(
                dht.read_raw(),
                {"temperature_c": 25.0, "humidity_percent": 50.0},
            )
        finally:
            dht.close()

        chip = fake.chips[0]
        req = chip.requests[0]
        self.assertTrue(req.released)
        self.assertTrue(chip.closed)

    def test_sequence_gap_during_capture_detected_as_overflow(self) -> None:
        fake = FakeGpiodV2Module()
        adapter = _GpiodLineV2(fake, 0, 4)
        try:
            adapter.drive_low()
            adapter.start_capture()
            req = fake.chips[0].requests[0]
            edges = build_dht11_edges()[:5]
            # Enqueue 5 events with a deliberate sequence-number jump on the 3rd.
            seq = 1
            for i, (ts, rising) in enumerate(edges):
                if i == 2:
                    seq += 5
                req.events.append(
                    fake.EdgeEvent(
                        fake.EdgeEvent.Type.RISING_EDGE if rising else fake.EdgeEvent.Type.FALLING_EDGE,
                        ts,
                        4,
                        seq,
                        seq,
                    )
                )
                seq += 1
            self.assertTrue(adapter.wait_events(0.01))
            with self.assertRaisesRegex(RuntimeError, "overflow"):
                adapter.read_events()
        finally:
            adapter.close()

    def test_pull_up_fallback_on_initial_and_reconfigure(self) -> None:
        fake = FakeGpiodV2Module()
        fake.fail_initial_bias = True
        adapter = _GpiodLineV2(fake, 0, 4)
        try:
            self.assertFalse(adapter._pull_up_supported)
            self.assertEqual(
                adapter._req.settings_by_pin[4].bias, FakeBias.AS_IS
            )
        finally:
            adapter.close()

        fake2 = FakeGpiodV2Module()
        adapter2 = _GpiodLineV2(fake2, 0, 4)
        try:
            adapter2.drive_low()
            fake2.fail_reconfigure_bias = True
            adapter2.start_capture()
            self.assertFalse(adapter2._pull_up_supported)
            self.assertEqual(
                adapter2._req.settings_by_pin[4].bias, FakeBias.AS_IS
            )
        finally:
            adapter2.close()

    def test_close_idempotent_even_when_chip_raises(self) -> None:
        fake = FakeGpiodV2Module()
        adapter = _GpiodLineV2(fake, 0, 4)
        adapter.close()
        adapter.close()  # must not raise despite chip already closed
        self.assertTrue(fake.chips[0].closed)


class DefaultFactoryAndPluginTests(unittest.TestCase):
    def test_default_factory_selects_v2_and_v1_and_rejects_unknown(self) -> None:
        fake_v2 = FakeGpiodV2Module()
        with mock.patch(
            "sensor_nexus.sensors.dht11._load_gpiod", return_value=fake_v2
        ):
            line = _default_gpio_factory(0, 4)
            self.assertIsInstance(line, _GpiodLineV2)
            line.close()

        fake_v1 = FakeGpiodV1Module()
        with mock.patch(
            "sensor_nexus.sensors.dht11._load_gpiod", return_value=fake_v1
        ):
            line = _default_gpio_factory(0, 4)
            self.assertIsInstance(line, _GpiodLineV1)
            line.close()

        with mock.patch(
            "sensor_nexus.sensors.dht11._load_gpiod",
            return_value=type("Empty", (), {})(),
        ):
            with self.assertRaisesRegex(RuntimeError, "unsupported gpiod"):
                _default_gpio_factory(0, 4)

    def test_load_gpiod_missing_raises_runtime_error_with_apt_hint(self) -> None:
        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == "gpiod":
                raise ImportError("No module named 'gpiod'")
            return real_import(name, *args, **kwargs)

        with mock.patch("builtins.__import__", side_effect=fake_import):
            with self.assertRaisesRegex(RuntimeError, "python3-libgpiod"):
                _load_gpiod()

    def test_dht11_sensor_lifecycle_calibration_and_describe(self) -> None:
        edges = build_dht11_edges(make_frame_bytes(50, 0, 25, 0))
        handle = ScriptedGpioHandle([edges])
        factory_calls = []

        def factory(chip_id: int, pin: int):
            factory_calls.append((chip_id, pin))
            return handle

        cfg = SensorConfig(
            id="room_dht",
            driver="dht11",
            pin=4,
            calibration={"temp_offset": 0.5, "humidity_offset": 1.0},
        )
        with mock.patch("sensor_nexus.sensors.dht11.time.sleep"):
            sensor = DHT11Sensor(cfg, gpio_factory=factory)
            desc = sensor.describe()
            self.assertEqual(desc["driver"], "dht11")
            self.assertEqual(desc["interface"], "gpio")
            self.assertEqual(desc["pin"], 4)
            self.assertEqual(desc["gpio_chip"], 0)
            self.assertTrue(desc["available"])  # base class: no recorded error yet
            self.assertIsNone(desc["last_read_at"])
            self.assertEqual(factory_calls, [])
            reading = sensor.read()
        try:
            # describe() did not touch hardware/factory before the first read.
            self.assertEqual(factory_calls, [(0, 4)])
            expected = cfg.calibration.apply(
                {"temperature_c": 25.0, "humidity_percent": 50.0}
            )
            self.assertEqual(reading["sensor"], "room_dht")
            self.assertEqual(reading["driver"], "dht11")
            self.assertIn("timestamp", reading)
            self.assertEqual(
                set(reading["values"]), {"temperature_c", "humidity_percent"}
            )
            self.assertEqual(reading["values"], expected)
            self.assertEqual(reading["values"]["temperature_c"], 25.5)
            self.assertNotEqual(reading["values"]["humidity_percent"], 51.0)
            self.assertTrue(sensor.describe()["available"])
            self.assertIsNotNone(sensor.describe()["last_read_at"])
        finally:
            sensor.close()
        self.assertTrue(handle.closed)

    def test_dht11_sensor_records_error_on_failure_and_recovers(self) -> None:
        bad = build_dht11_edges(make_frame_bytes(checksum_override=0x99))
        good = build_dht11_edges()
        handles = [
            ScriptedGpioHandle([bad]),
            ScriptedGpioHandle([bad]),
            ScriptedGpioHandle([bad]),
            ScriptedGpioHandle([bad]),
            ScriptedGpioHandle([good]),
        ]
        it = iter(handles)
        cfg = SensorConfig(id="d1", driver="dht11", pin=22)
        with mock.patch("sensor_nexus.sensors.dht11.time.sleep"):
            sensor = create_sensor(cfg, gpio_factory=lambda c, p: next(it))
            self.assertIsInstance(sensor, DHT11Sensor)
            self.assertIn("dht11", DRIVERS)
            try:
                with self.assertRaises(SensorError):
                    sensor.read()
                desc = sensor.describe()
                self.assertFalse(desc["available"])
                self.assertIsNotNone(desc["last_error"])
                self.assertIsNone(desc["last_read_at"])

                # Reader reopens cleanly on next read and recovers.
                recovered = sensor.read()["values"]
                self.assertTrue(sensor.describe()["available"])
                self.assertIsNone(sensor.describe()["last_error"])
            finally:
                sensor.close()
        self.assertEqual(
            recovered,
            {"temperature_c": 25.0, "humidity_percent": 50.0},
        )

    def test_dht11_sensor_without_pin_rejected(self) -> None:
        cfg = SensorConfig(id="x", driver="dht11", pin=4)
        cfg.pin = None
        with self.assertRaises(ValueError):
            DHT11Sensor(cfg)
