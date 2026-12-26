"""In-memory fakes for gpiod v1/v2 bindings and DHT11 pulse waveforms."""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import timedelta
from enum import Enum
from types import SimpleNamespace
from typing import Any, Callable


def make_frame_bytes(
    hum_int: int = 50,
    hum_dec: int = 0,
    temp_int: int = 25,
    temp_dec: int = 0,
    *,
    negative_temp: bool = False,
    checksum_override: int | None = None,
) -> list[int]:
    """Build 5 DHT11 data bytes with a valid (or overridden) checksum."""
    b3 = (temp_dec & 0x7F) | (0x80 if negative_temp else 0)
    data = [hum_int & 0xFF, hum_dec & 0xFF, temp_int & 0xFF, b3]
    checksum = sum(data) & 0xFF
    data.append(checksum if checksum_override is None else checksum_override)
    return data


def build_dht11_edges(
    data: list[int] | None = None,
    *,
    include_release_edge: bool = True,
    base_ts_ns: int = 1_000_000_000,
    host_high_us: float = 30.0,
    response_low_us: float = 80.0,
    response_high_us: float = 80.0,
    bit_low_us: float = 50.0,
    zero_high_us: float = 27.0,
    one_high_us: float = 70.0,
    jitter_ns: int = 0,
    seed: int = 1,
    drop_indices: set[int] | None = None,
    include_trailing_edge: bool = True,
) -> list[tuple[int, bool]]:
    """Build ``(timestamp_ns, is_rising)`` edges for one DHT11 frame.

    Canonical indices without drops:
      0 = R0 (host release rising, optional), 1 = F1 (response low start),
      2 = R1 (response high start), 3 = F2 (response high end),
      4..83 = 40 pairs of (bit rising, bit falling).
    """
    if data is None:
        data = make_frame_bytes()
    if len(data) != 5:
        raise ValueError("data must have exactly 5 bytes")

    bits: list[int] = []
    for byte in data:
        for shift in range(7, -1, -1):
            bits.append((byte >> shift) & 1)

    rng = random.Random(seed)

    def jitter() -> int:
        return rng.randint(-jitter_ns, jitter_ns) if jitter_ns else 0

    edges: list[tuple[int, bool]] = []
    t = base_ts_ns
    if include_release_edge:
        edges.append((t, True))
        t += int(host_high_us * 1000) + jitter()
        edges.append((t, False))

    # End of host high (or release point) -> sensor pulls low for response_low_us.
    t += int(response_low_us * 1000) + jitter()
    edges.append((t, True))  # R1
    t += int(response_high_us * 1000) + jitter()
    edges.append((t, False))  # F2

    for bit in bits:
        t += int(bit_low_us * 1000) + jitter()
        edges.append((t, True))
        high_us = one_high_us if bit else zero_high_us
        t += int(high_us * 1000) + jitter()
        edges.append((t, False))

    if include_trailing_edge:
        t += int(50_000) + jitter()
        edges.append((t, True))

    if drop_indices:
        edges = [ev for i, ev in enumerate(edges) if i not in drop_indices]
    return edges


