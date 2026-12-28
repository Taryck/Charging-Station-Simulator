"""Bounded command receipts: no credentials, no unrelated HA states."""
from collections import deque
from contextlib import contextmanager
from datetime import datetime, timezone

MAX_RECEIPTS = 1000


class CommandLog:
    def __init__(self):
        self.events = deque(maxlen=MAX_RECEIPTS)
        self.last = {}
        self.sequence = 0

    @staticmethod
    def state(charger):
        return {"setpoint_a": charger.setpoint, "actual_a": round(charger.actual, 3),
                "state": charger.state, "mode": charger.mode,
                "demand_a": charger.vehicle_demand, "currents_a": charger.current()}

    def restore(self, data):
        self.events.extend(data.get("events", [])[-MAX_RECEIPTS:])
        self.last = {int(k): v for k, v in data.get("last", {}).items()}
        self.sequence = int(data.get("sequence", 0))

    def export(self):
        return {"events": list(self.events), "last": {str(k): v for k, v in self.last.items()},
                "sequence": self.sequence}

    @contextmanager
    def receive(self, source, action, requested, chargers=()):
        """Record actual outcome (including refusal) before updating HA entities."""
        chargers = tuple(chargers)
        before = {c.index: self.state(c) for c in chargers}
        stamp = datetime.now(timezone.utc).isoformat()
        error = None
        try:
            yield
        except Exception as exc:
            error = str(exc)
            raise
        finally:
            self.sequence += 1
            event = {"seq": self.sequence, "time": stamp,
                     "source": source, "action": action, "requested": requested,
                     "accepted": error is None, "error": error,
                     "chargers": [{"id": c.index, "before": before[c.index],
                                   "after": self.state(c)} for c in chargers]}
            self.events.append(event)
            for c in chargers:
                self.last[c.index] = {"time": stamp, "seq": self.sequence,
                                      "action": action, "accepted": error is None}
