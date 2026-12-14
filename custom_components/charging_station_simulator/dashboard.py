from pathlib import Path
from homeassistant.components import panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
import voluptuous as vol
from .const import DOMAIN

PATH = "charging-station-simulator"
KEY = DOMAIN + "_dashboard"

async def register(hass, entry):
    entries = hass.data.setdefault(KEY, {})
    if not entries:
        if not hass.data.get(KEY + "_registered"):
            await hass.http.async_register_static_paths([StaticPathConfig("/"+DOMAIN+"_static", str(Path(__file__).parent / "frontend"), False)])
            websocket_api.async_register_command(hass, snapshot)
            websocket_api.async_register_command(hass, action)
            hass.data[KEY + "_registered"] = True
        await panel_custom.async_register_panel(hass, frontend_url_path=PATH, webcomponent_name=PATH+"-panel", module_url="/"+DOMAIN+"_static/panel.js?v=0.3.0", sidebar_title="Simulation VE", sidebar_icon="mdi:ev-station", require_admin=True, embed_iframe=False)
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
    result = []
    for entry in hass.data.get(KEY, {}).values():
        p = entry.runtime_data.parking
        rows = [dict(id=c.index, name=str(c.index), demand=c.vehicle_demand, setpoint=c.setpoint, actual=c.actual, target=c.target_kwh, remaining=c.remaining_kwh, delivered=c.delivered_kwh, state=c.state, mode=c.mode) for c in p.chargers]
        result.append(dict(id=entry.entry_id, name=entry.title, rows=rows, limits=p.limits, totals=p.totals(), tripped=p.tripped))
    connection.send_result(msg["id"], result)

@websocket_api.websocket_command({vol.Required("type"): DOMAIN+"/action", vol.Required("entry"): str, vol.Required("action"): vol.In(["start","stop","edit"]), vol.Optional("charger"): int, vol.Optional("demand"): vol.All(vol.Coerce(float),vol.Range(min=6,max=32)), vol.Optional("target"): vol.All(vol.Coerce(float),vol.Range(min=0.1,max=200))})
@websocket_api.require_admin
@websocket_api.async_response
async def action(hass, connection, msg):
    entry = hass.data.get(KEY, {}).get(msg["entry"])
    if entry is None:
        connection.send_error(msg["id"], "not_found", "Parking unavailable")
        return
    runtime = entry.runtime_data
    p = runtime.parking
    rows = [c for c in p.chargers if "charger" not in msg or c.index == msg["charger"]]
    if not rows or (msg["action"] == "start" and p.tripped):
        connection.send_error(msg["id"], "invalid", "Charger unavailable or breaker tripped")
        return
    for c in rows:
        if msg["action"] == "start":
            c.start()
        elif msg["action"] == "stop":
            c.stop()
        else:
            if "demand" in msg:
                c.starting_current = msg["demand"]
            if "target" in msg:
                c.target_kwh = msg["target"]
                c._taper_elapsed = None
    runtime.update()
    connection.send_result(msg["id"])
