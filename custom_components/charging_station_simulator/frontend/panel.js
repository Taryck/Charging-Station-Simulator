const DOMAIN = "charging_station_simulator";
const VERSION = "0.4.5";
const CONFIG_URL = "/config/integrations/integration/charging_station_simulator";
const STATES = {idle: "À l’arrêt", charging: "En charge", stopping: "Arrêt en cours", complete: "Terminée"};
const MODES = {tri: "Triphasé", l1: "Mono · L1", l2: "Mono · L2", l3: "Mono · L3"};
const fmt = (n, digits = 1) => Number.isFinite(n) ? new Intl.NumberFormat("fr-FR", {
  minimumFractionDigits: digits, maximumFractionDigits: digits
}).format(n) : "—";
const amps = n => Number.isFinite(n) ? fmt(n) + " A" : "Indisponible";
const eta = seconds => {
  if (!Number.isFinite(seconds)) return "—";
  if (seconds === 0) return "Terminée";
  if (seconds < 60) return "< 1 min";
  const minutes = Math.ceil(seconds / 60);
  return (minutes >= 60 ? Math.floor(minutes / 60) + " h " : "") + (minutes % 60) + " min";
};
const styles = `
:host {
  display:block; min-height:100%; box-sizing:border-box;
  background:var(--lovelace-background,var(--primary-background-color,#f5f7fa));
  color:var(--primary-text-color,#202b37); font:14px/1.45 var(--paper-font-body1_-_font-family,Roboto,Arial,sans-serif);
  --line:var(--divider-color,#dce2e8); --card:var(--card-background-color,#fff);
  --muted:var(--secondary-text-color,#586676); --accent:var(--primary-color,#1685b7);
  --live:var(--success-color,#16835a);
}
* {box-sizing:border-box}
main {max-width:1600px;margin:auto;padding:22px clamp(12px,2.4vw,32px) 36px}
header {display:flex; align-items:center; justify-content:space-between; gap:12px;flex-wrap:wrap;margin-bottom:16px}
h1 {font-size:25px;line-height:1.2;font-weight:650;margin:0 0 4px;letter-spacing:-.4px}
h2 {font-size:17px;margin:0;font-weight:650}
p {margin:0;color:var(--muted)}
section {margin-bottom:24px}
.toolbar,.metrics,.table-card {background:var(--card);border:1px solid var(--line);border-radius:12px}
.toolbar {display:flex;align-items:center;justify-content:space-between;gap:14px;padding:14px 16px;flex-wrap:wrap;margin-bottom:12px}
.actions,.factor,.legend {display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.factor label {font-weight:600}
.factor small {flex-basis:100%;color:var(--muted)}
.factor input {width:80px}
button,input,select {font:inherit;color:inherit}
button {border:1px solid var(--line);background:var(--card);border-radius:7px;padding:8px 12px;cursor:pointer;font-weight:600;white-space:nowrap;line-height:1.2}
button:hover:not(:disabled) {border-color:var(--accent)}
.settings-link {text-decoration:none;color:var(--accent);border:1px solid var(--line);border-radius:7px;padding:8px 12px;background:var(--card);font-weight:600}
.version {font-size:12px;color:var(--muted);font-weight:400;margin-left:8px}
button.primary {background:var(--accent);border-color:var(--accent);color:var(--text-primary-color,#fff)}
button.stop {color:var(--error-color,#b44141)}
button:disabled {opacity:.45;cursor:not-allowed}
button:focus-visible,input:focus-visible,select:focus-visible {outline:2px solid var(--accent);outline-offset:2px}
.metrics {display:grid;grid-template-columns:repeat(5,minmax(0,1fr));margin-bottom:16px}
.metric {padding:12px 14px;min-width:0;border-right:1px solid var(--line)}
.metric:last-child {border-right:none}
.metric .label {color:var(--muted);font-size:12px}
.metric strong {display:block;font-size:21px;font-weight:650;font-variant-numeric:tabular-nums;white-space:nowrap}
.metric small {color:var(--muted);font-size:11px;display:block}
.phase-source {overflow-wrap:anywhere;border-top:1px solid var(--line);padding-top:5px;margin-top:5px}
.metric.retained .phase-real {color:var(--warning-color,#bf750b);font-weight:600}
.metric.unavailable strong {font-size:15px;color:var(--warning-color,#bf750b);white-space:normal}
.metric.over strong {color:var(--error-color,#b44141)}
.table-card {overflow:hidden}
.table-head {display:flex;align-items:flex-start;justify-content:space-between;gap:10px;flex-wrap:wrap;padding:14px 16px;border-bottom:1px solid var(--line)}
.source-card {margin-bottom:14px;padding:12px 16px;overflow:visible}
.native-control {min-width:0;width:100%}
.native-control ha-entity-picker,.native-control ha-selector {display:block;width:100%;min-width:0}
.native-control small {color:var(--muted)}

.source-card h2 {margin-bottom:4px}
.source-grid {display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:10px;margin:12px 0}
.source-field {display:grid;gap:4px;min-width:0}
.source-field label {font-size:12px;font-weight:600}
.source-field select {width:100%;min-width:0}
.source-field small {color:var(--muted);overflow-wrap:anywhere}
.source-warning {font-size:12px;color:var(--warning-color,#bf750b);margin:6px 0}
.random-tools {display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.random-tools label {font-size:12px;color:var(--muted)}
.random-tools input {width:64px}
.random-tools button {border-color:var(--accent);color:var(--accent)}
.legend {font-size:12px;color:var(--muted);gap:12px}
.legend span {display:flex;align-items:center;gap:5px}
.swatch {height:13px;width:13px;border-radius:4px;display:inline-block;border:1px solid var(--line)}
.swatch.config {background:color-mix(in srgb,var(--accent) 10%,var(--card))}
.swatch.live {border-color:var(--live);background:color-mix(in srgb,var(--live) 9%,var(--card))}
.swatch.read {background:var(--card)}
.scroll {overflow:auto;max-height:70vh}
.command-log {max-height:300px;overflow:auto;padding:0 16px 12px}
.command-log article {padding:8px 0;border-bottom:1px solid var(--line);font-size:13px}
.command-log time {color:var(--muted);font-variant-numeric:tabular-nums;margin-right:10px}
.command-log .refused {color:var(--error-color,#c53e43)}
.last-command {font-size:11px;line-height:1.35;min-width:76px}
table {border-collapse:separate;border-spacing:0;width:100%;min-width:815px;font-variant-numeric:tabular-nums}
th,td {padding:8px 8px;text-align:left;border-bottom:1px solid var(--line);vertical-align:middle}
thead th {position:sticky;z-index:2;background:var(--card);color:var(--muted);font-weight:600;font-size:11px;line-height:1.2}
thead tr:first-child th {top:0;height:29px;letter-spacing:.25px}
thead tr:nth-child(2) th {top:29px;height:40px}
th[rowspan] {vertical-align:middle}
th.config,td.config {background:color-mix(in srgb,var(--accent) 5%,var(--card))}
th.live,td.live {background:color-mix(in srgb,var(--live) 6%,var(--card))}
th.config {color:var(--accent)}
th.live {color:var(--live)}
td {white-space:nowrap}
td.last-command {white-space:pre-line}
.scroll th,.scroll td {padding-left:5px;padding-right:5px}
tbody tr:last-child td {border-bottom:none}
tbody tr:hover td {box-shadow:inset 0 0 0 1000px color-mix(in srgb,var(--primary-text-color,#000) 2%,transparent)}
.id {font-size:15px;font-weight:700;width:5%}
.state {display:inline-flex;align-items:center;gap:5px;font-weight:600;font-size:11px;color:var(--muted)}
.state:before {content:"";width:7px;height:7px;border-radius:50%;background:currentColor;flex-shrink:0}
.state[data-state=charging] {color:var(--live)}
.state[data-state=stopping] {color:var(--warning-color,#bf750b)}
.state[data-state=complete] {color:var(--accent)}
input,select {max-width:100%;min-height:31px;background:var(--card);border:1px solid var(--line);border-radius:6px;padding:5px 7px;font-size:13px}
input[type=number] {width:64px;text-align:right}
select {width:102px}
.live input,.factor input {border-color:var(--live)}
input:disabled,select:disabled {opacity:1;color:var(--muted);background:color-mix(in srgb,var(--muted) 8%,var(--card));border-color:transparent;cursor:not-allowed}
.unit {font-size:11px;color:var(--muted);margin-left:3px}
.measure {font-weight:650;text-align:right}
.measure small {display:block;font-weight:400;color:var(--muted);font-size:11px}
.eta {display:block;margin-top:5px;color:var(--muted);font-size:11px;white-space:nowrap}
progress {display:block;width:100%;height:4px;margin-top:5px;accent-color:var(--accent)}
.cell-action {text-align:right}
.cell-action button {font-size:12px;padding:7px 8px;min-width:74px}
.notice {color:var(--error-color,#b44141);padding:10px 12px;border:1px solid currentColor;border-radius:7px;margin:10px 0}
.notice:empty {display:none}
.status {color:var(--muted);font-size:12px}
.status.tripped {color:var(--error-color,#b44141);font-weight:600}
.note {padding:10px 16px;border-top:1px solid var(--line);font-size:12px;color:var(--muted)}
[hidden] {display:none!important}
@media(max-width:700px){main{padding:12px}.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}.metric{border-bottom:1px solid var(--line)}.metric:nth-child(even){border-right:none}.metric:last-child{grid-column:span 2;border-bottom:none}.scroll{max-height:65vh}}
`;

