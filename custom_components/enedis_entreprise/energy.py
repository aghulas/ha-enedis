"""Pure aggregation of curve points into hourly values. No Home Assistant import here.

Points are kept in a buffer keyed by their UTC start (epoch seconds, as text because the buffer
is stored as JSON). Points of the buffer never overlap, whatever their steps: a new point takes
the place of what it covers, which is what makes a file processed twice a no-op and lets late
corrections win. A point covered only in part keeps the rest of its period, with the same mean
power: dropping it whole would leave a hole.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

Buffer = dict[str, list[int]]  # epoch seconds → [value in W, step in seconds]
Point = tuple[datetime, int, int]  # UTC start, value in W, step in seconds
_Span = tuple[int, int, int]  # the same with the start in epoch seconds
HOUR = 3600


@dataclass(frozen=True, slots=True)
class HourValue:
    energy_kwh: float
    mean_kw: float
    min_kw: float
    max_kw: float
    covered_seconds: int


def _tidy(points: Iterable[Point]) -> list[_Span]:
    """Points of one file, sorted and without overlap between them.

    Same start: the last one wins. Otherwise a point ends at the latest where the next one starts
    (a history file has a single step for all its rows, too long for some of them if it is mixed).
    """
    unique = {int(start.timestamp()): (value, step) for start, value, step in points}
    starts = sorted(unique)
    spans: list[_Span] = []
    for i, start in enumerate(starts):
        value, step = unique[start]
        if i + 1 < len(starts):
            step = min(step, starts[i + 1] - start)
        spans.append((start, value, step))
    return spans


def _spans(buffer: Buffer) -> list[_Span]:
    return sorted((int(key), value, step) for key, (value, step) in buffer.items())


def _outside(spans: Iterable[_Span], occupied: Iterable[_Span]) -> Iterator[list[_Span]]:
    """For each span, the parts of it that `occupied` (sorted by start) does not cover."""
    starts: list[int] = []
    ends: list[int] = []
    for start, _, step in occupied:
        if ends and start <= ends[-1]:
            ends[-1] = max(ends[-1], start + step)
        else:
            starts.append(start)
            ends.append(start + step)
    for start, value, step in spans:
        end = start + step
        parts: list[_Span] = []
        i = bisect_right(ends, start)
        while i < len(starts) and starts[i] < end:
            if starts[i] > start:
                parts.append((start, value, starts[i] - start))
            start = ends[i]
            i += 1
        if start < end:
            parts.append((start, value, end - start))
        yield parts


def uncovered(buffer: Buffer, points: Iterable[Point]) -> list[list[Point]]:
    """What the points would add to the buffer without replacing anything in it.

    One item per point that adds something: the parts of it that no point of the buffer covers.
    """
    return [
        [(datetime.fromtimestamp(start, UTC), value, step) for start, value, step in parts]
        for parts in _outside(_tidy(points), _spans(buffer))
        if parts
    ]


def merge(buffer: Buffer, points: Iterable[Point], *, force: bool = False) -> set[int]:
    """Add points, which replace what they cover; returns the hours (epoch) whose content changed.

    With `force`, also returns every hour that received a point, even with identical values: the
    buffer does not tell whether Home Assistant still has the statistics of these hours.
    """
    new = _tidy(points)
    before = dict(buffer)
    kept = [part for parts in _outside(_spans(buffer), new) for part in parts]
    buffer.clear()
    buffer.update({str(start): [value, step] for start, value, step in kept + new})
    changed = {int(key) for key in before | buffer if before.get(key) != buffer.get(key)}
    if force:
        changed.update(start for start, _, _ in new)
    return {epoch - epoch % HOUR for epoch in changed}


def hour_values(buffer: Buffer, hours: Iterable[int]) -> dict[datetime, HourValue]:
    """Values of the given hours (epoch), from every point of the buffer that starts in them."""
    wanted = set(hours)
    groups: dict[int, list[list[int]]] = {}
    for key, entry in buffer.items():
        hour = int(key) - int(key) % HOUR
        if hour in wanted:
            groups.setdefault(hour, []).append(entry)
    out: dict[datetime, HourValue] = {}
    for hour, entries in sorted(groups.items()):
        seconds = sum(step for _, step in entries)
        watt_seconds = sum(value * step for value, step in entries)
        values = [value for value, _ in entries]
        out[datetime.fromtimestamp(hour, UTC)] = HourValue(
            energy_kwh=watt_seconds / 3_600_000,
            mean_kw=watt_seconds / seconds / 1000,
            min_kw=min(values) / 1000,
            max_kw=max(values) / 1000,
            covered_seconds=seconds,
        )
    return out


def newest(buffer: Buffer) -> datetime:
    """Start of the most recent point (the epoch itself for an empty buffer)."""
    return datetime.fromtimestamp(max(map(int, buffer), default=0), UTC)


@dataclass(frozen=True, slots=True)
class DailyPeak:
    day: date
    kw: float
    at: datetime  # UTC start of the step


def last_day_peak(buffer: Buffer, zone: ZoneInfo) -> DailyPeak | None:
    """Highest step of the most recent local day that is complete (at least 23 h covered)."""
    if not buffer:
        return None
    since = int((newest(buffer) - timedelta(days=4)).timestamp())
    days: dict[date, list[tuple[int, int, int]]] = {}
    for key, (value, step) in buffer.items():
        epoch = int(key)
        if epoch >= since:
            local = datetime.fromtimestamp(epoch, zone).date()
            days.setdefault(local, []).append((value, step, epoch))
    for day in sorted(days, reverse=True):
        entries = days[day]
        if sum(step for _, step, _ in entries) >= 23 * HOUR:
            value, _, epoch = max(entries, key=lambda entry: (entry[0], -entry[2]))
            return DailyPeak(day, value / 1000, datetime.fromtimestamp(epoch, UTC))
    return None


def prune(buffer: Buffer, before: datetime) -> None:
    limit = int(before.timestamp())
    for key in [key for key in buffer if int(key) < limit]:
        del buffer[key]
