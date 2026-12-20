"""Unit tests for Virtual AMS coordinator and service logic."""

from __future__ import annotations

import asyncio
import sys
import types
import unittest
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


def _install_voluptuous_stub() -> None:
    """Install a minimal voluptuous stub when voluptuous is not installed."""
    if "voluptuous" in sys.modules:
        return
    vol = types.ModuleType("voluptuous")
    vol.Schema = lambda s: s
    vol.Optional = lambda k, **_kw: k
    vol.Required = lambda k, **_kw: k
    vol.All = lambda *args: args
    vol.Coerce = lambda t: t
    vol.Range = lambda **_kw: None
    sys.modules["voluptuous"] = vol


def _install_ha_stubs() -> None:
    """Install minimal Home Assistant module stubs for standalone unit testing."""
    _install_voluptuous_stub()
    if "homeassistant" in sys.modules:
        return

    ha = types.ModuleType("homeassistant")
    const = types.ModuleType("homeassistant.const")
    const.STATE_UNAVAILABLE = "unavailable"
    const.STATE_UNKNOWN = "unknown"

    class _Platform:
        SENSOR = "sensor"

    const.Platform = _Platform

    core = types.ModuleType("homeassistant.core")

    class _HomeAssistant:
        pass

    def _callback(func: Any) -> Any:
        return func

    core.HomeAssistant = _HomeAssistant
    core.ServiceCall = Any
    core.callback = _callback

    exceptions = types.ModuleType("homeassistant.exceptions")

    class _HomeAssistantError(Exception):
        pass

    exceptions.HomeAssistantError = _HomeAssistantError

    config_entries = types.ModuleType("homeassistant.config_entries")

    class _ConfigEntry:
        pass

    class _ConfigEntryState:
        LOADED = "loaded"

    config_entries.ConfigEntry = _ConfigEntry
    config_entries.ConfigEntryState = _ConfigEntryState

    helpers = types.ModuleType("homeassistant.helpers")
    dispatcher = types.ModuleType("homeassistant.helpers.dispatcher")
    dispatcher.async_dispatcher_send = lambda _hass, _signal: None
    dispatcher.async_dispatcher_connect = lambda _hass, _signal, _cb: lambda: None

    event_mod = types.ModuleType("homeassistant.helpers.event")
    event_mod.async_track_state_change_event = lambda _hass, _entities, _cb: (
        lambda: None
    )
    event_mod.async_call_later = lambda _hass, _delay, _cb: lambda: None

    storage = types.ModuleType("homeassistant.helpers.storage")

    class _Store:
        def __init__(self, *_args: Any, **_kwargs: Any) -> None:
            self._data: dict[str, Any] | None = None

        async def async_load(self) -> dict[str, Any] | None:
            return self._data

        async def async_save(self, data: dict[str, Any]) -> None:
            self._data = data

    storage.Store = _Store

    cv = types.ModuleType("homeassistant.helpers.config_validation")
    cv.config_entry_only_config_schema = lambda _domain: lambda x: x
    cv.string = str

    util = types.ModuleType("homeassistant.util")
    dt_mod = types.ModuleType("homeassistant.util.dt")
    dt_mod.now = lambda: datetime(2026, 12, 20, 18, 0, tzinfo=UTC)
    util.dt = dt_mod

    components = types.ModuleType("homeassistant.components")
    http = types.ModuleType("homeassistant.components.http")
    http.StaticPathConfig = dict

    for name, mod in {
        "homeassistant": ha,
        "homeassistant.const": const,
        "homeassistant.core": core,
        "homeassistant.exceptions": exceptions,
        "homeassistant.config_entries": config_entries,
        "homeassistant.helpers": helpers,
        "homeassistant.helpers.dispatcher": dispatcher,
        "homeassistant.helpers.event": event_mod,
        "homeassistant.helpers.storage": storage,
        "homeassistant.helpers.config_validation": cv,
        "homeassistant.util": util,
        "homeassistant.util.dt": dt_mod,
        "homeassistant.components": components,
        "homeassistant.components.http": http,
    }.items():
        sys.modules[name] = mod


_install_ha_stubs()

from custom_components.virtual_ams.const import (  # noqa: E402
    ATTR_FRIENDLY_NAME,
    ATTR_INITIAL_WEIGHT,
    ATTR_WEIGHT,
    CONF_PRINT_PROGRESS_SENSOR,
    CONF_PRINT_STATE_SENSOR,
    CONF_PRINT_WEIGHT_SENSOR,
    CONF_SPOOL_SENSOR,
)
from custom_components.virtual_ams.coordinator.base import (  # noqa: E402
    VirtualAmsCoordinator,
    normalize_color,
)
from custom_components.virtual_ams.data import SpoolRegistrationData  # noqa: E402
from custom_components.virtual_ams.service_actions.register_spool import (  # noqa: E402
    async_handle_register_spool,
)

