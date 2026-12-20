"""Base entity class for virtual_ams."""

from typing import TYPE_CHECKING

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import VirtualAmsCoordinator

if TYPE_CHECKING:
    from homeassistant.helpers.entity import EntityDescription


class VirtualAmsEntity(CoordinatorEntity[VirtualAmsCoordinator]):
    """Base class for all Virtual AMS entities."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: VirtualAmsCoordinator,
        entity_description: EntityDescription,
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self.entity_description = entity_description
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{entity_description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Virtual AMS",
            manufacturer="Virtual AMS",
            model="Filament Inventory Manager",
            entry_type=DeviceEntryType.SERVICE,
            sw_version=str(entry.runtime_data.integration.version or "0.0.0"),
        )
