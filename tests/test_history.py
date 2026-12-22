from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from homeassistant.components.recorder import get_instance
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.enedis_entreprise.api import HistoryError, parse_history_csv
from custom_components.enedis_entreprise.const import DOMAIN
from custom_components.enedis_entreprise.energy import Buffer, last_day_peak, merge

from . import synthetic as s
from .test_coordinator import ENERGY, POWER, curve, drop, refresh, rows, setup
from .test_entities import state_of

PARIS = ZoneInfo("Europe/Paris")


def export(start: datetime, kilowatts: list[float | None], minutes: int = 5) -> str:
    """The CSV written by enedis-mcp: local time with offset, decimal comma."""
    lines = ["debut;kw_moyen"]
    for i, value in enumerate(kilowatts):
        when = (start + timedelta(minutes=minutes * i)).astimezone(PARIS)
        lines.append(f"{when.isoformat()};{'' if value is None else str(value).replace('.', ',')}")
    return "\n".join(lines) + "\n"


def test_parse_history() -> None:
    start = datetime(2026, 1, 31, 23, tzinfo=UTC)  # 1 February 00:00 in Paris
    points = parse_history_csv("﻿" + export(start, [4.0, None, 12.5]) + "\n")
    assert points == [(start, 4000, 300), (start + timedelta(minutes=10), 12500, 300)]
    assert parse_history_csv(export(start, [1.0, 2.0], minutes=30))[0][2] == 1800
    assert parse_history_csv(export(start, [1.0])) == [(start, 1000, 300)]
    assert parse_history_csv("debut;kw_moyen\n") == []


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Identifiant PRM;Valeur\n",
        "debut;kw_moyen\nhier;1\n",
        "debut;kw_moyen\n2026-02-01T00:00:00+01:00;beaucoup\n",
        "debut;kw_moyen\n2026-02-01T00:00:00;1\n",
        "debut;kw_moyen\n2026-02-01T00:00:00+01:00;1\n2026-02-01T00:07:00+01:00;1\n",
        "debut;kw_moyen\n2026-02-01T00:00:00+01:00;1\n2026-02-01T00:00:00+01:00;1\n",
    ],
)
def test_parse_history_refuses(text: str) -> None:
    with pytest.raises(HistoryError):
        parse_history_csv(text)


def test_last_day_peak() -> None:
    buffer: Buffer = {}
    assert last_day_peak(buffer, PARIS) is None
    day = datetime(2026, 2, 28, 23, tzinfo=UTC)  # 1 March 00:00 in Paris
    values = [10000] * 288
    values[100] = values[200] = 45000
    merge(buffer, [(day + timedelta(minutes=5 * i), v, 300) for i, v in enumerate(values)])
    # The following day has only started: it is not "the last complete day".
    merge(buffer, [(day + timedelta(days=1, minutes=5 * i), 99000, 300) for i in range(12)])
    peak = last_day_peak(buffer, PARIS)
    assert peak is not None
    assert (peak.day, peak.kw) == (date(2026, 3, 1), 45.0)
    assert peak.at == day + timedelta(minutes=500)  # first of two equal peaks

    assert last_day_peak({k: v for k, v in list(buffer.items())[:100]}, PARIS) is None


