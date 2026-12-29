# Architecture — Charging Station Simulator (`charging_station_simulator`)

## Périmètre

Intégration HA indépendante de simulation d'un parking : borne, véhicule, demande, consigne, courant mesuré par phase, rampes, énergie, fin de recharge, bruit et coupure virtuelle. Aucun service d'un équipement réel n'est commandé. Les capteurs de base réels sont lus seulement. Un parking autonome fonctionne sans gestionnaire ; s'il est lié, le gestionnaire est propriétaire des limites électriques effectives.

```mermaid
flowchart LR
  L[LiXee ou autres capteurs A] --> B[background.py]
  N[Consignes et marche-arrêt HA] --> M[model.py]
  B --> M
  M --> T[telemetry.py]
  T --> S[Capteurs totaux et par borne]
  T --> V[Lecture live locale]
  S --> G[Pilotage recharge VE]
  V --> G
  G --> N
  G --> R[Limites effectives]
  R --> M
  M --> P[Session persistée et dashboard]
```

| Fichier | Responsabilité |
|---|---|
| `__init__.py` | Cycle de vie runtime par config entry, boucle de physique 0,5 s, persistence/restauration, orchestration de publication et lecteur live |
| `model.py` | Modèle pur Python : mono/tri, demande VE vs consigne, profil de charge, courant physique, énergie, parking, coupure virtuelle |
| `background.py`, `phase_config.py` | Sources réelles par phase, conversion A/mA/kA, dernière valeur valide, validation des capteurs et prévention de boucle directe |
| `telemetry.py` | Cadence des publications indépendante du tick ; phases avec source publiées uniquement sur nouvelle entrée réelle, autres à l'intervalle configuré ; lecture in-process |
| `entity.py`, `sensor.py`, `number.py`, `select.py`, `button.py` | Entités HA simulées et services standard ; contrôle des bornes et mesures |
| `regeneration.py`, `scenarios.py` | Scénarios/recréation du parking et réconciliation virtuelle ; mono <=32 A, tri jusqu'à 48 A en génération actuelle |
| `synchronization.py` | Construire le payload d'import depuis registre et config ; appeler exclusivement le flux du gestionnaire |
| `shared_limits.py` | Lire la limite effective de l'installation de pilotage liée ; fallback autonome si aucun lien |
| `command_log.py` | Journal borné des commandes reçues |
| `dashboard.py`, `dashboard_model.py`, `frontend/panel.js` | Paramétrage et pilotage des sessions via WS admin, diagnostic, affichage état/progression |
| `config_flow.py` | Configuration native HA, choix des sources réelles, quantité et options |

## Contrat d'articulation simple avec `ev_load_manager`

- **Sens simulation → gestionnaire** : trois courants totaux `total_l1/l2/l3` du registre (somme base + charges), par-borne `borne_XX_l1/l2/l3`, `borne_XX_setpoint` et `borne_XX_command`. IDs uniques préfixés par config entry. L'import fournit exactement ces entités, min/max et commande `Charging`/`Stopped`, plus identifiant stable `charging_station_simulator:<entry>:<index>`. Le manager possède son import et refuse les configurations physiques ou d'un autre parking.
- **Sens gestionnaire → simulation** : services HA sur les entités virtuelles autorisées. Le simulateur applique les consignes entières dans ses limites matérielles ; le courant consommé est plafonné par la demande VE, et la physique réagit via rampe/bruit. Il renvoie confirmations via états et mesures. L'énergie est puissance × temps réel × facteur simulé ; les délais de commande restent en temps réel.
- **Optimisation optionnelle** : `hass.data['charging_station_simulator_live_readers'][entry_id].read_live(entity_id)` retourne `{current_a, attributes?}` ou `None`, uniquement pour une entité de ce registre/parking. Les attributs portent phases, demande, cible physique, état et kWh restants. Signal local `charging_station_simulator_<entry_id>_updated_live`; aucun événement capteur Recorder à chaque tick. Le chemin standard HA reste disponible.
- **Limite commune** : après association, lire le capteur d'état du gestionnaire (`<entry_id>_installation_status`, via registre HA). En autonome, utiliser les limites propres au simulateur ; en lié, ne pas maintenir un deuxième réglage divergent. Si la limite liée est inconnue, ne pas inventer une valeur fixe.
- **Isolation** : seule la simulation peut additionner ses courants aux sources réelles. Un capteur réel physique ne peut jamais être l'entité de consigne/commande de cette installation simulée. Ne jamais choisir comme source un total simulé ou un capteur qui en dépend.

## Stockage et performances

La boucle de physique et la cadence de publication sont séparées. La persistance des sessions est périodique et au déchargement (runtime Store HA). Les mesures des sources indisponibles restent à leur dernière valeur valide. Les logs et attributs volatils sont bornés/rationalisés pour éviter la croissance Recorder. Le tableau de bord peut lire les états in-process sans augmenter le nombre d'états stockés.

## Maintenance

Les tests purs du modèle, sources, télémétrie, commande et synchronisation sont dans `tests/`; Chromium teste l'UI, `ha_smoke.py` vérifie le contrat Home Assistant réel avec le gestionnaire. Les tests croisés du gestionnaire utilisent le modèle **de ce dépôt**, pas l'ancien `ev_load_simulator` 0.1.0. Ce dernier a été retiré du dépôt Pilotage recharge VE 0.5.9. Sept scénarios historiques ont été adaptés à notre contrat et vérifiés dans tests/legacy_scenarios.json et tests/test_migrated_scenarios.py ; l’ancien cas de non-réponse est couvert côté contrôleur. Aucun second simulateur n’est nécessaire. Ne pas mélanger le banc de tests virtuels de stratégies (JSON pur dans le gestionnaire) et la simulation physique de sessions (ce dépôt).
