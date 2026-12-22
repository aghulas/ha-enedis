from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from custom_components.enedis_entreprise.energy import (
    Buffer,
    hour_values,
    merge,
    newest,
    prune,
    uncovered,
)

T0 = datetime(2026, 3, 1, 8, tzinfo=UTC)
H0 = int(T0.timestamp())


def points(start: datetime, values: list[int], minutes: int = 5) -> list[tuple[datetime, int, int]]:
    return [
        (start + timedelta(minutes=minutes * i), value, 60 * minutes)
        for i, value in enumerate(values)
    ]


def content(buffer: Buffer) -> list[tuple[int, int, int]]:
    """(start in minutes from T0, W, minutes), after checking that nothing overlaps."""
    spans = sorted((int(key), value, step) for key, (value, step) in buffer.items())
    for (start, _, step), following in zip(spans, spans[1:], strict=False):
        assert step > 0 and start + step <= following[0]
    return [((start - H0) // 60, value, step // 60) for start, value, step in spans]


@pytest.mark.parametrize(("old", "new"), [(5, 30), (30, 5), (5, 60), (60, 5), (10, 15)])
def test_other_step_replaces_what_it_covers(old: int, new: int) -> None:
    buffer: Buffer = {}
    merge(buffer, points(T0, [6000] * (60 // old), old))
    file = points(T0, [9000] * (60 // new), new)
    assert merge(buffer, file) == {H0}
    assert content(buffer) == [(i * new, 9000, new) for i in range(60 // new)]
    value = hour_values(buffer, {H0})[T0]
    assert (value.energy_kwh, value.covered_seconds) == (pytest.approx(9.0), 3600)

    before = dict(buffer)
    assert merge(buffer, file) == set()
    assert buffer == before


def test_point_covered_in_part_keeps_the_rest() -> None:
    buffer: Buffer = {}
    merge(buffer, points(T0, [6000], 60))
    file = points(T0 + timedelta(minutes=10), [12000] * 2)
    assert merge(buffer, file) == {H0}
    expected = [(0, 6000, 10), (10, 12000, 5), (15, 12000, 5), (20, 6000, 40)]
    assert content(buffer) == expected
    assert hour_values(buffer, {H0})[T0].covered_seconds == 3600
    assert merge(buffer, file) == set()
    assert content(buffer) == expected


def test_hour_that_only_loses_a_part_is_reported() -> None:
    buffer: Buffer = {}
    merge(buffer, points(T0 + timedelta(minutes=30), [6000], 60))  # 08:30 → 09:30
    assert merge(buffer, points(T0 + timedelta(hours=1), [9000], 30)) == {H0, H0 + 3600}
    assert content(buffer) == [(30, 6000, 30), (60, 9000, 30)]


def test_uncovered_only_fills_the_holes() -> None:
    buffer: Buffer = {}
    merge(buffer, points(T0, [12000] * 2) + points(T0 + timedelta(minutes=15), [12000] * 3))
    before = dict(buffer)
    file = points(T0, [6000] * 2, 30)
    parts = uncovered(buffer, file)
    assert buffer == before
    assert parts == [
        points(T0 + timedelta(minutes=10), [6000]),
        points(T0 + timedelta(minutes=30), [6000], 30),
    ]
    assert merge(buffer, [part for point in parts for part in point]) == {H0}
    assert hour_values(buffer, {H0})[T0].covered_seconds == 3600
    assert all(buffer[key] == entry for key, entry in before.items())
    assert uncovered(buffer, file) == []

    # The other way round: a coarse point already there leaves no room for finer ones.
    assert uncovered({str(H0): [12000, 1800]}, points(T0, [6000] * 7)) == [
        points(T0 + timedelta(minutes=30), [6000])
    ]


def test_file_overlapping_itself() -> None:
    buffer: Buffer = {}
    file = [(T0, 1000, 1800), (T0 + timedelta(minutes=5), 2000, 1800), (T0, 3000, 1800)]
    assert merge(buffer, file) == {H0}
    assert content(buffer) == [(0, 3000, 5), (5, 2000, 30)]
    assert merge(buffer, file) == set()


def test_hour_from_two_halves_and_idempotence() -> None:
    buffer: Buffer = {}
    assert merge(buffer, points(T0, [12000] * 6)) == {H0}
    half = hour_values(buffer, {H0})[T0]
    assert (half.energy_kwh, half.covered_seconds) == (pytest.approx(6.0), 1800)

    assert merge(buffer, points(T0 + timedelta(minutes=30), [36000] * 6)) == {H0}
    full = hour_values(buffer, {H0})[T0]
    assert full.energy_kwh == pytest.approx(24.0)
    assert (full.mean_kw, full.min_kw, full.max_kw) == (pytest.approx(24.0), 12.0, 36.0)
    assert full.covered_seconds == 3600

    # Same points again: nothing changed, nothing to import.
    assert merge(buffer, points(T0, [12000] * 6)) == set()


def test_forced_merge_marks_identical_hours() -> None:
    buffer: Buffer = {}
    merge(buffer, points(T0, [12000] * 24))
    before = dict(buffer)
    # Only the hours of the given points, even though their values are already there.
    assert merge(buffer, points(T0, [12000] * 12), force=True) == {H0}
    assert buffer == before


def test_correction_replaces_and_other_hours_are_left_alone() -> None:
    buffer: Buffer = {}
    merge(buffer, points(T0, [10000] * 24))
    assert merge(buffer, points(T0 + timedelta(minutes=5), [22000])) == {H0}
    values = hour_values(buffer, {H0})
    assert list(values) == [T0]
    assert values[T0].energy_kwh == pytest.approx(11.0)
    assert hour_values(buffer, {H0 - 3600}) == {}


def test_prune() -> None:
    buffer: Buffer = {}
    assert newest(buffer) == datetime.fromtimestamp(0, UTC)
    merge(buffer, points(T0, [1] * 24))
    assert newest(buffer) == T0 + timedelta(minutes=115)
    prune(buffer, T0 + timedelta(hours=1))
    assert len(buffer) == 12 and min(map(int, buffer)) == H0 + 3600
