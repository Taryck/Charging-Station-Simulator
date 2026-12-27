"""Read-only current sensor selection and actual simulator output identities."""
from homeassistant.helpers import entity_registry as er

from .background import PHASES, source_key
from .const import DOMAIN


def current_candidates(hass):
    """External sensors with a real current unit, including unavailable sensors
    whose registered unit is still known. Never infer A from an arbitrary number.
    """
    registry = er.async_get(hass)
    result = []
    for state in hass.states.async_all("sensor"):
        entity = registry.async_get(state.entity_id)
        if entity is not None and entity.platform == DOMAIN:
            continue
        unit = state.attributes.get("unit_of_measurement")
        if unit is None and entity is not None:
            unit = entity.unit_of_measurement
        if str(unit or "").strip().lower() in ("a", "ma", "ka"):
            result.append(state.entity_id)
    return sorted(result)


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
    if _validate_sources(hass, values, entry.runtime_data.real_sources):
        raise ValueError("Choisir des capteurs de courant externes au simulateur.")
    candidates = set(current_candidates(hass))
    configured = entry.runtime_data.real_sources
    for p in PHASES:
        value = values[source_key(p)]
        if value and value not in candidates and value != configured.get(p):
            raise ValueError(f"{p.upper()} : capteur de courant introuvable ou unité incompatible.")
    return {**entry.options, **values}
