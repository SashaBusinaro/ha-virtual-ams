"""Persistent storage for Virtual AMS inventory."""

from typing import TYPE_CHECKING, Any

from homeassistant.core import callback
from homeassistant.helpers.storage import Store

from .const import (
    ATTR_COLOR_HEX,
    ATTR_FINGERPRINT,
    ATTR_FRIENDLY_COLOR,
    ATTR_FRIENDLY_NAME,
    ATTR_INITIAL_WEIGHT,
    ATTR_LAST_USED,
    ATTR_MATERIAL,
    ATTR_NAME,
    ATTR_WEIGHT,
    COLOR_MAP,
    LOGGER,
    STORAGE_KEY,
    STORAGE_MINOR_VERSION,
    STORAGE_VERSION,
    normalize_color,
)
from .data import InventoryStoreData, SpoolRecord

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeassistant.core import HomeAssistant


class VirtualAmsStore(Store[InventoryStoreData]):
    """Store subclass for Virtual AMS spool inventory and active job persistence."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize the persistent store."""
        super().__init__(
            hass,
            STORAGE_VERSION,
            STORAGE_KEY,
            private=False,
            atomic_writes=True,
            minor_version=STORAGE_MINOR_VERSION,
        )

    async def _async_migrate_func(
        self,
        old_major_version: int,
        old_minor_version: int,
        old_data: dict[str, Any],
    ) -> InventoryStoreData:
        """Migrate stored inventory data to the current schema."""
        if old_major_version > STORAGE_VERSION:
            raise NotImplementedError

        LOGGER.debug(
            "Migrating Virtual AMS storage from v%s.%s to v%s.%s",
            old_major_version,
            old_minor_version,
            STORAGE_VERSION,
            STORAGE_MINOR_VERSION,
        )

        raw_spools = old_data.get("spools", {})
        migrated_spools: dict[str, SpoolRecord] = {}
        if isinstance(raw_spools, dict):
            for key, spool in raw_spools.items():
                if not isinstance(spool, dict):
                    continue
                raw_color = str(spool.get(ATTR_COLOR_HEX, "") or "")
                color_hex = normalize_color(raw_color) if raw_color else "#00000000"
                name = str(spool.get(ATTR_NAME, "")).strip()
                friendly_color = str(
                    spool.get(ATTR_FRIENDLY_COLOR)
                    or COLOR_MAP.get(color_hex, color_hex)
                )
                friendly_name = (
                    str(spool.get(ATTR_FRIENDLY_NAME, "")).strip()
                    or f"{name} {friendly_color}".strip()
                )
                weight = round(float(spool.get(ATTR_WEIGHT, 0.0)), 1)
                initial_weight = round(
                    float(spool.get(ATTR_INITIAL_WEIGHT, weight)),
                    1,
                )
                migrated_spools[key] = SpoolRecord(
                    fingerprint=str(spool.get(ATTR_FINGERPRINT) or key),
                    name=name,
                    color_hex=color_hex,
                    friendly_color=friendly_color,
                    friendly_name=friendly_name,
                    material=str(spool.get(ATTR_MATERIAL, "") or ""),
                    weight=weight,
                    initial_weight=initial_weight,
                    last_used=spool.get(ATTR_LAST_USED),
                )

        return InventoryStoreData(
            spools=migrated_spools,
            active_job=old_data.get("active_job"),
        )

    async def async_load_inventory(self) -> InventoryStoreData:
        """Load the spool inventory and active job snapshot from storage."""
        data = await self.async_load()
        return InventoryStoreData(
            spools=dict((data or {}).get("spools", {})),
            active_job=(data or {}).get("active_job"),
        )

    @callback
    def async_schedule_save(
        self,
        data_func: Callable[[], InventoryStoreData],
        delay: float = 1.0,
    ) -> None:
        """Schedule a debounced save of the inventory data."""
        self.async_delay_save(data_func, delay=delay)

    async def async_save_inventory(self, data: InventoryStoreData) -> None:
        """Immediately persist the inventory data to storage."""
        await self.async_save(data)