function node(parent, tag, text = "", cls = "") {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (cls) element.className = cls;
  parent.append(element);
  return element;
}

/** Use HA's own lazy-loaded controls, never a second entity-list implementation. */
let controlsPromise;
function loadNativeControls() {
  if (customElements.get("ha-entity-picker") && customElements.get("ha-selector")) return Promise.resolve();
  if (!controlsPromise) {
    // The Glance editor imports both ha-form (ha-selector) and hui-entity-editor (ha-entity-picker).
    // On a direct sidebar URL Lovelace may not have been loaded yet.
    const load = async () => {
      if (!window.loadCardHelpers) {
        await customElements.whenDefined("partial-panel-resolver");
        const resolver = document.createElement("partial-panel-resolver");
        await resolver._getRoutes([{url_path:"lovelace",component_name:"lovelace"}]).routes.lovelace.load();
      }
      const helpers = await window.loadCardHelpers();
      const card = await helpers.createCardElement({type:"glance",entities:[]});
      await card.constructor.getConfigElement();
      await Promise.all(["ha-entity-picker","ha-selector"].map(tag=>customElements.whenDefined(tag)));
    };
    let timeout;
    controlsPromise = Promise.race([load(),new Promise((_,reject)=>{
      timeout=setTimeout(()=>reject(new Error("HA controls not loaded")),15000);
    })]).finally(()=>clearTimeout(timeout)).catch(error=>{controlsPromise=null;throw error;});
  }
  return controlsPromise;
}

