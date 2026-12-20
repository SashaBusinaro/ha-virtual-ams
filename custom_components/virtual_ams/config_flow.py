"""Config flow for virtual_ams."""

from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import selector

from .const import (
    CONF_PRINT_PROGRESS_SENSOR,
    CONF_PRINT_STATE_SENSOR,
    CONF_PRINT_WEIGHT_SENSOR,
    CONF_SPOOL_SENSOR,
    DOMAIN,
)

_SENSOR_SELECTOR = selector.EntitySelector(
    selector.EntitySelectorConfig(domain="sensor")
)

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_SPOOL_SENSOR): _SENSOR_SELECTOR,
        vol.Required(CONF_PRINT_STATE_SENSOR): _SENSOR_SELECTOR,
        vol.Required(CONF_PRINT_WEIGHT_SENSOR): _SENSOR_SELECTOR,
        vol.Optional(CONF_PRINT_PROGRESS_SENSOR): _SENSOR_SELECTOR,
    }
)


def _has_duplicate_sensors(user_input: dict[str, Any]) -> bool:
    """Return True if any configured sensor entity IDs are duplicated."""
    selected = [
        entity_id
        for key in (
            CONF_SPOOL_SENSOR,
            CONF_PRINT_STATE_SENSOR,
            CONF_PRINT_WEIGHT_SENSOR,
            CONF_PRINT_PROGRESS_SENSOR,
        )
        if (entity_id := user_input.get(key))
    ]
    return len(selected) != len(set(selected))


class VirtualAmsConfigFlowHandler(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle the config flow for Virtual AMS."""

    VERSION = 1

    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """Handle the initial step."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if _has_duplicate_sensors(user_input):
                errors["base"] = "duplicate_sensors"
            else:
                await self.async_set_unique_id(DOMAIN)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="Virtual AMS", data=user_input)

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                STEP_USER_DATA_SCHEMA,
                user_input,
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> config_entries.ConfigFlowResult:
        """Handle a reconfiguration flow initialized by the user."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            if _has_duplicate_sensors(user_input):
                errors["base"] = "duplicate_sensors"
            else:
                return self.async_update_reload_and_abort(entry, data=user_input)

        suggested = user_input if user_input is not None else dict(entry.data)
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                STEP_USER_DATA_SCHEMA,
                suggested,
            ),
            errors=errors,
        )
