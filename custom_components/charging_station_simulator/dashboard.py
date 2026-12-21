from pathlib import Path
from homeassistant.components import panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
import voluptuous as vol
from .const import DOMAIN
from .model import MODES
from .dashboard_model import parking_snapshot, apply_action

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
        await panel_custom.async_register_panel(hass, frontend_url_path=PATH, webcomponent_name=PATH+"-panel", module_url="/"+DOMAIN+"_static/panel.js?v=0.3.1", sidebar_title="Simulation VE", sidebar_icon="mdi:ev-station", require_admin=True, embed_iframe=False)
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
        dict(id=entry.entry_id, name=entry.title, **parking_snapshot(entry.runtime_data.parking))
        for entry in hass.data.get(KEY, {}).values()
    ]
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command({
    vol.Required("type"): DOMAIN + "/action",
    vol.Required("entry"): str,
    vol.Required("action"): vol.In(["start", "stop", "edit", "time_factor", "reset_trip"]),
    vol.Optional("charger"): int,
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
    try:
        apply_action(runtime.parking, msg)
    except ValueError as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    runtime.update()
    await runtime.store.async_save(runtime.session_data())
    connection.send_result(msg["id"])
