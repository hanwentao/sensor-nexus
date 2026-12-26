"""Aosong DHT11 temperature/humidity sensor over GPIO using python3-libgpiod."""

from __future__ import annotations

import threading
import time
from typing import TYPE_CHECKING, Any, Callable

from ..calibration import Calibration
from .base import Sensor, SensorError

if TYPE_CHECKING:
    from ..config import SensorConfig

DHT11_CONSUMER = "sensor-nexus-dht11"
DHT11_DEFAULT_GPIO_CHIP = 0
DHT11_START_LOW_S = 0.018
DHT11_MIN_INTERVAL_S = 1.1
DHT11_MAX_ATTEMPTS = 4
DHT11_CAPTURE_TIMEOUT_S = 0.05
DHT11_EVENT_BUFFER_SIZE = 128
DHT11_MAX_CAPTURE_EVENTS = 256
DHT11_MAX_POLLS = 1000

# GPIO offset bounds enforced for configuration and constructor arguments.
GPIO_MAX_OFFSET = 1023
GPIO_MAX_CHIP_INDEX = 1023

# DHT11 timing windows in nanoseconds:
# - Response high is ~80 us preceded by ~80 us response low (bit lows are ~50 us).
# - Bit 0 high is ~26-28 us, bit 1 high is ~70 us, bit low is ~50 us.
PRE_LOW_MIN_NS = 55_000
PRE_LOW_MAX_NS = 110_000
PRE_HIGH_MIN_NS = 55_000
PRE_HIGH_MAX_NS = 105_000
BIT_LOW_MIN_NS = 15_000
BIT_LOW_MAX_NS = 105_000
BIT_ZERO_MIN_NS = 5_000
BIT_ZERO_MAX_NS = 40_000
BIT_ONE_MIN_NS = 60_000
BIT_ONE_MAX_NS = 115_000

HUMIDITY_MIN = 0.0
HUMIDITY_MAX = 100.0
TEMPERATURE_MIN = -40.0
TEMPERATURE_MAX = 80.0

# From R1 (start of response high) through F_bit39 inclusive: 2 + 80 = 82 edges.
_MIN_CANDIDATE_EVENTS = 82


def _load_gpiod() -> Any:
    try:
        import gpiod
    except ImportError as exc:
        raise RuntimeError(
            "gpiod (python3-libgpiod) is not installed; on Raspberry Pi OS run: "
            "sudo apt install python3-libgpiod"
        ) from exc
    return gpiod


