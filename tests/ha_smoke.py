"""Integration test using local HA Core and Pilotage recharge VE, no hardware.

Install homeassistant==2025.12.5 and home-assistant-frontend==20251203.3
on Python 3.13, then run with PILOTAGE_RECHARGE_VE_PATH pointing to manager
source (default: manager-source next to this repository's tests).
"""
import asyncio
import math
import os
from pathlib import Path
import shutil
import socket
import sys
import tempfile
from unittest.mock import patch

import ifaddr
from homeassistant import bootstrap
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er
from homeassistant.runner import RuntimeConfig

ROOT = Path(__file__).resolve().parents[1]
PHASES = ("l1", "l2", "l3")
DOMAIN = "charging_station_simulator"


def prepare_config(directory):
    manager_root = Path(os.environ.get("PILOTAGE_RECHARGE_VE_PATH", ROOT / "manager-source"))
    custom = directory / "custom_components"
    for root, domain in ((ROOT, DOMAIN), (manager_root, "ev_load_manager")):
        shutil.copytree(root / "custom_components" / domain, custom / domain,
                        ignore=shutil.ignore_patterns("__pycache__"))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    (directory / "configuration.yaml").write_text(f"""
homeassistant:
  name: Simulator integration test
  unit_system: metric
  country: FR
  time_zone: Europe/Paris
  latitude: 0
  longitude: 0
  elevation: 0
http:
  server_host: 127.0.0.1
  server_port: {port}
frontend:
""", encoding="utf-8")


async def wait_for(predicate, description, seconds=30):
    for _ in range(seconds * 10):
        if predicate():
            return
        await asyncio.sleep(.1)
    raise AssertionError(description)