class FakeLineEventV1:
    RISING_EDGE = 1
    FALLING_EDGE = 2

    def __init__(self, event_type: int, timestamp_ns: int, source: Any = None) -> None:
        self.type = event_type
        self.sec = int(timestamp_ns // 1_000_000_000)
        self.nsec = int(timestamp_ns % 1_000_000_000)
        self.source = source


class FakeGpiodV1Module:
    """Mimics the C-extension ``gpiod`` module shipped in python3-libgpiod 1.6.x."""

    def __init__(self) -> None:
        self.LINE_REQ_DIR_AS_IS = 0
        self.LINE_REQ_DIR_IN = 1
        self.LINE_REQ_DIR_OUT = 2
        self.LINE_REQ_EV_FALLING_EDGE = 3
        self.LINE_REQ_EV_RISING_EDGE = 4
        self.LINE_REQ_EV_BOTH_EDGES = 5
        self.LINE_REQ_FLAG_OPEN_DRAIN = 1
        self.LINE_REQ_FLAG_OPEN_SOURCE = 2
        self.LINE_REQ_FLAG_ACTIVE_LOW = 4
        self.LINE_REQ_FLAG_BIAS_PULL_UP = 16
        self.OPEN_LOOKUP = 0
        self.OPEN_BY_PATH = 2

        self.LineEvent = FakeLineEventV1
        self.fail_bias_requests = False
        self.request_failures: list[Exception] = []
        self.on_request: Callable[[Any, dict[str, Any]], None] | None = None
        self.chips: list[Any] = []

        module = self

        class Chip:
            def __init__(self, descr: str, how: int = 0) -> None:
                self.descr = descr
                self.how = how
                self.closed = False
                self.lines: dict[int, Line] = {}
                module.chips.append(self)

            def get_line(self, offset: int) -> Line:
                if self.closed:
                    raise RuntimeError("chip is closed")
                if offset not in self.lines:
                    self.lines[offset] = Line(module, self, offset)
                return self.lines[offset]

            def close(self) -> None:
                self.closed = True

        class Line:
            def __init__(self, mod: Any, chip: Chip, offset: int) -> None:
                self.module = mod
                self.chip = chip
                self._offset = offset
                self._requested = False
                self._type: int | None = None
                self._flags = 0
                self.events: list[FakeLineEventV1] = []
                self.op_log: list[str] = []
                self.requests: list[dict[str, Any]] = []
                self.wait_calls: list[tuple[int, int]] = []

            def offset(self) -> int:
                return self._offset

            def is_requested(self) -> bool:
                return self._requested

            def request(
                self,
                consumer: str,
                type: int = 0,
                flags: int = 0,
                default_val: int | None = None,
            ) -> None:
                self.op_log.append(f"request:{type}")
                params = {
                    "consumer": consumer,
                    "type": type,
                    "flags": flags,
                    "default_val": default_val,
                }
                self.requests.append(params)
                if self._requested:
                    raise OSError(16, "Device or resource busy")
                if (
                    module.fail_bias_requests
                    and flags & module.LINE_REQ_FLAG_BIAS_PULL_UP
                ):
                    raise OSError(22, "Invalid argument")
                if module.request_failures:
                    exc = module.request_failures.pop(0)
                    raise exc
                self._requested = True
                self._type = type
                self._flags = flags
                if type == module.LINE_REQ_DIR_OUT and default_val is not None:
                    self._last_default_val = default_val
                if module.on_request is not None:
                    module.on_request(self, params)

            def release(self) -> None:
                self.op_log.append("release")
                self._requested = False

            def event_wait(self, sec: int = 0, nsec: int = 0) -> bool:
                self.wait_calls.append((sec, nsec))
                if self._type != module.LINE_REQ_EV_BOTH_EDGES:
                    raise OSError(1, "Operation not permitted")
                return bool(self.events)

            def event_read_multiple(self) -> list[FakeLineEventV1]:
                if not self.events:
                    raise AssertionError(
                        "event_read_multiple called with empty queue (would block)"
                    )
                batch = self.events[:16]
                del self.events[:16]
                return batch

        self.Chip = Chip
        self.Line = Line


class FakeValue(Enum):
    INACTIVE = 0
    ACTIVE = 1


class FakeDirection(Enum):
    AS_IS = 0
    INPUT = 1
    OUTPUT = 2


class FakeBias(Enum):
    AS_IS = 0
    UNKNOWN = 1
    DISABLED = 2
    PULL_UP = 3
    PULL_DOWN = 4


class FakeDrive(Enum):
    PUSH_PULL = 1
    OPEN_DRAIN = 2


class FakeEdge(Enum):
    NONE = 0
    RISING = 1
    FALLING = 2
    BOTH = 3


class FakeClock(Enum):
    MONOTONIC = 0
    REALTIME = 1


class FakeEdgeEventType(Enum):
    RISING_EDGE = 1
    FALLING_EDGE = 2


@dataclass
class FakeLineSettings:
    direction: FakeDirection = FakeDirection.AS_IS
    edge_detection: FakeEdge = FakeEdge.NONE
    bias: FakeBias = FakeBias.AS_IS
    drive: FakeDrive = FakeDrive.PUSH_PULL
    active_low: bool = False
    debounce_period: timedelta = field(default_factory=timedelta)
    output_value: FakeValue = FakeValue.INACTIVE


class FakeEdgeEventV2:
    Type = FakeEdgeEventType

    def __init__(
        self,
        event_type: FakeEdgeEventType,
        timestamp_ns: int,
        line_offset: int,
        global_seqno: int,
        line_seqno: int,
    ) -> None:
        self.event_type = event_type
        self.timestamp_ns = timestamp_ns
        self.line_offset = line_offset
        self.global_seqno = global_seqno
        self.line_seqno = line_seqno


class FakeGpiodV2Module:
    """Mimics the pure-Python package ``gpiod`` shipped in libgpiod 2.x."""

    def __init__(self) -> None:
        self.LineSettings = FakeLineSettings
        self.EdgeEvent = FakeEdgeEventV2
        self.line = SimpleNamespace(
            Value=FakeValue,
            Direction=FakeDirection,
            Bias=FakeBias,
            Drive=FakeDrive,
            Edge=FakeEdge,
            Clock=FakeClock,
        )
        self.fail_initial_bias = False
        self.fail_reconfigure_bias = False
        self.on_reconfigure: Callable[[Any, dict[int, FakeLineSettings]], None] | None = None
        self.chips: list[Any] = []

        module = self

        class LineRequest:
            def __init__(self, config: dict[int, FakeLineSettings], event_buffer_size: int | None) -> None:
                self.settings_by_pin = dict(config)
                self.event_buffer_size = event_buffer_size
                self.reconfigure_calls: list[dict[int, FakeLineSettings]] = []
                self.wait_calls: list[Any] = []
                self.events: list[FakeEdgeEventV2] = []
                self.released = False
                self.release_calls = 0
                self._next_seqno = 1

            def reconfigure_lines(self, config: dict[int, FakeLineSettings]) -> None:
                if self.released:
                    raise RuntimeError("GPIO lines have been released")
                self.reconfigure_calls.append(dict(config))
                for pin, settings in config.items():
                    if (
                        module.fail_reconfigure_bias
                        and settings.bias == FakeBias.PULL_UP
                    ):
                        raise OSError(22, "Invalid argument")
                    self.settings_by_pin[pin] = settings
                if module.on_reconfigure is not None:
                    module.on_reconfigure(self, config)

            def enqueue_edges(self, edges: list[tuple[int, bool]], pin: int = 0, start_seqno: int | None = None) -> None:
                seq = self._next_seqno if start_seqno is None else start_seqno
                for ts_ns, is_rising in edges:
                    self.events.append(
                        FakeEdgeEventV2(
                            FakeEdgeEventType.RISING_EDGE if is_rising else FakeEdgeEventType.FALLING_EDGE,
                            ts_ns,
                            pin,
                            seq,
                            seq,
                        )
                    )
                    seq += 1
                self._next_seqno = max(self._next_seqno, seq)

            def wait_edge_events(self, timeout: Any = None) -> bool:
                self.wait_calls.append(timeout)
                return bool(self.events)

            def read_edge_events(self, max_events: int | None = None) -> list[FakeEdgeEventV2]:
                if not self.events:
                    raise AssertionError(
                        "read_edge_events called with empty queue (would block)"
                    )
                if max_events is None:
                    batch = self.events[:]
                    del self.events[:]
                else:
                    batch = self.events[:max_events]
                    del self.events[:max_events]
                return batch

            def release(self) -> None:
                self.released = True
                self.release_calls += 1

        class Chip:
            def __init__(self, path: str) -> None:
                self.path = path
                self.closed = False
                self.request_lines_calls: list[dict[str, Any]] = []
                self.requests: list[LineRequest] = []
                module.chips.append(self)

            def request_lines(
                self,
                config: dict[int, FakeLineSettings],
                consumer: str | None = None,
                event_buffer_size: int | None = None,
                output_values: dict[int, FakeValue] | None = None,
            ) -> LineRequest:
                if self.closed:
                    raise RuntimeError("I/O operation on closed chip")
                self.request_lines_calls.append(
                    {
                        "config": dict(config),
                        "consumer": consumer,
                        "event_buffer_size": event_buffer_size,
                    }
                )
                for settings in config.values():
                    if (
                        module.fail_initial_bias
                        and settings.bias == FakeBias.PULL_UP
                    ):
                        raise OSError(22, "Invalid argument")
                req = LineRequest(config, event_buffer_size)
                self.requests.append(req)
                return req

            def close(self) -> None:
                if self.closed:
                    raise RuntimeError("I/O operation on closed chip")
                self.closed = True

        self.Chip = Chip
        self.LineRequest = LineRequest


class FakeClockSource:
    def __init__(self, start: float = 100.0) -> None:
        self.now = start
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += max(0.0, seconds)


class ScriptedGpioHandle:
    """Implements the adapter protocol expected by ``DHT11``.

    ``captures`` is a list of items consumed one per ``start_capture()`` call;
    each item is either an edge list to serve or an Exception to raise.
    """

    def __init__(
        self,
        captures: list[Any],
        *,
        batch_size: int = 16,
        on_drive_low: Callable[[], None] | None = None,
    ) -> None:
        self.captures = list(captures)
        self.batch_size = batch_size
        self.on_drive_low = on_drive_low
        self.drive_errors: list[Exception] = []
        self.calls: list[str] = []
        self.wait_timeouts: list[float] = []
        self._pending: list[tuple[int, bool]] = []
        self.closed = False
        self.close_calls = 0

    def drive_low(self) -> None:
        self.calls.append("drive_low")
        if self.drive_errors:
            raise self.drive_errors.pop(0)
        if self.on_drive_low is not None:
            self.on_drive_low()

    def start_capture(self) -> None:
        self.calls.append("start_capture")
        item = self.captures.pop(0) if self.captures else []
        if isinstance(item, Exception):
            raise item
        self._pending = list(item)

    def wait_events(self, timeout_s: float) -> bool:
        self.wait_timeouts.append(timeout_s)
        return bool(self._pending)

    def read_events(self) -> list[tuple[int, bool]]:
        batch = self._pending[: self.batch_size]
        del self._pending[: self.batch_size]
        return batch

    def close(self) -> None:
        self.closed = True
        self.close_calls += 1