async def test_import_history_service(
    recorder_mock: Any, hass: HomeAssistant, tmp_path: Path
) -> None:
    # Enedis publications cover 1 March from 08:00; the portal export covers the whole day.
    drop(tmp_path, 1, curve("2026-03-01 08:00:00", [12000] * 12))
    entry = await setup(hass, tmp_path)
    path = tmp_path / "courbe.csv"
    path.write_text(export(datetime(2026, 2, 28, 23, tzinfo=UTC), [6.0] * 288))
    hass.config.allowlist_external_dirs.add(str(tmp_path))
    call = {"path": str(path), "prm": s.PRM}

    result = await hass.services.async_call(
        DOMAIN, "import_history", call, blocking=True, return_response=True
    )
    assert result == {"points": 276, "hours": 23}
    await async_wait_recording_done(hass)
    energy = await rows(hass)
    assert len(energy) == 24
    # The hour already received from Enedis is kept; the rest comes from the export.
    assert energy[8]["state"] == pytest.approx(12.0)
    assert energy[0]["state"] == pytest.approx(6.0)
    assert energy[-1]["sum"] == pytest.approx(23 * 6.0 + 12.0)

    # Again: nothing new. With overwrite: the export wins.
    again = await hass.services.async_call(
        DOMAIN, "import_history", call, blocking=True, return_response=True
    )
    assert again == {"points": 0, "hours": 0}
    await hass.services.async_call(
        DOMAIN, "import_history", call | {"overwrite": True, "config_entry_id": entry.entry_id},
        blocking=True,
    )  # fmt: skip
    await async_wait_recording_done(hass)
    energy = await rows(hass)
    assert energy[8]["state"] == pytest.approx(6.0)
    assert energy[-1]["sum"] == pytest.approx(144.0)

    # The day is now complete: the peak sensor appears.
    await hass.async_block_till_done()
    peak = state_of(hass, f"{s.PRM}_last_day_peak")
    assert (peak.state, peak.attributes["unit_of_measurement"]) == ("6.0", "kW")
    assert peak.attributes["day"] == "2026-03-01"
    assert entry.runtime_data.data.last_point[s.PRM] == datetime(2026, 3, 1, 22, 55, tzinfo=UTC)


async def clear_statistics(hass: HomeAssistant) -> None:
    """The statistics are gone from Home Assistant; the point buffer still holds everything."""
    get_instance(hass).async_clear_statistics([ENERGY, POWER])
    await async_wait_recording_done(hass)
    assert await rows(hass) == [] and await rows(hass, POWER) == []


async def test_overwrite_writes_identical_hours_again(
    recorder_mock: Any, hass: HomeAssistant, tmp_path: Path
) -> None:
    entry = await setup(hass, tmp_path)
    coordinator = entry.runtime_data
    start = datetime(2026, 2, 28, 23, tzinfo=UTC)
    points = [(start + timedelta(minutes=5 * i), 6000, 300) for i in range(288)]
    await coordinator.async_import_history(s.PRM, points)
    energy, power = await rows(hass), await rows(hass, POWER)
    assert len(energy) == len(power) == 24
    assert energy[-1]["sum"] == pytest.approx(144.0)

    # Statistics intact: written again, but the figures do not move.
    result = await coordinator.async_import_history(s.PRM, points, overwrite=True)
    assert result == {"points": 288, "hours": 24}
    assert (await rows(hass), await rows(hass, POWER)) == (energy, power)

    # Statistics lost: every hour of the file comes back.
    await clear_statistics(hass)
    result = await coordinator.async_import_history(s.PRM, points, overwrite=True)
    assert result == {"points": 288, "hours": 24}
    assert (await rows(hass), await rows(hass, POWER)) == (energy, power)


@pytest.mark.parametrize("lost", [[ENERGY, POWER], [ENERGY], [POWER]])
async def test_import_fills_hours_missing_from_the_statistics(
    recorder_mock: Any, hass: HomeAssistant, tmp_path: Path, lost: list[str]
) -> None:
    # 08:00 comes from Enedis (12 kW); the export (6 kW) covers the whole day.
    drop(tmp_path, 1, curve("2026-03-01 08:00:00", [12000] * 12))
    coordinator = (await setup(hass, tmp_path)).runtime_data
    start = datetime(2026, 2, 28, 23, tzinfo=UTC)
    points = [(start + timedelta(minutes=5 * i), 6000, 300) for i in range(288)]
    await coordinator.async_import_history(s.PRM, points)
    energy, power = await rows(hass), await rows(hass, POWER)

    get_instance(hass).async_clear_statistics(lost)
    await async_wait_recording_done(hass)
    result = await coordinator.async_import_history(s.PRM, points)
    # No new point, but no gap either, and the values received from Enedis still win.
    assert result == {"points": 0, "hours": 24}
    assert (await rows(hass), await rows(hass, POWER)) == (energy, power)
    assert energy[8]["state"] == pytest.approx(12.0)
    assert await coordinator.async_import_history(s.PRM, points) == {"points": 0, "hours": 0}


