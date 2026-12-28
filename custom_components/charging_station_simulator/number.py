"""Writable numbers simulate charger settings, not physical currents."""
from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.exceptions import HomeAssistantError
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .entity import SimEntity
from .telemetry import setpoint_attributes
from .model import whole_amp


class ChargerNumber(SimEntity, NumberEntity):
    _attr_mode = NumberMode.BOX
    _unrecorded_attributes = frozenset({"simulator_expected_draw_a", "simulator_remaining_kwh"})

    def __init__(self, runtime, charger, field):
        self.field = field
        label = {"setpoint": "Current", "starting_current": "Starting current",
                 "hardware_min": "Hardware minimum", "hardware_max": "Hardware maximum",
                 "target_kwh": "Target energy"}[field]
        super().__init__(runtime, f"borne_{charger.index:02d}_{field}",
                         f"EV Sim Borne {charger.index:02d} {label}", charger)
        self._attr_translation_key = field
        self._attr_translation_placeholders = {"index": f"{charger.index:02d}"}
        self._attr_native_unit_of_measurement = "kWh" if field == "target_kwh" else "A"
        self._attr_native_min_value = 0.01 if field == "target_kwh" else 0.0
        self._attr_native_max_value = 500 if field == "target_kwh" else 100.0
        self._attr_native_step = 0.01 if field == "target_kwh" else 1.0

    async def async_added_to_hass(self):
        self._last_control = self._control_signature()
        await super().async_added_to_hass()
        if self.field == "setpoint":
            self.async_on_remove(async_dispatcher_connect(
                self.hass, self.runtime.telemetry_signal, self._periodic_updated))

    def _control_signature(self):
        c = self.charger
        return (self.native_value, c.state, c.mode, c.vehicle_demand) if self.field == "setpoint" else self.native_value

    @callback
    def _updated(self):
        key = self._control_signature()
        if key != self._last_control:
            self._last_control = key
            self.async_write_ha_state()

    @callback
    def _periodic_updated(self):
        self._last_control = self._control_signature()
        self.async_write_ha_state()

    @property
    def native_value(self):
        return getattr(self.charger, self.field)

    @property
    def extra_state_attributes(self):
        if self.field != "setpoint":
            return None
        # Dynamic diagnostics are read live by the manager and dashboard.
        return setpoint_attributes(self.charger)

    async def async_set_native_value(self, value):
        c = self.charger
        if self.runtime.rebuilding:
            raise HomeAssistantError("Parking is being regenerated")
        with self.runtime.command_log.receive("number", self.field, value, [c]):
            if self.field == "setpoint":
                if not c.set_current(value):
                    raise HomeAssistantError("Charger rejected setpoint (whole amperes within hardware limits)")
            elif self.field in ("starting_current", "target_kwh"):
                try:
                    c.configure(**{"demand" if self.field == "starting_current" else "target": value})
                except ValueError as err:
                    raise HomeAssistantError(str(err)) from err
            elif self.field in ("hardware_min", "hardware_max"):
                if not whole_amp(value) or not 1 <= value <= 100:
                    raise HomeAssistantError("Hardware limit must be a whole amp between 1 and 100")
                if c.state in ("charging", "stopping"):
                    raise HomeAssistantError("Hardware limits are locked during a session")
                if self.field == "hardware_min" and value > c.hardware_max:
                    raise HomeAssistantError("Minimum greater than maximum")
                if self.field == "hardware_max" and value < c.hardware_min:
                    raise HomeAssistantError("Maximum lower than minimum")
                setattr(c, self.field, value)
        self.runtime.update()


async def async_setup_entry(hass, entry, async_add_entities):
    runtime = entry.runtime_data
    fields = ("setpoint", "starting_current", "hardware_min", "hardware_max", "target_kwh")
    async_add_entities([ChargerNumber(runtime, c, f) for c in runtime.parking.chargers for f in fields])
