"""Common fixtures and helpers for Virtual AMS tests."""

from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.virtual_ams.const import (
    CONF_PRINT_PROGRESS_SENSOR,
    CONF_PRINT_STATE_SENSOR,
    CONF_PRINT_WEIGHT_SENSOR,
    CONF_SPOOL_SENSOR,
    DOMAIN,
)
from custom_components.virtual_ams.data import SpoolRegistrationData

if TYPE_CHECKING:
    from collections.abc import Generator

    from homeassistant.core import HomeAssistant

SPOOL_SENSOR = "sensor.a1_external_spool"
STATUS_SENSOR = "sensor.a1_print_status"
WEIGHT_SENSOR = "sensor.a1_print_weight"
PROGRESS_SENSOR = "sensor.a1_print_progress"
SPOOL_NAME = "Bambu PLA Matte"
SPOOL_COLOR = "#FFFFFFFF"
SPOOL_FP = f"{SPOOL_NAME}_{SPOOL_COLOR}"

DEFAULT_ENTRY_DATA: dict[str, Any] = {
    CONF_SPOOL_SENSOR: SPOOL_SENSOR,
    CONF_PRINT_STATE_SENSOR: STATUS_SENSOR,
    CONF_PRINT_WEIGHT_SENSOR: WEIGHT_SENSOR,
    CONF_PRINT_PROGRESS_SENSOR: PROGRESS_SENSOR,
}


@pytest.fixture(autouse=True)
def mock_frontend_dependencies(hass: HomeAssistant) -> None:
    """Stub http and lovelace dependencies for headless pytest runs."""
    hass.config.components.update({"http", "lovelace"})
    if getattr(hass, "http", None) is None:
        hass.http = MagicMock()  # type: ignore[assignment]
        hass.http.async_register_static_paths = AsyncMock()


@pytest.fixture
def mock_setup_entry() -> Generator[AsyncMock]:
    """Override async_setup_entry."""
    with patch(
        "custom_components.virtual_ams.async_setup_entry",
        return_value=True,
    ) as mock_setup:
        yield mock_setup


def seed_printer_states(
    hass: HomeAssistant,
    *,
    with_progress: bool = True,
    print_status: str = "idle",
    print_weight: str = "100.0",
    progress: str = "0",
) -> None:
    """Seed realistic ha-bambulab printer sensor states in hass."""
    hass.states.async_set(
        SPOOL_SENSOR,
        SPOOL_NAME,
        {
            "name": SPOOL_NAME,
            "color": SPOOL_COLOR,
            "type": "PLA",
            "empty": False,
        },
    )
    hass.states.async_set(STATUS_SENSOR, print_status)
    hass.states.async_set(WEIGHT_SENSOR, print_weight)
    if with_progress:
        hass.states.async_set(PROGRESS_SENSOR, progress)


async def setup_virtual_ams(
    hass: HomeAssistant,
    *,
    with_progress: bool = True,
    register_default_spool: bool = True,
    seed_states: bool = True,
) -> MockConfigEntry:
    """Create, set up, and optionally seed a Virtual AMS config entry."""
    if seed_states:
        seed_printer_states(hass, with_progress=with_progress)

    data: dict[str, Any] = {
        CONF_SPOOL_SENSOR: SPOOL_SENSOR,
        CONF_PRINT_STATE_SENSOR: STATUS_SENSOR,
        CONF_PRINT_WEIGHT_SENSOR: WEIGHT_SENSOR,
    }
    if with_progress:
        data[CONF_PRINT_PROGRESS_SENSOR] = PROGRESS_SENSOR

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        title="Virtual AMS",
        data=data,
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    if register_default_spool:
        await entry.runtime_data.coordinator.register_spool(
            SpoolRegistrationData(
                name=SPOOL_NAME,
                color_hex=SPOOL_COLOR,
                material="PLA",
                weight=500.0,
                initial_weight=1000.0,
                friendly_name="My Matte White",
            )
        )
        await hass.async_block_till_done()

    return entry
