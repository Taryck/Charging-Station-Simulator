"""Pure dashboard contract, shared by WebSocket handlers and unit tests."""


def parking_snapshot(parking, sources=None, source_status=None, last_commands=None):
    rows = []
    for c in parking.chargers:
        currents = c.current()
        power_kw = 230 * sum(currents.values()) / 1000
        remaining_seconds = (0.0 if c.remaining_kwh <= 0 else
                             3600 * c.remaining_kwh / (power_kw * parking.multiplier)
                             if c.state == "charging" and power_kw > 0 and parking.multiplier > 0 else None)
        rows.append({
            "id": c.index, "name": f"{c.index:02d}", "mode": c.mode,
            "demand": c.vehicle_demand, "setpoint": c.setpoint, "actual": sum(currents.values()) / len(c.active_phases),
            "target": c.target_kwh, "remaining": c.remaining_kwh,
            "delivered": c.delivered_kwh, "state": c.state,
            "hardware_min": c.hardware_min, "hardware_max": c.hardware_max,
            "configuration_locked": c.configuration_locked,
            "can_start": c.can_start and not parking.tripped,
            "can_stop": c.state == "charging",
            "last_command": (last_commands or {}).get(c.index),
            "currents": currents, "power_kw": power_kw, "remaining_real_seconds": remaining_seconds,
        })
    simulated = parking.simulated_totals()
    totals = parking.totals()
    return {
        "rows": rows, "limits": parking.limits, "totals": totals,
        "real_currents": parking.base_currents.copy(), "simulated_currents": simulated,
        "source_entities": sources or dict.fromkeys(totals),
        "source_status": source_status or dict.fromkeys(totals, "none"),
        "tripped": parking.tripped, "time_factor": parking.multiplier,
        # Existing power remains the power of virtual chargers only.
        "power_kw": 230 * sum(simulated.values()) / 1000,
        "trip_delay": parking.trip_delay,
    }


def apply_action(parking, msg):
    """Apply one validated dashboard command without modifying unrelated rows."""
    action = msg["action"]
    index = msg.get("charger")
    if action in ("time_factor", "reset_trip"):
        if index is not None:
            raise ValueError("Cette action concerne le parking entier.")
        if action == "time_factor":
            if "time_factor" not in msg:
                raise ValueError("Facteur temps manquant.")
            parking.set_multiplier(msg["time_factor"])
        else:
            parking.reset_trip()
        return
    rows = [c for c in parking.chargers if index is None or c.index == index]
    if not rows:
        raise ValueError("Borne introuvable.")
    if action == "start":
        if parking.tripped:
            raise ValueError("Réarmer la coupure virtuelle avant de démarrer.")
        candidates = [c for c in rows if not c.configuration_locked]
        if index is not None and not candidates:
            raise ValueError("Cette borne est déjà en charge ou en cours d’arrêt.")
        if any(not c.can_start for c in candidates):
            raise ValueError("Vérifier les limites matérielles des bornes avant de démarrer.")
        for c in candidates:
            c.start()
    elif action == "stop":
        for c in rows:
            c.stop()
    elif action == "edit":
        if index is None:
            raise ValueError("Sélectionner une borne à modifier.")
        c = rows[0]
        if "setpoint" in msg:
            if any(k in msg for k in ("mode", "demand", "target")):
                raise ValueError("Modifier la consigne séparément.")
            if c.state != "charging":
                raise ValueError("La consigne en direct nécessite une borne en charge.")
            if not c.set_current(msg["setpoint"]):
                raise ValueError(f"Consigne refusée : {c.hardware_min:g}–{c.hardware_max:g} A autorisés.")
        else:
            settings = {k: msg[k] for k in ("mode", "demand", "target") if k in msg}
            if not settings:
                raise ValueError("Aucun paramètre à modifier.")
            c.configure(**settings)
    else:
        raise ValueError("Action inconnue.")
