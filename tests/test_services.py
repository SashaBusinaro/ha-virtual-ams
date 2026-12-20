"""Tests for Virtual AMS service actions and validation errors."""

from typing import TYPE_CHECKING

import pytest
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.exceptions import ServiceValidationError

from custom_components.virtual_ams.const import (
    ATTR_FRIENDLY_NAME,
    ATTR_INITIAL_WEIGHT,
    ATTR_MATERIAL,
    ATTR_WEIGHT,
    DOMAIN,
)
from custom_components.virtual_ams.services import (
    SERVICE_REGISTER_SPOOL,
    SERVICE_REMOVE_SPOOL,
    SERVICE_UPDATE_SPOOL,
)

from .conftest import SPOOL_FP, SPOOL_SENSOR, setup_virtual_ams

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


async def test_register_spool_auto_detected_and_explicit(hass: HomeAssistant) -> None:
    """Register spools using both auto-detection and explicit parameters."""
    entry = await setup_virtual_ams(hass, register_default_spool=False)
    coord = entry.runtime_data.coordinator

    # Auto-detect name, color, and material from loaded spool sensor
    await hass.services.async_call(
        DOMAIN,
        SERVICE_REGISTER_SPOOL,
        {"weight": 800},
        blocking=True,
    )
    expected_auto_weight = 800.0
    assert SPOOL_FP in coord.inventory
    assert coord.inventory[SPOOL_FP][ATTR_WEIGHT] == expected_auto_weight
    assert coord.inventory[SPOOL_FP][ATTR_INITIAL_WEIGHT] == expected_auto_weight

    # Explicit registration derives canonical fingerprint automatically
    await hass.services.async_call(
        DOMAIN,
        SERVICE_REGISTER_SPOOL,
        {
            "name": "Generic PETG",
            "color_hex": "ff6a13",
            "material": "PETG",
            "weight": 250.0,
        },
        blocking=True,
    )
    petg_fp = "Generic PETG_#FF6A13FF"
    expected_petg_weight = 250.0
    assert petg_fp in coord.inventory
    assert coord.inventory[petg_fp][ATTR_WEIGHT] == expected_petg_weight
    assert coord.inventory[petg_fp][ATTR_INITIAL_WEIGHT] == expected_petg_weight


async def test_register_spool_validation_errors(hass: HomeAssistant) -> None:
    """Raise translated ServiceValidationError on invalid register_spool inputs."""
    await setup_virtual_ams(hass, register_default_spool=False)

    # Invalid hex color
    with pytest.raises(ServiceValidationError) as err_color:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_REGISTER_SPOOL,
            {"name": "Generic PLA", "color_hex": "not-a-color"},
            blocking=True,
        )
    assert err_color.value.translation_key == "invalid_color"

    # No loaded spool and no explicit data
    hass.states.async_set(SPOOL_SENSOR, STATE_UNAVAILABLE)
    with pytest.raises(ServiceValidationError) as err_no_spool:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_REGISTER_SPOOL,
            {"weight": 500},
            blocking=True,
        )
    assert err_no_spool.value.translation_key == "no_spool_data"


async def test_update_spool_and_validation_errors(hass: HomeAssistant) -> None:
    """Update spool fields, reset blank display names, and validate inputs."""
    entry = await setup_virtual_ams(hass)
    coord = entry.runtime_data.coordinator

    await hass.services.async_call(
        DOMAIN,
        SERVICE_UPDATE_SPOOL,
        {
            "weight": 123.456,
            "initial_weight": 750.04,
            "friendly_name": "",
            "material": "PLA Matte",
        },
        blocking=True,
    )
    spool = coord.inventory[SPOOL_FP]
    expected_weight = 123.5
    expected_initial = 750.0
    assert spool[ATTR_WEIGHT] == expected_weight
    assert spool[ATTR_INITIAL_WEIGHT] == expected_initial
    assert spool[ATTR_FRIENDLY_NAME] == "Bambu PLA Matte Jade White"
    assert spool[ATTR_MATERIAL] == "PLA Matte"

    # No fields to update
    with pytest.raises(ServiceValidationError) as err_empty:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_UPDATE_SPOOL,
            {"fingerprint": SPOOL_FP},
            blocking=True,
        )
    assert err_empty.value.translation_key == "no_update_fields"

    # Non-existent spool
    with pytest.raises(ServiceValidationError) as err_missing:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_UPDATE_SPOOL,
            {"fingerprint": "Missing_#000000FF", "weight": 100},
            blocking=True,
        )
    assert err_missing.value.translation_key == "spool_not_found"

    # No fingerprint and no spool loaded
    hass.states.async_set(SPOOL_SENSOR, STATE_UNAVAILABLE)
    with pytest.raises(ServiceValidationError) as err_no_fp:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_UPDATE_SPOOL,
            {"weight": 100},
            blocking=True,
        )
    assert err_no_fp.value.translation_key == "no_fingerprint"


async def test_remove_spool_and_unloaded_entry_error(hass: HomeAssistant) -> None:
    """Remove an existing spool and verify unloaded entry raises error."""
    entry = await setup_virtual_ams(hass)
    coord = entry.runtime_data.coordinator

    await hass.services.async_call(
        DOMAIN,
        SERVICE_REMOVE_SPOOL,
        {"fingerprint": SPOOL_FP},
        blocking=True,
    )
    assert SPOOL_FP not in coord.inventory

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    with pytest.raises(ServiceValidationError) as err_unloaded:
        await hass.services.async_call(
            DOMAIN,
            SERVICE_REMOVE_SPOOL,
            {"fingerprint": SPOOL_FP},
            blocking=True,
        )
    assert err_unloaded.value.translation_key == "not_loaded"
