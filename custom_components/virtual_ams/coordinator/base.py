"""Event-driven coordinator for Virtual AMS inventory management."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util import dt as dt_util

from ..const import (
    ATTR_COLOR_HEX,
    ATTR_DISPLAY_NAME,
    ATTR_FINGERPRINT,
    ATTR_FRIENDLY_COLOR,
    ATTR_FRIENDLY_NAME,
    ATTR_IN_INVENTORY,
    ATTR_INITIAL_WEIGHT,
    ATTR_LAST_USED,
    ATTR_MATERIAL,
    ATTR_NAME,
    ATTR_WEIGHT,
    COLOR_MAP,
    CONF_PRINT_PROGRESS_SENSOR,
    CONF_PRINT_STATE_SENSOR,
    CONF_PRINT_WEIGHT_SENSOR,
    CONF_SPOOL_SENSOR,
    DOMAIN,
    LOGGER,
    PRINT_STATE_IDLE,
    PRINT_STATE_PRINTING,
    PRINT_STATUS_FAILED,
    PRINT_STATUS_FINISH,
    PRINT_STATUS_PAUSE,
    PRINT_STATUS_RESET_STATES,
    PRINT_STATUS_RUNNING,
)
from ..store import VirtualAmsStore

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeassistant.config_entries import ConfigEntry

    from ..data import SpoolRegistrationData

_HEX_RGB_LEN = 7
_EMPTY_SPOOL_NAME = "empty"
_INVALID_STATES = frozenset({STATE_UNAVAILABLE, STATE_UNKNOWN})
_ACTIVE_PRINT_STATUSES = frozenset({PRINT_STATUS_RUNNING, PRINT_STATUS_PAUSE})


def normalize_color(raw: str) -> str:
    """Normalize a color value to uppercase #RRGGBBAA format."""
    color = raw.strip().upper()
    if not color.startswith("#"):
        color = "#" + color
    if len(color) == _HEX_RGB_LEN:
        color += "FF"
    return color


