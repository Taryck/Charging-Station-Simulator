"""Regression tests for publication rates independent of simulated time."""
import importlib
from pathlib import Path
import sys
import types

import pytest

package = types.ModuleType("telemetry_test_package")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components" / "charging_station_simulator")]
sys.modules[package.__name__] = package
telemetry = importlib.import_module(package.__name__ + ".telemetry")
Parking = importlib.import_module(package.__name__ + ".model").Parking


def test_one_hour_at_default_rate_and_no_catchup_burst():
    schedule = telemetry.PublicationSchedule({"l1": "sensor.actual", "l2": None, "l3": None}, 30, 0)
    assert sum(schedule.periodic_due(tick / 2) for tick in range(1, 7201)) == 120
    assert schedule.periodic_phases() == ("l2", "l3")
    assert schedule.periodic_due(9000)
    assert not schedule.periodic_due(9000.5)
    assert schedule.periodic_due(9030)


def test_reports_only_matching_sources_even_if_same_source_used_twice():
    schedule = telemetry.PublicationSchedule({"l1": "sensor.real", "l2": "sensor.other", "l3": "sensor.real"}, 30, 0)
    assert schedule.periodic_phases() == ()
    assert schedule.reported_phases("sensor.real") == ("l1", "l3")
    assert schedule.reported_phases("sensor.other") == ("l2",)
    assert schedule.reported_phases("sensor.unknown") == ()
    assert schedule.reported_phases(None) == ()


@pytest.mark.parametrize("value", [True, 0, .5, 3601, float("nan"), float("inf"), "bad"])
def test_invalid_interval(value):
    with pytest.raises(ValueError):
        telemetry.validated_interval(value)


def test_live_reads_are_not_tied_to_publication_and_use_stable_suffixes():
    parking = Parking(count=1)
    charger = parking.chargers[0]
    charger.start()
    parking.tick(2)
    assert telemetry.live_reading(parking, "borne_01_l1", "sensor")["current_a"] == charger.current()["l1"]
    assert telemetry.live_reading(parking, "total_l1", "sensor")["current_a"] == parking.totals()["l1"]
    assert telemetry.live_reading(parking, "borne_01_setpoint", "number")["attributes"]["simulator_session_state"] == "charging"
    assert telemetry.live_reading(parking, "borne_02_l1", "sensor") is None
    assert telemetry.live_reading(parking, "borne_01_l1", "number") is None
    parking.base_currents["l1"] = None
    assert telemetry.live_reading(parking, "total_l1", "sensor") == {"current_a": None}


def test_previous_fractional_session_is_migrated_without_increasing_authorization():
    from telemetry_test_package.model import migrate_setpoint
    c = Parking(count=1).chargers[0]
    c.setpoint, c.starting_current, c.actual, c.delivered_kwh = 12.3, 16.9, 12.2, 0.4
    migrate_setpoint(c)
    assert c.setpoint == 12 and c.starting_current == 16 and c.delivered_kwh == 0.4


@pytest.mark.parametrize("value", [12.3, True, float("nan"), float("inf"), -1, 33])
def test_invalid_setpoint_cannot_change_existing_authorization(value):
    c = Parking(count=1).chargers[0]
    before = c.setpoint
    assert not c.set_current(value)
    assert c.setpoint == before
    assert c.set_current(12.0) and c.setpoint == 12