async def run(directory):
    hass = await bootstrap.async_setup_hass(RuntimeConfig(config_dir=str(directory), log_no_color=True))
    assert hass is not None
    sim = manager = None
    try:
        await hass.async_start()

        def real(phase, value, unit="A"):
            hass.states.async_set(f"sensor.real_{phase}", value,
                                  {"unit_of_measurement": unit, "device_class": "current"})

        def value(entity_id):
            state = hass.states.get(entity_id)
            try:
                return float(state.state) if state else math.nan
            except ValueError:
                return math.nan

        real("l1", 12000, "mA")
        real("l2", 10)
        config = dict(name="Test", count=1, time_factor=10, trip_delay=60, seed=12345,
                      limit_l1=60, limit_l2=60, limit_l3=60,
                      source_l1="sensor.real_l1", source_l2="sensor.real_l2")
        flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
        assert flow["type"] == "form" and {str(k) for k in flow["data_schema"].schema} >= {
            "source_l1", "source_l2", "source_l3"}
        result = await hass.config_entries.flow.async_configure(flow["flow_id"], config)
        assert result["type"] == "create_entry", result
        sim = result["result"]
        assert sim.state == ConfigEntryState.LOADED, sim.state

        def entity(domain, suffix):
            return er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"{sim.entry_id}_{suffix}")

        totals = {p: entity("sensor", f"total_{p}") for p in PHASES}
        charger = entity("sensor", "borne_01_l1")
        command = entity("select", "borne_01_command")
        setpoint = entity("number", "borne_01_setpoint")
        await wait_for(lambda: [value(totals[p]) for p in PHASES] == [12, 10, 0],
                       "Initial phase totals incorrect")
        assert hass.states.get(totals["l1"]).attributes["real_current_a"] == 12
        assert hass.states.get(totals["l1"]).attributes["source_entity"] == "sensor.real_l1"
        assert "charging-station-simulator" in hass.data["frontend_panels"]

        async def options(step):
            flow = await hass.config_entries.options.async_init(sim.entry_id, context={"source": "user"})
            assert flow["type"] == "menu", flow
            return await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": step})

        flow = await options("sync")
        assert flow["type"] == "form" and not flow["errors"], flow
        result = await hass.config_entries.options.async_configure(flow["flow_id"], {"confirm": True})
        assert result["type"] == "create_entry", result
        manager = next(e for e in hass.config_entries.async_entries("ev_load_manager")
                       if e.data.get("simulator_entry_id") == sim.entry_id)
        assert manager.state == ConfigEntryState.LOADED
        assert all(manager.data[f"current_{p}"] == totals[p] for p in PHASES)
        assert next(iter(manager.subentries.values())).data["setpoint"] == setpoint
        print("Native config flow and real synchronization passed.", flush=True)

        await hass.services.async_call("select", "select_option",
                                       {"entity_id": command, "option": "Charging"}, blocking=True)
        await wait_for(lambda: value(charger) > 15, "Simulated charger did not ramp up")
        assert math.isclose(value(totals["l1"]), 12 + value(charger), abs_tol=.005)
        # A rise in real consumption must cause the *actual* manager controller
        # to reduce the virtual charger, not modify the source entity.
        real("l1", 50)
        await wait_for(lambda: value(setpoint) < 16, "Manager did not reduce simulated current")
        await wait_for(lambda: value(totals["l1"]) <= 60.5, "Combined overload not corrected")
        assert value("sensor.real_l1") == 50 and value("sensor.real_l2") == 10
        assert not sim.runtime_data.parking.tripped
        print("Automatic regulation with a real-input variation passed.", flush=True)

        real("l1", "unavailable")
        await wait_for(lambda: hass.states.get(totals["l1"]).attributes.get("source_status") == "retained",
                       "The last measurement was not retained")
        assert math.isclose(value(totals["l1"]), 50 + value(charger), abs_tol=.005)
        assert math.isfinite(value(totals["l2"]))
        assert manager.runtime_data.controller._state()[0]["l1"] is not None
        # A reload while the real sensor is unavailable restores the same
        # cached baseline and ongoing simulated session.
        energy = sim.runtime_data.parking.chargers[0].delivered_kwh
        assert await hass.config_entries.async_reload(sim.entry_id)
        await wait_for(lambda: hass.states.get(totals["l1"]).attributes.get("source_status") == "retained"
                       and math.isclose(value(totals["l1"]), 50 + value(charger), abs_tol=.005),
                       "Last valid measurement lost on reload")
        assert sim.runtime_data.parking.chargers[0].delivered_kwh >= energy
        real("l1", 14)
        await wait_for(lambda: hass.states.get(totals["l1"]).attributes.get("source_status") == "live"
                       and math.isclose(value(totals["l1"]), 14 + value(charger), abs_tol=.005),
                       "Live sensor did not replace cached measurement")
        real("l1", "unavailable")
        await wait_for(lambda: hass.states.get(totals["l1"]).attributes.get("source_status") == "retained"
                       and hass.states.get(totals["l1"]).attributes.get("real_current_a") == 14,
                       "New last real measurement was not cached")

        # A real native settings flow permits clearing a source, but rejects
        # the simulator's own virtual sensors to prevent direct feedback.
        flow = await options("settings")
        fields = flow["data_schema"].schema
        key = next(k for k in fields if str(k) == "source_l1")
        assert key.description["suggested_value"] == "sensor.real_l1"
        result = await hass.config_entries.options.async_configure(
            flow["flow_id"], {**config, "source_l1": totals["l1"]})
        assert result["type"] == "form" and result["errors"]["source_l1"] == "invalid_source", result
        updated = {k: v for k, v in config.items() if k != "source_l1"}
        previous_runtime = sim.runtime_data
        energy = previous_runtime.parking.chargers[0].delivered_kwh
        result = await hass.config_entries.options.async_configure(flow["flow_id"], updated)
        assert result["type"] == "create_entry", result
        assert sim.options["source_l1"] is None
        await wait_for(lambda: sim.state == ConfigEntryState.LOADED and
                       sim.runtime_data is not previous_runtime and
                       math.isclose(value(totals["l1"]), value(charger), abs_tol=.005),
                       "Cleared source or settings reload did not take effect")
        assert sim.runtime_data.real_sources["l1"] is None
        assert sim.runtime_data.parking.chargers[0].delivered_kwh >= energy
        assert entity("sensor", "total_l1") == totals["l1"]
        print("Last valid reading retained across outage/reload, new readings supersede cache, source clearing passed.", flush=True)
        from custom_components.charging_station_simulator.regeneration import regenerate
        await hass.services.async_call("select", "select_option",
                                       {"entity_id": command, "option": "Stopped"}, blocking=True)
        await wait_for(lambda: not sim.runtime_data.parking.chargers[0].configuration_locked,
                       "Charger not stopped before generation")
        old_ids = set(manager.subentries)
        old_data, old_options = dict(manager.data), dict(manager.options)
        await regenerate(hass, sim, 6)
        assert sim.state == manager.state == ConfigEntryState.LOADED
        assert sim.options["count"] == sim.runtime_data.parking.count == len(manager.subentries) == 6
        assert set(manager.subentries).isdisjoint(old_ids)
        assert dict(manager.data) == old_data and dict(manager.options) == old_options
        assert entity("sensor", "total_l1") == totals["l1"]
        assert entity("sensor", "borne_01_l1") == charger
        assert all(c.state == "idle" and c.delivered_kwh == 0 for c in sim.runtime_data.parking.chargers)
        assert all(sub.data["max_current"] >= 32 for sub in manager.subentries.values())
        sixth = entity("sensor", "borne_06_l1")
        assert sixth and hass.states.get(sixth)
        await regenerate(hass, sim, 2)
        assert sim.options["count"] == sim.runtime_data.parking.count == len(manager.subentries) == 2
        assert entity("sensor", "borne_06_l1") is None
        assert hass.states.get(sixth) is None
        assert all(c.state == "idle" for c in sim.runtime_data.parking.chargers)
        assert dict(manager.data) == old_data and dict(manager.options) == old_options
        profiles = [(c.mode, c.starting_current, c.target_kwh) for c in sim.runtime_data.parking.chargers]
        assert await hass.config_entries.async_reload(sim.entry_id)
        assert sim.runtime_data.parking.count == 2
        assert [(c.mode, c.starting_current, c.target_kwh) for c in sim.runtime_data.parking.chargers] == profiles
        assert len(manager.subentries) == 2
        print("Random parking: increase/decrease, entity registry cleanup, linked manager replacement and persistence passed.", flush=True)
    finally:
        for entry in (manager, sim):
            if entry is not None and entry.state == ConfigEntryState.LOADED:
                await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_stop(force=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="ev-simulator-ha-smoke-") as directory:
        path = Path(directory)
        prepare_config(path)
        # Load both integrations from the temporary HA installation, not the
        # current repository's custom_components namespace.
        sys.path.insert(0, str(path))
        # Only localhost is needed; some restricted test environments do not
        # allow interface enumeration.
        try:
            ifaddr.get_adapters()
        except OSError:
            loopback = ifaddr.Adapter("lo", "lo", [ifaddr.IP("127.0.0.1", 8, "lo")], index=1)
            with (patch("ifaddr.get_adapters", return_value=[loopback]),
                  patch("homeassistant.components.network.util.async_get_source_ip", return_value="127.0.0.1")):
                asyncio.run(run(path))
        else:
            asyncio.run(run(path))
