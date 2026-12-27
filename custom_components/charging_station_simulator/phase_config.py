"""Read-only current sensor selection and actual simulator output identities."""
from homeassistant.helpers import entity_registry as er

from .background import PHASES, source_key
from .const import DOMAIN


def current_candidates(hass):
    """Offer external current sensors, excluding feedback from this integration."""
    registry = er.async_get(hass)
    return sorted(
        state.entity_id for state in hass.states.async_all("sensor")
        if (state.attributes.get("device_class") == "current"
            or str(state.attributes.get("unit_of_measurement", "")).lower() in ("a", "ma", "ka"))
        and (not (entity := registry.async_get(state.entity_id)) or entity.platform != DOMAIN)
    )


def output_entities(hass, entry):
    """Resolve the actual registered IDs, including renamed entities."""
    registry = er.async_get(hass)
    return {
        p: registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_total_{p}")
        for p in PHASES
    }


def source_options(hass, entry, sources):
    """Validate all phases before changing only these three settings."""
    from .config_flow import _validate_sources

    values = {source_key(p): sources[p] or None for p in PHASES}
    if _validate_sources(hass, values):
        raise ValueError("Choisir des capteurs de courant externes au simulateur.")
    candidates = set(current_candidates(hass))
    configured = entry.runtime_data.real_sources
    for p in PHASES:
        value = values[source_key(p)]
        if value and value not in candidates and value != configured.get(p):
            raise ValueError(f"{p.upper()} : capteur de courant introuvable ou unité incompatible.")
    return {**entry.options, **values}
