"""Further behavior checks for the HACS parking simulator."""
from test_model import Parking


def test_three_phase_total_equals_sum_of_charger_sensors():
    p = Parking(count=10, seed=123, limits={"l1": 1000, "l2": 1000, "l3": 1000})
    for index, charger in enumerate(p.chargers):
        charger.mode = ("tri", "l1", "l2", "l3")[index % 4]
        charger.start()
    for _ in range(10):
        p.tick(.5)
    for phase in ("l1", "l2", "l3"):
        assert abs(p.totals()[phase] - sum(c.current()[phase] for c in p.chargers)) < .001


def test_target_and_starting_current_remain_configured_during_regulation():
    p = Parking(count=1, seed=25)
    c = p.chargers[0]
    c.starting_current = 20
    c.target_kwh = 12
    assert c.start()
    for _ in range(8):
        p.tick(.5)
    assert c.set_current(14)
    for _ in range(30):
        p.tick(.5)
    assert c.starting_current == 20
    assert c.target_kwh == 12
    assert c.setpoint == 14


def test_hardware_minimum_refusal_does_not_change_physical_target():
    p = Parking(count=1)
    c = p.chargers[0]
    c.hardware_min = 12
    c.starting_current = 18
    assert c.start()
    assert not c.set_current(11)
    assert c.setpoint == 18
    for _ in range(30):
        p.tick(.5)
    assert abs(c.actual - 18) < .001


def test_multiple_phase_excess_is_computed_independently():
    p = Parking(count=2, seed=5, limits={"l1": 10, "l2": 10, "l3": 100})
    p.chargers[0].mode = "l1"
    p.chargers[1].mode = "l2"
    for c in p.chargers:
        assert c.start()
    for _ in range(20):
        p.tick(.5)
    excess = p.excess()
    assert excess["l1"] > 0
    assert excess["l2"] > 0
    assert excess["l3"] == 0


def test_overload_timer_resets_when_current_drops_below_threshold():
    p = Parking(count=1, trip_delay=10, limits={"l1": 4, "l2": 4, "l3": 4})
    c = p.chargers[0]
    assert c.start()
    for _ in range(5):
        p.tick(1)
    assert p.overload_elapsed > 0
    c.stop()
    for _ in range(3):
        p.tick(1)
    assert p.overload_elapsed == 0
    assert not p.tripped


def test_ev_request_is_independent_from_station_authorization():
    p = Parking(count=1, seed=7, limits={"l1": 100, "l2": 100, "l3": 100})
    c = p.chargers[0]
    c.starting_current = 16
    assert c.start()
    assert c.set_current(12)
    for _ in range(40):
        p.tick(.5)
    assert c.vehicle_demand == 16
    assert c.setpoint == 12
    assert abs(c.actual - 12) < .001

    assert c.set_current(32)
    for _ in range(40):
        p.tick(.5)
    assert c.setpoint == 32
    assert abs(c.actual - 16) < .001


def test_resume_preserves_energy_delivered_and_reduced_station_limit():
    p = Parking(count=1, seed=8, limits={"l1": 100, "l2": 100, "l3": 100})
    c = p.chargers[0]
    c.starting_current = 20
    assert c.start()
    assert c.set_current(12)
    for _ in range(30):
        p.tick(.5)
    previous = c.delivered_kwh
    assert previous > 0
    c.stop()
    for _ in range(5):
        p.tick(.5)
    assert c.state == "idle"
    assert c.start()
    assert c.setpoint == 12
    assert c.delivered_kwh == previous


def test_prepared_minimum_survives_start_before_any_energy_delivered():
    p = Parking(count=1)
    c = p.chargers[0]
    c.starting_current = 48
    c.hardware_max = 48
    assert c.set_current(6)
    assert c.start() and c.setpoint == 6
    c.stop()
    p.tick(2)
    assert c.delivered_kwh == 0
    assert c.start() and c.setpoint == 6


def test_scenario_rejects_fractional_command_without_mutating_charger():
    import pytest
    p = Parking(count=1)
    charger = p.chargers[0]
    with pytest.raises(ValueError):
        p.load_scenario({"chargers":[{"id":1, "mode":"l1", "starting_current":12.3}]})
    assert charger.setpoint == 16 and charger.mode == "tri"
    p.load_scenario({"chargers":[{"id":1, "mode":"l1", "starting_current":12}]})
    assert charger.setpoint == charger.vehicle_demand == 12
