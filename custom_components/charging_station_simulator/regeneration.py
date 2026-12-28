"""Rebuild one stopped virtual parking using Home Assistant's config APIs."""
from __future__ import annotations

from types import MappingProxyType

from homeassistant.config_entries import ConfigEntryState, ConfigSubentry
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from .synchronization import MANAGER_DOMAIN, SIMULATOR_DOMAIN, build_import_data


def linked_manager(hass, entry):
    """Never select a manual or another parking's installation."""
    return next(
        (manager for manager in hass.config_entries.async_entries(MANAGER_DOMAIN)
         if manager.unique_id == f"simulator_{entry.entry_id}"
         and manager.data.get("simulator_entry_id") == entry.entry_id),
        None,
    )


def replace_imported_chargers(hass, sim, manager):
    """Recreate only this parking's imported subentries while manager is unloaded.

    New subentry IDs isolate old reduction/stop snapshots from the new sessions.
    Keep other subentries, the installation's general sensors, limits and tuning.
    """
    payload = build_import_data(hass, sim)
    prefix = f"{SIMULATOR_DOMAIN}:{sim.entry_id}:"
    for sub in list(manager.subentries.values()):
        if sub.subentry_type == "charger" and (sub.unique_id or "").startswith(prefix):
            hass.config_entries.async_remove_subentry(manager, sub.subentry_id)
    for row in payload["simulator_chargers"]:
        data = {k: v for k, v in row.items() if k != "simulator_key"}
        hass.config_entries.async_add_subentry(manager, ConfigSubentry(
            subentry_type="charger", title=row["name"], unique_id=row["simulator_key"],
            data=MappingProxyType(data),
        ))


def remove_surplus_entities(hass, entry, count):
    """Remove obsolete virtual entity registry rows; keep reused IDs and renames."""
    registry = er.async_get(hass)
    prefix = f"{entry.entry_id}_borne_"
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.platform != SIMULATOR_DOMAIN or not entity.unique_id.startswith(prefix):
            continue
        index = entity.unique_id[len(prefix):].split("_", 1)[0]
        if index.isdigit() and int(index) > count:
            registry.async_remove(entity.entity_id)


async def regenerate(hass, entry, count: int):
    """Replace stopped sessions, persist count, reload entities and linked manager."""
    runtime = entry.runtime_data
    if runtime.rebuilding:
        raise HomeAssistantError("Génération déjà en cours.")
    if type(count) is not int or not 1 <= count <= 100:
        raise ValueError("Nombre de bornes : 1 à 100.")
    if any(c.configuration_locked for c in runtime.parking.chargers):
        raise ValueError("Arrêter toutes les bornes avant de générer un parking.")
    manager = linked_manager(hass, entry)
    if manager is not None and manager.state not in (
        ConfigEntryState.LOADED, ConfigEntryState.NOT_LOADED
    ):
        raise HomeAssistantError("Le gestionnaire doit être disponible ou arrêté avant la génération.")
    manager_was_loaded = manager is not None and manager.state == ConfigEntryState.LOADED
    runtime.rebuilding = True
    manager_unloaded = False
    try:
        # Pause the associated test controller before replacing its sessions,
        # so pending start/stop/restore commands cannot target the new parking.
        if manager_was_loaded:
            if not await hass.config_entries.async_unload(manager.entry_id):
                raise HomeAssistantError("Impossible d’arrêter le gestionnaire simulé.")
            manager_unloaded = True
        if any(c.configuration_locked for c in runtime.parking.chargers):
            raise ValueError("Une borne a redémarré. Arrêter toutes les bornes et réessayer.")
        if not await hass.config_entries.async_unload(entry.entry_id):
            raise HomeAssistantError("Impossible de recharger le parking simulé.")

        # No HA entity or controller is attached to these objects any more.
        runtime.parking.random_parking(count)
        with runtime.command_log.receive("dashboard", "random_parking", count):
            pass
        runtime.command_log.last.clear()
        await runtime.store.async_save(runtime.session_data())
        hass.config_entries.async_update_entry(entry, options={**entry.options, "count": count})
        remove_surplus_entities(hass, entry, count)
        if not await hass.config_entries.async_setup(entry.entry_id):
            raise HomeAssistantError("Parking généré mais rechargement impossible. Vérifier les journaux.")
        if manager is not None:
            replace_imported_chargers(hass, entry, manager)
    finally:
        runtime.rebuilding = False
        if manager_unloaded:
            if not await hass.config_entries.async_setup(manager.entry_id):
                raise HomeAssistantError("Impossible de redémarrer le gestionnaire simulé.")
