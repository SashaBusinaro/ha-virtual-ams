"""Runtime data types for virtual_ams."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, TypedDict

from homeassistant.config_entries import ConfigEntry

if TYPE_CHECKING:
    from homeassistant.loader import Integration

    from .coordinator import VirtualAmsCoordinator
    from .frontend import VirtualAmsCardRegistration


class SpoolRecord(TypedDict):
    """Persisted inventory record for a single filament spool."""

    fingerprint: str
    name: str
    color_hex: str
    friendly_color: str
    friendly_name: str
    material: str
    weight: float
    initial_weight: float
    last_used: str | None


class ActiveJobRecord(TypedDict):
    """Persisted snapshot of an in-progress print job."""

    fingerprint: str | None
    planned_weight: float | None
    last_progress: float


class InventoryStoreData(TypedDict):
    """Top-level schema persisted to Home Assistant storage."""

    spools: dict[str, SpoolRecord]
    active_job: ActiveJobRecord | None


class ActiveSpoolState(TypedDict):
    """Derived state describing the spool currently loaded on the printer."""

    fingerprint: str
    name: str
    color_hex: str
    friendly_color: str
    display_name: str
    material: str
    weight: float
    initial_weight: float
    in_inventory: bool
    last_used: str | None


@dataclass(frozen=True, slots=True)
class VirtualAmsState:
    """Immutable coordinator state snapshot exposed to entities."""

    spools: dict[str, SpoolRecord]
    active_spool: ActiveSpoolState | None


@dataclass(slots=True)
class SpoolRegistrationData:
    """Parameters for registering a spool in the inventory."""

    name: str
    color_hex: str
    material: str
    weight: float
    initial_weight: float | None = None
    friendly_name: str | None = None


@dataclass(slots=True)
class VirtualAmsData:
    """Runtime data attached to each Virtual AMS config entry."""

    coordinator: VirtualAmsCoordinator
    cards: VirtualAmsCardRegistration
    integration: Integration


type VirtualAmsConfigEntry = ConfigEntry[VirtualAmsData]
