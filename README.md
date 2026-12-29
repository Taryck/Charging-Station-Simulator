# Charging Station Simulator / Simulateur de bornes de recharge

[Architecture et contrat avec Pilotage recharge VE](ARCHITECTURE.md). Version 0.4.7 : architecture documentée et migration des scénarios de test de l’ancien simulateur ; aucune modification du moteur physique.


Integration Home Assistant installable via HACS. **Aucune commande n'est envoyée à un appareil physique.** Depuis la version 0.4.0, les courants de capteurs réels peuvent être lus et additionnés à la consommation des bornes virtuelles.

## Installation

1. HACS → Dépôts personnalisés → `https://github.com/Taryck/Charging-Station-Simulator` → catégorie **Intégration**.
2. Installer, redémarrer Home Assistant, puis ajouter **Charging Station Simulator** depuis Paramètres → Appareils et services.
3. Configurer le **nombre de bornes** (1–100, défaut 10), le multiplicateur de temps (défaut ×10), le temps maximum de dépassement (défaut 15 s) la graine aléatoire et, facultativement, un capteur de courant réel par phase.


## 0.4.6 — Consignes entières et profils réalistes

- Consignes et demandes VE configurables au pas de 1 A. Les fractions sont
  refusées ; les anciennes consignes fractionnaires sauvegardées sont
  ramenées à l'ampère entier inférieur dans les limites matérielles.
- Mesures par phase fluctuantes entre −0,3 A et +0,1 A autour du courant
  simulé, indépendamment des autres phases.
- Random : demande et maximum matériel limités à 32 A en monophasé ;
  les profils triphasés peuvent atteindre 48 A.
- Sécurité : contrôle des nombres finis et des commandes pendant une
  reconstruction du parking. Les sources sont uniquement lues. Les interfaces
  d'administration et diagnostics restent réservés aux administrateurs.
  Les actions CI sont épinglées à des commits, avec permissions en lecture seule.
  Les diagnostics contiennent potentiellement des données de consommation.
  Une revue statique ne garantit pas l'absence de toute vulnérabilité.
- La fréquence de publication HA et les exclusions Recorder de la version
  précédente sont conservées. Pour le pilotage, utiliser la version 0.5.9.

## 0.4.5 — Réduction du débit de télémétrie et du volume Recorder

- **Intervalle de publication HA** : 30 secondes réelles par défaut (1 à
  3 600 s), configurable dans le tableau de bord sous les sources de courant
  ou dans les paramètres de l'intégration. Le facteur d'accélération du temps
  ne modifie pas cette fréquence.
- Avec une source réelle sur une phase, son capteur de sortie total
  `total_l1`, `total_l2` ou `total_l3` est publié exclusivement à la réception
  d'une nouvelle mesure de cette source (même si sa valeur est inchangée).
  Chaque phase est indépendante. L'état initial est également publié au
  chargement. Si la source devient indisponible, la dernière valeur valide
  est conservée ; aucune publication périodique artificielle ne la remplace.
- Sans source réelle sur une phase, le total est publié à l'intervalle choisi.
  Les capteurs de courant par borne et d'énergie (kWh) suivent ce même
  intervalle. La puissance (kW) du tableau de bord est calculée en direct ;
  elle ne crée pas de capteur supplémentaire dans Recorder.
- Les commandes, leurs accusés de réception et les transitions d'état sont
  immédiats. La simulation reste calculée toutes les 0,5 s ; le tableau de
  bord et le gestionnaire lié **0.5.7** lisent directement ce modèle, sans
  créer d'états HA supplémentaires. Mettre à jour les deux intégrations
  ensemble si le pilotage du parking simulé est utilisé.
- Le capteur d'état du parking ne contient plus le compteur d'horloge qui
  changeait même sans recharge. Le temps écoulé reste dans le diagnostic
  JSON. Les attributs volatils (mesures dupliquées et détails de commande)
  ne sont plus enregistrés par Recorder ; ils restent consultables en direct.
