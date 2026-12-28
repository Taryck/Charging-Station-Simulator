"""HACS virtual EV charger simulation. Never talks to physical hardware."""
from __future__ import annotations

import asyncio
from contextlib import suppress
import logging
from dataclasses import asdict, fields
from homeassistant.helpers.storage import Store
from .model import Charger
from .command_log import CommandLog

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import DOMAIN, PLATFORMS
from .model import Parking
from .background import retained_measurements, restore_measurements, source_entities
from .shared_limits import bootstrap_limits, read_limits

_LOGGER = logging.getLogger(__name__)


class SimulationRuntime:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry):
        self.hass = hass
        self.entry = entry
        config = {**entry.data, **entry.options}
        self.standalone_limits = bootstrap_limits(config)
        self.parking = Parking(
            count=int(config["count"]), multiplier=float(config["time_factor"]),
            limits=self.standalone_limits.copy(),
            trip_delay=float(config["trip_delay"]), seed=int(config["seed"]),
        )
        self.real_sources = source_entities(config)
        # Until the first reading (or restoration), a configured source is unknown.
        self.parking.base_currents = dict.fromkeys(self.real_sources)
        self.source_status = {}
        self.refresh_background()
        self.refresh_limits()
        self.rebuilding = False
        self.configured_multiplier = self.parking.multiplier
        self.store = Store(hass, 1, f"{DOMAIN}_{entry.entry_id}_sessions")
        self.task: asyncio.Task | None = None
        self.scenario = "balanced"
        self.command_log = CommandLog()
        self.signal = f"{DOMAIN}_{entry.entry_id}_updated"

    def session_data(self):
        return {
            "chargers": [asdict(c) for c in self.parking.chargers],
            "multiplier": self.parking.multiplier,
            "configured_multiplier": self.configured_multiplier,
            "real_sources": self.real_sources,
            "last_real_currents": self.parking.base_currents.copy(),
            "tripped": self.parking.tripped,
            "overload_elapsed": self.parking.overload_elapsed,
            "elapsed": self.parking.elapsed,
            "scenario": self.scenario,
            "command_log": self.command_log.export(),
        }

    async def restore(self):
        saved = await self.store.async_load()
        if not saved:
            return
        # A newly available reading always wins over a persisted fallback.
        # A cache from a different sensor is never applied to a new source.
        restored = restore_measurements(self.real_sources, saved)
        self.parking.base_currents = {
            p: self.parking.base_currents[p] if self.source_status[p] == "live" else restored[p]
            for p in self.real_sources
        }
        self.refresh_background()
        # Explicit changes in the integration options take precedence over a
        # previously saved dashboard override. Old session files remain valid.
        if saved.get("configured_multiplier") == self.configured_multiplier:
            try:
                self.parking.set_multiplier(float(saved["multiplier"]))
            except (KeyError, TypeError, ValueError):
                pass
        allowed = {f.name for f in fields(Charger)}
        for row in saved.get("chargers", []):
            index = row.get("index")
            if isinstance(index, int) and 1 <= index <= self.parking.count:
                self.parking.chargers[index - 1] = Charger(**{k: v for k, v in row.items() if k in allowed})
        self.parking.tripped = bool(saved.get("tripped", False))
        if saved.get("real_sources", dict.fromkeys(self.real_sources)) == self.real_sources:
            self.parking.overload_elapsed = float(saved.get("overload_elapsed", 0))
        self.parking.elapsed = float(saved.get("elapsed", 0))
        self.scenario = saved.get("scenario", "balanced")
        self.command_log.restore(saved.get("command_log", {}))
        self.command_log.last = {i: event for i, event in self.command_log.last.items() if i <= self.parking.count}

    def refresh_background(self):
        self.parking.base_currents, self.source_status = retained_measurements(
            self.hass.states, self.real_sources, self.parking.base_currents
        )

    def refresh_limits(self):
        self.parking.limits, self.limit_status, self.limit_manager = read_limits(
            self.hass, self.entry, self.standalone_limits
        )

    def update(self):
        async_dispatcher_send(self.hass, self.signal)

    async def run(self):
        loop = asyncio.get_running_loop()
        last = loop.time()
        last_save = last
        try:
            while True:
                await asyncio.sleep(0.5)
                now = loop.time()
                # Bound wall-clock discontinuities (suspend/resume).
                self.refresh_background()
                self.refresh_limits()
                was_tripped = self.parking.tripped
                self.parking.tick(min(now - last, 2.0))
                if self.parking.tripped and not was_tripped:
                    with self.command_log.receive("automatic", "breaker_trip", self.parking.totals()):
                        pass
                last = now
                self.update()
                if now - last_save >= 5:
                    await self.store.async_save(self.session_data())
                    last_save = now
        except asyncio.CancelledError:
            raise


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry):
    runtime = SimulationRuntime(hass, entry)
    await runtime.restore()
    entry.runtime_data = runtime
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    runtime.task = hass.async_create_task(runtime.run(), f"{DOMAIN} tick")
    entry.async_on_unload(entry.add_update_listener(_entry_updated))
    from .dashboard import register
    await register(hass, entry)
    return True


async def _entry_updated(hass, entry):
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry):
    runtime = entry.runtime_data
    if runtime.task is not None:
        runtime.task.cancel()
        with suppress(asyncio.CancelledError):
            await runtime.task
    await runtime.store.async_save(runtime.session_data())
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        from .dashboard import unregister
        unregister(hass, entry)
    return unloaded
