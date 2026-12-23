"""Read-only background current measurements; no service calls or HA dependency."""
from math import isfinite

PHASES = ("l1", "l2", "l3")
_SOURCE_PREFIX = "source_"
_CURRENT_UNITS = {"a": 1.0, "ma": 0.001, "ka": 1000.0}


def source_key(phase):
    return _SOURCE_PREFIX + phase


def source_entities(config):
    """Missing/empty configuration means a deliberately absent background load."""
    return {phase: config.get(source_key(phase)) or None for phase in PHASES}


def read_current(state):
    """Convert RMS amperes; reject unknown, non-finite, negative or wrong units."""
    if state is None:
        return None
    scale = _CURRENT_UNITS.get(str(state.attributes.get("unit_of_measurement", "")).strip().lower())
    if scale is None:
        return None
    try:
        value = float(state.state) * scale
    except (TypeError, ValueError, OverflowError):
        return None
    return value if isfinite(value) and value >= 0 else None


def read_sources(states, sources):
    """Read each assigned sensor; only an unassigned phase counts as zero."""
    return {p: read_current(states.get(sources[p])) if sources[p] else 0.0
            for p in PHASES}


def retained_measurements(states, sources, previous):
    """Use the last valid current if the configured sensor fails.

    An unknown first measurement remains unknown until the first valid reading.
    The caller must only supply cached values from the same source per phase.
    """
    readings = read_sources(states, sources)
    values, status = {}, {}
    for phase in PHASES:
        if not sources[phase]:
            values[phase], status[phase] = 0.0, "none"
        elif readings[phase] is not None:
            values[phase], status[phase] = readings[phase], "live"
        else:
            values[phase] = previous.get(phase)
            status[phase] = "retained" if values[phase] is not None else "missing"
    return values, status


def restore_measurements(sources, saved):
    """Restore only finite nonnegative currents belonging to the same source."""
    previous_sources = saved.get("real_sources", {})
    previous_values = saved.get("last_real_currents", {})
    result = {}
    for phase in PHASES:
        value = previous_values.get(phase)
        if (sources[phase] and sources[phase] == previous_sources.get(phase)
                and isinstance(value, (int, float)) and not isinstance(value, bool)
                and isfinite(value) and value >= 0):
            result[phase] = float(value)
        else:
            result[phase] = None
    return result
