from pathlib import Path
from datetime import datetime, timezone
from homeassistant.components import panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
import voluptuous as vol
from .const import DOMAIN, VERSION, CONF_TELEMETRY_INTERVAL, MIN_TELEMETRY_INTERVAL, MAX_TELEMETRY_INTERVAL
from .model import MODES
from .dashboard_model import parking_snapshot, apply_action
from homeassistant.exceptions import HomeAssistantError
from .regeneration import regenerate
from .background import PHASES
from .phase_config import current_candidates, output_entities, source_options

PATH = "charging-station-simulator"
KEY = DOMAIN + "_dashboard"

async def register(hass, entry):
    entries = hass.data.setdefault(KEY, {})
    if not entries:
        if not hass.data.get(KEY + "_registered"):
            await hass.http.async_register_static_paths([StaticPathConfig("/"+DOMAIN+"_static", str(Path(__file__).parent / "frontend"), False)])
            websocket_api.async_register_command(hass, snapshot)
            websocket_api.async_register_command(hass, action)
            websocket_api.async_register_command(hass, configure_sources)
            websocket_api.async_register_command(hass, configure_telemetry)
            websocket_api.async_register_command(hass, diagnostics)
            hass.data[KEY + "_registered"] = True
        await panel_custom.async_register_panel(hass, frontend_url_path=PATH, webcomponent_name=PATH+"-panel", module_url="/"+DOMAIN+"_static/panel.js?v="+VERSION, sidebar_title="Simulation VE", sidebar_icon="mdi:ev-station", require_admin=True, embed_iframe=False)
    entries[entry.entry_id] = entry

def unregister(hass, entry):
    entries = hass.data.get(KEY, {})
    entries.pop(entry.entry_id, None)
    if not entries:
        from homeassistant.components.frontend import async_remove_panel
        async_remove_panel(hass, PATH)

@websocket_api.websocket_command({vol.Required("type"): DOMAIN+"/dashboard"})
@websocket_api.require_admin
@websocket_api.async_response
async def snapshot(hass, connection, msg):
    result = [
        dict(id=entry.entry_id, name=entry.title, backend_version=VERSION,
             source_candidates=current_candidates(hass), output_entities=output_entities(hass, entry),
             limit_status=entry.runtime_data.limit_status, limit_manager=entry.runtime_data.limit_manager,
             telemetry_interval=entry.runtime_data.publication.interval,
             command_events=list(entry.runtime_data.command_log.events)[-100:],
             **parking_snapshot(entry.runtime_data.parking, entry.runtime_data.real_sources, entry.runtime_data.source_status, entry.runtime_data.command_log.last))
        for entry in hass.data.get(KEY, {}).values()
    ]
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command({
    vol.Required("type"): DOMAIN + "/action",
    vol.Required("entry"): str,
    vol.Required("action"): vol.In(["start", "stop", "edit", "time_factor", "reset_trip", "random_parking"]),
    vol.Optional("charger"): int,
    vol.Optional("count"): vol.All(int, vol.Range(min=1, max=100)),
    vol.Optional("mode"): vol.In(MODES),
    vol.Optional("demand"): vol.All(vol.Coerce(float), vol.Range(min=0, max=100)),
    vol.Optional("setpoint"): vol.All(vol.Coerce(float), vol.Range(min=0, max=100)),
    vol.Optional("target"): vol.All(vol.Coerce(float), vol.Range(min=0.01, max=500)),
    vol.Optional("time_factor"): vol.All(vol.Coerce(float), vol.Range(min=0.1, max=1000)),
})
@websocket_api.require_admin
@websocket_api.async_response
async def action(hass, connection, msg):
    entry = hass.data.get(KEY, {}).get(msg["entry"])
    if entry is None:
        connection.send_error(msg["id"], "not_found", "Parking indisponible.")
        return
    runtime = entry.runtime_data
    rebuilding = hass.data.setdefault(KEY + "_rebuilding", set())
    if entry.entry_id in rebuilding:
        connection.send_error(msg["id"], "busy", "Génération du parking en cours.")
        return
    try:
        if msg["action"] == "random_parking":
            if "charger" in msg or "count" not in msg:
                raise ValueError("Indiquer le nombre de bornes à générer.")
            rebuilding.add(entry.entry_id)
            try:
                await regenerate(hass, entry, msg["count"])
            finally:
                rebuilding.discard(entry.entry_id)
        else:
            affected = [c for c in runtime.parking.chargers
                        if msg["action"] in ("start", "stop", "edit")
                        and ("charger" not in msg or msg["charger"] == c.index)]
            with runtime.command_log.receive("dashboard", msg["action"],
                                             {k: v for k,v in msg.items() if k not in ("id", "type", "entry")}, affected):
                apply_action(runtime.parking, msg)
            runtime.update()
            await runtime.store.async_save(runtime.session_data())
    except (ValueError, HomeAssistantError) as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    connection.send_result(msg["id"])

