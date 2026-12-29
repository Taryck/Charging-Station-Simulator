"""Integration constants."""
DOMAIN = "charging_station_simulator"
PLATFORMS = ("sensor", "number", "select", "button")
SCENARIO_NAMES = ("balanced", "mono_mix", "overload_two_phases", "wrong_minimum", "short_sessions", "random")

VERSION = "0.4.7"

DEFAULT_TELEMETRY_INTERVAL = 30
MIN_TELEMETRY_INTERVAL = 1
MAX_TELEMETRY_INTERVAL = 3600
CONF_TELEMETRY_INTERVAL = "telemetry_interval"
LIVE_READERS_KEY = DOMAIN + "_live_readers"
