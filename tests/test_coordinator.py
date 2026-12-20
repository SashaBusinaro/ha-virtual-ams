"""Tests for Virtual AMS coordinator, sensors, persistence, and storage migration."""

from typing import TYPE_CHECKING

from homeassistant.const import MATCH_ALL, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.helpers.storage import Store

from custom_components.virtual_ams.const import (
    ATTR_FRIENDLY_NAME,
    ATTR_INITIAL_WEIGHT,
    ATTR_SPOOLS,
    ATTR_WEIGHT,
    STORAGE_KEY,
    is_valid_color_hex,
    normalize_color,
)
from custom_components.virtual_ams.sensor import (
    VirtualAmsActiveSpoolSensor,
    VirtualAmsInventorySensor,
)
from custom_components.virtual_ams.store import VirtualAmsStore

from .conftest import (
    PROGRESS_SENSOR,
    SPOOL_COLOR,
    SPOOL_FP,
    SPOOL_NAME,
    SPOOL_SENSOR,
    STATUS_SENSOR,
    WEIGHT_SENSOR,
    setup_virtual_ams,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


def test_normalize_color_and_validation() -> None:
    """Ensure 6-char and 8-char colors normalize to #RRGGBBAA and validate."""
    assert normalize_color("ffffff") == "#FFFFFFFF"
    assert normalize_color("#ff6a13") == "#FF6A13FF"
    assert normalize_color("FF6A13FF") == "#FF6A13FF"
    assert normalize_color(" #174b35ff ") == "#174B35FF"
    assert is_valid_color_hex("#FF6A13FF") is True
    assert is_valid_color_hex("#GGGGGGFF") is False
    assert is_valid_color_hex("#FFF") is False


async def test_entities_and_recorder_exclusions(hass: HomeAssistant) -> None:
    """Verify sensor states, numeric weight sensor, and Recorder exclusions."""
    await setup_virtual_ams(hass)

    assert VirtualAmsActiveSpoolSensor._unrecorded_attributes == frozenset(  # noqa: SLF001
        {MATCH_ALL}
    )
    assert VirtualAmsInventorySensor._unrecorded_attributes == frozenset(  # noqa: SLF001
        {ATTR_SPOOLS}
    )

    active_state = hass.states.get("sensor.virtual_ams_active_spool")
    weight_state = hass.states.get("sensor.virtual_ams_active_spool_weight")
    inventory_state = hass.states.get("sensor.virtual_ams_inventory")

    assert active_state is not None
    assert active_state.state == "My Matte White"
    assert weight_state is not None
    assert weight_state.state == "500.0"
    assert inventory_state is not None
    assert inventory_state.state == "1"
    assert SPOOL_FP in inventory_state.attributes[ATTR_SPOOLS]

    # Switching to an unregistered spool clears active_spool_weight to unknown
    hass.states.async_set(
        SPOOL_SENSOR,
        "Generic PETG",
        {"name": "Generic PETG", "color": "#000000FF", "type": "PETG", "empty": False},
    )
    await hass.async_block_till_done()

    weight_state = hass.states.get("sensor.virtual_ams_active_spool_weight")
    assert weight_state is not None
    assert weight_state.state == STATE_UNKNOWN


async def test_empty_and_unavailable_spool_returns_none(hass: HomeAssistant) -> None:
    """Ensure empty or unavailable spool sensor reports no active spool."""
    entry = await setup_virtual_ams(hass)
    coord = entry.runtime_data.coordinator

    hass.states.async_set(
        SPOOL_SENSOR,
        "Empty",
        {"name": "Empty", "color": "#00000000", "type": "Empty", "empty": True},
    )
    await hass.async_block_till_done()
    assert coord.get_current_fingerprint() is None
    assert coord.get_active_spool() is None

    hass.states.async_set(
        SPOOL_SENSOR,
        STATE_UNAVAILABLE,
        {"name": SPOOL_NAME},
    )
    await hass.async_block_till_done()
    assert coord.get_active_spool() is None


async def test_full_deduction_on_finish(hass: HomeAssistant) -> None:
    """Deduct 100% weight when print transitions running -> finish."""
    entry = await setup_virtual_ams(hass)
    coord = entry.runtime_data.coordinator

    hass.states.async_set(STATUS_SENSOR, "prepare")
    hass.states.async_set(STATUS_SENSOR, "running")
    hass.states.async_set(PROGRESS_SENSOR, "100")
    hass.states.async_set(STATUS_SENSOR, "finish")
    await hass.async_block_till_done()

    expected_weight = 400.0
    assert coord.inventory[SPOOL_FP][ATTR_WEIGHT] == expected_weight
    assert coord.active_job is None

    weight_state = hass.states.get("sensor.virtual_ams_active_spool_weight")
    assert weight_state is not None
    assert weight_state.state == "400.0"


async def test_full_deduction_survives_pause_offline_and_late_weight(
    hass: HomeAssistant,
) -> None:
    """Deduct 100% weight after pause, offline drop, and weight arriving late."""
    entry = await setup_virtual_ams(hass)
    coord = entry.runtime_data.coordinator

    # Simulate print weight still 0 when running begins, arriving shortly after
    hass.states.async_set(WEIGHT_SENSOR, "0")
    hass.states.async_set(STATUS_SENSOR, "running")
    await hass.async_block_till_done()

    hass.states.async_set(WEIGHT_SENSOR, "120.0")
    hass.states.async_set(STATUS_SENSOR, "pause")
    hass.states.async_set(STATUS_SENSOR, "offline")
    # Simulate weight sensor unavailable at exact moment finish arrives
    hass.states.async_set(WEIGHT_SENSOR, STATE_UNAVAILABLE)
    hass.states.async_set(STATUS_SENSOR, "finish")
    await hass.async_block_till_done()

    expected_weight = 380.0
    assert coord.inventory[SPOOL_FP][ATTR_WEIGHT] == expected_weight


async def test_proportional_deduction_on_failed_with_cached_progress(
    hass: HomeAssistant,
) -> None:
    """Deduct proportional weight on failure even if sensor resets to 0."""
    entry = await setup_virtual_ams(hass)
    coord = entry.runtime_data.coordinator

    hass.states.async_set(STATUS_SENSOR, "running")
    hass.states.async_set(PROGRESS_SENSOR, "2")
    await hass.async_block_till_done()

    # Simulate firmware resetting progress to 0 right as print fails
    hass.states.async_set(PROGRESS_SENSOR, "0")
    hass.states.async_set(STATUS_SENSOR, "failed")
    await hass.async_block_till_done()

    expected_after_2pct = 498.0
    assert coord.inventory[SPOOL_FP][ATTR_WEIGHT] == expected_after_2pct

    # Second print fails at 99%
    hass.states.async_set(STATUS_SENSOR, "prepare")
    hass.states.async_set(STATUS_SENSOR, "running")
    hass.states.async_set(PROGRESS_SENSOR, "99")
    hass.states.async_set(STATUS_SENSOR, "failed")
    await hass.async_block_till_done()

    expected_after_99pct = 399.0
    assert coord.inventory[SPOOL_FP][ATTR_WEIGHT] == expected_after_99pct


async def test_proportional_deduction_on_direct_cancel_to_idle(
    hass: HomeAssistant,
) -> None:
    """Deduct proportional weight when an active print cancels directly to idle."""
    entry = await setup_virtual_ams(hass)
    coord = entry.runtime_data.coordinator

    hass.states.async_set(STATUS_SENSOR, "running")
    hass.states.async_set(PROGRESS_SENSOR, "25")
    await hass.async_block_till_done()

    hass.states.async_set(PROGRESS_SENSOR, "0")
    hass.states.async_set(STATUS_SENSOR, "idle")
    await hass.async_block_till_done()

    expected_weight = 475.0
    assert coord.inventory[SPOOL_FP][ATTR_WEIGHT] == expected_weight
    assert coord.active_job is None


async def test_failed_without_progress_sensor_skips_deduction(
    hass: HomeAssistant,
) -> None:
    """Do not deduct weight on failure if no progress sensor is configured."""
    entry = await setup_virtual_ams(hass, with_progress=False)
    coord = entry.runtime_data.coordinator

    hass.states.async_set(STATUS_SENSOR, "running")
    hass.states.async_set(STATUS_SENSOR, "failed")
    await hass.async_block_till_done()

    expected_weight = 500.0
    assert coord.inventory[SPOOL_FP][ATTR_WEIGHT] == expected_weight


async def test_mid_print_restart_recovery_on_finish_and_unavailable_sensors(
    hass: HomeAssistant,
) -> None:
    """Recover deduction when print finishes while HA is restarting."""
    entry = await setup_virtual_ams(hass)
    coord = entry.runtime_data.coordinator

    hass.states.async_set(STATUS_SENSOR, "running")
    hass.states.async_set(PROGRESS_SENSOR, "60")
    await hass.async_block_till_done()

    # Flush debounced active_job save to disk before simulating HA restart
    await coord._store.async_save_inventory(coord._data_to_save())  # noqa: SLF001
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    # Print finishes and weight/spool sensors drop while integration is unloaded
    hass.states.async_set(STATUS_SENSOR, "finish")
    hass.states.async_set(WEIGHT_SENSOR, STATE_UNAVAILABLE)
    hass.states.async_set(SPOOL_SENSOR, STATE_UNAVAILABLE)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    reloaded_coord = entry.runtime_data.coordinator
    expected_weight = 400.0
    assert reloaded_coord.inventory[SPOOL_FP][ATTR_WEIGHT] == expected_weight
    assert reloaded_coord.active_job is None


async def test_mid_print_restart_recovery_on_failed(hass: HomeAssistant) -> None:
    """Recover proportional deduction when print fails while HA is restarting."""
    entry = await setup_virtual_ams(hass)
    coord = entry.runtime_data.coordinator

    hass.states.async_set(STATUS_SENSOR, "running")
    hass.states.async_set(PROGRESS_SENSOR, "40")
    await hass.async_block_till_done()

    await coord._store.async_save_inventory(coord._data_to_save())  # noqa: SLF001
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    hass.states.async_set(PROGRESS_SENSOR, "0")
    hass.states.async_set(STATUS_SENSOR, "failed")

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    reloaded_coord = entry.runtime_data.coordinator
    expected_weight = 460.0
    assert reloaded_coord.inventory[SPOOL_FP][ATTR_WEIGHT] == expected_weight
    assert reloaded_coord.active_job is None


async def test_storage_migration_v1_1_to_v1_2(hass: HomeAssistant) -> None:
    """Migrate existing v1.1 storage payload seamlessly to v1.2."""
    legacy_store: Store[dict] = Store(hass, 1, STORAGE_KEY, minor_version=1)
    await legacy_store.async_save(
        {
            "spools": {
                SPOOL_FP: {
                    "fingerprint": SPOOL_FP,
                    "name": SPOOL_NAME,
                    "color_hex": "ffffff",
                    "material": "PLA",
                    "weight": 345.67,
                    "initial_weight": 1000,
                }
            }
        }
    )

    store = VirtualAmsStore(hass)
    migrated = await store.async_load_inventory()

    assert migrated["active_job"] is None
    assert SPOOL_FP in migrated["spools"]
    spool = migrated["spools"][SPOOL_FP]
    expected_weight = 345.7
    expected_initial = 1000.0
    assert spool[ATTR_WEIGHT] == expected_weight
    assert spool[ATTR_INITIAL_WEIGHT] == expected_initial
    assert spool["color_hex"] == SPOOL_COLOR
    assert spool[ATTR_FRIENDLY_NAME] == f"{SPOOL_NAME} Jade White"