- À 30 s, le nombre maximal de publications périodiques par mesure passe
  de 7 200 à 120 par heure (facteur 60), hors chargement. La cadence des
  totaux raccordés suit celle des capteurs réels. Le volume effectivement
  économisé dépend des changements de valeur et du paramétrage Recorder.
  Les anciennes données ne sont pas supprimées par cette mise à jour.

## 0.4.4 — Durée restante et précision des consignes

- À côté de la progression énergétique, estimation du temps réel restant
  au rythme actuel : énergie restante / (puissance mesurée × facteur temps).
  Affichage indisponible si la borne ne charge pas, terminé à zéro kWh.
  L'estimation évolue avec la régulation et la fin de charge.
- Journal des commandes : le facteur temps demandé figure dans le libellé,
  par exemple « Facteur temps × 20,0 · Acceptée · dashboard ».
- Entité de consigne par pas de 0,1 A et état de session exposé au gestionnaire
  0.5.6 pour une allocation plus précise et l'exclusion des VE terminés.

## 0.4.3 — Traçabilité des commandes

- Colonne **Dernière commande** avec la date et l'heure locale pour chaque borne.
- Journal global des commandes reçues (services HA number/select/button et
  commandes du tableau de bord), avec heure, origine, consigne avant/après,
  résultat accepté ou refusé et motif d'erreur. L'acceptation d'une consigne
  n'indique pas que la rampe physique est déjà terminée.
- Les 1 000 derniers événements et la dernière commande par borne sont
  conservés dans le stockage des sessions, y compris après redémarrage.
- Bouton **Télécharger le diagnostic** : fichier JSON administrateur avec
  l'état du parking, sources, sessions et journal. Il contient les noms et
  identifiants d'entités ; vérifier son contenu avant de le partager.
- Les entités de consigne exposent les phases et la cible de consommation
  prévue du VE au gestionnaire 0.5.5 pour anticiper les rampes.
  Une consigne préparée pour un redémarrage à 6 A reste effective même si
  aucune énergie n'a encore été délivrée.

## 0.4.2 — Recherche des entités d’intensité

Les trois champs de source utilisent le sélecteur natif Home Assistant
(`ha-entity-picker`) avec recherche par nom convivial ou
identifiant (et, si disponibles dans Home Assistant, appareil et zone).
Seuls les capteurs avec une unité d’intensité (A, mA ou kA) sont proposés.
Le formulaire natif de configuration utilise également ce filtre.
Les contrôles natifs sont chargés à la demande depuis le frontend installé
(sans CDN). En cas d’échec de chargement, le panneau indique d’utiliser
Paramétrage. Le workflow teste aussi la recherche avec 500 capteurs dans
un navigateur connecté à Home Assistant Core. Les
sources déjà configurées sont conservées ; les capteurs du parking lui-même
ne peuvent pas être sélectionnés.

## 0.4.1 — Configuration des sources directement dans Simulation VE

Le bloc permanent **Sources de courant réel** comporte trois sélecteurs L1/L2/L3
et affiche l'identifiant réel de chaque capteur de sortie du parking, y compris
après renommage dans le registre HA. Sélectionner les trois capteurs LiXee
puis cliquer sur **Enregistrer les sources**. Il n'est pas nécessaire de
recréer le parking : la configuration et les sessions sont conservées.
Le formulaire natif (roue dentée du hub → Paramètres) reste disponible.

