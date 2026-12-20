"""Tests for Virtual AMS diagnostics export."""

from typing import TYPE_CHECKING

from custom_components.virtual_ams.const import (
    CONF_PRINT_STATE_SENSOR,
    CONF_SPOOL_SENSOR,
)
from custom_components.virtual_ams.diagnostics import (
    async_get_config_entry_diagnostics,
)

from .conftest import SPOOL_FP, SPOOL_SENSOR, STATUS_SENSOR, setup_virtual_ams

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


async def test_config_entry_diagnostics(hass: HomeAssistant) -> None:
    """Verify diagnostics snapshot contains config, sensors, job, and inventory."""
    entry = await setup_virtual_ams(hass)

    hass.states.async_set(STATUS_SENSOR, "running")
    await hass.async_block_till_done()

    diag = await async_get_config_entry_diagnostics(hass, entry)

    assert diag["entry_data"][CONF_SPOOL_SENSOR] == SPOOL_SENSOR
    assert diag["sensor_states"][CONF_PRINT_STATE_SENSOR]["state"] == "running"
    assert diag["active_job"] is not None
    assert diag["active_job"]["fingerprint"] == SPOOL_FP
    assert diag["active_spool"]["fingerprint"] == SPOOL_FP
    assert SPOOL_FP in diag["inventory"]