class VirtualAmsCoordinator:
    """Manages the filament inventory and listens to printer state changes."""

    def __init__(self, hass: HomeAssistant, config_entry: ConfigEntry) -> None:
        """Initialize the coordinator."""
        self.hass = hass
        self._config_entry = config_entry
        self._store = VirtualAmsStore(hass)
        self.inventory: dict[str, dict] = {}
        self._unsub_listeners: list[Callable] = []
        self._was_running: bool = False
        self._last_progress: float = 0.0

    @property
    def entry_id(self) -> str:
        """Return the config entry ID."""
        return self._config_entry.entry_id

    @property
    def signal(self) -> str:
        """Return the dispatcher signal for this entry."""
        return f"{DOMAIN}_{self._config_entry.entry_id}_update"

    @property
    def spool_sensor(self) -> str:
        """Return the spool sensor entity ID."""
        return self._config_entry.data[CONF_SPOOL_SENSOR]

    @property
    def print_state_sensor(self) -> str:
        """Return the print state sensor entity ID."""
        return self._config_entry.data[CONF_PRINT_STATE_SENSOR]

    @property
    def print_weight_sensor(self) -> str:
        """Return the print weight sensor entity ID."""
        return self._config_entry.data[CONF_PRINT_WEIGHT_SENSOR]

    @property
    def print_progress_sensor(self) -> str | None:
        """Return the optional print progress sensor entity ID."""
        return self._config_entry.data.get(CONF_PRINT_PROGRESS_SENSOR) or None

    async def async_setup(self) -> None:
        """Load inventory and subscribe to sensor state changes."""
        self.inventory = await self._store.async_load()

        # Seed running state in case HA restarted mid-print
        current_print = self.hass.states.get(self.print_state_sensor)
        if current_print and current_print.state in _ACTIVE_PRINT_STATUSES:
            self._was_running = True
            self._last_progress = self._read_progress() or 0.0

        self._unsub_listeners.extend(
            [
                async_track_state_change_event(
                    self.hass, [self.print_state_sensor], self._handle_print_state
                ),
                async_track_state_change_event(
                    self.hass, [self.spool_sensor], self._handle_spool_change
                ),
            ]
        )
        if self.print_progress_sensor:
            self._unsub_listeners.append(
                async_track_state_change_event(
                    self.hass,
                    [self.print_progress_sensor],
                    self._handle_progress_change,
                )
            )

    def teardown(self) -> None:
        """Unsubscribe all state-change listeners."""
        for unsub in self._unsub_listeners:
            unsub()
        self._unsub_listeners.clear()

    def _read_progress(self) -> float | None:
        """Read current print progress percentage (0..100), or None."""
        if not self.print_progress_sensor:
            return None
        state = self.hass.states.get(self.print_progress_sensor)
        if not state or state.state in _INVALID_STATES:
            return None
        try:
            pct = float(state.state)
        except ValueError, TypeError:
            return None
        return min(100.0, max(0.0, pct))

    @callback
    def _handle_spool_change(self, _event: object) -> None:
        async_dispatcher_send(self.hass, self.signal)

    @callback
    def _handle_progress_change(self, _event: object) -> None:
        if not self._was_running:
            return
        pct = self._read_progress()
        if pct is not None:
            self._last_progress = pct

    @callback
    def _handle_print_state(self, event: object) -> None:
        old = event.data.get("old_state")
        new = event.data.get("new_state")
        if not new:
            return

        old_state = old.state if old else None
        new_state = new.state

        if new_state in PRINT_STATUS_RESET_STATES:
            self._was_running = False
            self._last_progress = 0.0
            return

        if new_state in _ACTIVE_PRINT_STATUSES:
            if not self._was_running:
                self._last_progress = self._read_progress() or 0.0
            self._was_running = True
            return

        was_active = self._was_running or old_state in _ACTIVE_PRINT_STATUSES

        if new_state == PRINT_STATUS_FINISH and was_active:
            self._was_running = False
            self._last_progress = 0.0
            self.hass.async_create_task(self._auto_deduct(ratio=1.0))
            return

        if new_state == PRINT_STATUS_FAILED and was_active:
            progress = max(self._read_progress() or 0.0, self._last_progress)
            self._was_running = False
            self._last_progress = 0.0
            if self.print_progress_sensor and progress > 0:
                self.hass.async_create_task(
                    self._auto_deduct(ratio=min(1.0, progress / 100.0))
                )
            else:
                LOGGER.info(
                    "Print failed with no usable progress (sensor=%s, progress=%.1f); "
                    "skipping auto-deduction",
                    self.print_progress_sensor,
                    progress,
                )
            return

        # Backward compatibility for legacy current_stage sensor (printing -> idle)
        if old_state == PRINT_STATE_PRINTING and new_state == PRINT_STATE_IDLE:
            self.hass.async_create_task(self._auto_deduct(ratio=1.0))

    async def _auto_deduct(self, *, ratio: float = 1.0) -> None:
        weight_state = self.hass.states.get(self.print_weight_sensor)
        if not weight_state or weight_state.state in _INVALID_STATES:
            return
        try:
            total_weight = float(weight_state.state)
        except ValueError, TypeError:
            return
        deducted = round(total_weight * ratio, 1)
        if deducted <= 0:
            return

        fingerprint = self.get_current_fingerprint()
        if not fingerprint or fingerprint not in self.inventory:
            LOGGER.info(
                "Spool %s not in inventory, skipping auto-deduction", fingerprint
            )
            return

        current = self.inventory[fingerprint]
        new_spool = {
            **current,
            ATTR_WEIGHT: round(max(0.0, current[ATTR_WEIGHT] - deducted), 1),
            ATTR_LAST_USED: dt_util.now().isoformat(),
        }
        self.inventory = {**self.inventory, fingerprint: new_spool}
        await self._store.async_save(self.inventory)
        LOGGER.debug(
            "Auto-deducted %.1fg (%.0f%% of %.1fg) from %s (remaining: %.1fg)",
            deducted,
            ratio * 100,
            total_weight,
            fingerprint,
            new_spool[ATTR_WEIGHT],
        )
        async_dispatcher_send(self.hass, self.signal)

    def _get_loaded_spool_state(self) -> tuple[str, str, str] | None:
        """Return (name, color_hex, material) for the loaded spool, or None."""
        state = self.hass.states.get(self.spool_sensor)
        if not state or state.state in _INVALID_STATES:
            return None
        if state.attributes.get("empty") is True:
            return None
        name = str(state.attributes.get("name", "")).strip()
        if not name or name.lower() == _EMPTY_SPOOL_NAME:
            return None
        raw_color = str(state.attributes.get("color", "") or "")
        color_hex = normalize_color(raw_color) if raw_color else "#00000000"
        material = str(state.attributes.get("type", "") or "")
        return name, color_hex, material

    def get_current_fingerprint(self) -> str | None:
        """Return the fingerprint of the currently loaded spool, or None."""
        loaded = self._get_loaded_spool_state()
        if not loaded:
            return None
        name, color_hex, _ = loaded
        return f"{name}_{color_hex}"

    def get_active_spool(self) -> dict | None:
        """Return a dict describing the currently loaded spool, or None."""
        loaded = self._get_loaded_spool_state()
        if not loaded:
            return None
        name, color_hex, material = loaded
        fingerprint = f"{name}_{color_hex}"
        friendly_color = COLOR_MAP.get(color_hex, color_hex)
        spool_data = self.inventory.get(fingerprint, {})
        display_name = spool_data.get(ATTR_FRIENDLY_NAME, f"{name} {friendly_color}")
        return {
            ATTR_FINGERPRINT: fingerprint,
            ATTR_NAME: name,
            ATTR_COLOR_HEX: color_hex,
            ATTR_FRIENDLY_COLOR: friendly_color,
            # Use display_name instead of friendly_name to avoid collision
            # with HA's auto-injected entity friendly_name attribute.
            ATTR_DISPLAY_NAME: display_name,
            ATTR_MATERIAL: spool_data.get(ATTR_MATERIAL, material),
            ATTR_WEIGHT: spool_data.get(ATTR_WEIGHT, 0),
            ATTR_INITIAL_WEIGHT: spool_data.get(ATTR_INITIAL_WEIGHT, 0),
            ATTR_IN_INVENTORY: fingerprint in self.inventory,
            ATTR_LAST_USED: spool_data.get(ATTR_LAST_USED),
        }

    async def register_spool(self, data: SpoolRegistrationData) -> None:
        """Add or replace a spool in the inventory."""
        color_hex = normalize_color(data.color_hex)
        friendly_color = COLOR_MAP.get(color_hex, color_hex)
        existing = self.inventory.get(data.fingerprint, {})
        weight = round(data.weight, 1)
        initial_weight = round(
            data.initial_weight if data.initial_weight is not None else weight,
            1,
        )
        new_spool = {
            ATTR_FINGERPRINT: data.fingerprint,
            ATTR_NAME: data.name,
            ATTR_COLOR_HEX: color_hex,
            ATTR_FRIENDLY_COLOR: friendly_color,
            ATTR_FRIENDLY_NAME: data.friendly_name or f"{data.name} {friendly_color}",
            ATTR_MATERIAL: data.material,
            ATTR_WEIGHT: weight,
            ATTR_INITIAL_WEIGHT: initial_weight,
            ATTR_LAST_USED: existing.get(ATTR_LAST_USED),
        }
        self.inventory = {**self.inventory, data.fingerprint: new_spool}
        await self._store.async_save(self.inventory)
        async_dispatcher_send(self.hass, self.signal)

    async def update_spool(self, fingerprint: str, **kwargs: object) -> None:
        """Update specific fields of an existing spool."""
        if fingerprint not in self.inventory:
            msg = f"Spool '{fingerprint}' not found in inventory"
            raise ValueError(msg)
        current = self.inventory[fingerprint]
        updates: dict[str, object] = {}
        for key in (
            ATTR_WEIGHT,
            ATTR_INITIAL_WEIGHT,
            ATTR_FRIENDLY_NAME,
            ATTR_MATERIAL,
        ):
            if key not in kwargs:
                continue
            value = kwargs[key]
            if key in (ATTR_WEIGHT, ATTR_INITIAL_WEIGHT) and isinstance(
                value, (int, float)
            ):
                updates[key] = round(float(value), 1)
            elif key == ATTR_FRIENDLY_NAME and not str(value).strip():
                updates[key] = f"{current[ATTR_NAME]} {current[ATTR_FRIENDLY_COLOR]}"
            else:
                updates[key] = value
        if not updates:
            return
        new_spool = {**current, **updates}
        self.inventory = {**self.inventory, fingerprint: new_spool}
        await self._store.async_save(self.inventory)
        async_dispatcher_send(self.hass, self.signal)

    async def remove_spool(self, fingerprint: str) -> None:
        """Remove a spool from the inventory."""
        if fingerprint not in self.inventory:
            return
        self.inventory = {k: v for k, v in self.inventory.items() if k != fingerprint}
        await self._store.async_save(self.inventory)
        async_dispatcher_send(self.hass, self.signal)
