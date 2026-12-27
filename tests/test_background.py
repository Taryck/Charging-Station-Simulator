"""Regression tests for real + simulated current and missing inputs."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import pytest

from test_model import Parking
from test_dashboard_model import snapshot

spec = importlib.util.spec_from_file_location(
    "background_test", Path(__file__).resolve().parents[1] /
    "custom_components/charging_station_simulator/background.py")
background = importlib.util.module_from_spec(spec)
spec.loader.exec_module(background)


def reading(value, unit="A"):
    return SimpleNamespace(state=value, attributes={"unit_of_measurement": unit})


@pytest.mark.parametrize("value,unit,expected", [
    ("12.5", "A", 12.5), ("12500", "mA", 12.5), ("0.0125", "kA", 12.5),
    ("0", "A", 0), ("unknown", "A", None), ("unavailable", "A", None),
    ("nan", "A", None), ("inf", "A", None), ("-3", "A", None),
    ("123", "W", None), ("123", None, None), ("", "A", None),
])
def test_read_valid_current_only(value, unit, expected):
    assert background.read_current(reading(value, unit)) == expected


def test_optional_source_and_unavailable_are_distinct():
    sources = background.source_entities({"source_l1": "sensor.actual_l1", "source_l2": "sensor.absent"})
    assert sources == {"l1": "sensor.actual_l1", "l2": "sensor.absent", "l3": None}
    states = {"sensor.actual_l1": reading(12000, "mA")}
    assert background.read_sources(states, sources) == {"l1": 12, "l2": None, "l3": 0}
    assert background.source_entities({"source_l1": None}) == dict.fromkeys(sources)


def test_combined_totals_do_not_change_charger_measurement_or_energy():
    a, b = Parking(count=2), Parking(count=2)
    a.base_currents = {"l1": 12.5, "l2": 18, "l3": None}
    for p in (a, b):
        p.limits = dict.fromkeys(p.limits, 100)
        p.chargers[0].mode = "l1"
        p.chargers[1].mode = "l2"
        for c in p.chargers:
            c.start()
        for _ in range(20):
            p.tick(.5)
    sim = b.simulated_totals()
    assert a.simulated_totals() == sim
    assert a.totals() == {"l1": round(12.5 + sim["l1"], 3),
                          "l2": round(18 + sim["l2"], 3), "l3": None}
    assert a.excess()["l3"] is None
    assert [c.delivered_kwh for c in a.chargers] == [c.delivered_kwh for c in b.chargers]
    state = snapshot(a, {"l1":"sensor.real1", "l2":"sensor.real2", "l3":"sensor.unavailable"})
    assert state["source_entities"]["l1"] == "sensor.real1"
    assert state["real_currents"] == a.base_currents
    assert state["simulated_currents"] == sim
    assert state["power_kw"] == pytest.approx(230 * sum(sim.values()) / 1000)
    assert state["totals"]["l3"] is None


def test_virtual_trip_observes_combined_load_and_unknown_does_not_fake_a_zero():
    p = Parking(count=1, trip_delay=2, limits=dict.fromkeys(("l1","l2","l3"), 30))
    c = p.chargers[0]
    c.mode = "l1"
    c.start()
    p.base_currents = {"l1":None, "l2":0, "l3":0}
    for _ in range(30):
        p.tick(.5)
    assert not p.tripped and p.overload_elapsed == 0
    assert p.totals()["l1"] is None and c.actual > 0
    p.base_currents["l1"] = 20
    assert p.excess()["l1"] > 0
    for _ in range(4):
        p.tick(.5)
    assert p.tripped
    for _ in range(5):
        p.tick(.5)
    assert p.totals()["l1"] == 20
    assert p.simulated_totals()["l1"] == 0
    # A virtual trip never changes the real source.
    assert p.base_currents["l1"] == 20


def test_known_overload_still_trips_when_another_source_is_missing():
    p = Parking(count=1, trip_delay=1, limits=dict.fromkeys(("l1","l2","l3"), 30))
    p.base_currents = {"l1":None, "l2":35, "l3":0}
    p.tick(1)
    assert p.tripped
    assert p.totals() == {"l1":None, "l2":35, "l3":0}


def test_last_valid_value_retained_per_phase_and_recovery():
    sources = {"l1": "sensor.actual1", "l2": "sensor.actual2", "l3": None}
    states = {"sensor.actual1": reading(12), "sensor.actual2": reading(8)}
    values, status = background.retained_measurements(states, sources, {})
    assert values == {"l1": 12, "l2": 8, "l3": 0}
    assert status == {"l1": "live", "l2": "live", "l3": "none"}
    for invalid in ("unknown", "unavailable", "nan", "-1"):
        states["sensor.actual1"] = reading(invalid)
        states["sensor.actual2"] = reading(15)
        values, status = background.retained_measurements(states, sources, values)
        assert values == {"l1": 12, "l2": 15, "l3": 0}
        assert status["l1"] == "retained" and status["l2"] == "live"
    states["sensor.actual1"] = reading(0)
    values, status = background.retained_measurements(states, sources, values)
    assert values["l1"] == 0 and status["l1"] == "live"
    states.pop("sensor.actual1")
    values, status = background.retained_measurements(states, sources, values)
    assert values["l1"] == 0 and status["l1"] == "retained"


def test_restore_measurement_only_if_same_source_and_valid():
    sources = {"l1": "sensor.actual1", "l2": "sensor.new", "l3": "sensor.actual3"}
    saved = {"real_sources": {"l1": "sensor.actual1", "l2": "sensor.old", "l3": "sensor.actual3"},
             "last_real_currents": {"l1": 12, "l2": 8, "l3": float("nan")}}
    cached = background.restore_measurements(sources, saved)
    assert cached == {"l1": 12, "l2": None, "l3": None}
    values, status = background.retained_measurements({}, sources, cached)
    assert values == cached
    assert status == {"l1": "retained", "l2": "missing", "l3": "missing"}
    assert background.restore_measurements(sources, {}) == dict.fromkeys(sources)


def test_combined_total_keeps_evolving_with_cached_measurement():
    p = Parking(count=1, limits=dict.fromkeys(("l1", "l2", "l3"), 100))
    sources = {"l1": "sensor.actual1", "l2": None, "l3": None}
    p.base_currents, _ = background.retained_measurements({"sensor.actual1": reading(12)}, sources, {})
    p.chargers[0].start()
    for _ in range(20):
        p.base_currents, status = background.retained_measurements({}, sources, p.base_currents)
        p.tick(.5)
        assert p.totals()["l1"] == round(12 + p.simulated_totals()["l1"], 3)
    assert status["l1"] == "retained"


def test_unknown_shared_limit_does_not_invent_trip_threshold():
    p = Parking(count=1, trip_delay=1, limits=dict.fromkeys(("l1","l2","l3")))
    p.base_currents = {"l1":100, "l2":0, "l3":0}
    assert p.excess() == dict.fromkeys(("l1","l2","l3"))
    p.tick(2)
    assert not p.tripped
    p.limits = dict.fromkeys(("l1","l2","l3"), 60)
    p.tick(1)
    assert p.tripped
