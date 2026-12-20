"""Tests for the Virtual AMS config and reconfigure flows."""

from typing import TYPE_CHECKING

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.common import MockConfigEntry

from custom_components.virtual_ams.const import (
    CONF_PRINT_PROGRESS_SENSOR,
    CONF_PRINT_STATE_SENSOR,
    CONF_PRINT_WEIGHT_SENSOR,
    CONF_SPOOL_SENSOR,
    DOMAIN,
)

from .conftest import (
    DEFAULT_ENTRY_DATA,
    PROGRESS_SENSOR,
    SPOOL_SENSOR,
    STATUS_SENSOR,
    WEIGHT_SENSOR,
)

if TYPE_CHECKING:
    from unittest.mock import AsyncMock

    from homeassistant.core import HomeAssistant


async def test_user_flow_success(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
) -> None:
    """Test a successful initial user config flow."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        DEFAULT_ENTRY_DATA,
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Virtual AMS"
    assert result["data"] == DEFAULT_ENTRY_DATA
    assert result["result"].unique_id == DOMAIN
    mock_setup_entry.assert_awaited_once()


async def test_user_flow_duplicate_sensors_and_recovery(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
) -> None:
    """Reject duplicate sensor selections and allow recovery."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
    )

    bad_input = {
        CONF_SPOOL_SENSOR: SPOOL_SENSOR,
        CONF_PRINT_STATE_SENSOR: SPOOL_SENSOR,
        CONF_PRINT_WEIGHT_SENSOR: WEIGHT_SENSOR,
    }
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        bad_input,
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "duplicate_sensors"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        DEFAULT_ENTRY_DATA,
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    mock_setup_entry.assert_awaited_once()


async def test_user_flow_already_configured(hass: HomeAssistant) -> None:
    """Abort when Virtual AMS is already configured."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data=DEFAULT_ENTRY_DATA,
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": config_entries.SOURCE_USER},
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        DEFAULT_ENTRY_DATA,
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reconfigure_flow_success_and_duplicate_validation(
    hass: HomeAssistant,
    mock_setup_entry: AsyncMock,
) -> None:
    """Test reconfigure flow validation and update/reload."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data=DEFAULT_ENTRY_DATA,
    )
    entry.add_to_hass(hass)

    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"

    bad_input = {
        CONF_SPOOL_SENSOR: SPOOL_SENSOR,
        CONF_PRINT_STATE_SENSOR: STATUS_SENSOR,
        CONF_PRINT_WEIGHT_SENSOR: STATUS_SENSOR,
        CONF_PRINT_PROGRESS_SENSOR: PROGRESS_SENSOR,
    }
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        bad_input,
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "duplicate_sensors"}

    updated_data = {
        CONF_SPOOL_SENSOR: SPOOL_SENSOR,
        CONF_PRINT_STATE_SENSOR: STATUS_SENSOR,
        CONF_PRINT_WEIGHT_SENSOR: "sensor.a1_new_print_weight",
    }
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        updated_data,
    )
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data == updated_data
    mock_setup_entry.assert_awaited()
