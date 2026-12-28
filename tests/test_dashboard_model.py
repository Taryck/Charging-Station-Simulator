"""Regression tests for the simulator panel's real backend contract."""
import importlib.util
from pathlib import Path
import sys

import pytest

from test_model import Parking


path = Path(__file__).resolve().parents[1] / "custom_components" / "charging_station_simulator" / "dashboard_model.py"
spec = importlib.util.spec_from_file_location("dashboard_model_test", path)
dashboard = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = dashboard
spec.loader.exec_module(dashboard)
apply = dashboard.apply_action
snapshot = dashboard.parking_snapshot


def test_default_factor_and_live_factor_preserve_real_physics():
    a, b = Parking(count=1), Parking(count=1)
    assert a.multiplier == b.multiplier == 10
    apply(a, {"action": "start"})
    apply(b, {"action": "start"})
    for _ in range(10):
        a.tick(0.5)
        b.tick(0.5)
    before = a.chargers[0].delivered_kwh
    assert before == b.chargers[0].delivered_kwh
    apply(b, {"action": "time_factor", "time_factor": 20})
    a.tick(0.5)
    b.tick(0.5)
    assert a.chargers[0].actual == b.chargers[0].actual
    assert b.chargers[0].delivered_kwh - before == pytest.approx(2 * (a.chargers[0].delivered_kwh - before))
    assert snapshot(b)["time_factor"] == 20


@pytest.mark.parametrize("factor", [0, -1, 1001, float("nan"), float("inf")])
def test_bad_factor_does_not_change_runtime(factor):
    p = Parking(count=1)
    with pytest.raises(ValueError):
        apply(p, {"action": "time_factor", "time_factor": factor})
    assert p.multiplier == 10


def test_configuration_phase_energy_and_live_setpoint():
    p = Parking(count=2, limits=dict.fromkeys(("l1", "l2", "l3"), 100))
    apply(p, {"action": "edit", "charger": 1, "mode": "l2", "demand": 16, "target": 14})
    apply(p, {"action": "start", "charger": 1})
    c, other = p.chargers
    assert c.mode == "l2" and other.mode == "tri"
    assert c.state == "charging" and other.state == "idle"
    apply(p, {"action": "edit", "charger": 1, "setpoint": 12})
    for _ in range(40):
        p.tick(.5)
    row = snapshot(p)["rows"][0]
    assert row["configuration_locked"] and row["can_stop"]
    assert row["currents"]["l1"] == row["currents"]["l3"] == 0
    assert 11.7 <= row["actual"] <= 12.1 and row["demand"] == 16 and row["setpoint"] == 12
    assert row["power_kw"] == pytest.approx(230 * row["currents"]["l2"] / 1000)
    assert row["target"] == 14 and row["remaining"] == pytest.approx(14 - row["delivered"])
    apply(p, {"action": "edit", "charger": 1, "setpoint": 32})
    for _ in range(40):
        p.tick(.5)
    assert c.actual == 16 and c.setpoint == 32


@pytest.mark.parametrize("settings", [{"mode": "l1"}, {"demand": 20}, {"target": 12}])
def test_locked_configuration_is_enforced_by_backend_during_charge_and_ramp_down(settings):
    p = Parking(count=1)
    c = p.chargers[0]
    apply(p, {"action": "start"})
    with pytest.raises(ValueError):
        apply(p, {"action": "edit", "charger": 1, **settings})
    apply(p, {"action": "stop"})
    with pytest.raises(ValueError):
        apply(p, {"action": "edit", "charger": 1, **settings})
    assert (c.mode, c.starting_current, c.target_kwh) == ("tri", 16, 10)
    p.tick(2)
    apply(p, {"action": "edit", "charger": 1, **settings})


def test_individual_stop_resume_does_not_touch_other_bornes_or_reset_energy():
    p = Parking(count=2, limits=dict.fromkeys(("l1", "l2", "l3"), 100))
    apply(p, {"action": "start"})
    apply(p, {"action": "edit", "charger": 1, "setpoint": 12})
    for _ in range(10):
        p.tick(.5)
    c, other = p.chargers
    apply(p, {"action": "stop", "charger": 1})
    p.tick(2)
    energy = c.delivered_kwh
    assert energy > 0 and c.state == "idle" and other.state == "charging"
    apply(p, {"action": "start", "charger": 1})
    assert c.delivered_kwh == energy and c.setpoint == 12
    apply(p, {"action": "stop"})
    p.tick(2)
    assert all(c.state == "idle" for c in p.chargers)


def test_invalid_configuration_atomic_and_trip_reset():
    p = Parking(count=1)
    c = p.chargers[0]
    with pytest.raises(ValueError):
        apply(p, {"action": "edit", "charger": 1, "mode": "l1", "demand": 40})
    assert c.mode == "tri"
    p.tripped = True
    assert not snapshot(p)["rows"][0]["can_start"]
    with pytest.raises(ValueError):
        apply(p, {"action": "start"})
    apply(p, {"action": "reset_trip"})
    assert snapshot(p)["rows"][0]["can_start"]
    apply(p, {"action": "start"})
    with pytest.raises(ValueError):
        apply(p, {"action": "edit", "charger": 1, "setpoint": 4})
    assert c.setpoint == 16


def test_stopped_target_cannot_discard_delivered_energy():
    p = Parking(count=1)
    c = p.chargers[0]
    c.delivered_kwh = 2
    with pytest.raises(ValueError):
        apply(p, {"action": "edit", "charger": 1, "target": 1})
    assert c.delivered_kwh == 2 and c.target_kwh == 10
    apply(p, {"action": "edit", "charger": 1, "target": 15})
    assert c.remaining_kwh == 13


def test_eta_accounts_for_actual_phases_power_factor_and_stopped_state():
    p=Parking(count=1,limits=dict.fromkeys(("l1","l2","l3"),100))
    assert snapshot(p)["rows"][0]["remaining_real_seconds"] is None
    apply(p,{"action":"edit","charger":1,"mode":"l2","demand":16,"target":10})
    apply(p,{"action":"start"})
    for _ in range(40):
        p.tick(.5)
    row=snapshot(p)["rows"][0]
    eta=row["remaining_real_seconds"]
    assert eta == pytest.approx(3600*row["remaining"]/(row["power_kw"]*10))
    apply(p,{"action":"time_factor","time_factor":20})
    assert snapshot(p)["rows"][0]["remaining_real_seconds"] == pytest.approx(eta/2)
    apply(p,{"action":"stop"})
    assert snapshot(p)["rows"][0]["remaining_real_seconds"] is None
    p.tick(2)
    c=p.chargers[0]
    c.delivered_kwh=c.target_kwh
    c.state="complete"
    assert snapshot(p)["rows"][0]["remaining_real_seconds"] == 0
