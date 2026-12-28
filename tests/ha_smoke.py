"""Integration test using local HA Core and Pilotage recharge VE, no hardware.

Install homeassistant==2025.12.5 and home-assistant-frontend==20251203.3
on Python 3.13, then run with PILOTAGE_RECHARGE_VE_PATH pointing to manager
source (default: manager-source next to this repository's tests).
"""
import asyncio
import json
import math
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import sys
import tempfile
from unittest.mock import patch

import ifaddr
import aiohttp
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER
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
lovelace:
recorder:
  commit_interval: 1
""", encoding="utf-8")
    if os.environ.get("TEST_NATIVE_HA_BROWSER"):
        # Use the real frontend without running its first-launch wizard.
        storage = directory / ".storage"
        storage.mkdir(exist_ok=True)
        (storage / "onboarding").write_text(json.dumps({
            "version":4,"minor_version":1,"key":"onboarding",
            "data":{"done":["user","core_config","integration","analytics"]},
        }), encoding="utf-8")
    return port


async def wait_for(predicate, description, seconds=30):
    for _ in range(seconds * 10):
        if predicate():
            return
        await asyncio.sleep(.1)
    raise AssertionError(description)


async def ws_call(hass, port, message, admin=True):
    url = f"http://127.0.0.1:{port}"
    user = await hass.auth.async_create_user("Source tester", group_ids=[GROUP_ID_ADMIN if admin else GROUP_ID_USER])
    token = await hass.auth.async_create_refresh_token(user, client_id=url + "/")
    access = hass.auth.async_create_access_token(token)
    async with aiohttp.ClientSession(trust_env=False) as session:
        async with session.ws_connect(url.replace("http:", "ws:") + "/api/websocket") as ws:
            assert (await ws.receive_json())["type"] == "auth_required"
            await ws.send_json({"type": "auth", "access_token": access})
            assert (await ws.receive_json())["type"] == "auth_ok"
            await ws.send_json({"id": 1, **message})
            return await asyncio.wait_for(ws.receive_json(), 15)


async def run(directory, port):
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
        hass.states.async_set("sensor.bad_current", 10, {"device_class":"current", "unit_of_measurement":"W"})
        hass.states.async_set("sensor.unitless", 10)
        config = dict(name="Test", count=1, time_factor=10, trip_delay=60, seed=12345, telemetry_interval=30,
                      source_l1="sensor.real_l1", source_l2="sensor.real_l2")
        flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
        assert flow["type"] == "form" and {str(k) for k in flow["data_schema"].schema} >= {
            "source_l1", "source_l2", "source_l3", "telemetry_interval"}
        assert not any(str(k).startswith("limit_") for k in flow["data_schema"].schema)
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

        from homeassistant.components.recorder import get_instance

        async def recorded_attributes(entity_id):
            await get_instance(hass).async_block_till_done()
            def query():
                with sqlite3.connect(directory / "home-assistant_v2.db") as db:
                    return [json.loads(row[0]) for row in db.execute(
                        "SELECT a.shared_attrs FROM states s "
                        "JOIN states_meta m ON m.metadata_id=s.metadata_id "
                        "JOIN state_attributes a ON a.attributes_id=s.attributes_id "
                        "WHERE m.entity_id=?", (entity_id,))]
            return await hass.async_add_executor_job(query)

        parking_id = entity("sensor", "parking_status")
        before_idle = hass.states.get(parking_id).last_updated
        idle_rows = await recorded_attributes(parking_id)
        assert idle_rows, "Recorder has not stored the initial parking status"
        # Accelerate several publication intervals without advancing the
        # model clock artificially. Idle status must not generate state rows.
        for _ in range(3):
            previous = hass.states.get(parking_id).last_reported
            sim.runtime_data.publication.last -= 30
            await wait_for(lambda: hass.states.get(parking_id).last_reported > previous,
                           "Idle periodic refresh failed", seconds=3)
        assert hass.states.get(parking_id).last_updated == before_idle
        assert len(await recorded_attributes(parking_id)) == len(idle_rows)
        assert all("elapsed_real_s" not in a and "totals_a" not in a for a in idle_rows)
        print("Recorder: idle parking produces no new state rows; volatile attributes excluded.", flush=True)

        real("l3", 5)
        snap = await ws_call(hass, port, {"type": DOMAIN + "/dashboard"})
        row = snap["result"][0]
        version = json.loads((ROOT/"custom_components"/DOMAIN/"manifest.json").read_text())["version"]
        assert row["backend_version"] == version and row["output_entities"] == totals
        assert row["telemetry_interval"] == 30
        assert all(c["remaining_real_seconds"] is None for c in row["rows"])
        assert hass.states.get(setpoint).attributes["step"] == 1
        assert "sensor.real_l3" in row["source_candidates"] and totals["l1"] not in row["source_candidates"]
        assert {"sensor.bad_current", "sensor.unitless"}.isdisjoint(row["source_candidates"])
        sources = {p: f"sensor.real_{p}" for p in PHASES}
        change = {"type": DOMAIN + "/configure_sources", "entry": sim.entry_id, "sources": sources}
        assert not (await ws_call(hass, port, change, admin=False))["success"]
        assert not (await ws_call(hass, port, {**change, "sources": {**sources, "l1": totals["l1"]}}))["success"]
        assert not (await ws_call(hass, port, {**change, "sources": {**sources, "l1": "sensor.bad_current"}}))["success"]
        old_runtime = sim.runtime_data
        assert (await ws_call(hass, port, change))["success"]
        await wait_for(lambda: sim.state == ConfigEntryState.LOADED and sim.runtime_data is not old_runtime
                       and value(totals["l3"]) == 5, "Dashboard source configuration did not reload")
        old_runtime = sim.runtime_data
        assert (await ws_call(hass, port, {**change, "sources": {**sources, "l3": None}}))["success"]
        await wait_for(lambda: sim.state == ConfigEntryState.LOADED and sim.runtime_data is not old_runtime
                       and value(totals["l3"]) == 0, "Dashboard source clearing failed")
        if os.environ.get("TEST_NATIVE_HA_BROWSER"):
            for i in range(500):
                hass.states.async_set(f"sensor.native_current_{i}", i, {"unit_of_measurement":"A", "device_class":"current", "friendly_name":f"Native garage {i}"})
            hass.states.async_set("sensor.native_wrong_unit", 3, {"unit_of_measurement":"W","friendly_name":"Native wrong unit"})
            url_native = f"http://127.0.0.1:{port}"
            browser_user = await hass.auth.async_create_user("Native browser test", group_ids=[GROUP_ID_ADMIN])
            token = await hass.auth.async_create_refresh_token(browser_user, client_id=url_native+"/")
            tokens = {"hassUrl":url_native,"clientId":url_native+"/","access_token":hass.auth.async_create_access_token(token),"refresh_token":token.token,"expires_in":1800}
            process = await asyncio.create_subprocess_exec("node", str(ROOT / "tests" / "test_native_controls.cjs"), env={**os.environ,"HA_NATIVE_MODE":"simulator","HA_NATIVE_URL":url_native,"HA_NATIVE_TOKENS":json.dumps(tokens)})
            try:
                assert await asyncio.wait_for(process.wait(), 120) == 0, "Native HA browser test failed"
            finally:
                if process.returncode is None:
                    process.kill()
                    await process.wait()
            for i in range(500):
                hass.states.async_remove(f"sensor.native_current_{i}")
            hass.states.async_remove("sensor.native_wrong_unit")
        print("Dashboard sources: registry identities, permissions, feedback rejection and saved settings passed.", flush=True)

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
        from custom_components.charging_station_simulator.synchronization import build_import_data
        forged = build_import_data(hass, sim)
        forged["simulator_chargers"][0]["setpoint"] = "number.unrelated_real_charger"
        result = await hass.config_entries.flow.async_init("ev_load_manager", context={"source": "import"}, data=forged)
        assert result["type"] == "abort" and result["reason"] == "invalid_import", result
        assert next(iter(manager.subentries.values())).data["setpoint"] == setpoint
        forged = build_import_data(hass, sim)
        forged["current_l1"] = "sensor.real_l1"
        result = await hass.config_entries.flow.async_init("ev_load_manager", context={"source": "import"}, data=forged)
        assert result["type"] == "abort" and result["reason"] == "invalid_import", result
        print("Security: forged simulator command and source mappings rejected.", flush=True)
        assert next(iter(manager.subentries.values())).data["setpoint"] == setpoint
        manager_snap = await ws_call(hass, port, {"type": "ev_load_manager/dashboard"})
        manager_row = manager_snap["result"][0]
        if "backend_version" in manager_row:
            assert manager_row["simulator_outputs"] == totals
            assert manager_row["phase_entities"] == totals
            msg = {"type": "ev_load_manager/configure_sources", "entry": manager.entry_id, "sources": totals}
            assert not (await ws_call(hass, port, {**msg, "sources": {**totals, "l1": "sensor.real_l1"}}))["success"]
            assert (await ws_call(hass, port, msg))["success"]
            await wait_for(lambda: manager.state == ConfigEntryState.LOADED
                           and manager.runtime_data.controller._options()["current_l1"] == totals["l1"],
                           "Manager source mapping failed")
            old_ids = set(manager.subentries)
            flow = await options("sync")
            assert flow["type"] == "form" and not flow["errors"], flow
            result = await hass.config_entries.options.async_configure(flow["flow_id"], {"confirm": True})
            assert result["type"] == "create_entry", result
            assert manager.state == ConfigEntryState.LOADED and set(manager.subentries) == old_ids
        # Fixed edits in the manager are the single source of truth for the
        # virtual breaker (including backward compatibility with manager 0.5.2).
        await wait_for(lambda: sim.runtime_data.limit_status == "manager", "Manager limits not connected")
        assert sim.runtime_data.parking.limits == dict.fromkeys(PHASES, 60)
        limit_msg = {"type": "ev_load_manager/manual", "entry": manager.entry_id,
                     "kind": "limit", "target": "l1", "value": 54}
        assert (await ws_call(hass, port, limit_msg))["success"]
        await wait_for(lambda: sim.runtime_data.parking.limits["l1"] == 54, "Fixed manager limit not propagated")
        assert sim.runtime_data.parking.limits["l2"] == 60
        assert (await ws_call(hass, port, {**limit_msg, "value": 60}))["success"]
        await wait_for(lambda: sim.runtime_data.parking.limits["l1"] == 60, "Fixed limit restoration failed")
        if "limit_candidates" in manager_row:
            hass.states.async_set("sensor.shared_limit", 60000, {"unit_of_measurement": "mA", "device_class": "current"})
            old_runtime = manager.runtime_data
            msg = {"type": "ev_load_manager/configure_limit_source", "entry": manager.entry_id,
                   "entity": "sensor.shared_limit"}
            assert not (await ws_call(hass, port, msg, admin=False))["success"]
            assert (await ws_call(hass, port, msg))["success"]
            await wait_for(lambda: manager.state == ConfigEntryState.LOADED and
                           manager.runtime_data is not old_runtime and sim.runtime_data.limit_status == "manager",
                           "Dynamic source reload failed")
            assert not (await ws_call(hass, port, limit_msg))["success"]
            hass.states.async_set("sensor.shared_limit", 52000, {"unit_of_measurement": "mA"})
            await wait_for(lambda: sim.runtime_data.parking.limits == dict.fromkeys(PHASES, 52),
                           "Dynamic limit did not reach simulator")
            assert manager.runtime_data.controller._state()[1] == dict.fromkeys(PHASES, 52)
            hass.states.async_set("sensor.shared_limit", "unavailable", {"unit_of_measurement": "mA"})
            await wait_for(lambda: sim.runtime_data.parking.limits == dict.fromkeys(PHASES),
                           "Unavailable limit silently fell back to fixed value")
            assert manager.runtime_data.controller._state()[1] == dict.fromkeys(PHASES)
            hass.states.async_set("sensor.shared_limit", 60000, {"unit_of_measurement": "mA"})
            await wait_for(lambda: sim.runtime_data.parking.limits == dict.fromkeys(PHASES, 60),
                           "Dynamic limit recovery failed")
        print("Native configuration, real synchronization and shared fixed/entity limits passed.", flush=True)

        interval_msg = {"type": DOMAIN+"/configure_telemetry", "entry": sim.entry_id, "interval": 30}
        assert not (await ws_call(hass, port, interval_msg, admin=False))["success"]
        assert not (await ws_call(hass, port, {**interval_msg, "interval": 0}))["success"]
        old_runtime = sim.runtime_data
        assert (await ws_call(hass, port, {**interval_msg, "interval": 60}))["success"]
        await wait_for(lambda: sim.state == ConfigEntryState.LOADED and sim.runtime_data is not old_runtime
                       and sim.runtime_data.publication.interval == 60, "Interval not saved")
        assert sim.options["telemetry_interval"] == 60
        runtime = sim.runtime_data
        # The public entities must remain unchanged while the physical model
        # and the linked controller continue using live measurements.
        def live_total(p):
            return sim.runtime_data.parking.totals()[p]
        def breakdown(entity_id):
            attrs = hass.states.get(entity_id).attributes
            return attrs["real_current_a"] + attrs["simulated_current_a"]
        before = hass.states.get(totals["l1"]).last_reported
        before_l2 = hass.states.get(totals["l2"]).last_reported
        before_charger = hass.states.get(charger).last_reported
        energy_entity = entity("sensor", "borne_01_energy")
        before_energy = hass.states.get(energy_entity).last_reported
        await hass.services.async_call("select", "select_option",
                                       {"entity_id": command, "option": "Charging"}, blocking=True)
        await wait_for(lambda: runtime.parking.chargers[0].current()["l1"] > 15,
                       "Simulated charger did not ramp up", seconds=20)
        assert value(totals["l1"]) == 12
        assert hass.states.get(totals["l1"]).last_reported == before
        assert hass.states.get(totals["l2"]).last_reported == before_l2
        assert hass.states.get(charger).last_reported == before_charger
        assert hass.states.get(energy_entity).last_reported == before_energy
        assert manager.runtime_data.controller._state()[0]["l1"] == live_total("l1")
        # A report with the unchanged 12 A reading still emits exactly the
        # matching total; the other two phases must not be emitted.
        real("l1", 12000, "mA")
        await wait_for(lambda: value(totals["l1"]) > 27, "Unchanged real reading did not publish")
        assert math.isclose(value(totals["l1"]), breakdown(totals["l1"]), abs_tol=.005)
        assert hass.states.get(totals["l2"]).last_reported == before_l2
        after_l1 = hass.states.get(totals["l1"]).last_reported
        # Exercise the actual periodic dispatcher without waiting 60 s.
        runtime.publication.last -= 60
        await wait_for(lambda: hass.states.get(charger).last_reported > before_charger
                       and hass.states.get(energy_entity).last_reported > before_energy
                       and value(totals["l3"]) > 15, "Periodic measurement publication failed")
        assert hass.states.get(totals["l1"]).last_reported == after_l1
        assert hass.states.get(totals["l2"]).last_reported == before_l2
        print("Source-only total publication, same-value reports, independently paced telemetry and live control passed.", flush=True)
        # A rise in real consumption must cause the *actual* manager controller
        # to reduce the virtual charger, not modify the source entity.
        real("l1", 50)
        await wait_for(lambda: value(setpoint) < 16, "Manager did not reduce simulated current")
        await wait_for(lambda: live_total("l1") <= 60.5, "Combined overload not corrected")
        assert value("sensor.real_l1") == 50 and value("sensor.real_l2") == 10
        assert not sim.runtime_data.parking.tripped
        if "limit_candidates" in manager_row:
            # No change in measured background; lowering the source must
            # trigger a new correction and alter both dashboard thresholds.
            old_setpoint = value(setpoint)
            hass.states.async_set("sensor.shared_limit", 57000, {"unit_of_measurement": "mA"})
            await wait_for(lambda: sim.runtime_data.parking.limits["l1"] == 57, "Dynamic limit not propagated")
            await wait_for(lambda: value(setpoint) < old_setpoint, "Entity limit change did not launch regulation")
            await wait_for(lambda: live_total("l1") <= 57.5, "Dynamic overload not corrected")
            hass.states.async_set("sensor.shared_limit", 60000, {"unit_of_measurement": "mA"})
            await wait_for(lambda: sim.runtime_data.parking.limits["l1"] == 60, "Limit recovery failed")
        diag_msg = {"type": DOMAIN+"/diagnostics", "entry": sim.entry_id}
        assert not (await ws_call(hass, port, diag_msg, admin=False))["success"]
        diag = (await ws_call(hass, port, diag_msg))["result"]
        receipts = diag["sessions"]["command_log"]["events"]
        assert any(e["action"] == "setpoint" and e["source"] == "number" and e["accepted"] for e in receipts)
        assert diag["snapshot"]["rows"][0]["last_command"]["time"]
        manager_id = er.async_get(hass).async_get_entity_id("sensor", "ev_load_manager",
                                                            f"{manager.entry_id}_installation_status")
        assert hass.states.get(manager_id).attributes["recent_regulation_events"]
        attrs = await recorded_attributes(manager_id)
        assert attrs and all("recent_regulation_events" not in a and "pending_commands" not in a
                             for a in attrs), "Audit duplicated in Recorder"
        attrs = await recorded_attributes(totals["l1"])
        assert attrs and all("simulated_current_a" not in a and "real_current_a" not in a for a in attrs)
        print("Automatic regulation, command receipts, diagnostic permissions and Recorder exclusions passed.", flush=True)

        real("l1", "unavailable")
        await wait_for(lambda: hass.states.get(totals["l1"]).attributes.get("source_status") == "retained",
                       "The last measurement was not retained")
        assert math.isclose(value(totals["l1"]), breakdown(totals["l1"]), abs_tol=.005)
        assert math.isfinite(value(totals["l2"]))
        assert manager.runtime_data.controller._state()[0]["l1"] is not None
        # A reload while the real sensor is unavailable restores the same
        # cached baseline and ongoing simulated session.
        energy = sim.runtime_data.parking.chargers[0].delivered_kwh
        assert await hass.config_entries.async_reload(sim.entry_id)
        await wait_for(lambda: hass.states.get(totals["l1"]).attributes.get("source_status") == "retained"
                       and math.isclose(value(totals["l1"]), breakdown(totals["l1"]), abs_tol=.005),
                       "Last valid measurement lost on reload")
        assert sim.runtime_data.parking.chargers[0].delivered_kwh >= energy
        real("l1", 14)
        await wait_for(lambda: hass.states.get(totals["l1"]).attributes.get("source_status") == "live"
                       and math.isclose(value(totals["l1"]), breakdown(totals["l1"]), abs_tol=.005),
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
        from homeassistant.data_entry_flow import InvalidData
        try:
            result = await hass.config_entries.options.async_configure(
                flow["flow_id"], {**config, "source_l1": totals["l1"]})
            assert result["type"] == "form" and result["errors"]["source_l1"] == "invalid_source", result
        except InvalidData:
            pass  # The native entity selector now also excludes this ID.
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

        # Both new integrations: an actual Home Assistant scenario at 20 EVs.
        if os.environ.get("TEST_PAIRED_LONG"):
            assert hasattr(manager.runtime_data.controller, "_recovery_phases"), "Paired test requires manager 0.5.6 or later"
            import random
            # Re-enable L1 background, choose 20 deterministic profiles.
            active_sources = {p: f"sensor.real_{p}" for p in PHASES}
            old_runtime = sim.runtime_data
            assert (await ws_call(hass, port, {**change, "sources": active_sources}))["success"]
            # ConfigEntry removes runtime_data while the integration unloads.
            # Only inspect the replacement runtime once HA reports it loaded.
            await wait_for(lambda: sim.state == ConfigEntryState.LOADED
                           and getattr(sim, "runtime_data", None) is not None
                           and sim.runtime_data is not old_runtime
                           and sim.runtime_data.real_sources == active_sources,
                           "Setting test sources failed")
            for p, background in zip(PHASES, (8,10,12)):
                real(p, background)
            parking_cls = type(sim.runtime_data.parking)
            original_random = parking_cls.random_parking
            with patch.object(parking_cls, "random_parking", lambda parking,count: original_random(parking,count,random.Random(42))):
                await regenerate(hass, sim, 20)
            parking = sim.runtime_data.parking
            parking.trip_delay = 15
            assert (await ws_call(hass, port, {"type":DOMAIN+"/action","entry":sim.entry_id,"action":"start"}))["success"]
            await wait_for(lambda: max(parking.totals().values()) >= 48, "Parking did not become loaded")
            await asyncio.sleep(8)
            assert max(parking.totals().values()) <= 60.5 and not parking.tripped
            real("l1",28)
            await wait_for(lambda: parking.base_currents["l1"] == 28, "Background change not seen")
            await wait_for(lambda: max(parking.totals().values()) <= 60.5, "Failed to shed excess", seconds=12)
            await asyncio.sleep(3)
            assert not parking.tripped
            controller = manager.runtime_data.controller
            # Anticipatory regulation can prevent a measured overload entirely.
            # Force an observed threshold crossing briefly with the real HA
            # source, then verify the explicit end of the overload episode.
            real("l1", 65)
            await wait_for(lambda: controller._previous_overload is not None,
                           "Observed overload was not logged", seconds=5)
            for p, background in zip(PHASES, (0,0,0)):
                real(p, background)
            await wait_for(lambda: any(e["event"] == "overload_cleared" for e in controller.dashboard_audit),
                           "No return to normal logged", seconds=12)
            await wait_for(lambda: any(e["event"] == "command" and e["action"] in ("start", "restore") for e in controller.dashboard_audit),
                           "No controlled recovery",seconds=55)
            assert not any(e["event"] == "ack_timeout" for e in controller.dashboard_audit)
            assert any(e["event"] == "overload_cleared" for e in controller.dashboard_audit)
            assert not parking.tripped
            diag = (await ws_call(hass,port,{"type":"ev_load_manager/diagnostics","entry":manager.entry_id}))["result"]
            assert diag["operational_events"] and diag["detailed_events"]
            print("20-borne real HA scenario: overload, controlled recovery, receipts and no false timeout passed.", flush=True)
    finally:
        for entry in (manager, sim):
            if entry is not None and entry.state == ConfigEntryState.LOADED:
                await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_stop(force=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="ev-simulator-ha-smoke-") as directory:
        path = Path(directory)
        port = prepare_config(path)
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
                asyncio.run(run(path, port))
        else:
            asyncio.run(run(path, port))
