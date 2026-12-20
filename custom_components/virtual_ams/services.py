"""Service actions for virtual_ams."""

from typing import TYPE_CHECKING

import homeassistant.helpers.config_validation as cv
import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import callback
from homeassistant.exceptions import ServiceValidationError

from .const import (
    ATTR_COLOR_HEX,
    ATTR_FINGERPRINT,
    ATTR_FRIENDLY_NAME,
    ATTR_INITIAL_WEIGHT,
    ATTR_MATERIAL,
    ATTR_NAME,
    ATTR_WEIGHT,
    DOMAIN,
    LOGGER,
    is_valid_color_hex,
    normalize_color,
)
from .data import SpoolRegistrationData

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant, ServiceCall

    from .coordinator import VirtualAmsCoordinator

SERVICE_REGISTER_SPOOL = "register_spool"
SERVICE_UPDATE_SPOOL = "update_spool"
SERVICE_REMOVE_SPOOL = "remove_spool"

_SCHEMA_REGISTER = vol.Schema(
    {
        vol.Optional(ATTR_NAME): cv.string,
        vol.Optional(ATTR_COLOR_HEX): cv.string,
        vol.Optional(ATTR_MATERIAL): cv.string,
        vol.Optional(ATTR_WEIGHT): vol.All(
            vol.Coerce(float), vol.Range(min=0, max=9999)
        ),
        vol.Optional(ATTR_INITIAL_WEIGHT): vol.All(
            vol.Coerce(float), vol.Range(min=0, max=9999)
        ),
        vol.Optional(ATTR_FRIENDLY_NAME): cv.string,
    }
)

_SCHEMA_UPDATE = vol.Schema(
    {
        vol.Optional(ATTR_FINGERPRINT): cv.string,
        vol.Optional(ATTR_WEIGHT): vol.All(
            vol.Coerce(float), vol.Range(min=0, max=9999)
        ),
        vol.Optional(ATTR_INITIAL_WEIGHT): vol.All(
            vol.Coerce(float), vol.Range(min=0, max=9999)
        ),
        vol.Optional(ATTR_FRIENDLY_NAME): cv.string,
        vol.Optional(ATTR_MATERIAL): cv.string,
    }
)

_SCHEMA_REMOVE = vol.Schema(
    {
        vol.Required(ATTR_FINGERPRINT): cv.string,
    }
)


def _get_coordinator(hass: HomeAssistant) -> VirtualAmsCoordinator:
    """Return the coordinator for the single Virtual AMS config entry."""
    entries = hass.config_entries.async_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="not_configured",
        )
    entry = entries[0]
    if entry.state is not ConfigEntryState.LOADED or not entry.runtime_data:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="not_loaded",
        )
    return entry.runtime_data.coordinator


async def _async_handle_register_spool(
    coordinator: VirtualAmsCoordinator,
    call: ServiceCall,
) -> None:
    """Register or update a spool in the inventory."""
    name: str | None = call.data.get(ATTR_NAME)
    color_hex: str | None = call.data.get(ATTR_COLOR_HEX)
    material: str = call.data.get(ATTR_MATERIAL, "")
    weight: float = call.data.get(ATTR_WEIGHT, 1000.0)
    initial_weight: float | None = call.data.get(ATTR_INITIAL_WEIGHT)
    friendly_name: str | None = call.data.get(ATTR_FRIENDLY_NAME) or None

    if not name or not color_hex:
        active = coordinator.get_active_spool()
        if not active:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="no_spool_data",
            )
        name = name or active[ATTR_NAME]
        color_hex = color_hex or active[ATTR_COLOR_HEX]
        if not material:
            material = active.get(ATTR_MATERIAL, "")

    cleaned_name = name.strip()
    if not cleaned_name:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="no_spool_data",
        )

    normalized_color = normalize_color(color_hex)
    if not is_valid_color_hex(normalized_color):
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="invalid_color",
            translation_placeholders={"color": color_hex},
        )

    LOGGER.debug(
        "Registering spool: name=%s color=%s weight=%.1f",
        cleaned_name,
        normalized_color,
        weight,
    )
    await coordinator.register_spool(
        SpoolRegistrationData(
            name=cleaned_name,
            color_hex=normalized_color,
            material=material,
            weight=weight,
            initial_weight=initial_weight,
            friendly_name=friendly_name,
        )
    )


async def _async_handle_update_spool(
    coordinator: VirtualAmsCoordinator,
    call: ServiceCall,
) -> None:
    """Update weight, name, or material of an existing spool."""
    fingerprint: str | None = call.data.get(ATTR_FINGERPRINT)
    if not fingerprint:
        fingerprint = coordinator.get_current_fingerprint()
    if not fingerprint:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="no_fingerprint",
        )

    kwargs = {
        key: call.data[key]
        for key in (ATTR_WEIGHT, ATTR_INITIAL_WEIGHT, ATTR_FRIENDLY_NAME, ATTR_MATERIAL)
        if key in call.data
    }
    if not kwargs:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="no_update_fields",
        )

    LOGGER.debug("Updating spool %s: %s", fingerprint, kwargs)
    try:
        await coordinator.update_spool(fingerprint, **kwargs)
    except KeyError as exc:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="spool_not_found",
            translation_placeholders={"fingerprint": fingerprint},
        ) from exc


async def _async_handle_remove_spool(
    coordinator: VirtualAmsCoordinator,
    call: ServiceCall,
) -> None:
    """Remove a spool from the inventory."""
    fingerprint: str = call.data[ATTR_FINGERPRINT]
    LOGGER.debug("Removing spool %s from inventory", fingerprint)
    await coordinator.remove_spool(fingerprint)


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register Virtual AMS service actions at component level."""

    async def handle_register_spool(call: ServiceCall) -> None:
        await _async_handle_register_spool(_get_coordinator(hass), call)

    async def handle_update_spool(call: ServiceCall) -> None:
        await _async_handle_update_spool(_get_coordinator(hass), call)

    async def handle_remove_spool(call: ServiceCall) -> None:
        await _async_handle_remove_spool(_get_coordinator(hass), call)

    if not hass.services.has_service(DOMAIN, SERVICE_REGISTER_SPOOL):
        hass.services.async_register(
            DOMAIN,
            SERVICE_REGISTER_SPOOL,
            handle_register_spool,
            schema=_SCHEMA_REGISTER,
        )

    if not hass.services.has_service(DOMAIN, SERVICE_UPDATE_SPOOL):
        hass.services.async_register(
            DOMAIN,
            SERVICE_UPDATE_SPOOL,
            handle_update_spool,
            schema=_SCHEMA_UPDATE,
        )

    if not hass.services.has_service(DOMAIN, SERVICE_REMOVE_SPOOL):
        hass.services.async_register(
            DOMAIN,
            SERVICE_REMOVE_SPOOL,
            handle_remove_spool,
            schema=_SCHEMA_REMOVE,
        )

    LOGGER.debug("Services registered for %s", DOMAIN)
