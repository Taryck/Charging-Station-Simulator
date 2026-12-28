"""Recreation of a parking with realistic random charge profiles."""
from collections import Counter
import math
import random

import pytest

from test_model import Parking


@pytest.mark.parametrize("count", [1, 2, 6, 20, 72, 100])
def test_random_park_replaces_sessions_and_preserves_settings(count):
    p = Parking(count=3, multiplier=20, limits={"l1": 80, "l2": 60, "l3": 90}, trip_delay=30)
    p.base_currents = {"l1": 12, "l2": 16, "l3": 18}
    previous = list(p.chargers)
    p.chargers[0].delivered_kwh = 7
    p.chargers[0].setpoint = 10
    p.tripped = True
    p.random_parking(count, random.Random(123))
    assert p.count == count == len(p.chargers)
    assert p.multiplier == 20 and p.limits == {"l1":80,"l2":60,"l3":90}
    assert p.base_currents == {"l1":12,"l2":16,"l3":18}
    assert p.tripped and p.trip_delay == 30
    modes = Counter(c.mode for c in p.chargers)
    full_batches = count // 6
    for mode, copies in {"tri":3, "l1":1, "l2":1, "l3":1}.items():
        assert full_batches * copies <= modes[mode] <= (full_batches + bool(count % 6)) * copies
    for i, c in enumerate(p.chargers, 1):
        assert c.index == i and all(c is not old for old in previous)
        assert c.state == "idle" and c.actual == 0 and c.delivered_kwh == 0
        assert c.starting_current in (8,16,24,32,40,48)
        if c.mode != "tri":
            assert c.hardware_max == 32 and c.starting_current <= 32
        assert c.hardware_min <= c.setpoint == c.starting_current <= c.hardware_max
        kw = 230 * c.starting_current * len(c.active_phases) / 1000
        assert math.ceil(max(5, kw)) <= c.target_kwh <= math.floor(min(120, max(5, 4*kw)))
        assert c.can_start
    assert p.simulated_totals() == dict.fromkeys(p.base_currents, 0)
    assert p.totals() == p.base_currents


@pytest.mark.parametrize("count", [0, -1, 101, 2.5, True])
def test_random_parking_bad_count_is_atomic(count):
    p = Parking(count=1)
    old = p.chargers
    with pytest.raises(ValueError):
        p.random_parking(count)
    assert p.chargers is old and p.count == 1


def test_random_parking_blocked_while_charging_and_stopping():
    p = Parking(count=1)
    old = p.chargers
    p.chargers[0].start()
    with pytest.raises(ValueError):
        p.random_parking(3)
    p.chargers[0].stop()
    with pytest.raises(ValueError):
        p.random_parking(3)
    assert p.chargers is old
    p.tick(2)
    p.random_parking(3, random.Random(42))
    assert p.count == 3


def test_low_power_energy_stays_low_and_high_power_can_reach_120():
    samples = []
    rng = random.Random(45)
    p = Parking(count=1)
    for _ in range(50):
        p.random_parking(100, rng)
        samples.extend(p.chargers)
    low = [c.target_kwh for c in samples if c.mode != "tri" and c.starting_current == 8]
    high = [c.target_kwh for c in samples if c.mode == "tri" and c.starting_current == 48]
    assert min(low) == 5 and max(low) == 7
    assert min(high) >= 34 and max(high) >= 115

    class MaxEnergy(random.Random):
        def randint(self, a, b):
            return b

    p.random_parking(100, MaxEnergy(45))
    maximum = [c.target_kwh for c in p.chargers if c.mode == "tri" and c.starting_current == 48]
    assert maximum and set(maximum) == {120}
