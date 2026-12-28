"""Configuration of an entire simulated parking site."""
import voluptuous as vol
from math import isfinite
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er, selector

from .const import DOMAIN, CONF_TELEMETRY_INTERVAL, DEFAULT_TELEMETRY_INTERVAL, MIN_TELEMETRY_INTERVAL, MAX_TELEMETRY_INTERVAL
from .model import DEFAULT_TIME_FACTOR
from .background import PHASES, source_key
from .phase_config import current_candidates


def _finite_number(value):
    value = float(value)
    if not isfinite(value):
        raise vol.Invalid("Value must be finite")
    return value


def _schema(hass, values=None):
    d = values or {}
    fields = {
        vol.Required("name", default=d.get("name", "Parking simulé")): str,
        vol.Required("count", default=d.get("count", 10)):
            vol.All(vol.Coerce(int), vol.Range(min=1, max=100)),
        vol.Required("time_factor", default=d.get("time_factor", DEFAULT_TIME_FACTOR)):
            vol.All(_finite_number, vol.Range(min=0.1, max=1000)),
        vol.Required("trip_delay", default=d.get("trip_delay", 15)):
            vol.All(_finite_number, vol.Range(min=1, max=3600)),
        vol.Required("seed", default=d.get("seed", 12345)): vol.Coerce(int),
        vol.Required(CONF_TELEMETRY_INTERVAL, default=d.get(CONF_TELEMETRY_INTERVAL, DEFAULT_TELEMETRY_INTERVAL)):
            selector.NumberSelector(selector.NumberSelectorConfig(
                min=MIN_TELEMETRY_INTERVAL, max=MAX_TELEMETRY_INTERVAL, step=1,
                unit_of_measurement="s", mode=selector.NumberSelectorMode.BOX)),

    }
    candidates = current_candidates(hass)
    for phase in PHASES:
        key = source_key(phase)
        # Suggested value rather than a default allows clearing a sensor.
        fields[vol.Optional(key, description={"suggested_value": d[key]} if d.get(key) else {})] = \
            selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", include_entities=candidates, **({} if candidates else {"device_class": "current"})))
    return vol.Schema(fields)


def _validate_sources(hass, values, previous=None):
    """Exclude direct feedback from the simulator's own virtual sensors."""
    registry = er.async_get(hass)
    errors = {}
    candidates = set(current_candidates(hass))
    previous = previous or {}
    for phase in PHASES:
        key = source_key(phase)
        entity_id = values.get(key)
        if not entity_id:
            continue
        entity = registry.async_get(entity_id)
        if (not entity_id.startswith("sensor.") or (entity is not None and entity.platform == DOMAIN)
                or (entity_id not in candidates and entity_id != previous.get(phase))):
            errors[key] = "invalid_source"
    return errors


def _settings(values):
    """Explicit nulls override original entry.data when a source is removed."""
    return {**values, **{source_key(p): values.get(source_key(p)) or None for p in PHASES}}


class ChargingStationSimulatorConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            errors = _validate_sources(self.hass, user_input)
            if not isfinite(user_input.get(CONF_TELEMETRY_INTERVAL, DEFAULT_TELEMETRY_INTERVAL)):
                errors["base"] = "invalid_interval"
            if not errors:
                return self.async_create_entry(title=user_input["name"], data=_settings({CONF_TELEMETRY_INTERVAL: DEFAULT_TELEMETRY_INTERVAL, **user_input}))
        return self.async_show_form(step_id="user", data_schema=_schema(self.hass, user_input), errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return ChargingStationSimulatorOptionsFlow()


class ChargingStationSimulatorOptionsFlow(config_entries.OptionsFlow):
    """Change simulator settings or explicitly synchronize with EV load manager."""

    async def async_step_init(self, user_input=None):
        return self.async_show_menu(step_id="init", menu_options=["settings", "sync"])

    async def async_step_settings(self, user_input=None):
        errors = {}
        data = {**self.config_entry.data, **self.config_entry.options}
        if user_input is not None:
            errors = _validate_sources(self.hass, user_input, {p: data.get(source_key(p)) for p in PHASES})
            if not isfinite(user_input.get(CONF_TELEMETRY_INTERVAL, DEFAULT_TELEMETRY_INTERVAL)):
                errors["base"] = "invalid_interval"
            if not errors:
                return self.async_create_entry(title="", data={**self.config_entry.options, **_settings({CONF_TELEMETRY_INTERVAL: data.get(CONF_TELEMETRY_INTERVAL, DEFAULT_TELEMETRY_INTERVAL), **user_input})})
            data = _settings(user_input)
        return self.async_show_form(step_id="settings", data_schema=_schema(self.hass, data), errors=errors)

    async def async_step_sync(self, user_input=None):
        """Preview and require explicit confirmation of the test import."""
        from homeassistant.exceptions import HomeAssistantError
        from homeassistant.loader import IntegrationNotFound, async_get_integration

        from .synchronization import build_import_data, async_import_into_manager

        errors = {}
        try:
            await async_get_integration(self.hass, "ev_load_manager")
        except IntegrationNotFound:
            errors["base"] = "manager_missing"

        payload = None
        if not errors:
            try:
                payload = build_import_data(self.hass, self.config_entry)
            except HomeAssistantError:
                errors["base"] = "entities_missing"

        if user_input is not None and user_input.get("confirm") and not errors:
            try:
                await async_import_into_manager(self.hass, payload)
            except (HomeAssistantError, ValueError, KeyError):
                errors["base"] = "sync_failed"
            else:
                # Do not alter simulator settings when synchronizing.
                return self.async_create_entry(
                    title="", data=dict(self.config_entry.options)
                )

        existing = next(
            (e for e in self.hass.config_entries.async_entries("ev_load_manager")
             if e.data.get("simulator_entry_id") == self.config_entry.entry_id),
            None,
        )
        existing_keys = (
            {s.unique_id for s in existing.subentries.values()}
            if existing else set()
        )
        new_count = (
            sum(1 for item in payload["simulator_chargers"]
                if item["simulator_key"] not in existing_keys)
            if payload else 0
        )
        return self.async_show_form(
            step_id="sync",
            data_schema=vol.Schema({
                vol.Required("confirm", default=False):
                    selector.BooleanSelector(),
            }),
            errors=errors,
            description_placeholders={
                "count": str(self.config_entry.runtime_data.parking.count),
                "parking": self.config_entry.title,
                "new_count": str(new_count),
                "updated_count": str(len(payload["simulator_chargers"]) - new_count) if payload else "0",
                "meter_l1": payload["current_l1"] if payload else "—",
                "meter_l2": payload["current_l2"] if payload else "—",
                "meter_l3": payload["current_l3"] if payload else "—",
            },
        )
