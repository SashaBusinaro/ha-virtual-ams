"""Event-driven coordinator for Virtual AMS inventory management."""

from typing import TYPE_CHECKING, Any

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    ACTIVE_PRINT_STATUSES,
    ATTR_COLOR_HEX,
    ATTR_FINGERPRINT,
    ATTR_FRIENDLY_COLOR,
    ATTR_FRIENDLY_NAME,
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
    PRINT_STATUS_FAILED,
    PRINT_STATUS_FINISH,
    PRINT_STATUS_IDLE,
    PRINT_STATUS_RESET_STATES,
    normalize_color,
)
from .data import (
    ActiveJobRecord,
    ActiveSpoolState,
    InventoryStoreData,
    SpoolRecord,
    SpoolRegistrationData,
    VirtualAmsConfigEntry,
    VirtualAmsState,
)
from .store import VirtualAmsStore

if TYPE_CHECKING:
    from collections.abc import Callable

_EMPTY_SPOOL_NAME = "empty"
_INVALID_STATES = frozenset({STATE_UNAVAILABLE, STATE_UNKNOWN})
_FAILED_OR_IDLE_STATUSES = frozenset({PRINT_STATUS_FAILED, PRINT_STATUS_IDLE})


class VirtualAmsCoordinator(DataUpdateCoordinator[VirtualAmsState]):
    """Manages filament inventory and reacts to printer sensor state changes."""

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: VirtualAmsConfigEntry,
        store: VirtualAmsStore | None = None,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass=hass,
            logger=LOGGER,
            name=DOMAIN,
            config_entry=config_entry,
            update_interval=None,
            always_update=False,
        )
        self.config_entry: VirtualAmsConfigEntry = config_entry
        self._store = store or VirtualAmsStore(hass)
        self.inventory: dict[str, SpoolRecord] = {}
        self.active_job: ActiveJobRecord | None = None
        self._unsub_listeners: list[Callable[[], None]] = []

    @property
    def spool_sensor(self) -> str:
        """Return the spool sensor entity ID."""
        return self.config_entry.data[CONF_SPOOL_SENSOR]

    @property
    def print_state_sensor(self) -> str:
        """Return the print state sensor entity ID."""
        return self.config_entry.data[CONF_PRINT_STATE_SENSOR]

    @property
    def print_weight_sensor(self) -> str:
        """Return the print weight sensor entity ID."""
        return self.config_entry.data[CONF_PRINT_WEIGHT_SENSOR]

    @property
    def print_progress_sensor(self) -> str | None:
        """Return the optional print progress sensor entity ID."""
        return self.config_entry.data.get(CONF_PRINT_PROGRESS_SENSOR) or None

    async def _async_setup(self) -> None:
        """Load persisted inventory, reconcile active job, and subscribe to sensors."""
        stored = await self._store.async_load_inventory()
        self.inventory = stored["spools"]
        self.active_job = stored["active_job"]

        current_print = self.hass.states.get(self.print_state_sensor)
        state = current_print.state if current_print else None

        if state in ACTIVE_PRINT_STATUSES:
            self._refresh_active_job_snapshot()
            self._schedule_save(delay=5.0)
        elif self.active_job is not None:
            if state == PRINT_STATUS_FINISH:
                cached_job = self.active_job
                self.active_job = None
                self._apply_deduction(ratio=1.0, cached_job=cached_job)
                self._schedule_save(delay=1.0)
            elif state in _FAILED_OR_IDLE_STATUSES:
                progress = max(
                    self._read_progress() or 0.0,
                    self.active_job["last_progress"],
                )
                cached_job = self.active_job
                self.active_job = None
                if self.print_progress_sensor and progress > 0:
                    self._apply_deduction(
                        ratio=min(1.0, progress / 100.0),
                        cached_job=cached_job,
                    )
                self._schedule_save(delay=1.0)
            elif state in PRINT_STATUS_RESET_STATES:
                self.active_job = None
                self._schedule_save(delay=1.0)

        self._unsub_listeners.extend(
            [
                async_track_state_change_event(
                    self.hass,
                    [self.print_state_sensor],
                    self._handle_print_state,
                ),
                async_track_state_change_event(
                    self.hass,
                    [self.spool_sensor],
                    self._handle_spool_change,
                ),
                async_track_state_change_event(
                    self.hass,
                    [self.print_weight_sensor],
                    self._handle_weight_change,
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

    async def _async_update_data(self) -> VirtualAmsState:
        """Build the current coordinator state snapshot."""
        return self._build_state()

    def teardown(self) -> None:
        """Unsubscribe all state-change listeners."""
        for unsub in self._unsub_listeners:
            unsub()
        self._unsub_listeners.clear()

    @callback
    def _data_to_save(self) -> InventoryStoreData:
        """Return the current storage payload."""
        return InventoryStoreData(
            spools=self.inventory,
            active_job=self.active_job,
        )

    @callback
    def _schedule_save(self, delay: float = 1.0) -> None:
        """Schedule a debounced persistence write."""
        self._store.async_schedule_save(self._data_to_save, delay=delay)

    def _read_weight(self) -> float | None:
        """Read current print weight in grams, or None if unavailable."""
        state = self.hass.states.get(self.print_weight_sensor)
        if not state or state.state in _INVALID_STATES:
            return None
        try:
            return float(state.state)
        except ValueError, TypeError:
            return None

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
    def _refresh_active_job_snapshot(self) -> None:
        """Initialize or refresh the active print job snapshot from live sensors."""
        existing = self.active_job
        fingerprint = self.get_current_fingerprint() or (
            existing["fingerprint"] if existing else None
        )
        live_weight = self._read_weight()
        planned_weight = (
            live_weight
            if live_weight is not None and live_weight > 0
            else (existing["planned_weight"] if existing else None)
        )
        live_progress = self._read_progress()
        prev_progress = existing["last_progress"] if existing else 0.0
        last_progress = (
            max(live_progress, prev_progress)
            if live_progress is not None
            else prev_progress
        )
        self.active_job = ActiveJobRecord(
            fingerprint=fingerprint,
            planned_weight=planned_weight,
            last_progress=last_progress,
        )

    @callback
    def _handle_spool_change(self, _event: Event[EventStateChangedData]) -> None:
        """React to changes in the loaded spool sensor."""
        if self.active_job is not None:
            fingerprint = self.get_current_fingerprint()
            if fingerprint and fingerprint != self.active_job["fingerprint"]:
                self.active_job = ActiveJobRecord(
                    fingerprint=fingerprint,
                    planned_weight=self.active_job["planned_weight"],
                    last_progress=self.active_job["last_progress"],
                )
                self._schedule_save(delay=5.0)
        self.async_set_updated_data(self._build_state())

    @callback
    def _handle_weight_change(self, _event: Event[EventStateChangedData]) -> None:
        """Capture live print weight while a print job is active."""
        if self.active_job is None:
            return
        weight = self._read_weight()
        if (
            weight is not None
            and weight > 0
            and weight != self.active_job["planned_weight"]
        ):
            self.active_job = ActiveJobRecord(
                fingerprint=self.active_job["fingerprint"],
                planned_weight=weight,
                last_progress=self.active_job["last_progress"],
            )
            self._schedule_save(delay=5.0)

    @callback
    def _handle_progress_change(self, _event: Event[EventStateChangedData]) -> None:
        """Capture peak live print progress while a print job is active."""
        if self.active_job is None:
            return
        pct = self._read_progress()
        if pct is not None and pct > self.active_job["last_progress"]:
            self.active_job = ActiveJobRecord(
                fingerprint=self.active_job["fingerprint"],
                planned_weight=self.active_job["planned_weight"],
                last_progress=pct,
            )
            self._schedule_save(delay=10.0)

    @callback
    def _handle_print_state(self, event: Event[EventStateChangedData]) -> None:
        """React to print status transitions and trigger filament deductions."""
        old = event.data["old_state"]
        new = event.data["new_state"]
        if not new:
            return

        old_state = old.state if old else None
        new_state = new.state

        if new_state in PRINT_STATUS_RESET_STATES:
            if self.active_job is not None:
                self.active_job = None
                self._schedule_save(delay=1.0)
            return

        if new_state in ACTIVE_PRINT_STATUSES:
            self._refresh_active_job_snapshot()
            self._schedule_save(delay=5.0)
            return

        was_active = self.active_job is not None or old_state in ACTIVE_PRINT_STATUSES

        if new_state == PRINT_STATUS_FINISH and was_active:
            cached_job = self.active_job
            self.active_job = None
            self._apply_deduction(ratio=1.0, cached_job=cached_job)
            self._schedule_save(delay=1.0)
            self.async_set_updated_data(self._build_state())
            return

        if new_state in _FAILED_OR_IDLE_STATUSES and was_active:
            progress = max(
                self._read_progress() or 0.0,
                self.active_job["last_progress"] if self.active_job else 0.0,
            )
            cached_job = self.active_job
            self.active_job = None
            if self.print_progress_sensor and progress > 0:
                self._apply_deduction(
                    ratio=min(1.0, progress / 100.0),
                    cached_job=cached_job,
                )
                self.async_set_updated_data(self._build_state())
            else:
                LOGGER.info(
                    "Print ended in state '%s' with no usable progress "
                    "(sensor=%s, progress=%.1f); skipping auto-deduction",
                    new_state,
                    self.print_progress_sensor,
                    progress,
                )
            self._schedule_save(delay=1.0)

    @callback
    def _apply_deduction(
        self,
        *,
        ratio: float,
        cached_job: ActiveJobRecord | None,
    ) -> bool:
        """Deduct filament weight from the active spool inventory record."""
        live_weight = self._read_weight()
        total_weight = (
            live_weight
            if live_weight is not None and live_weight > 0
            else (cached_job["planned_weight"] if cached_job else None)
        )
        if total_weight is None:
            return False

        deducted = round(total_weight * ratio, 1)
        if deducted <= 0:
            return False

        fingerprint = self.get_current_fingerprint() or (
            cached_job["fingerprint"] if cached_job else None
        )
        if not fingerprint or fingerprint not in self.inventory:
            LOGGER.info(
                "Spool %s not in inventory, skipping auto-deduction",
                fingerprint,
            )
            return False

        current = self.inventory[fingerprint]
        new_spool: SpoolRecord = {
            **current,
            ATTR_WEIGHT: round(max(0.0, current[ATTR_WEIGHT] - deducted), 1),
            ATTR_LAST_USED: dt_util.now().isoformat(),
        }
        self.inventory = {**self.inventory, fingerprint: new_spool}
        LOGGER.debug(
            "Auto-deducted %.1fg (%.0f%% of %.1fg) from %s (remaining: %.1fg)",
            deducted,
            ratio * 100,
            total_weight,
            fingerprint,
            new_spool[ATTR_WEIGHT],
        )
        return True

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

    def get_active_spool(self) -> ActiveSpoolState | None:
        """Return a dict describing the currently loaded spool, or None."""
        loaded = self._get_loaded_spool_state()
        if not loaded:
            return None
        name, color_hex, material = loaded
        fingerprint = f"{name}_{color_hex}"
        friendly_color = COLOR_MAP.get(color_hex, color_hex)
        spool_data = self.inventory.get(fingerprint)
        display_name = (
            spool_data[ATTR_FRIENDLY_NAME] if spool_data else f"{name} {friendly_color}"
        )
        return ActiveSpoolState(
            fingerprint=fingerprint,
            name=name,
            color_hex=color_hex,
            friendly_color=friendly_color,
            # Use display_name instead of friendly_name to avoid collision
            # with HA's auto-injected entity friendly_name attribute.
            display_name=display_name,
            material=spool_data[ATTR_MATERIAL] if spool_data else material,
            weight=spool_data[ATTR_WEIGHT] if spool_data else 0.0,
            initial_weight=spool_data[ATTR_INITIAL_WEIGHT] if spool_data else 0.0,
            in_inventory=spool_data is not None,
            last_used=spool_data[ATTR_LAST_USED] if spool_data else None,
        )

    def _build_state(self) -> VirtualAmsState:
        """Construct the immutable coordinator state snapshot."""
        return VirtualAmsState(
            spools=self.inventory,
            active_spool=self.get_active_spool(),
        )

    async def register_spool(self, data: SpoolRegistrationData) -> SpoolRecord:
        """Add or replace a spool in the inventory using its canonical fingerprint."""
        name = data.name.strip()
        color_hex = normalize_color(data.color_hex)
        fingerprint = f"{name}_{color_hex}"
        friendly_color = COLOR_MAP.get(color_hex, color_hex)
        existing = self.inventory.get(fingerprint)
        weight = round(data.weight, 1)
        initial_weight = round(
            data.initial_weight if data.initial_weight is not None else weight,
            1,
        )
        friendly_name = (data.friendly_name or "").strip() or f"{name} {friendly_color}"
        new_spool = SpoolRecord(
            fingerprint=fingerprint,
            name=name,
            color_hex=color_hex,
            friendly_color=friendly_color,
            friendly_name=friendly_name,
            material=data.material,
            weight=weight,
            initial_weight=initial_weight,
            last_used=existing[ATTR_LAST_USED] if existing else None,
        )
        self.inventory = {**self.inventory, fingerprint: new_spool}
        await self._store.async_save_inventory(self._data_to_save())
        self.async_set_updated_data(self._build_state())
        return new_spool

    async def update_spool(self, fingerprint: str, **kwargs: Any) -> SpoolRecord:
        """Update specific fields of an existing spool."""
        if fingerprint not in self.inventory:
            raise KeyError(fingerprint)
        current = self.inventory[fingerprint]
        updated: dict[str, Any] = dict(current)
        changed = False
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
                updated[key] = round(float(value), 1)
            elif key == ATTR_FRIENDLY_NAME and not str(value).strip():
                updated[key] = f"{current[ATTR_NAME]} {current[ATTR_FRIENDLY_COLOR]}"
            else:
                updated[key] = value
            changed = True
        if not changed:
            return current
        new_spool: SpoolRecord = SpoolRecord(
            fingerprint=updated[ATTR_FINGERPRINT],
            name=updated[ATTR_NAME],
            color_hex=updated[ATTR_COLOR_HEX],
            friendly_color=updated[ATTR_FRIENDLY_COLOR],
            friendly_name=updated[ATTR_FRIENDLY_NAME],
            material=updated[ATTR_MATERIAL],
            weight=updated[ATTR_WEIGHT],
            initial_weight=updated[ATTR_INITIAL_WEIGHT],
            last_used=updated[ATTR_LAST_USED],
        )
        self.inventory = {**self.inventory, fingerprint: new_spool}
        await self._store.async_save_inventory(self._data_to_save())
        self.async_set_updated_data(self._build_state())
        return new_spool

    async def remove_spool(self, fingerprint: str) -> None:
        """Remove a spool from the inventory."""
        if fingerprint not in self.inventory:
            return
        self.inventory = {k: v for k, v in self.inventory.items() if k != fingerprint}
        await self._store.async_save_inventory(self._data_to_save())
        self.async_set_updated_data(self._build_state())