Après une mise à jour HACS, redémarrer **Home Assistant** (pas seulement
recharger l'intégration ou la page), puis actualiser le navigateur (Ctrl+F5).
Vérifier la version dans Paramètres → Appareils et services et sur le panneau.
Si le moteur Python est encore ancien ou si le navigateur affiche une version
différente, le tableau reste lisible et signale le décalage ; les fonctionnalités
de configuration nécessitant la nouvelle API restent désactivées.

### Limite de courant : un seul réglage dans Pilotage VE

Après synchronisation, le parking lit les limites effectives du gestionnaire
lié depuis son capteur d'état d'installation Home Assistant (registre
d'entités, renommages acceptés), environ toutes les 0,5 s. Le disjoncteur
virtuel et le tableau de bord utilisent les mêmes limites que l'automate :
valeurs fixes ou entité commune. Aucun seuil n'est à ressaisir dans Simulation
VE. Le temps de déclenchement du disjoncteur virtuel reste réglable ici.

Un parking autonome (pas encore lié) utilise 60 A par phase en lecture seule,
ou les anciens seuils enregistrés avant la mise à jour. Ces valeurs amorcent
la première importation, sans modifier les seuils d'un gestionnaire existant.
Si le gestionnaire lié ou son entité de limite est indisponible, la limite
concernée est signalée inconnue ; aucun seuil de remplacement n'est inventé.
Le disjoncteur virtuel ne peut pas évaluer une phase sans limite valide.
Les mesures réelles LiXee continuent à conserver leur dernière valeur valide,
indépendamment du seuil.

## 0.4.0 — Courant réel + bornes simulées

Dans **Simulation VE → Sources de courant réel** (ou **Paramètres → Appareils et services →
Charging Station Simulator → Configurer → Paramètres**), sélectionner un
capteur de courant réel facultatif pour chaque phase. Les choix sont également
disponibles lors de la création du parking.

Exemple de configuration avec des capteurs LiXee (adapter leurs identifiants
à votre installation) :

| Phase | Capteur source (exemple) | Courant réel | Bornes simulées | Total transmis au pilotage |
| --- | --- | ---: | ---: | ---: |
| L1 | `sensor.lixee_irms1` | 12 A | 16 A | 28 A |
| L2 | `sensor.lixee_irms2` | 10 A | 0 A | 10 A |
| L3 | `sensor.lixee_irms3` | 8 A | 16 A | 24 A |

- Le tableau de bord affiche séparément **Réel**, **Simulé** et **Total**, ainsi
  que la source choisie et la limite de chaque phase.
- Avec les bornes arrêtées, le total correspond au courant réel (une fois la
  rampe d'arrêt terminée).
- Les mesures sont relues à chaque mise à jour du simulateur (environ
  toutes les 0,5 s). Les unités A, mA et kA sont acceptées et converties en A.
- Laisser un champ vide revient à ne pas ajouter de courant réel sur cette
  phase. Lorsqu'un capteur configuré devient absent, indisponible, non
  numérique, négatif ou présente une unité incompatible, **la dernière
  mesure valide est conservée**. Le courant total continue d'évoluer avec les
  bornes simulées. L'état `source_status` (`live`, `retained`, `missing`,
  `none`) indique la qualité de la source, et la dernière valeur est signalée
  visuellement. La mesure est actualisée dès que le capteur redevient valide.
  Si aucune mesure valide n'a jamais été reçue et qu'aucune valeur n'a été
  sauvegardée pour ce capteur, le total reste indisponible jusqu'à la
  première lecture valide (ne pas inventer de courant).
- Les sources sont uniquement lues. Ne pas sélectionner un capteur du
  simulateur (ce choix est refusé), ni un capteur template qui réutilise
  son courant total : cela créerait une boucle de mesure.
- Les trois capteurs `sensor.ev_sim_total_l1/l2/l3` conservent leurs identifiants
  et restent les entrées générales de **Pilotage recharge VE**. Si les deux
  intégrations sont déjà synchronisées, aucune nouvelle synchronisation
  n'est nécessaire pour cette fonctionnalité. Sinon, utiliser la
  synchronisation décrite plus bas.
- Le seuil et le disjoncteur virtuels tiennent compte du courant combiné ;
  les limites effectives sont celles du gestionnaire lié.
  La puissance (kW), l'énergie (kWh) et le facteur temps ne concernent que
  les bornes fictives, jamais la consommation réelle.
- Modifier les sources recharge la configuration et conserve les sessions
  simulées en cours. La dernière mesure valide est sauvegardée toutes les
  cinq secondes ainsi qu'au déchargement. Après un redémarrage, la valeur
  sauvegardée est utilisée si la source est toujours indisponible et si
  l'identifiant du capteur est inchangé. Une lecture valide a toujours la
  priorité sur le cache.

Les tests couvrent les conversions d'unités, les mesures indisponibles,
les sommes par phase et l'interaction avec le coupe-circuit virtuel.
Le test `tests/ha_smoke.py` lance une instance locale Home Assistant
temporaire avec Pilotage recharge VE : création et configuration,
synchronisation, variation de la charge réelle, correction automatique
par le gestionnaire, conservation des dernières valeurs pendant une
indisponibilité et après rechargement, changement de source, génération
aléatoire du parking et réconciliation du gestionnaire, sans appareil physique. Il vérifie également la sélection des sources par WebSocket, les droits administrateur et le rejet d’une boucle directe. Les tests vérifient également la propagation des seuils fixes et de la source de limite dynamique, son indisponibilité et la réaction automatique lors de sa diminution. Pour le reproduire, utiliser
Python 3.13 et les dépendances épinglées dans le workflow GitHub Actions,
puis lancer `PILOTAGE_RECHARGE_VE_PATH=/chemin/vers/Pilotage-recharge-ve python tests/ha_smoke.py`.


### Générer un nouveau parking — Random

À côté de **Bornes de recharge**, saisir une quantité de **1 à 100** et cliquer
sur **Random**. Cette action est disponible lorsque toutes les bornes sont
arrêtées (y compris la fin de la rampe d'arrêt). Après confirmation, elle
efface les anciennes sessions et crée exactement la quantité demandée,
avec les nouvelles bornes **à l'arrêt**. Utiliser **Exécuter** pour les
faire consommer.

- Raccordement : chaque groupe de six profils contient trois triphasés
  et un monophasé sur chacune des phases L1, L2 et L3. Les profils sont
  mélangés ; les derniers profils, si la quantité n'est pas multiple de
  six, sont tirés sans remise dans un nouveau groupe.
- Demande VE : 8, 16, 24 ou 32 A en monophasé et 8, 16, 24, 32, 40 ou 48 A en triphasé.
  Maximum matériel de 32 A en monophasé et d’au moins 32 A en triphasé.
- Énergie cible : nombre entier de kWh entre 5 et 120, selon une durée
  de charge nominale d'environ 1 à 4 heures à la puissance du profil.
  La puissance nominale est calculée par `230 × demande (A) × nombre de phases / 1000`.
  La plage est ramenée à 5–120 kWh.

| Raccordement | Demande | Puissance nominale | Plage d'énergie aléatoire |
| --- | ---: | ---: | ---: |
| Monophasé | 8 A | 1,84 kW | 5–7 kWh |
| Monophasé | 32 A | 7,36 kW | 8–29 kWh |
| Triphasé | 16 A | 11,04 kW | 12–44 kWh |
| Triphasé | 48 A | 33,12 kW | 34–120 kWh |

Ces valeurs élevées sont des profils de simulation, non des recommandations
d'installation électrique. Le compteur, les limites, le facteur temps et les
sources réelles sont conservés. Une coupure virtuelle déjà déclenchée reste
à réarmer explicitement.

Le nombre de bornes et leurs nouvelles configurations sont sauvegardés.
Les entités virtuelles excédentaires sont retirées, tandis que les identifiants
des positions réutilisées et les trois compteurs généraux restent stables.
Si le parking est déjà raccordé à Pilotage recharge VE, les bornes importées
de **ce parking simulé** sont remplacées automatiquement : aucune ancienne
session de régulation n'est réutilisée. Les autres installations, les bornes
ajoutées manuellement et le paramétrage du gestionnaire (limites, sources et
temporisations) sont conservés. Le contrôleur lié est temporairement déchargé
puis redémarré s'il était chargé. Aucune nouvelle installation du gestionnaire
n'est créée automatiquement si le parking n'est pas encore raccordé.

## Entités générées

- `sensor.ev_sim_total_l1`, `sensor.ev_sim_total_l2`, `sensor.ev_sim_total_l3` : courant général **réel + simulé**, en A ; les attributs `source_entity`, `real_current_a`, `source_status`, `simulated_current_a` détaillent le calcul.
- Par borne, exemple 01 : `sensor.ev_sim_borne_01_l1/l2/l3`, `sensor.ev_sim_borne_01_energy`, `sensor.ev_sim_borne_01_status`.
- `number.ev_sim_borne_01_setpoint` : consigne envoyée par le module de pilotage.
- `number.ev_sim_borne_01_starting_current` : intensité de départ **non modifiable pendant une session**.
- `number.ev_sim_borne_01_target_kwh`, `number.ev_sim_borne_01_hardware_min`, `number.ev_sim_borne_01_hardware_max` : paramètres de cycle.
- `select.ev_sim_borne_01_mode` : `tri`, `l1`, `l2`, `l3`; `select.ev_sim_borne_01_command` : `Charging`, `Stopped`, `Paused`.
- `button.ev_sim_borne_01_start` : démarrer une session.
- `select.ev_sim_scenario` et `button.ev_sim_parking_load_scenario` : choisir/exécuter un scénario prédéfini.
- `button.ev_sim_parking_start_all`, `button.ev_sim_parking_stop_all`, `button.ev_sim_parking_reset_trip`.
- `sensor.ev_sim_parking_status` : état du coupe-circuit fictif et attributs `overload_elapsed_s`, `totals_a`, `excess_a`, `limits_a`.

Les identifiants d'entités peuvent recevoir un suffixe si déjà utilisés sur l'instance.

## Fonctionnement

- Pour chaque phase, `total = courant réel mesuré + somme des courants des bornes virtuelles`. Sans capteur réel choisi, le comportement précédent est conservé.
- Les bornes sont toutes triphasées capables de fonctionner en `tri` ou en monophasé sur `l1`, `l2` ou `l3`.
- Pour une borne triphasée, chaque phase reçoit un bruit indépendant de −0,3 à +0,1 A, les valeurs restent liées à la consigne.
- Le courant physique monte/descend de **1 à 2 A/s** en temps réel après changement de consigne, même avec un multiplicateur d'énergie ×20.
- La commande d'arrêt ramène le courant à 0 A en **2 secondes réelles**. À la fin de la quantité d'énergie demandée, la borne s'arrête aussi.
- L'énergie cumulée est calculée à 230 V phase-neutre et avec le multiplicateur de temps : `dE (kWh) = 230 × Σ(Iphase) × secondes_reelles × multiplicateur / 3600000`.
- La borne **refuse** une nouvelle consigne inférieure à son minimum matériel ou supérieure à son maximum matériel, qui peuvent être différents des paramètres dans le module de pilotage.
- Le compteur virtuel suit le courant réel augmenté de celui des bornes et observe la durée du dépassement continu sur les phases dont la mesure est connue. Au-delà du délai configuré, un coupe-circuit **virtuel** s'ouvre et les recharges s'arrêtent. Réarmement manuel via `button.ev_sim_parking_reset_trip`.
- Le courant de départ d'une session est conservé à part de la consigne courante. Il n'est pas écrasé par les baisses et hausses demandées par le pilotage.

## Scénarios

Choisir `balanced`, `mono_mix`, `overload_two_phases`, `wrong_minimum`, `short_sessions` ou `random`, puis presser **Load Scenario**. Les scénarios ne sont chargés que lorsque toutes les sessions sont terminées ou arrêtées. Le fichier `scenarios/examples.json` documente les cas.

Pour une configuration pilotage avec borne 01 : utiliser les capteurs `sensor.ev_sim_borne_01_l1/l2/l3`, la consigne `number.ev_sim_borne_01_setpoint`, et la commande `select.ev_sim_borne_01_command`, démarrage `Charging`, arrêt `Stopped`. Les courants généraux sont `sensor.ev_sim_total_l1/l2/l3`. **Les capteurs LiXee physiques sont à sélectionner dans les paramètres du simulateur**, et non à la place des courants généraux virtuels dans la configuration de test du gestionnaire.

## Tests

`python -m pip install pytest && python -m pytest -q tests`

Les tests unitaires et le navigateur sont complétés par un test d’intégration sur Home Assistant Core avec le gestionnaire réel (voir ci-dessous). Les sessions (configuration des bornes, consignes, état et énergie délivrée) sont sauvegardées périodiquement et lors du déchargement de l’intégration ; elles sont restaurées au redémarrage.
## Synchronisation automatique avec Pilotage recharge VE (v0.2.0)

Installer **les deux intégrations** à jour sur la même instance Home Assistant :
- [Charging Station Simulator](https://github.com/Taryck/Charging-Station-Simulator), version 0.2.0 ou supérieure ;
- [Pilotage recharge VE](https://github.com/Taryck/Pilotage-recharge-ve), version 0.2.1 ou supérieure.

Ensuite, ouvrir **Paramètres → Appareils et services → Charging Station Simulator →
Configurer → Synchroniser avec Pilotage recharge VE**.

L'écran présente :
- Le parking et le nombre de bornes ;
- Les identifiants des entités du **compteur virtuel** L1, L2 et L3 ;
- Le nombre de bornes virtuelles à ajouter et à actualiser.

Cocher la confirmation pour lancer la synchronisation. Il n'y a aucune écriture
dans les fichiers `.storage` : la configuration passe par les API de Home
Assistant, avec une nouvelle entrée de pilotage identifiée comme *simulation*.
Les installations physiques ne sont jamais sélectionnées ni écrasées.

Une nouvelle synchronisation est possible après une modification du nombre de bornes
ou des paramètres du simulateur : les bornes déjà créées sont actualisées en
conservant leur identifiant stable ; les nouvelles sont ajoutées. Aucune borne
absente n'est supprimée automatiquement.

Le régulateur obtient les entités du registre HA, pas des IDs reconstruits :
cela fonctionne même si un utilisateur a renommé ses entités.

**Effet attendu :** l'intégration de pilotage peut agir sur les consignes
virtuelles dès la première synchronisation. Pour éviter une coupure virtuelle
avant même de commencer le test, ajuster d'abord les seuils dans Pilotage VE et
la durée de dépassement.

Tests associés : `tests/test_synchronization.py`.


## Énergie cible, tirage aléatoire et fin de charge / Energy targets and taper

Chaque borne possède une cible individuelle en kWh (`number.ev_sim_borne_XX_target_kwh`) et un seuil matériel minimal en ampères (`number.ev_sim_borne_XX_hardware_min`). Le bouton `button.ev_sim_parking_randomize_targets` tire une nouvelle cible aléatoire **entre 5 et 40 kWh** pour chaque borne inactive, sans démarrer de session ni modifier les bornes en charge. Le scénario `random` continue à générer des sessions complètes.

À l'approche de la cible, la borne réduit automatiquement son courant suivant un profil en deux étapes : baisse rapide pendant les 3 premières minutes, puis queue lente sur les 17 minutes suivantes (**20 minutes simulées**, divisées par `time_factor` en temps réel). Le début de réduction est estimé à partir de l'énergie restante et de l'intégrale du profil ; l'arrêt se fait lorsque l'énergie cible est atteinte. La puissance du véhicule ne descend pas sous son minimum matériel avant l'arrêt ; le temps réel nécessaire à la variation physique (1–2 A/s) reste inchangé. En cas de variation de consigne externe ou de cible très faible, la durée réelle de la fin de charge peut différer de 20 minutes. Le profil ne modifie jamais la consigne externe. Les attributs `tapering` et `taper_elapsed_simulated_s` sont visibles sur le capteur d'état de chaque borne.

Each charger has its own target in kWh and its own hardware current minimum in A. Use `button.ev_sim_parking_randomize_targets` to regenerate targets between 5 and 40 kWh for idle chargers without restarting sessions. Near completion, current follows a two-stage taper in simulated time, with an initial fast drop and a slow tail. The external current setpoint is preserved; the hardware minimum remains enforced. Charging ends when the target energy is reached.


## 0.3.1 — Tableau de bord Simulation VE

Ouvrir **Simulation VE** dans la barre latérale de Home Assistant (administrateur).

- Le tableau regroupe les réglages de la session, le pilotage et les mesures en direct.
- **Réglages à l’arrêt (bleu)** : raccordement triphasé (L1+L2+L3) ou monophasé
  (L1, L2 ou L3), demande VE en A et énergie cible en kWh. Champs verrouillés
  pendant la charge et la rampe d’arrêt, côté interface et côté serveur.
  Une cible modifiée sur une session interrompue doit dépasser l’énergie déjà
  délivrée ; une modification après une charge terminée prépare une nouvelle session.
- **Réglage en charge (vert)** : consigne de courant de la borne (A), acceptée
  uniquement dans les limites matérielles indiquées. Le courant réel évolue
  progressivement vers le minimum entre la demande VE, la consigne et le profil
  de fin de charge. Le gestionnaire peut également piloter cette consigne.
- **Lecture seule** : état, courant réel (A, valeur de référence par phase),
  puissance électrique mesurée (kW), énergie restante (kWh), progression et estimation du temps réel restant.
  Survoler le courant réel pour voir les trois intensités simulées.
- Le résumé indique le nombre de bornes en charge, la puissance simulée et les
  courants et limites par phase ; un dépassement apparaît en rouge.
- **Exécuter / Stop** démarrent (ou reprennent) / arrêtent toutes les bornes.
  L’action **Démarrer / Arrêter / Reprendre** d’une ligne agit uniquement sur
  cette borne. L’arrêt prend 2 secondes réelles, conserve l’énergie délivrée
  et la consigne réduite ; la reprise continue cette session. Une nouvelle
  session après achèvement repart de zéro.
- Le facteur de temps est visible et modifiable même en charge (de ×0,1 à ×1000,
  défaut ×10 sur les nouvelles installations). Une configuration existante
  conserve son facteur précédent. Le réglage du dashboard est sauvegardé ;
  une modification explicite du facteur dans les options de l'intégration
  prend priorité. Il accélère l'énergie et le profil de fin de charge,
  pas la rampe de courant ni le délai du disjoncteur.
- Le bouton Réarmer apparaît si la coupure virtuelle est déclenchée.
  Les actions du tableau sont sauvegardées immédiatement et le reste de la
  télémétrie toutes les cinq secondes.

Puissance et énergie :

```
P (kW) = 230 × (I_L1 + I_L2 + I_L3) / 1000
ΔE (kWh) = P (kW) × Δt réel (h) × facteur temps
```

En monophasé, seules les intensités de la phase sélectionnée sont non nulles.
À ×10, 1 minute réelle représente 10 minutes simulées.

La synchronisation avec Pilotage recharge VE reste accessible dans les options.
Aucun équipement physique n'est modifié.

EN: Structured sidebar for virtual chargers, mono/three-phase configuration,
live station current control, energy and power telemetry, global and per-charger
start/stop/resume, and a persisted live time multiplier (default ×10 for new
installations). Existing configurations are preserved.

Tests de non-régression : `tests/test_dashboard_model.py` (contrat de commande,
restrictions, phases, énergie et reprise) et `tests/test_dashboard_frontend.cjs`
(interface testée avec un WebSocket simulé).

### Régression croisée à 20 bornes

Avec le dépôt Pilotage-recharge-ve 0.5.5 à côté du simulateur :

    PILOTAGE_RECHARGE_VE_PATH=../Pilotage-recharge-ve TEST_PAIRED_LONG=1 python tests/ha_smoke.py

Le scénario vérifie le comportement des véritables services HA avec 20 bornes,
les variations de charge extérieure, le retour sous le seuil et la reprise.
