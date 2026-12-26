"""Deterministic clock and transport settings for local duel experiments."""

from dataclasses import dataclass
from random import Random
from typing import Iterator, Optional, Tuple, Union


MS_NS = 1_000_000
TICK_NS = 50 * MS_NS
MAX_RTT_NS = 150 * MS_NS


@dataclass(frozen=True)
class TickClock:
    phase_ns: int = 0
    period_ns: int = TICK_NS
    intervals_ns: Tuple[int, ...] = ()
    jitter_ns: int = 0

    def __post_init__(self):
        if type(self.phase_ns) is not int or self.phase_ns < 0:
            raise ValueError("clock phase must be a nonnegative integer")
        if any(type(interval) is not int or interval <= 0 for interval in (self.period_ns, *self.intervals_ns)):
            raise ValueError("clock intervals must be positive integers")
        if type(self.jitter_ns) is not int or not 0 <= self.jitter_ns < self.period_ns:
            raise ValueError("clock jitter must be a nonnegative integer smaller than its period")

    def interval_after(self, tick: int, rng: Optional[Random] = None) -> int:
        if tick < len(self.intervals_ns):
            return self.intervals_ns[tick]
        if self.jitter_ns:
            if rng is None:
                raise ValueError("clock jitter requires a random stream")
            return self.period_ns + rng.randint(-self.jitter_ns, self.jitter_ns)
        return self.period_ns


@dataclass(frozen=True)
class ClientFrameClock:
    """Frame polling with a 20 Hz game tick accumulator and a bounded catch-up batch."""

    frames: TickClock = TickClock(period_ns=16 * MS_NS)
    stall_ns: int = 0
    stall_probability: float = 0.0

    def __post_init__(self):
        if type(self.stall_ns) is not int or self.stall_ns < 0 or not 0 <= self.stall_probability <= 1:
            raise ValueError("expected a nonnegative stall length and a probability in [0, 1]")


ClientClock = Union[TickClock, ClientFrameClock]


def client_frames(clock: ClientClock, rng: Random) -> Iterator[Tuple[int, int]]:
    """Yield frame timestamps and counts of logical ticks after inbound task draining."""
    direct = isinstance(clock, TickClock)
    frames = clock if direct else clock.frames
    now = frames.phase_ns
    accumulator = TICK_NS
    frame = 0
    while True:
        ticks, accumulator = divmod(accumulator, TICK_NS)
        yield now, 1 if direct else min(ticks, 10)
        interval = frames.interval_after(frame, rng)
        if not direct:
            if clock.stall_ns and rng.random() < clock.stall_probability:
                interval += clock.stall_ns
            accumulator += min(interval, 1_000 * MS_NS)
        now += interval
        frame += 1


@dataclass(frozen=True)
class LinkTiming:
    """Base one-way delays and independent uniform jitter half-widths."""

    outbound_ns: int = 0
    inbound_ns: int = 0
    outbound_jitter_ns: int = 0
    inbound_jitter_ns: int = 0

    def __post_init__(self):
        if any(type(value) is not int or value < 0 for value in
               (self.outbound_ns, self.inbound_ns, self.outbound_jitter_ns, self.inbound_jitter_ns)):
            raise ValueError("link delays and jitter must be nonnegative integer nanoseconds")
        if self.rtt_ns > MAX_RTT_NS:
            raise ValueError("nominal link RTT must be in [0, 150] ms")

    @property
    def rtt_ns(self) -> int:
        return self.outbound_ns + self.inbound_ns

    def sample(self, to_server: bool, rng: Random) -> int:
        base = self.outbound_ns if to_server else self.inbound_ns
        jitter = self.outbound_jitter_ns if to_server else self.inbound_jitter_ns
        return max(0, base + rng.randint(-jitter, jitter)) if jitter else base
