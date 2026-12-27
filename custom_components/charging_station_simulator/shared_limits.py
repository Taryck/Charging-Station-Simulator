"""Read the linked manager's effective limits via registered HA telemetry."""
from math import isfinite

from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er

from .background import PHASES
from .regeneration import linked_manager
from .synchronization import MANAGER_DOMAIN


def valid_limit(value):
    try:
        value = float(value)
        return value if isfinite(value) and 0.1 <= value <= 10000 else None
    except (ValueError, TypeError):
        return None


def bootstrap_limits(config):
    """Legacy standalone limits seed the first manager import; no duplicate editor."""
    return {p: valid_limit(config.get(f"limit_{p}", 60)) or 60.0 for p in PHASES}


def read_limits(hass, entry, defaults):
    manager = linked_manager(hass, entry)
    if manager is None:
        return defaults.copy(), "standalone", None
    # By unique ID, works after the telemetry entity is renamed. Never read
    # another parking's thresholds or fall back to a second editable setting.
    sensor = er.async_get(hass).async_get_entity_id(
        "sensor", MANAGER_DOMAIN, f"{manager.entry_id}_installation_status"
    )
    state = hass.states.get(sensor) if sensor and manager.state == ConfigEntryState.LOADED else None
    limits = {p: valid_limit(state.attributes.get(p + "_threshold_a")) if state else None for p in PHASES}
    return limits, "manager" if all(v is not None for v in limits.values()) else "unavailable", manager.title