/** Keep drafts outside the native control while it is lazy-loaded. */
function nativeControl(parent,tag,initial,changed,messages) {
  const host=node(parent,"div","","native-control");
  const status=node(host,"small",messages.loading);
  const props={...initial};
  let element;
  const sync=()=>{if(element)for(const [key,value] of Object.entries(props))if(element[key]!==value)element[key]=value;};
  const mount=()=>{
    if(element)return;
    element=document.createElement(tag);
    sync();
    if(changed)element.addEventListener("value-changed",event=>{
      event.stopPropagation();
      if(props.disabled){sync();return;}
      changed(event.detail?.value);
      sync();
    });
    status.remove();
    host.append(element);
  };
  if(customElements.get(tag))mount();
  else loadNativeControls().then(mount).catch(()=>{status.textContent=messages.failed;status.classList.add("source-warning");});
  return {
    get value(){return props.value;},
    set value(value){props.value=value;sync();},
    get disabled(){return props.disabled;},
    set disabled(value){props.disabled=Boolean(value);sync();},
    setProps(values){Object.assign(props,values);sync();},
    host,
  };
}

function entityPicker(parent,label,onChange,messages,hass,clear=true) {
  let allowed = [];
  let signature;
  const control=nativeControl(parent,"ha-entity-picker",{
    hass,label,value:"",disabled:true,required:!clear,hideClearIcon:!clear,
    allowCustomEntity:false,showEntityId:true,includeEntities:[],
    placeholder:messages.empty,entityFilter:()=>false,
  },value=>{
    const next=value||"";
    if((next&&allowed.includes(next))||(!next&&clear)){
      if(next!==control.value){control.value=next;onChange();}
    }
  },messages);
  control.setOptions=(ids,ha)=>{
    const next=[...new Set(ids.filter(id=>typeof id==="string"&&id))];
    const current=JSON.stringify(next);
    if(current!==signature){
      signature=current;
      allowed=next;
      const permitted=new Set(next);
      control.setProps({includeEntities:next,entityFilter:entity=>permitted.has(entity.entity_id)});
    }
    control.setProps({hass:ha});
  };
  return control;
}

const PICKER_WORDS={empty:"Sans capteur réel",loading:"Chargement du sélecteur Home Assistant…",failed:"Sélecteur Home Assistant indisponible. Utilisez Paramétrage."};