@websocket_api.websocket_command({
    vol.Required("type"): DOMAIN + "/configure_sources",
    vol.Required("entry"): str,
    vol.Required("sources"): vol.Schema({vol.Required(p): vol.Any(None, str) for p in PHASES}),
})
@websocket_api.require_admin
@websocket_api.async_response
async def configure_sources(hass, connection, msg):
    entry = hass.data.get(KEY, {}).get(msg["entry"])
    if entry is None:
        connection.send_error(msg["id"], "not_found", "Parking indisponible.")
        return
    if entry.entry_id in hass.data.get(KEY + "_rebuilding", set()):
        connection.send_error(msg["id"], "busy", "Génération du parking en cours.")
        return
    try:
        with entry.runtime_data.command_log.receive("dashboard", "configure_sources", msg["sources"]):
            options = source_options(hass, entry, msg["sources"])
    except ValueError as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    # Native update listener reloads the parking; its store preserves sessions,
    # factor and last measurements for unchanged sources.
    hass.config_entries.async_update_entry(entry, options=options)
    connection.send_result(msg["id"])

@websocket_api.websocket_command({
    vol.Required("type"): DOMAIN + "/configure_telemetry",
    vol.Required("entry"): str,
    vol.Required("interval"): vol.All(vol.Coerce(float), vol.Range(min=MIN_TELEMETRY_INTERVAL, max=MAX_TELEMETRY_INTERVAL)),
})
@websocket_api.require_admin
@websocket_api.async_response
async def configure_telemetry(hass, connection, msg):
    entry = hass.data.get(KEY, {}).get(msg["entry"])
    if entry is None or entry.entry_id in hass.data.get(KEY + "_rebuilding", set()):
        connection.send_error(msg["id"], "busy", "Parking indisponible.")
        return
    from .telemetry import validated_interval
    try:
        interval = validated_interval(msg["interval"])
    except (TypeError, ValueError):
        connection.send_error(msg["id"], "invalid", "Intervalle de publication invalide.")
        return
    # Apply immediately; the native options listener persists/reloads normally.
    entry.runtime_data.publication.interval = interval
    hass.config_entries.async_update_entry(entry, options={**entry.options, CONF_TELEMETRY_INTERVAL: interval})
    connection.send_result(msg["id"])


@websocket_api.websocket_command({
    vol.Required("type"): DOMAIN + "/diagnostics",
    vol.Required("entry"): str,
})
@websocket_api.require_admin
@websocket_api.async_response
async def diagnostics(hass, connection, msg):
    entry = hass.data.get(KEY, {}).get(msg["entry"])
    if entry is None:
        connection.send_error(msg["id"], "not_found", "Parking indisponible.")
        return
    runtime = entry.runtime_data
    connection.send_result(msg["id"], {
        "version": VERSION, "name": entry.title, "exported_at": datetime.now(timezone.utc).isoformat(),
        "telemetry_interval": runtime.publication.interval,
        "snapshot": parking_snapshot(runtime.parking, runtime.real_sources,
                                     runtime.source_status, runtime.command_log.last),
        "sessions": runtime.session_data(),
    })
