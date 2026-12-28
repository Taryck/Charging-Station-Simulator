import importlib.util
from pathlib import Path
import pytest
from test_model import Parking

spec = importlib.util.spec_from_file_location("command_log", Path(__file__).parents[1] /
    "custom_components/charging_station_simulator/command_log.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_refused_command_and_accepted_command_with_before_after_and_persistence():
    log=module.CommandLog()
    c=Parking(count=1).chargers[0]
    c.start()
    with log.receive("number","setpoint",12,[c]):
        assert c.set_current(12)
    with pytest.raises(ValueError):
        with log.receive("number","setpoint",1,[c]):
            if not c.set_current(1):
                raise ValueError("outside hardware limit")
    first,last=log.events
    assert first["accepted"] and first["chargers"][0]["before"]["setpoint_a"]==16
    assert first["chargers"][0]["after"]["setpoint_a"]==12
    assert not last["accepted"] and last["error"]=="outside hardware limit"
    assert last["chargers"][0]["after"]["setpoint_a"]==12
    assert log.last[c.index]["time"]==last["time"]
    other=module.CommandLog()
    other.restore(log.export())
    assert other.export()==log.export()


def test_log_bounded_and_sequence_monotonic():
    log=module.CommandLog()
    for i in range(module.MAX_RECEIPTS+3):
        with log.receive("dashboard","test",i):
            pass
    assert len(log.events)==module.MAX_RECEIPTS
    assert log.events[0]["seq"]==4