def _check_int_range(value: Any, name: str, max_value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer, got {value!r}")
    if not 0 <= value <= max_value:
        raise ValueError(f"{name} must be between 0 and {max_value}, got {value}")
    return value


def _is_pull_up_error(exc: Exception) -> bool:
    """Best-effort check whether an error may be caused by unsupported bias flags.

    Pull-up fallback is cheap and idempotent (line is unrequested or still owned by
    our request), so adapters also retry without bias on generic request errors.
    """
    err_no = getattr(exc, "errno", None)
    if err_no is None:
        return True
    return err_no in (22, 38, 95)  # EINVAL, ENOSYS, EOPNOTSUPP


class _GpiodLineV1:
    """Line handle for python3-libgpiod 1.6.x (LINE_REQ_* API).

    In libgpiod v1 an edge-event line cannot change direction via SET_CONFIG, and a
    direction linehandle does not emit edge events. We therefore release and
    immediately re-request the line as LINE_REQ_EV_BOTH_EDGES with two adjacent C
    calls and no Python work in between. The decoder syncs on the ~80 us response
    high pulse so missing the first response-low falling edge is tolerated.
    """

    def __init__(self, gpiod: Any, gpio_chip: int, pin: int) -> None:
        self._gpiod = gpiod
        self._pin = pin
        self._chip: Any = None
        self._line: Any = None
        self._pull_up_supported = True
        self._consumer = DHT11_CONSUMER
        self._dir_out_type = gpiod.LINE_REQ_DIR_OUT
        self._ev_both_type = gpiod.LINE_REQ_EV_BOTH_EDGES
        self._pull_up_flag = gpiod.LINE_REQ_FLAG_BIAS_PULL_UP
        self._rising_event_type = gpiod.LineEvent.RISING_EDGE
        try:
            self._chip = gpiod.Chip(
                f"/dev/gpiochip{gpio_chip}", gpiod.OPEN_BY_PATH
            )
            self._line = self._chip.get_line(pin)
        except Exception:
            self.close()
            raise

    def drive_low(self) -> None:
        line = self._line
        if line is None:
            raise RuntimeError("GPIO line is closed")
        if line.is_requested():
            line.release()
        line.request(
            consumer=self._consumer,
            type=self._dir_out_type,
            flags=0,
            default_val=0,
        )

    def start_capture(self) -> None:
        line = self._line
        if line is None:
            raise RuntimeError("GPIO line is closed")
        # Keep these two calls strictly back-to-back: DHT11 pulls the bus low
        # 20-40 us after release and we must be listening well before that.
        release = line.release
        request = line.request
        consumer = self._consumer
        req_type = self._ev_both_type
        flags = self._pull_up_flag if self._pull_up_supported else 0
        release()
        try:
            request(consumer=consumer, type=req_type, flags=flags)
        except Exception as exc:
            if not flags or not _is_pull_up_error(exc):
                raise
            self._pull_up_supported = False
            request(consumer=consumer, type=req_type, flags=0)

    def wait_events(self, timeout_s: float) -> bool:
        if self._line is None:
            raise RuntimeError("GPIO line is closed")
        total_ns = int(max(0.0, float(timeout_s)) * 1_000_000_000)
        sec, nsec = divmod(total_ns, 1_000_000_000)
        return bool(self._line.event_wait(sec, nsec))

    def read_events(self) -> list[tuple[int, bool]]:
        if self._line is None:
            raise RuntimeError("GPIO line is closed")
        rising = self._rising_event_type
        return [
            (ev.sec * 1_000_000_000 + ev.nsec, ev.type == rising)
            for ev in self._line.event_read_multiple()
        ]

    def close(self) -> None:
        line, chip = self._line, self._chip
        self._line = None
        self._chip = None
        if line is not None:
            try:
                line.release()
            except Exception:
                pass
        if chip is not None:
            try:
                chip.close()
            except Exception:
                pass


class _GpiodLineV2:
    """Line handle for python3-libgpiod 2.x (LineSettings / LineRequest API)."""

    def __init__(
        self,
        gpiod: Any,
        gpio_chip: int,
        pin: int,
        event_buffer_size: int = DHT11_EVENT_BUFFER_SIZE,
    ) -> None:
        self._gpiod = gpiod
        self._pin = pin
        self._chip: Any = None
        self._req: Any = None
        self._pull_up_supported = True
        self._last_line_seqno: int | None = None
        line_mod = gpiod.line
        self._dir_input = line_mod.Direction.INPUT
        self._dir_output = line_mod.Direction.OUTPUT
        self._edge_both = line_mod.Edge.BOTH
        self._edge_none = line_mod.Edge.NONE
        self._bias_pull_up = line_mod.Bias.PULL_UP
        self._bias_as_is = line_mod.Bias.AS_IS
        self._value_inactive = line_mod.Value.INACTIVE
        self._rising_event_type = gpiod.EdgeEvent.Type.RISING_EDGE
        self._linesettings_cls = gpiod.LineSettings
        try:
            self._chip = gpiod.Chip(f"/dev/gpiochip{gpio_chip}")
            self._req = self._request_initial(event_buffer_size)
        except Exception:
            self.close()
            raise

    def _input_edge_settings(self):
        if self._pull_up_supported:
            return self._linesettings_cls(
                direction=self._dir_input,
                edge_detection=self._edge_both,
                bias=self._bias_pull_up,
            )
        return self._linesettings_cls(
            direction=self._dir_input,
            edge_detection=self._edge_both,
        )

    def _request_initial(self, event_buffer_size: int):
        try:
            return self._chip.request_lines(
                config={self._pin: self._input_edge_settings()},
                consumer=DHT11_CONSUMER,
                event_buffer_size=event_buffer_size,
            )
        except Exception as exc:
            if not self._pull_up_supported or not _is_pull_up_error(exc):
                raise
            self._pull_up_supported = False
            return self._chip.request_lines(
                config={self._pin: self._input_edge_settings()},
                consumer=DHT11_CONSUMER,
                event_buffer_size=event_buffer_size,
            )

    def drive_low(self) -> None:
        req = self._req
        if req is None:
            raise RuntimeError("GPIO line request is closed")
        # Drain any edges from the idle period so capture starts with a clean queue.
        # Sequence gaps among stale idle events do not fail the new measurement;
        # the last drained sequence number becomes the baseline for the capture.
        for _ in range(16):
            if not req.wait_edge_events(0):
                break
            drained = req.read_edge_events()
            if drained:
                self._last_line_seqno = drained[-1].line_seqno

        out_settings = self._linesettings_cls(
            direction=self._dir_output,
            edge_detection=self._edge_none,
            output_value=self._value_inactive,
        )
        req.reconfigure_lines({self._pin: out_settings})

    def start_capture(self) -> None:
        req = self._req
        if req is None:
            raise RuntimeError("GPIO line request is closed")
        try:
            req.reconfigure_lines({self._pin: self._input_edge_settings()})
        except Exception as exc:
            if not self._pull_up_supported or not _is_pull_up_error(exc):
                raise
            self._pull_up_supported = False
            req.reconfigure_lines({self._pin: self._input_edge_settings()})

    def _convert_events(self, events: Any) -> list[tuple[int, bool]]:
        rising = self._rising_event_type
        out: list[tuple[int, bool]] = []
        for ev in events:
            seq = ev.line_seqno
            if (
                self._last_line_seqno is not None
                and seq != self._last_line_seqno + 1
            ):
                raise RuntimeError(
                    f"DHT11 GPIO edge buffer overflow (line_seqno "
                    f"{self._last_line_seqno} -> {seq})"
                )
            self._last_line_seqno = seq
            out.append((ev.timestamp_ns, ev.event_type == rising))
        return out

    def wait_events(self, timeout_s: float) -> bool:
        if self._req is None:
            raise RuntimeError("GPIO line request is closed")
        return bool(self._req.wait_edge_events(max(0.0, float(timeout_s))))

    def read_events(self) -> list[tuple[int, bool]]:
        if self._req is None:
            raise RuntimeError("GPIO line request is closed")
        return self._convert_events(self._req.read_edge_events())

    def close(self) -> None:
        req, chip = self._req, self._chip
        self._req = None
        self._chip = None
        if req is not None:
            try:
                req.release()
            except Exception:
                pass
        if chip is not None:
            try:
                chip.close()
            except Exception:
                pass


def _default_gpio_factory(gpio_chip: int, pin: int) -> Any:
    gpiod = _load_gpiod()
    if hasattr(gpiod, "LineSettings") and hasattr(gpiod, "Chip"):
        return _GpiodLineV2(gpiod, gpio_chip, pin)
    if hasattr(gpiod, "LINE_REQ_EV_BOTH_EDGES") and hasattr(gpiod, "Chip"):
        return _GpiodLineV1(gpiod, gpio_chip, pin)
    raise RuntimeError(
        "unsupported gpiod Python bindings (expected python3-libgpiod 1.6+ or gpiod 2.x)"
    )


def _decode_candidate(edges: list[tuple[int, bool]], r: int) -> dict[str, float]:
    bits: list[int] = []
    for k in range(40):
        prev_fall_idx = r + 1 + 2 * k
        rise_idx = r + 2 + 2 * k
        fall_idx = r + 3 + 2 * k
        prev_fall_ts, prev_is_rising = edges[prev_fall_idx]
        rise_ts, rise_is_rising = edges[rise_idx]
        fall_ts, fall_is_rising = edges[fall_idx]
        if prev_is_rising or not rise_is_rising or fall_is_rising:
            raise RuntimeError("DHT11 edges do not alternate during data bits")

        low_ns = rise_ts - prev_fall_ts
        high_ns = fall_ts - rise_ts
        if not BIT_LOW_MIN_NS <= low_ns <= BIT_LOW_MAX_NS:
            raise RuntimeError(f"DHT11 bit low pulse out of range: {low_ns} ns")
        if BIT_ZERO_MIN_NS <= high_ns <= BIT_ZERO_MAX_NS:
            bits.append(0)
        elif BIT_ONE_MIN_NS <= high_ns <= BIT_ONE_MAX_NS:
            bits.append(1)
        else:
            raise RuntimeError(f"DHT11 ambiguous bit high pulse: {high_ns} ns")

    data: list[int] = []
    for byte_idx in range(5):
        value = 0
        for bit_idx in range(8):
            value = (value << 1) | bits[byte_idx * 8 + bit_idx]
        data.append(value)

    checksum = (data[0] + data[1] + data[2] + data[3]) & 0xFF
    if checksum != data[4]:
        raise RuntimeError(
            f"DHT11 checksum mismatch (expected {checksum:#x}, got {data[4]:#x})"
        )

    humidity = data[0] + data[1] * 0.1
    temp_magnitude = data[2] + (data[3] & 0x7F) * 0.1
    temperature = -temp_magnitude if (data[3] & 0x80) else temp_magnitude

    if not HUMIDITY_MIN <= humidity <= HUMIDITY_MAX:
        raise RuntimeError(f"DHT11 humidity out of range: {humidity:.2f}")
    if not TEMPERATURE_MIN <= temperature <= TEMPERATURE_MAX:
        raise RuntimeError(f"DHT11 temperature out of range: {temperature:.2f}")

    return {
        "temperature_c": round(temperature, 2),
        "humidity_percent": round(humidity, 2),
    }


def decode_dht11_edges(edges: list[tuple[int, bool]]) -> dict[str, float]:
    """Decode DHT11 edges given as ``(timestamp_ns, is_rising)`` pairs.

    Syncs on the ~80 us response high pulse (``R1 -> F2``) so a missed response-low
    start edge (possible right after releasing the bus) is tolerated. Searches all
    plausible preamble candidates and returns the first frame passing timing,
    checksum, and range checks. Raises ``RuntimeError`` on failure.
    """
    for i in range(1, len(edges)):
        if edges[i][0] < edges[i - 1][0]:
            raise RuntimeError("DHT11 edge timestamps are not monotonic")

    candidates: list[int] = []
    for r in range(len(edges) - 1):
        ts_rise, is_rising = edges[r]
        ts_fall, next_is_rising = edges[r + 1]
        if not is_rising or next_is_rising:
            continue
        width = ts_fall - ts_rise
        if not PRE_HIGH_MIN_NS <= width <= PRE_HIGH_MAX_NS:
            continue
        # When a falling edge precedes R1 it should be F1 ending an ~80 us response
        # low, not a ~50 us bit low. Skipping data-bit highs cuts false candidates.
        if r >= 1 and not edges[r - 1][1]:
            pre_low = ts_rise - edges[r - 1][0]
            if not PRE_LOW_MIN_NS <= pre_low <= PRE_LOW_MAX_NS:
                continue
        candidates.append(r)

    if not candidates:
        raise RuntimeError("DHT11 response preamble (~80 us high pulse) not found")

    last_hard_error: RuntimeError | None = None
    incomplete_error: RuntimeError | None = None
    for r in candidates:
        if len(edges) < r + _MIN_CANDIDATE_EVENTS:
            if incomplete_error is None:
                incomplete_error = RuntimeError(
                    "incomplete DHT11 frame (need more edges)"
                )
            continue
        try:
            return _decode_candidate(edges, r)
        except RuntimeError as exc:
            last_hard_error = exc

    if last_hard_error is not None:
        raise last_hard_error
    if incomplete_error is not None:
        raise incomplete_error
    raise RuntimeError("invalid DHT11 frame")


class DHT11:
    """Low-level thread-safe DHT11 reader using python3-libgpiod.

    The line is driven low for the start signal, released with edge capture on,
    and decoded from kernel-timestamped edges. ``gpio_factory(gpio_chip, pin)``
    returns an opened handle implementing ``drive_low()``, ``start_capture()``,
    ``wait_events(timeout_s)``, ``read_events()`` and ``close()``.
    """

    def __init__(
        self,
        pin: int,
        gpio_chip: int = DHT11_DEFAULT_GPIO_CHIP,
        *,
        min_interval_s: float = DHT11_MIN_INTERVAL_S,
        max_attempts: int = DHT11_MAX_ATTEMPTS,
        start_low_s: float = DHT11_START_LOW_S,
        capture_timeout_s: float = DHT11_CAPTURE_TIMEOUT_S,
        max_capture_events: int = DHT11_MAX_CAPTURE_EVENTS,
        gpio_factory: Callable[[int, int], Any] | None = None,
        sleep: Callable[[float], None] | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.pin = _check_int_range(pin, "pin", GPIO_MAX_OFFSET)
        self.gpio_chip = _check_int_range(gpio_chip, "gpio_chip", GPIO_MAX_CHIP_INDEX)
        self.min_interval_s = float(min_interval_s)
        if self.min_interval_s < 0:
            raise ValueError("min_interval_s must be >= 0")
        self.max_attempts = int(max_attempts)
        if isinstance(max_attempts, bool) or self.max_attempts < 1:
            raise ValueError("max_attempts must be an integer >= 1")
        self.start_low_s = float(start_low_s)
        if self.start_low_s <= 0:
            raise ValueError("start_low_s must be > 0")
        self.capture_timeout_s = float(capture_timeout_s)
        if self.capture_timeout_s <= 0:
            raise ValueError("capture_timeout_s must be > 0")
        self.max_capture_events = int(max_capture_events)
        if self.max_capture_events < _MIN_CANDIDATE_EVENTS:
            raise ValueError(
                f"max_capture_events must be >= {_MIN_CANDIDATE_EVENTS}"
            )

        self._gpio_factory = gpio_factory or _default_gpio_factory
        self._sleep = sleep or time.sleep
        self._clock = clock or time.monotonic
        self._lock = threading.Lock()
        self._handle: Any = None
        self._last_start_at: float | None = None

    def _open(self) -> None:
        if self._handle is None:
            self._handle = self._gpio_factory(self.gpio_chip, self.pin)

    def _close(self) -> None:
        handle, self._handle = self._handle, None
        if handle is not None:
            try:
                handle.close()
            except Exception:
                pass

    def close(self) -> None:
        with self._lock:
            self._close()

    def _wait_min_interval(self) -> None:
        if self._last_start_at is not None:
            elapsed = self._clock() - self._last_start_at
            remaining = self.min_interval_s - elapsed
            if remaining > 0:
                self._sleep(remaining)

    def _read_once(self) -> dict[str, float]:
        handle = self._handle
        if handle is None:
            raise RuntimeError("DHT11 GPIO handle is not open")

        self._wait_min_interval()
        self._last_start_at = self._clock()
        handle.drive_low()
        self._sleep(self.start_low_s)
        handle.start_capture()

        deadline = self._clock() + self.capture_timeout_s
        edges: list[tuple[int, bool]] = []
        last_error: Exception | None = None

        for _ in range(DHT11_MAX_POLLS):
            now = self._clock()
            if now >= deadline or len(edges) >= self.max_capture_events:
                break
            if not handle.wait_events(deadline - now):
                break
            batch = handle.read_events()
            if batch:
                edges.extend(batch)
            if len(edges) >= _MIN_CANDIDATE_EVENTS:
                try:
                    return decode_dht11_edges(edges)
                except Exception as exc:
                    last_error = exc

        if last_error is not None:
            raise RuntimeError(f"DHT11 frame error: {last_error}") from last_error
        raise TimeoutError(
            f"DHT11 timed out waiting for response edges (got {len(edges)} edges)"
        )

    def read_raw(self) -> dict[str, float]:
        """Read uncalibrated temperature_c and humidity_percent values."""
        with self._lock:
            last_error: Exception | None = None
            for _ in range(self.max_attempts):
                try:
                    self._open()
                    return self._read_once()
                except Exception as exc:
                    last_error = exc
                    self._close()
            raise SensorError(
                f"DHT11 read failed on /dev/gpiochip{self.gpio_chip} "
                f"pin {self.pin}: {last_error}"
            ) from last_error


class DHT11Sensor(Sensor):
    """DHT11 driver plugin applying temperature/humidity ``Calibration``."""

    driver = "dht11"

    def __init__(
        self,
        config: SensorConfig,
        *,
        gpio_factory: Callable[[int, int], Any] | None = None,
        bus_factory: Callable[..., Any] | None = None,
        spi_factory: Callable[..., Any] | None = None,
    ) -> None:
        super().__init__(config)
        if config.pin is None:
            raise ValueError("dht11 sensor requires 'pin'")
        # bus_factory and spi_factory are accepted (and ignored) so callers using
        # a uniform factory signature do not fail with TypeError.
        del bus_factory, spi_factory
        self.calibration: Calibration = config.calibration
        self._reader = DHT11(
            pin=config.pin,
            gpio_chip=(
                config.gpio_chip
                if config.gpio_chip is not None
                else DHT11_DEFAULT_GPIO_CHIP
            ),
            gpio_factory=gpio_factory,
        )

    def _read_values(self) -> dict[str, float]:
        return self.calibration.apply(self._reader.read_raw())

    def _describe_hardware(self) -> dict[str, Any]:
        return {
            "interface": "gpio",
            "gpio_chip": self._reader.gpio_chip,
            "pin": self._reader.pin,
        }

    def _describe_calibration(self) -> dict[str, Any]:
        return self.calibration.describe()

    def close(self) -> None:
        with self._lock:
            self._reader.close()
