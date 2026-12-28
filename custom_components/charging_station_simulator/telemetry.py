"""Publication is independent of the physics clock and control commands."""
from math import isfinite

from .const import DEFAULT_TELEMETRY_INTERVAL, MIN_TELEMETRY_INTERVAL, MAX_TELEMETRY_INTERVAL
from .model import PHASES


def validated_interval(value=DEFAULT_TELEMETRY_INTERVAL):
    """Require a finite number of real seconds, never a simulation-time interval."""
    if isinstance(value, bool):
        raise ValueError("Invalid telemetry interval")
    value = float(value)
    if not isfinite(value) or not MIN_TELEMETRY_INTERVAL <= value <= MAX_TELEMETRY_INTERVAL:
        raise ValueError("Telemetry interval must be between 1 and 3600 seconds")
    return value


class PublicationSchedule:
    def __init__(self, sources, interval, now):
        self.sources = dict(sources)
        self.interval = validated_interval(interval)
        self.last = now

    def periodic_due(self, now):
        if now - self.last < self.interval:
            return False
        # Coalesce missed intervals; no bursts after suspension or reload.
        self.last = now
        return True

    def periodic_phases(self):
        return tuple(p for p in PHASES if not self.sources.get(p))

    def reported_phases(self, entity_id):
        return tuple(p for p in PHASES if self.sources.get(p) == entity_id and entity_id)


def setpoint_attributes(charger):
    return {"simulator_active_phases": list(charger.active_phases),
            "simulator_vehicle_demand_a": charger.vehicle_demand,
            "simulator_expected_draw_a": round(charger.expected_draw, 3),
            "simulator_session_state": charger.state,
            "simulator_remaining_kwh": round(charger.remaining_kwh, 5),
            "step": 0.1}


def live_reading(parking, suffix, domain):
    """Resolve stable simulator unique-ID suffixes, not user-facing entity names."""
    if domain == "sensor" and suffix in {f"total_{p}" for p in PHASES}:
        return {"current_a": parking.totals()[suffix[-2:]]}
    parts = suffix.split("_")
    if len(parts) != 3 or parts[0] != "borne" or not parts[1].isdigit():
        return None
    index = int(parts[1])
    if not 1 <= index <= len(parking.chargers):
        return None
    charger = parking.chargers[index - 1]
    field = parts[2]
    if domain == "sensor" and field in PHASES:
        return {"current_a": charger.current()[field]}
    if domain == "number" and field == "setpoint":
        return {"current_a": charger.setpoint, "attributes": setpoint_attributes(charger)}
    return None