SPOOL_SENSOR = "sensor.a1_spool_bobina_esterna"
STATUS_SENSOR = "sensor.a1_stato_di_stampa"
WEIGHT_SENSOR = "sensor.a1_grammatura_di_stampa"
PROGRESS_SENSOR = "sensor.a1_progressi_di_stampa"
SPOOL_FP = "Bambu PLA Matte_#FFFFFFFF"


@dataclass
class FakeState:
    """Minimal HA State stand-in."""

    state: str
    attributes: dict[str, Any] = field(default_factory=dict)


class FakeStates:
    """Minimal HA state machine stand-in."""

    def __init__(self) -> None:
        """Initialize empty state store."""
        self._states: dict[str, FakeState] = {}

    def set(
        self, entity_id: str, state: str, attributes: dict[str, Any] | None = None
    ) -> FakeState:
        """Store and return a fake state."""
        fake = FakeState(state=state, attributes=attributes or {})
        self._states[entity_id] = fake
        return fake

    def get(self, entity_id: str) -> FakeState | None:
        """Return stored state or None."""
        return self._states.get(entity_id)


class FakeHass:
    """Minimal HomeAssistant stand-in."""

    def __init__(self) -> None:
        """Initialize fake hass."""
        self.states = FakeStates()
        self._tasks: list[asyncio.Task[Any]] = []

    def async_create_task(self, coro: Any) -> asyncio.Task[Any]:
        """Schedule coroutine on running loop and track it."""
        task = asyncio.create_task(coro)
        self._tasks.append(task)
        return task

    async def async_block_till_done(self) -> None:
        """Await all scheduled tasks."""
        while self._tasks:
            tasks = self._tasks[:]
            self._tasks.clear()
            await asyncio.gather(*tasks)


@dataclass
class FakeConfigEntry:
    """Minimal ConfigEntry stand-in."""

    entry_id: str
    data: dict[str, Any]


@dataclass
class FakeEvent:
    """Minimal state_changed event stand-in."""

    data: dict[str, Any]


@dataclass
class FakeServiceCall:
    """Minimal ServiceCall stand-in."""

    data: dict[str, Any]


