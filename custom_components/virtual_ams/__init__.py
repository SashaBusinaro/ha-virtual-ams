"""Virtual AMS - filament inventory manager for Bambulab printers."""

from typing import TYPE_CHECKING

import homeassistant.helpers.config_validation as cv
from homeassistant.const import Platform
from homeassistant.loader import async_get_loaded_integration

from .const import DOMAIN
from .coordinator import VirtualAmsCoordinator
from .data import VirtualAmsData
from .frontend import VirtualAmsCardRegistration
from .services import async_setup_services

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.typing import ConfigType

    from .data import VirtualAmsConfigEntry

PLATFORMS: list[Platform] = [Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, _config: ConfigType) -> bool:
    """Register Virtual AMS service actions (called once at component load)."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: VirtualAmsConfigEntry) -> bool:
    """Set up a Virtual AMS config entry."""
    integration = async_get_loaded_integration(hass, entry.domain)
    coordinator = VirtualAmsCoordinator(hass, entry)
    cards = VirtualAmsCardRegistration(hass, str(integration.version or "0.0.0"))
    entry.runtime_data = VirtualAmsData(
        coordinator=coordinator,
        cards=cards,
        integration=integration,
    )

    await coordinator.async_config_entry_first_refresh()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await cards.async_register()

    return True


async def async_unload_entry(hass: HomeAssistant, entry: VirtualAmsConfigEntry) -> bool:
    """Unload a Virtual AMS config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        entry.runtime_data.coordinator.teardown()
        entry.runtime_data.cards.cancel_retry()

    return unload_ok


async def async_remove_entry(
    hass: HomeAssistant,
    _entry: VirtualAmsConfigEntry,
) -> None:
    """Remove the Lovelace resource when the integration is permanently removed."""
    if not hass.config_entries.async_entries(DOMAIN):
        cards = VirtualAmsCardRegistration(hass)
        await cards.async_unregister()
