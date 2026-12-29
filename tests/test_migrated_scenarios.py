"""Regression cases migrated from the retired EV Load Simulator."""
import json
from pathlib import Path
import pytest
from test_model import Parking, Charger

CASES = json.loads((Path(__file__).parent / "legacy_scenarios.json").read_text())["cases"]


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_migrated_configuration(case):
    parking = Parking(count=case["count"], multiplier=case["multiplier"],
                      limits=case["limits"], trip_delay=case["trip_delay"])
    parking.load_scenario(case)
    assert len(parking.chargers) == case["count"]
    for row in case["chargers"]:
        c = parking.chargers[row["id"]-1]
        assert c.mode == row["mode"] and c.state == "charging"
        assert c.starting_current == row["starting_current"]
    parking.tick(1)
    for p in ("l1", "l2", "l3"):
        assert parking.totals()[p] == pytest.approx(sum(c.current()[p] for c in parking.chargers), abs=.002)


def test_overload_disappearing_before_trip_resets_timer():
    parking = Parking(count=1, trip_delay=10, limits=dict.fromkeys(("l1","l2","l3"), 1))
    c = parking.chargers[0]
    c.start()
    parking.tick(1)
    assert parking.overload_elapsed == 1
    c.stop()
    parking.tick(2)
    assert parking.overload_elapsed == 0 and not parking.tripped
