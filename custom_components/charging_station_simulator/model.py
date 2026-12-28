"""Dependency-free EV parking simulator with optional measured background load."""
from __future__ import annotations

from dataclasses import dataclass, field
import math
import random

PHASES = ("l1", "l2", "l3")
MODES = ("tri", "l1", "l2", "l3")
DEFAULT_TIME_FACTOR = 10.0
RANDOM_DEMANDS = (8, 16, 24, 32, 40, 48)
RANDOM_PHASES = ("tri", "tri", "tri", "l1", "l2", "l3")
TAPER_DURATION_S = 20 * 60  # Simulated seconds, scaled by Parking.multiplier


def whole_amp(value):
    """Integer amperes only, never NaN, infinity or boolean."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and float(value).is_integer()


def migrate_setpoint(charger):
    """Safely round down pre-0.4.6 fractional authorizations on load."""
    low, high = math.ceil(charger.hardware_min), math.floor(charger.hardware_max)
    if low > high:
        raise ValueError("No whole-amp setpoint in charger bounds")
    charger.setpoint = max(low, min(high, math.floor(charger.setpoint)))
    charger.starting_current = max(low, min(high, math.floor(charger.starting_current)))



@dataclass
class Charger:
    index: int
    mode: str = "tri"
    starting_current: float = 16.0
    hardware_min: float = 6.0
    hardware_max: float = 32.0
    target_kwh: float = 10.0
    setpoint: float = 16.0
    actual: float = 0.0
    delivered_kwh: float = 0.0
    state: str = "idle"
    jitter: dict[str, float] = field(default_factory=lambda: dict.fromkeys(PHASES, 0.0))
    _taper_elapsed: float | None = None
    _stop_initial: float = 0.0
    _stop_remaining: float = 0.0
    _explicit_setpoint: bool = False

    @property
    def vehicle_demand(self) -> float:
        return self.starting_current

    @property
    def remaining_kwh(self) -> float:
        return max(0.0, self.target_kwh - self.delivered_kwh)

    @property
    def active_phases(self) -> tuple[str, ...]:
        return PHASES if self.mode == "tri" else (self.mode,)

    @property
    def configuration_locked(self) -> bool:
        return self.state in ("charging", "stopping")

    @property
    def can_start(self) -> bool:
        if self.configuration_locked:
            return False
        requested = self.starting_current if not self._explicit_setpoint and (self.delivered_kwh <= 0 or self.state == "complete") else self.setpoint
        return self.hardware_min <= requested <= self.hardware_max

    def configure(self, *, mode=None, demand=None, target=None) -> None:
        """Change session settings only while stopped; preserve partial energy."""
        if self.configuration_locked:
            raise ValueError("Arrêter la borne avant de modifier sa configuration.")
        if mode is not None and mode not in MODES:
            raise ValueError("Mode de phases invalide.")
        if demand is not None and (not whole_amp(demand) or not self.hardware_min <= demand <= self.hardware_max):
            raise ValueError(f"Demande VE hors limites matérielles ({self.hardware_min:g}–{self.hardware_max:g} A).")
        if target is not None and not 0.01 <= target <= 500:
            raise ValueError("Énergie cible : 0,01 à 500 kWh.")
        if target is not None and self.state != "complete" and target <= self.delivered_kwh:
            raise ValueError("La cible doit dépasser l’énergie déjà délivrée.")
        changed = ((mode is not None and mode != self.mode)
                   or (demand is not None and demand != self.starting_current)
                   or (target is not None and target != self.target_kwh))
        if not changed:
            return
        if self.state == "complete":
            self.state = "idle"
            self.delivered_kwh = 0.0
        if mode is not None:
            self.mode = mode
        if demand is not None:
            self.starting_current = demand
        if target is not None:
            self.target_kwh = target
        if self.delivered_kwh <= 0:
            self.setpoint = self.starting_current
            self._explicit_setpoint = False
        self._taper_elapsed = None

    def start(self) -> bool:
        if not self.can_start:
            return False
        # A fresh session starts from the EV's requested current; a resumed
        # session retains the station's possibly reduced authorization.
        fresh = self.state in ("idle", "complete") and (
            self.delivered_kwh <= 0 or self.state == "complete"
        )
        if fresh and not self._explicit_setpoint:
            self.setpoint = self.starting_current
        if self.state == "complete":
            self.delivered_kwh = 0.0
            self._taper_elapsed = None
        self.actual = 0.0
        self._stop_remaining = 0.0
        self.state = "charging"
        return True

    def set_current(self, value: float) -> bool:
        """Mimic a charger silently refusing an invalid limit."""
        if not whole_amp(value) or not self.hardware_min <= value <= self.hardware_max:
            return False
        self.setpoint = int(value)
        self._explicit_setpoint = True
        return True

    def stop(self) -> None:
        if self.state == "charging":
            self.state = "stopping"
            self._stop_initial = self.actual
            self._stop_remaining = 2.0

    def current(self) -> dict[str, float]:
        return {p: (round(max(0.0, self.actual + self.jitter[p]), 3)
                    if self.actual > 0 and p in self.active_phases else 0.0)
                for p in PHASES}

    @property
    def tapering(self) -> bool:
        return self.state == "charging" and self._taper_elapsed is not None

    def _taper_current(self, elapsed: float) -> float:
        """EV-style taper: a rapid first drop, followed by a slow tail.

        The simulated battery may reduce its draw without rewriting the
        externally requested current setpoint. Never go below hardware_min.
        """
        fraction = min(1.0, max(0.0, elapsed / TAPER_DURATION_S))
        # From the starting reference down to ~half, then slowly to the floor.
        reference = max(self.hardware_min, min(self.vehicle_demand, self.setpoint))
        knee = max(self.hardware_min, reference * 0.52)
        if fraction < 0.15:
            return reference + (knee - reference) * fraction / 0.15
        return knee + (self.hardware_min - knee) * (fraction - 0.15) / 0.85

    def _taper_energy_kwh(self) -> float:
        """Energy expected over a 20-minute taper at the present setpoint."""
        reference = max(self.hardware_min, min(self.vehicle_demand, self.setpoint))
        knee = max(self.hardware_min, reference * 0.52)
        # Integral of two linear segments, weighted by their durations.
        avg_a = 0.15 * (reference + knee) / 2 + 0.85 * (knee + self.hardware_min) / 2
        return 230.0 * len(self.active_phases) * avg_a * TAPER_DURATION_S / 3_600_000

    @property
    def expected_draw(self) -> float:
        """Current physical target (before ramp), separate from authorization."""
        ceiling = min(self.vehicle_demand, self.setpoint)
        if self.tapering:
            ceiling = min(ceiling, self._taper_current(self._taper_elapsed))
        return ceiling

    def tick(self, dt: float, time_factor: float, rng: random.Random) -> None:
        if dt <= 0:
            return
        if self.state == "charging":
            if (self._taper_elapsed is None
                    and self.target_kwh - self.delivered_kwh <= self._taper_energy_kwh()):
                self._taper_elapsed = 0.0
            desired = min(self.vehicle_demand, self.setpoint)
            if self._taper_elapsed is not None:
                desired = min(self.vehicle_demand, self.setpoint, self._taper_current(self._taper_elapsed))
                self._taper_elapsed += dt * time_factor
            self.actual += min(abs(desired - self.actual), rng.uniform(1, 2) * dt) * (1 if desired > self.actual else -1)
        elif self.state == "stopping":
            self._stop_remaining = max(0.0, self._stop_remaining - dt)
            self.actual = self._stop_initial * self._stop_remaining / 2.0
            if self._stop_remaining <= 0:
                self.actual = 0.0
                self.state = "complete" if self.delivered_kwh >= self.target_kwh else "idle"
                if self.state == "complete":
                    self._explicit_setpoint = False
        else:
            self.actual = 0.0
        self.jitter = {p: rng.uniform(-0.3, 0.1) for p in PHASES}
        if self.state == "charging":
            self.delivered_kwh = min(self.target_kwh, self.delivered_kwh +
                                     (230 * sum(self.current().values()) * dt * time_factor / 3_600_000))
            if self.delivered_kwh >= self.target_kwh:
                self.stop()


@dataclass
class Parking:
    count: int = 10
    multiplier: float = DEFAULT_TIME_FACTOR
    limits: dict[str, float | None] = field(default_factory=lambda: dict.fromkeys(PHASES, 50.0))
    trip_delay: float = 15.0
    seed: int = 12345
    chargers: list[Charger] = field(init=False)
    overload_elapsed: float = 0.0
    tripped: bool = False
    elapsed: float = 0.0
    rng: random.Random = field(init=False, repr=False)
    # None means a configured background measurement is unavailable.
    base_currents: dict[str, float | None] = field(default_factory=lambda: dict.fromkeys(PHASES, 0.0))

    def __post_init__(self):
        if not 1 <= self.count <= 100:
            raise ValueError("count must be between 1 and 100")
        if not (math.isfinite(self.multiplier) and 0.1 <= self.multiplier <= 1000 and math.isfinite(self.trip_delay) and 1 <= self.trip_delay <= 3600):
            raise ValueError("multiplier and trip_delay must be positive")
        self.chargers = [Charger(i) for i in range(1, self.count + 1)]
        self.rng = random.Random(self.seed)

    def set_multiplier(self, value: float) -> None:
        if not math.isfinite(value) or not 0.1 <= value <= 1000:
            raise ValueError("Facteur temps : 0,1 à 1000.")
        self.multiplier = float(value)

    def simulated_totals(self) -> dict[str, float]:
        """Only the virtual chargers; their energy calculation is unchanged."""
        currents = [c.current() for c in self.chargers]
        return {p: round(sum(x[p] for x in currents), 3) for p in PHASES}

    def totals(self) -> dict[str, float | None]:
        """Virtual grid meter = measured background + simulated chargers."""
        simulated = self.simulated_totals()
        return {p: round(self.base_currents[p] + simulated[p], 3)
                if self.base_currents[p] is not None else None for p in PHASES}

    def excess(self) -> dict[str, float | None]:
        totals = self.totals()
        return {p: round(max(0.0, totals[p] - self.limits[p]), 3)
                if totals[p] is not None and self.limits[p] is not None else None for p in PHASES}

    def tick(self, dt: float) -> None:
        """Advance real-time physics by dt; only energy is accelerated."""
        if dt <= 0:
            return
        self.elapsed += dt
        if self.tripped:
            for c in self.chargers:
                c.tick(dt, self.multiplier, self.rng)
            return
        for c in self.chargers:
            c.tick(dt, self.multiplier, self.rng)
        # An unknown measurement can neither prove a safe zero nor trigger a
        # virtual trip by itself. A known overload on another phase still counts.
        if any(x is not None and x > 0 for x in self.excess().values()):
            self.overload_elapsed += dt
            if self.overload_elapsed >= self.trip_delay:
                self.tripped = True
                for c in self.chargers:
                    c.stop()
        else:
            self.overload_elapsed = 0.0

    def reset_trip(self) -> None:
        self.tripped = False
        self.overload_elapsed = 0.0

    def random_parking(self, count: int, rng=None) -> None:
        """Replace all sessions with independent stopped, credible profiles.

        Shuffle batches of six to guarantee 3 triphasic and 1 of each mono
        phase per full batch, and sample the partial batch without bias.
        Nominal charging duration is 1–4 hours, bounded by 5–120 kWh.
        """
        if type(count) is not int or not 1 <= count <= 100:
            raise ValueError("Nombre de bornes : 1 à 100.")
        if any(c.configuration_locked for c in self.chargers):
            raise ValueError("Arrêter toutes les bornes avant de générer un parking.")
        rng = rng if rng is not None else random.SystemRandom()
        modes = []
        while len(modes) < count:
            modes.extend(rng.sample(RANDOM_PHASES, min(6, count - len(modes))))
        rng.shuffle(modes)
        chargers = []
        for index, mode in enumerate(modes, 1):
            demand = rng.choice(RANDOM_DEMANDS if mode == "tri" else RANDOM_DEMANDS[:4])
            power_kw = 230 * demand * (3 if mode == "tri" else 1) / 1000
            minimum = math.ceil(min(120, max(5, power_kw)))
            maximum = math.floor(min(120, max(5, 4 * power_kw)))
            chargers.append(Charger(
                index=index, mode=mode, starting_current=demand, setpoint=demand,
                hardware_max=max(32, demand),
                target_kwh=rng.randint(minimum, maximum),
            ))
        self.chargers = chargers
        self.count = count
        # The grid, real-current cache, limits, time factor and virtual breaker
        # are not replaced. The breaker is reset only by the explicit button.

    def randomize_targets(self, *, minimum_kwh: float = 5, maximum_kwh: float = 40) -> None:
        """Generate per-charger energy requests without touching active sessions."""
        if minimum_kwh <= 0 or minimum_kwh > maximum_kwh:
            raise ValueError("Invalid energy range")
        for c in self.chargers:
            if c.state not in ("charging", "stopping"):
                c.target_kwh = round(self.rng.uniform(minimum_kwh, maximum_kwh), 2)

    def randomize(self, *, minimum_kwh: float = 5, maximum_kwh: float = 40) -> None:
        if minimum_kwh <= 0 or minimum_kwh > maximum_kwh:
            raise ValueError("Invalid energy range")
        for c in self.chargers:
            if c.state in ("charging", "stopping"):
                continue
            c.mode = self.rng.choice(MODES)
            if c.mode != "tri":
                c.hardware_max = min(c.hardware_max, 32)
                c.hardware_min = min(c.hardware_min, c.hardware_max)
            c.target_kwh = round(self.rng.uniform(minimum_kwh, maximum_kwh), 2)
            c.starting_current = float(self.rng.randint(math.ceil(c.hardware_min), math.floor(c.hardware_max)))
            c.setpoint = c.starting_current
            c.start()

    def load_scenario(self, data: dict) -> None:
        """Apply a scenario before starting its cycles."""
        for row in data.get("chargers", []):
            i = int(row["id"])
            if not 1 <= i <= self.count:
                raise ValueError(f"Charger {i} out of range")
            c = self.chargers[i - 1]
            if c.state in ("charging", "stopping"):
                c.stop()
                # Scenario may not replace an active cycle.
                continue
            mode = row.get("mode", c.mode)
            if mode not in MODES:
                raise ValueError(f"Invalid phase mode: {mode}")
            low, high, demand = (row.get(field, getattr(c, field))
                                 for field in ("hardware_min", "hardware_max", "starting_current"))
            target = float(row.get("target_kwh", c.target_kwh))
            if (not all(whole_amp(v) for v in (low, high, demand))
                    or not 1 <= low <= high <= 100
                    or not math.isfinite(target) or target <= 0):
                raise ValueError("Invalid charger limits or energy target")
            c.mode = mode
            c.hardware_min = int(low)
            c.hardware_max = int(high)
            c.starting_current = min(high, max(low, demand))
            c.target_kwh = target
            c.setpoint = int(c.starting_current)
            if row.get("start", False):
                c.start()
        if "limits" in data:
            self.limits = {p: float(data["limits"][p]) for p in PHASES}
        if "trip_delay" in data:
            self.trip_delay = float(data["trip_delay"])
        if "multiplier" in data:
            self.multiplier = float(data["multiplier"])