async def test_import_leaves_no_gap_when_the_buffer_has_part_of_the_file(
    recorder_mock: Any, hass: HomeAssistant, tmp_path: Path
) -> None:
    drop(tmp_path, 1, curve("2026-03-01 08:00:00", [12000] * 12))
    coordinator = (await setup(hass, tmp_path)).runtime_data
    await clear_statistics(hass)
    start = datetime(2026, 2, 28, 23, tzinfo=UTC)
    points = [(start + timedelta(minutes=5 * i), 6000, 300) for i in range(288)]
    result = await coordinator.async_import_history(s.PRM, points)
    assert result == {"points": 276, "hours": 24}
    energy = await rows(hass)
    assert len(energy) == len(await rows(hass, POWER)) == 24
    assert energy[8]["state"] == pytest.approx(12.0)
    assert energy[-1]["sum"] == pytest.approx(150.0)


async def test_import_with_another_step_than_the_publications(
    recorder_mock: Any, hass: HomeAssistant, tmp_path: Path
) -> None:
    # Enedis: 08:00 → 09:30 by 5 minutes at 12 kW. File: 08:00 → 11:00 by 30 minutes at 6 kW.
    drop(tmp_path, 1, curve("2026-03-01 08:00:00", [12000] * 18))
    entry = await setup(hass, tmp_path)
    coordinator = entry.runtime_data
    start = datetime(2026, 3, 1, 7, tzinfo=UTC)
    points = [(start + timedelta(minutes=30 * i), 6000, 1800) for i in range(6)]

    result = await coordinator.async_import_history(s.PRM, points)
    assert result == {"points": 3, "hours": 2}
    kept = await rows(hass)
    assert [row["state"] for row in kept] == [pytest.approx(v) for v in (12.0, 9.0, 6.0)]
    assert await coordinator.async_import_history(s.PRM, points) == {"points": 0, "hours": 0}
    assert await rows(hass) == kept

    for _ in range(2):
        result = await coordinator.async_import_history(s.PRM, points, overwrite=True)
        assert result == {"points": 6, "hours": 3}
        energy = await rows(hass)
        assert [row["state"] for row in energy] == [pytest.approx(6.0)] * 3
        assert energy[-1]["sum"] == pytest.approx(18.0)

    # A publication received afterwards wins over the file.
    drop(tmp_path, 2, curve("2026-03-01 08:00:00", [24000] * 6))
    await refresh(hass, entry)
    assert [row["state"] for row in await rows(hass)] == [
        pytest.approx(v) for v in (15.0, 6.0, 6.0)
    ]


async def test_import_history_refusals(
    recorder_mock: Any, hass: HomeAssistant, tmp_path: Path
) -> None:
    entry = await setup(hass, tmp_path)
    path = tmp_path / "courbe.csv"
    path.write_text("not a history file\n")

    async def call(**data: Any) -> Any:
        return await hass.services.async_call(
            DOMAIN, "import_history", {"path": str(path), "prm": s.PRM} | data, blocking=True
        )

    with pytest.raises(ServiceValidationError) as err:
        await call()
    assert err.value.translation_key == "path_not_allowed"
    hass.config.allowlist_external_dirs.add(str(tmp_path))
    with pytest.raises(ServiceValidationError) as err:
        await call()
    assert err.value.translation_key == "history_unreadable"
    with pytest.raises(ServiceValidationError) as err:
        await call(path=str(tmp_path / "absent.csv"))
    assert err.value.translation_key == "history_unreadable"
    with pytest.raises(ServiceValidationError) as err:
        await call(config_entry_id="unknown")
    assert err.value.translation_key == "entry_not_found"
    with pytest.raises(Exception, match="prm"):
        await call(prm="123")
    await refresh(hass, entry)