class Dashboard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode: "open"});
    node(this.shadowRoot, "style", styles);
    this.main = node(this.shadowRoot, "main");
    this.message = node(this.main, "div", "", "notice");
    this.message.setAttribute("role", "alert");
    this.content = node(this.main, "div");
    this.sections = new Map();
    this.pending = false;
    this.generation = 0;
    this.awaitingSnapshot = true;
  }
  set hass(value) {
    this._hass = value;
    if (this.isConnected && !this.timer) this.connectedCallback();
  }
  connectedCallback() {
    if (this.timer) return;
    if (this.awaitingSnapshot) this.message.textContent = "Chargement du parking simulé…";
    this.timer = setInterval(() => this.refresh(), 1500);
    this.refresh();
  }
  disconnectedCallback() {
    clearInterval(this.timer);
    this.timer = null;
  }
  async refresh() {
    if (!this._hass || this.fetching || this.pending) return;
    const generation = this.generation;
    this.fetching = true;
    try {
      const data = await this._hass.callWS({type: DOMAIN + "/dashboard"});
      if (generation !== this.generation) return;
      this.render(data);
      if (this.awaitingSnapshot || this.refreshError) {
        this.awaitingSnapshot = false;
        this.refreshError = false;
        this.message.textContent = "";
      }
    } catch (error) {
      this.refreshError = true;
      this.message.textContent = error?.message || String(error);
    } finally {
      this.fetching = false;
      if (generation !== this.generation && !this.pending) this.refresh();
    }
  }
  async downloadDiagnostics(entry) {
    try {
      const data=await this._hass.callWS({type:DOMAIN+"/diagnostics",entry});
      const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
      const link=document.createElement("a");link.href=url;link.download="charging-station-simulator-"+new Date().toISOString().replaceAll(":","-")+".json";link.click();
      setTimeout(()=>URL.revokeObjectURL(url),1000);
    } catch(error) {this.message.textContent=error.message||String(error);}
  }
  commandTime(value) {
    if(!value)return "—";
    const date=new Date(value);
    return Number.isNaN(date.getTime())?"—":date.toLocaleString("fr-FR");
  }
  renderCommands(section, events) {
    const signature=JSON.stringify(events.map(e=>e.seq));
    if(section.commandSignature===signature)return;
    section.commandSignature=signature;
    const log=section.commandLog;
    const following=log.scrollHeight-log.scrollTop-log.clientHeight<20, top=log.scrollTop;
    log.replaceChildren();
    if(!events.length)node(log,"p","Aucune commande enregistrée.","note");
    const labels={setpoint:"Consigne",command:"Commande de charge",start:"Démarrage",stop:"Arrêt",edit:"Modification",breaker_trip:"Coupure virtuelle",random_parking:"Génération aléatoire",start_all:"Démarrage global",stop_all:"Arrêt global",reset_trip:"Réarmement",configure_sources:"Sources",time_factor:"Facteur temps"};
    for(const event of events){
      const item=node(log,"article");
      const time=node(item,"time",this.commandTime(event.time));time.dateTime=event.time;
      const factor=event.requested?.time_factor;
      const label=(labels[event.action]||event.action)+(event.action==="time_factor"&&Number.isFinite(factor)?" × "+fmt(factor):"");
      node(item,"strong",label+" · "+(event.accepted?"Acceptée":"Refusée")+" · "+event.source,event.accepted?"":"refused");
      const rows=event.chargers||[];
      for(const row of rows){
        const before=row.before,after=row.after;
        const text="Borne "+String(row.id).padStart(2,"0")+" : "+fmt(before.setpoint_a)+" A → "+fmt(after.setpoint_a)+" A · "+(STATES[after.state]||after.state);
        node(item,"div",text);
      }
      if(event.error)node(item,"div",event.error,"refused");
      if(!event.accepted&&event.requested!==undefined)node(item,"small","Demande : "+JSON.stringify(event.requested));
    }
    log.scrollTop=following?log.scrollHeight:top;
  }
  async command(entry, action, charger, extra = {}) {
    if (this.pending) return;
    this.pending = true;
    this.content.inert = true;
    this.generation++;
    this.message.textContent = "";
    try {
      if (action === "configure_sources") {
        await this._hass.callWS({type: DOMAIN + "/configure_sources", entry, ...extra});
        const section = this.sections.get(entry);
        if (section) {section.sourceDirty = false;section.sourceSignature = null;}
      } else if (action === "configure_telemetry") {
        await this._hass.callWS({type: DOMAIN + "/configure_telemetry", entry, ...extra});
      } else {
        await this._hass.callWS({type: DOMAIN + "/action", entry, action,
          ...(charger === undefined ? {} : {charger}), ...extra});
      }
    } catch (error) {
      this.message.textContent = error.message || String(error);
    } finally {
      this.pending = false;
      this.content.inert = false;
      this.refresh();
    }
  }
  button(parent, label, title, action, cls = "") {
    const b = node(parent, "button", label, cls);
    b.type = "button";
    b.title = title;
    b.addEventListener("click", action);
    return b;
  }
  numeric(parent, label, unit, min, max, step, handler) {
    const input = node(parent, "input");
    input.type = "number";
    input.min = min;
    input.max = max;
    input.step = step;
    input.required = true;
    input.setAttribute("aria-label", label);
    node(parent, "span", unit, "unit");
    input.addEventListener("change", () => {
      if (!input.checkValidity() || !Number.isFinite(input.valueAsNumber)) {
        input.reportValidity();
        input.value = input.dataset.server;
        return;
      }
      handler(input.valueAsNumber);
      input.blur();
    });
    input.addEventListener("blur", () => {
      if (!this.pending && !input.checkValidity()) input.value = input.dataset.server;
    });
    return input;
  }
  updateInput(input, value) {
    input.dataset.server = value;
    if (this.shadowRoot.activeElement !== input || input.disabled) input.value = value;
  }
  createSection(entry) {
    const root = node(this.content, "section");
    const header = node(root, "header");
    const heading = node(header, "div");
    const title = node(heading, "h1", entry.name);
    const status = node(heading, "p", "", "status");
    const headerActions = node(header,"div","","actions");
    const versionLabel = node(headerActions,"small","v"+VERSION,"version");
    this.button(headerActions,"Télécharger le diagnostic","Exporter les commandes et mesures en JSON",()=>this.downloadDiagnostics(entry.id));
    const settings = node(headerActions,"a","Paramétrage","settings-link");
    settings.href = CONFIG_URL;
    const sourceCard = node(root,"div","","table-card source-card");
    node(sourceCard,"h2","Sources de courant réel");
    node(sourceCard,"p","Capteurs réels (A) + consommation simulée. Chaque sortie configurée suit les rapports de son capteur réel.","status");
    const sourceWarning = node(sourceCard,"p","","source-warning");
    const sourceGrid = node(sourceCard,"div","","source-grid");
    const sourceFields = {};
    let section;
    for (const phase of ["l1","l2","l3"]) {
      const field = node(sourceGrid,"div","","source-field");
      const label="Capteur réel "+phase.toUpperCase();
      const select=entityPicker(field,label,()=>{section.sourceDirty=true;section.saveSources.disabled=false;},PICKER_WORDS,this._hass);
      const output = node(field,"small");
      sourceFields[phase]={select,output};
    }
    const saveSources = this.button(sourceCard,"Enregistrer les sources","Enregistrer les trois capteurs réels",()=>{
      this.command(entry.id,"configure_sources",undefined,{sources:Object.fromEntries(
        Object.entries(sourceFields).map(([p,f])=>[p,f.select.value||null]))});
    },"primary");
    const telemetry = node(sourceCard,"div","","factor");
    telemetry.style.marginTop="12px";
    node(telemetry,"label","Intervalle de publication HA");
    const interval = this.numeric(telemetry,"Intervalle de publication des mesures (s)","s",1,3600,1,
      value=>this.command(entry.id,"configure_telemetry",undefined,{interval:value}));
    node(telemetry,"small","Secondes réelles · courants sans source réelle, mesures des bornes et énergie. Pilotage et dashboard restent en direct.");
    const toolbar = node(root, "div", "", "toolbar");
    const actions = node(toolbar, "div", "", "actions");
    const start = this.button(actions, "Exécuter", "Démarrer ou reprendre toutes les bornes à l’arrêt", () => this.command(entry.id, "start"), "primary");
    const stop = this.button(actions, "Stop", "Arrêter toutes les bornes sans perdre l’énergie délivrée", () => this.command(entry.id, "stop"), "stop");
    const reset = this.button(actions, "Réarmer", "Réarmer le disjoncteur virtuel", () => this.command(entry.id, "reset_trip"));
    const factor = node(toolbar, "div", "", "factor");
    node(factor, "label", "Accélération du temps");
    const time = this.numeric(factor, "Facteur multiplicateur du temps", "×", 0.1, 1000, "any",
      value => this.command(entry.id, "time_factor", undefined, {time_factor: value}));
    const factorHint = node(factor, "small");
    const metrics = node(root, "div", "", "metrics");
    const metric = (label) => {
      const m = node(metrics, "div", "", "metric");
      node(m, "div", label, "label");
      return {box:m, value:node(m,"strong"), hint:node(m,"small")};
    };
    const active = metric("Bornes en charge");
    const power = metric("Puissance simulée");
    const phases = {};
    for (const phase of ["l1","l2","l3"]) {
      const m = metric("Phase " + phase.toUpperCase() + " · total");
      m.box.dataset.phase = phase;
      m.real = node(m.box, "small", "", "phase-real");
      m.simulated = node(m.box, "small", "", "phase-simulated");
      m.source = node(m.box, "small", "", "phase-source");
      phases[phase] = m;
    }
    const card = node(root, "div", "", "table-card");
    const top = node(card, "div", "", "table-head");
    const stationHeading = node(top, "div", "", "random-tools");
    node(stationHeading, "h2", "Bornes de recharge");
    const countLabel = node(stationHeading, "label", "Quantité");
    const count = node(countLabel, "input");
    count.type = "number"; count.min = "1"; count.max = "100"; count.step = "1";
    count.required = true; count.value = entry.rows.length;
    count.setAttribute("aria-label", "Quantité de bornes aléatoires");
    const random = this.button(stationHeading, "Random", "Remplacer toutes les bornes par des profils aléatoires", () => {
      if (!count.reportValidity()) return;
      const n = count.valueAsNumber;
      if (!Number.isInteger(n)) return;
      if (!window.confirm("Remplacer toutes les bornes et effacer leurs sessions ? " + n + " nouvelles bornes seront créées à l’arrêt. Le gestionnaire simulé sera actualisé s’il est déjà raccordé.")) return;
      this.command(entry.id, "random_parking", undefined, {count:n});
    });
    const legend = node(top, "div", "", "legend");
    for (const [cls, label] of [["config", "Réglage à l’arrêt"], ["live", "Réglage en charge"], ["read", "Lecture seule"]]) {
      const item = node(legend, "span");
      node(item, "i", "", "swatch " + cls);
      node(item, "span", label);
    }
    const scroll = node(card, "div", "", "scroll");
    const table = node(scroll, "table");
    table.setAttribute("aria-label", "Bornes de recharge du " + entry.name);
    const thead = node(table, "thead");
    const group = node(thead, "tr");
    const column = (parent, label, cls, span = 1, rows = 1) => {
      const th = node(parent, "th", label, cls);
      th.colSpan = span; th.rowSpan = rows;
      th.scope = span > 1 ? "colgroup" : "col";
      return th;
    };
    column(group, "Borne", "", 1, 2);
    column(group, "État", "", 1, 2);
    column(group, "Configuration de la session", "config", 3);
    column(group, "Pilotage", "live", 1);
    column(group, "Mesures en direct", "", 2);
    column(group, "Dernière commande", "", 1, 2);
    column(group, "Action", "", 1, 2);
    const labels = node(thead, "tr");
    column(labels, "Raccordement", "config");
    column(labels, "Demande VE (A)", "config");
    column(labels, "Énergie cible (kWh)", "config");
    column(labels, "Consigne (A)", "live");
    column(labels, "Réel (A) / kW");
    column(labels, "Restant (kWh)");
    const body = node(table, "tbody");
    node(card, "div", "La configuration bleue est verrouillée pendant la charge et l’arrêt. La consigne verte agit en direct, dans les limites matérielles. Arrêter une borne conserve son énergie délivrée. Énergie (kWh) = puissance (kW) × temps réel (h) × facteur.", "note");
    const commands=node(root,"section","","table-card");commands.style.marginTop="14px";
    const commandsHeader=node(commands,"div","","table-head");
    node(commandsHeader,"h3","Journal des commandes reçues");
    const commandLog=node(commands,"div","","command-log");
    section = {root, title, status, start, stop, reset, time, factorHint, active, power, phases, body, count, random,commandLog,
      versionLabel, sourceWarning, sourceFields, saveSources, interval, sourceDirty:false, serverCount:entry.rows.length, rows:new Map()};
    return section;
  }
  createRow(section, entry, c) {
    const row = node(section.body, "tr");
    node(row, "td", c.name, "id");
    const state = node(node(row, "td"), "span", "", "state");
    const mode = node(node(row, "td", "", "config"), "select");
    mode.setAttribute("aria-label", "Raccordement borne " + c.name);
    for (const [value, label] of Object.entries(MODES)) {
      const opt = node(mode, "option", label); opt.value = value;
    }
    mode.addEventListener("change", () => {
      this.command(entry.id, "edit", c.id, {mode: mode.value}); mode.blur();
    });
    const edit = (key, value) => this.command(entry.id, "edit", c.id, {[key]:value});
    const demand = this.numeric(node(row, "td", "", "config"), "Demande VE borne " + c.name + " (A)", "A", 0, 100, "any", v => edit("demand", v));
    const target = this.numeric(node(row, "td", "", "config"), "Énergie cible borne " + c.name + " (kWh)", "kWh", .01, 500, "any", v => edit("target", v));
    const liveCell = node(row, "td", "", "live");
    const setpoint = this.numeric(liveCell, "Consigne borne " + c.name + " (A)", "A", 0, 100, "any", v => edit("setpoint", v));
    const hardware = node(liveCell, "small", "", "unit");
    hardware.style.display = "block";
    const measured = node(row, "td", "", "measure");
    const real = node(measured, "div");
    const kw = node(measured, "small");
    const energy = node(row, "td", "", "measure");
    const remaining = node(energy, "div");
    const progress = node(energy, "progress");
    progress.setAttribute("aria-label", "Énergie délivrée borne " + c.name);
    const remainingTime=node(energy,"small","","eta");
    const lastCommand=node(row,"td","","last-command");
    const action = this.button(node(row, "td", "", "cell-action"), "", "", () =>
      this.command(entry.id, state.dataset.state === "charging" ? "stop" : "start", c.id));
    return {row,state,mode,demand,target,setpoint,hardware,real,kw,remaining,progress,remainingTime,action,lastCommand};
  }
  render(entries) {
    const ids = new Set(entries.map(e => e.id));
    for (const [id, section] of this.sections) {
      if (!ids.has(id)) {section.root.remove();this.sections.delete(id);}
    }
    for (const e of entries) {
      let s = this.sections.get(e.id);
      if (!s) {s = this.createSection(e);this.sections.set(e.id,s);}
      s.title.textContent = e.name;
      const sourceAPI = e.backend_version === VERSION && Array.isArray(e.source_candidates);
      const oldPayload = !e.source_status || !e.real_currents || !e.simulated_currents || !e.source_entities;
      s.versionLabel.textContent = "v"+VERSION+(e.backend_version && e.backend_version!==VERSION ? " · Backend "+e.backend_version : "");
      s.sourceWarning.textContent = sourceAPI ? "" :
        "Interface et moteur non synchronisés. Mettez à jour le simulateur et redémarrez Home Assistant, puis actualisez cette page.";
      const sourceSignature = JSON.stringify([e.source_entities,e.source_candidates,e.backend_version]);
      if (s.sourceSignature !== sourceSignature && !s.sourceDirty) {
        s.sourceSignature = sourceSignature;
        for (const [phase,field] of Object.entries(s.sourceFields)) {
          const value = e.source_entities?.[phase] || "";
          field.select.value=value;
        }
      }
      for (const [phase,field] of Object.entries(s.sourceFields)) {
        field.select.setOptions(e.source_candidates||[],this._hass);
        field.select.disabled=!sourceAPI;
        field.output.textContent="Sortie pilotage : "+(e.output_entities?.[phase]||"non fournie");
      }
      s.saveSources.disabled=!sourceAPI||!s.sourceDirty;
      s.interval.disabled=!sourceAPI || !Number.isFinite(e.telemetry_interval);
      this.updateInput(s.interval,e.telemetry_interval??30);
      s.status.textContent = e.tripped ? "Disjoncteur virtuel déclenché" : e.rows.length + " bornes virtuelles · 230 V phase-neutre";
      s.status.classList.toggle("tripped", e.tripped);
      s.start.disabled = !e.rows.some(c => c.can_start) || e.rows.some(c => !c.configuration_locked && !c.can_start);
      s.stop.disabled = !e.rows.some(c => c.can_stop);
      s.reset.hidden = !e.tripped;
      const running = e.rows.some(c => c.configuration_locked);
      s.count.disabled = running;
      s.random.disabled = running || oldPayload;
      s.random.title = running ? "Arrêter toutes les bornes avant de générer un parking" : "Remplacer le parking par des bornes aléatoires à l’arrêt";
      if (s.serverCount !== e.rows.length) {
        s.serverCount = e.rows.length;
        s.count.value = e.rows.length;
      }
      this.updateInput(s.time, e.time_factor);
      s.factorHint.textContent = "1 min réelle = " + fmt(e.time_factor, 1) + " min simulées · énergie et fin de charge";
      s.active.value.textContent = e.rows.filter(c => c.state === "charging").length + " / " + e.rows.length;
      s.active.hint.textContent = e.rows.filter(c => c.state === "complete").length + " terminée(s)";
      s.power.value.textContent = fmt(e.power_kw, 2) + " kW";
      s.power.hint.textContent = "Bornes virtuelles uniquement · 230 V";
      for (const phase of ["l1","l2","l3"]) {
        const m = s.phases[phase];
        const total = e.totals?.[phase];
        m.value.textContent = amps(total);
        const limit=e.limits?.[phase];
        m.hint.textContent = "Limite : " + amps(limit) + (e.limit_status==="manager" ? " · Pilotage VE" : e.limit_status==="unavailable" ? " · Pilotage VE indisponible" : " · autonome");
        m.hint.title=e.limit_manager||"Limite réglable dans Pilotage VE après synchronisation";
        const sourceStatus = e.source_status?.[phase];
        m.real.textContent = "Réel : " + amps(e.real_currents?.[phase]) +
          (sourceStatus === "retained" ? " · dernière valeur" : sourceStatus === "missing" ? " · aucune mesure reçue" : "");
        m.real.title = sourceStatus === "retained" ? "Source indisponible : dernière mesure valide conservée" : "";
        m.box.classList.toggle("retained", sourceStatus === "retained");
        m.simulated.textContent = "Simulé : " + amps(e.simulated_currents?.[phase]);
        m.source.textContent = e.source_entities ? (e.source_entities[phase] || "Sans capteur réel") : "Source non fournie par le moteur";
        m.source.title = m.source.textContent;
        m.box.classList.toggle("over", Number.isFinite(total) && Number.isFinite(limit) && total > limit);
        m.box.classList.toggle("unavailable", !Number.isFinite(total));
      }
      this.renderCommands(s,e.command_events||[]);
      const rowIds = new Set(e.rows.map(c => c.id));
      for (const [id,r] of s.rows) if (!rowIds.has(id)) {r.row.remove();s.rows.delete(id);}
      for (const c of e.rows) {
        let r = s.rows.get(c.id);
        if (!r) {r = this.createRow(s,e,c);s.rows.set(c.id,r);}
        r.state.textContent = STATES[c.state] || c.state;
        r.state.dataset.state = c.state;
        for (const input of [r.mode,r.demand,r.target]) {
          input.disabled = c.configuration_locked;
          input.title = c.configuration_locked ? "Arrêter la borne pour modifier ce réglage" : "";
        }
        r.demand.min = c.hardware_min; r.demand.max = c.hardware_max;
        r.setpoint.min = c.hardware_min; r.setpoint.max = c.hardware_max;
        r.setpoint.disabled = c.state !== "charging";
        r.setpoint.title = r.setpoint.disabled ? "Disponible pendant la charge" : "Intensité autorisée par la borne, également pilotable par le gestionnaire";
        this.updateInput(r.mode,c.mode);
        this.updateInput(r.demand,c.demand);
        this.updateInput(r.target,c.target);
        this.updateInput(r.setpoint,c.setpoint);
        r.hardware.textContent = "Min–max : " + fmt(c.hardware_min,0) + "–" + fmt(c.hardware_max,0) + " A";
        r.real.textContent = fmt(c.actual) + " A";
        r.real.title = Object.entries(c.currents).map(([p,v]) => p.toUpperCase()+": "+fmt(v)+" A").join(" · ");
        r.kw.textContent = fmt(c.power_kw,2) + " kW";
        r.remaining.textContent = fmt(c.remaining,2) + " kWh";
        r.remainingTime.textContent = Number.isFinite(c.remaining_real_seconds) ? (c.remaining_real_seconds===0?"Terminée":"≈ "+eta(c.remaining_real_seconds)+" réelles") : "Temps restant : —";
        r.remainingTime.title = "Estimation au rythme actuel, facteur × "+fmt(e.time_factor)+" ; hors variation de puissance";
        r.progress.max = c.target; r.progress.value = c.delivered;
        r.progress.title = fmt(c.delivered,2) + " kWh délivrés sur " + fmt(c.target,2) + " kWh";
        r.lastCommand.textContent = this.commandTime(c.last_command?.time).replace(/,? /,"\n");
        r.lastCommand.title = c.last_command ? c.last_command.action+" · "+(c.last_command.accepted?"Acceptée":"Refusée") : "Aucune commande";
        r.action.textContent = c.state === "charging" ? "Arrêter" : c.state === "stopping" ? "Arrêt…" : c.state === "idle" && c.delivered > 0 ? "Reprendre" : "Démarrer";
        r.action.title = c.state === "charging" ? "Arrêter uniquement cette borne (conserve l’énergie délivrée)" : "Démarrer ou reprendre uniquement cette borne";
        r.action.disabled = !c.can_start && !c.can_stop;
        r.action.classList.toggle("stop",c.can_stop);
      }
    }
  }
}
if (!customElements.get("charging-station-simulator-panel")) {
  customElements.define("charging-station-simulator-panel", Dashboard);
}
