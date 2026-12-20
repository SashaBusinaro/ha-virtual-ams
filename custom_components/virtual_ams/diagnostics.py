"""Diagnostics support for virtual_ams."""

from typing import TYPE_CHECKING, Any

from .const import (
    CONF_PRINT_PROGRESS_SENSOR,
    CONF_PRINT_STATE_SENSOR,
    CONF_PRINT_WEIGHT_SENSOR,
    CONF_SPOOL_SENSOR,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .data import VirtualAmsConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: VirtualAmsConfigEntry,
) -> dict[str, Any]:
    """Return diagnostics for a Virtual AMS config entry."""
    coordinator = entry.runtime_data.coordinator

    sensor_keys = (
        CONF_SPOOL_SENSOR,
        CONF_PRINT_STATE_SENSOR,
        CONF_PRINT_WEIGHT_SENSOR,
        CONF_PRINT_PROGRESS_SENSOR,
    )
    sensor_states: dict[str, dict[str, Any] | None] = {}
    for key in sensor_keys:
        entity_id = entry.data.get(key)
        if not entity_id:
            sensor_states[key] = None
            continue
        state = hass.states.get(entity_id)
        sensor_states[key] = (
            {
                "entity_id": entity_id,
                "state": state.state,
                "attributes": dict(state.attributes),
            }
            if state is not None
            else None
        )

    return {
        "entry_data": dict(entry.data),
        "sensor_states": sensor_states,
        "active_job": coordinator.active_job,
        "active_spool": coordinator.get_active_spool(),
        "inventory": coordinator.inventory,
    }
