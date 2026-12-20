"""Sensor platform for virtual_ams."""

from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import MATCH_ALL, UnitOfMass

from .const import (
    ATTR_DISPLAY_NAME,
    ATTR_IN_INVENTORY,
    ATTR_SPOOLS,
    ATTR_WEIGHT,
)
from .entity import VirtualAmsEntity

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .coordinator import VirtualAmsCoordinator
    from .data import VirtualAmsConfigEntry

PARALLEL_UPDATES = 0

ACTIVE_SPOOL_DESCRIPTION = SensorEntityDescription(
    key="active_spool",
    translation_key="active_spool",
)

ACTIVE_SPOOL_WEIGHT_DESCRIPTION = SensorEntityDescription(
    key="active_spool_weight",
    translation_key="active_spool_weight",
    device_class=SensorDeviceClass.WEIGHT,
    native_unit_of_measurement=UnitOfMass.GRAMS,
    state_class=SensorStateClass.MEASUREMENT,
    suggested_display_precision=1,
)

INVENTORY_DESCRIPTION = SensorEntityDescription(
    key="inventory",
    translation_key="inventory",
    state_class=SensorStateClass.MEASUREMENT,
)


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: VirtualAmsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Virtual AMS sensor entities."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        [
            VirtualAmsActiveSpoolSensor(coordinator),
            VirtualAmsActiveSpoolWeightSensor(coordinator),
            VirtualAmsInventorySensor(coordinator),
        ]
    )


class VirtualAmsActiveSpoolSensor(VirtualAmsEntity, SensorEntity):
    """Sensor representing the currently loaded spool."""

    _unrecorded_attributes = frozenset({MATCH_ALL})

    def __init__(self, coordinator: VirtualAmsCoordinator) -> None:
        """Initialize the active spool sensor."""
        super().__init__(coordinator, ACTIVE_SPOOL_DESCRIPTION)

    @property
    def native_value(self) -> str | None:
        """Return the display name of the active spool, or None."""
        active = self.coordinator.data.active_spool
        if not active:
            return None
        return active[ATTR_DISPLAY_NAME]

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return full spool data as extra attributes."""
        active = self.coordinator.data.active_spool
        if not active:
            return None
        return dict(active)


class VirtualAmsActiveSpoolWeightSensor(VirtualAmsEntity, SensorEntity):
    """Sensor representing the remaining weight of the currently loaded spool."""

    def __init__(self, coordinator: VirtualAmsCoordinator) -> None:
        """Initialize the active spool weight sensor."""
        super().__init__(coordinator, ACTIVE_SPOOL_WEIGHT_DESCRIPTION)

    @property
    def native_value(self) -> float | None:
        """Return the remaining weight in grams if the active spool is registered."""
        active = self.coordinator.data.active_spool
        if not active or not active[ATTR_IN_INVENTORY]:
            return None
        return active[ATTR_WEIGHT]


class VirtualAmsInventorySensor(VirtualAmsEntity, SensorEntity):
    """Sensor exposing the full spool inventory."""

    _unrecorded_attributes = frozenset({ATTR_SPOOLS})

    def __init__(self, coordinator: VirtualAmsCoordinator) -> None:
        """Initialize the inventory sensor."""
        super().__init__(coordinator, INVENTORY_DESCRIPTION)

    @property
    def native_value(self) -> int:
        """Return the number of spools in inventory."""
        return len(self.coordinator.data.spools)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the full inventory as extra attributes."""
        return {ATTR_SPOOLS: self.coordinator.data.spools}