class TestVirtualAmsCoordinator(unittest.IsolatedAsyncioTestCase):
    """Test suite for VirtualAmsCoordinator and register_spool."""

    async def _make_coordinator(
        self, *, with_progress: bool = True
    ) -> tuple[FakeHass, VirtualAmsCoordinator]:
        hass = FakeHass()
        hass.states.set(
            SPOOL_SENSOR,
            "Bambu PLA Matte",
            {
                "name": "Bambu PLA Matte",
                "color": "#FFFFFFFF",
                "type": "PLA",
                "empty": False,
            },
        )
        hass.states.set(WEIGHT_SENSOR, "100.0")
        hass.states.set(STATUS_SENSOR, "idle")
        if with_progress:
            hass.states.set(PROGRESS_SENSOR, "0")

        data: dict[str, Any] = {
            CONF_SPOOL_SENSOR: SPOOL_SENSOR,
            CONF_PRINT_STATE_SENSOR: STATUS_SENSOR,
            CONF_PRINT_WEIGHT_SENSOR: WEIGHT_SENSOR,
        }
        if with_progress:
            data[CONF_PRINT_PROGRESS_SENSOR] = PROGRESS_SENSOR

        entry = FakeConfigEntry(entry_id="test_entry", data=data)
        coord = VirtualAmsCoordinator(hass, entry)  # type: ignore[arg-type]
        await coord.async_setup()
        await coord.register_spool(
            SpoolRegistrationData(
                fingerprint=SPOOL_FP,
                name="Bambu PLA Matte",
                color_hex="#FFFFFFFF",
                material="PLA",
                weight=500.0,
                initial_weight=1000.0,
                friendly_name="My Matte White",
            )
        )
        return hass, coord

    def _emit_status(
        self, hass: FakeHass, coord: VirtualAmsCoordinator, new_state: str
    ) -> None:
        old = hass.states.get(STATUS_SENSOR)
        new = hass.states.set(STATUS_SENSOR, new_state)
        coord._handle_print_state(  # noqa: SLF001
            FakeEvent(data={"old_state": old, "new_state": new})
        )

    def _emit_progress(
        self, hass: FakeHass, coord: VirtualAmsCoordinator, pct: str
    ) -> None:
        old = hass.states.get(PROGRESS_SENSOR)
        new = hass.states.set(PROGRESS_SENSOR, pct)
        coord._handle_progress_change(  # noqa: SLF001
            FakeEvent(data={"old_state": old, "new_state": new})
        )

    def test_normalize_color(self) -> None:
        """Ensure 6-char and 8-char colors normalize to #RRGGBBAA."""
        assert normalize_color("ffffff") == "#FFFFFFFF"
        assert normalize_color("#ff6a13") == "#FF6A13FF"
        assert normalize_color("FF6A13FF") == "#FF6A13FF"
        assert normalize_color(" #174b35ff ") == "#174B35FF"

    async def test_empty_spool_returns_none(self) -> None:
        """Ensure empty or unavailable spool sensor reports no active spool."""
        hass, coord = await self._make_coordinator()

        hass.states.set(
            SPOOL_SENSOR,
            "Empty",
            {"name": "Empty", "color": "#00000000", "type": "Empty", "empty": True},
        )
        assert coord.get_current_fingerprint() is None
        assert coord.get_active_spool() is None

        hass.states.set(SPOOL_SENSOR, "unavailable", {"name": "Bambu PLA Matte"})
        assert coord.get_active_spool() is None

    async def test_full_deduction_on_finish(self) -> None:
        """Deduct 100% weight when print transitions running -> finish."""
        hass, coord = await self._make_coordinator()
        self._emit_status(hass, coord, "prepare")
        self._emit_status(hass, coord, "running")
        self._emit_progress(hass, coord, "100")
        self._emit_status(hass, coord, "finish")
        await hass.async_block_till_done()

        expected = 400.0
        assert coord.inventory[SPOOL_FP][ATTR_WEIGHT] == expected

    async def test_full_deduction_survives_pause_and_offline(self) -> None:
        """Deduct 100% weight even after pause or temporary offline drop."""
        hass, coord = await self._make_coordinator()
        self._emit_status(hass, coord, "running")
        self._emit_status(hass, coord, "pause")
        self._emit_status(hass, coord, "offline")
        self._emit_status(hass, coord, "finish")
        await hass.async_block_till_done()

        expected = 400.0
        assert coord.inventory[SPOOL_FP][ATTR_WEIGHT] == expected

    async def test_proportional_deduction_on_failed_with_cached_progress(self) -> None:
        """Deduct proportional weight on failure even if sensor resets to 0."""
        hass, coord = await self._make_coordinator(with_progress=True)
        self._emit_status(hass, coord, "running")
        self._emit_progress(hass, coord, "2")
        # Simulate firmware resetting progress to 0 right as print fails
        hass.states.set(PROGRESS_SENSOR, "0")
        self._emit_status(hass, coord, "failed")
        await hass.async_block_till_done()

        expected_after_2pct = 498.0
        assert coord.inventory[SPOOL_FP][ATTR_WEIGHT] == expected_after_2pct

        # Second print fails at 99%
        self._emit_status(hass, coord, "prepare")
        self._emit_status(hass, coord, "running")
        self._emit_progress(hass, coord, "99")
        self._emit_status(hass, coord, "failed")
        await hass.async_block_till_done()

        expected_after_99pct = 399.0
        assert coord.inventory[SPOOL_FP][ATTR_WEIGHT] == expected_after_99pct

    async def test_failed_without_progress_sensor_skips_deduction(self) -> None:
        """Do not deduct weight on failure if no progress sensor is configured."""
        hass, coord = await self._make_coordinator(with_progress=False)
        self._emit_status(hass, coord, "running")
        self._emit_status(hass, coord, "failed")
        await hass.async_block_till_done()

        expected = 500.0
        assert coord.inventory[SPOOL_FP][ATTR_WEIGHT] == expected

    async def test_legacy_stage_printing_to_idle(self) -> None:
        """Keep backward compatibility for legacy current_stage (printing -> idle)."""
        hass, coord = await self._make_coordinator(with_progress=False)
        self._emit_status(hass, coord, "printing")
        self._emit_status(hass, coord, "idle")
        await hass.async_block_till_done()

        expected = 400.0
        assert coord.inventory[SPOOL_FP][ATTR_WEIGHT] == expected

    async def test_register_spool_explicit_derives_fingerprint_and_initial_weight(
        self,
    ) -> None:
        """Derive fingerprint from explicit name+color and default initial_weight."""
        _, coord = await self._make_coordinator()
        await async_handle_register_spool(
            coord,
            FakeServiceCall(  # type: ignore[arg-type]
                data={
                    "name": "Generic PETG",
                    "color_hex": "ff6a13",
                    "material": "PETG",
                    "weight": 250.0,
                }
            ),
        )
        fp = "Generic PETG_#FF6A13FF"
        assert fp in coord.inventory
        expected = 250.0
        assert coord.inventory[fp][ATTR_WEIGHT] == expected
        assert coord.inventory[fp][ATTR_INITIAL_WEIGHT] == expected

    async def test_update_spool_rounds_and_clears_friendly_name(self) -> None:
        """Round weights to 1 decimal and reset friendly_name when blank."""
        _, coord = await self._make_coordinator()
        await coord.update_spool(
            SPOOL_FP,
            weight=123.456,
            initial_weight=750.04,
            friendly_name="",
        )
        spool = coord.inventory[SPOOL_FP]
        expected_weight = 123.5
        expected_initial = 750.0
        assert spool[ATTR_WEIGHT] == expected_weight
        assert spool[ATTR_INITIAL_WEIGHT] == expected_initial
        assert spool[ATTR_FRIENDLY_NAME] == "Bambu PLA Matte Jade White"


if __name__ == "__main__":
    unittest.main()
