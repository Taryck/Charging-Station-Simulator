// Browser smoke/regression test for the actual custom element with a fake HA WebSocket.
// Run: npm install --no-save playwright && npx playwright install chromium
//      node tests/test_dashboard_frontend.cjs
const assert = require("node:assert/strict");
const path = require("node:path");
const {version} = require("../custom_components/charging_station_simulator/manifest.json");
const { chromium } = require("playwright");

(async () => {
  const browser = await chromium.launch({
    ...(process.env.CHROMIUM_EXECUTABLE ? {executablePath: process.env.CHROMIUM_EXECUTABLE} : {}),
    headless: true,
  });
  try {
    const page = await browser.newPage({viewport: {width: 1145, height: 930}});
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    await page.setContent('<style>body{margin:0}aside{width:252px;position:fixed;inset:0 auto 0 0}article{margin-left:252px}</style><aside>Home Assistant</aside><article></article>');
    // Stub only the host API of HA's native controls for dashboard command tests.
    // The real search, number field and mode toggle are tested in the HA browser smoke test.
    await page.evaluate(()=>{
      customElements.define("ha-entity-picker",class extends HTMLElement {connectedCallback(){this.style.minHeight="20px";}});
      customElements.define("ha-selector",class extends HTMLElement {connectedCallback(){this.style.minHeight="20px";}});
    });
    const setNative=(locator,value)=>locator.evaluate((el,v)=>el.dispatchEvent(new CustomEvent("value-changed",{detail:{value:v},bubbles:true,composed:true})),value);
    const nativeValue=locator=>locator.evaluate(el=>el.value);
    await page.addScriptTag({path: path.resolve(__dirname, "../custom_components/charging_station_simulator/frontend/panel.js"), type:"module"});
    await page.evaluate(()=>customElements.whenDefined("charging-station-simulator-panel"));
    await page.evaluate(version => {
      const rows = Array.from({length: 20}, (_, i) => ({
        id: i + 1, name: String(i + 1).padStart(2, "0"), mode: "tri",
        demand: 16, setpoint: 16, actual: 0, target: 10, remaining: 10,
        delivered: 0, state: "idle", hardware_min: 6, hardware_max: 32,
        configuration_locked: false, can_start: true, can_stop: false,
        currents: {l1:0,l2:0,l3:0}, power_kw: 0, remaining_real_seconds: i===0 ? 1250 : null
      }));
      const entry = {id:"test",name:"Parking simulé",rows,time_factor:10,telemetry_interval:30,
        backend_version: version,
        source_candidates:["sensor.lixee_irms1","sensor.lixee_irms2","sensor.lixee_irms3","sensor.lixee_other",...Array.from({length:500},(_,i)=>"sensor.current_"+i)],
        output_entities:{l1:"sensor.ev_sim_total_l1",l2:"sensor.ev_sim_total_l2",l3:"sensor.ev_sim_total_l3"},
        totals:{l1:12.5,l2:16,l3:null},limits:{l1:100,l2:100,l3:100},tripped:false,power_kw:0,
        real_currents:{l1:12.5,l2:16,l3:null},simulated_currents:{l1:0,l2:0,l3:0},
        source_entities:{l1:"sensor.lixee_irms1",l2:"sensor.lixee_irms2",l3:"sensor.lixee_irms3"},
        source_status:{l1:"live",l2:"live",l3:"missing"}};
      rows[0].last_command={time:new Date().toISOString(),action:"setpoint",accepted:true};
      entry.command_events=[{seq:1,time:rows[0].last_command.time,source:"number",action:"setpoint",accepted:true,
        chargers:[{id:1,before:{setpoint_a:16,state:"charging"},after:{setpoint_a:12,state:"charging"}}]}, {seq:2,time:rows[0].last_command.time,source:"dashboard",action:"time_factor",accepted:true,requested:{time_factor:20},chargers:[]}];
      window.legacy=true;
      window.commands = [];
      window.entry = entry;
      const panel = document.createElement("charging-station-simulator-panel");
      if (!(panel instanceof customElements.get("charging-station-simulator-panel")) || !panel.shadowRoot)
        throw new Error("Custom panel construction failed");
      panel.hass = {
        states:{
          "sensor.lixee_other":{attributes:{friendly_name:"Intensité garage secondaire",unit_of_measurement:"A"}},
          "sensor.temperature":{attributes:{friendly_name:"Température",unit_of_measurement:"°C"}}
        },
        callWS: async msg => {
          if (msg.type.endsWith("/diagnostics")) return {version,events:entry.command_events};
          if (msg.type.endsWith("/dashboard")) {
            const payload=structuredClone(entry);
            if(window.legacy)for(const key of ["backend_version","source_candidates","output_entities","source_entities","source_status","real_currents","simulated_currents"])delete payload[key];
            return [payload];
          }
          if (msg.type.endsWith("/configure_telemetry")) {
            window.commands.push(msg);entry.telemetry_interval=msg.interval;return {};
          }
          if (msg.type.endsWith("/configure_sources")) {
            window.commands.push(msg);entry.source_entities=msg.sources;return {};
          }
          window.commands.push(msg);
          if (msg.action === "time_factor") entry.time_factor = msg.time_factor;
          if (msg.action === "random_parking") {
            const template = {...entry.rows[0], state:"idle", configuration_locked:false,
              can_stop:false, can_start:true, actual:0, delivered:0, target:120,
              remaining:120, demand:48, setpoint:48, hardware_max:48};
            entry.rows = Array.from({length:msg.count}, (_, i)=>({...template,id:i+1,name:String(i+1).padStart(2,"0")}));
            return;
          }
          const selected = entry.rows.filter(c => msg.charger === undefined || c.id === msg.charger);
          for (const c of selected) {
            if (msg.action === "edit") {
              if (msg.setpoint === 7) throw Error("Consigne refusée");
              for (const key of ["mode","demand","target","setpoint"]) if (key in msg) c[key] = msg[key];
            } else if (msg.action === "start") {
              Object.assign(c, {state:"charging",configuration_locked:true,can_start:false,can_stop:true});
            } else if (msg.action === "stop") {
              Object.assign(c, {state:"idle",configuration_locked:false,can_start:true,can_stop:false});
            }
          }
        }
      };
      document.querySelector("article").append(panel);
    },version);
    await page.getByText("Parking simulé").waitFor();
    await page.getByText("Interface et moteur non synchronisés",{exact:false}).waitFor();
    assert.equal(await page.locator("tbody tr").count(),20);
    assert.ok(await page.getByText("Dernière commande",{exact:true}).isVisible());
    assert.match(await page.locator(".last-command").first().innerText(),/\d{2}\/\d{2}\/\d{4}/);
    assert.match(await page.locator(".command-log").innerText(),/Borne 01 : 16,0 A → 12,0 A/);
    assert.match(await page.locator(".command-log").innerText(),/Facteur temps × 20,0 · Acceptée · dashboard/);
    assert.equal(await page.locator(".eta").first().innerText(),"≈ 21 min réelles");
    const diagnosticDownload=page.waitForEvent("download");
    await page.getByRole("button",{name:"Télécharger le diagnostic"}).click();
    assert.match((await diagnosticDownload).suggestedFilename(),/^charging-station-simulator-.*\.json$/);
    assert.ok(await page.getByRole("button",{name:"Random",exact:true}).isDisabled());
    const source=page.locator("ha-entity-picker").first();
    assert.ok(await source.evaluate(el=>el.disabled));
    await page.evaluate(()=>window.legacy=false);
    await page.waitForFunction(()=>!document.querySelector("charging-station-simulator-panel").shadowRoot.querySelector("ha-entity-picker").disabled);
    assert.equal(await nativeValue(source),"sensor.lixee_irms1");
    const interval = page.getByRole("spinbutton",{name:"Intervalle de publication des mesures (s)"});
    assert.equal(await interval.inputValue(),"30");
    await interval.fill("60");
    await interval.press("Tab");
    await page.waitForFunction(()=>window.entry.telemetry_interval===60);
    assert.ok(await page.getByText("Sortie pilotage : sensor.ev_sim_total_l1",{exact:true}).isVisible());
    assert.equal(await source.evaluate(el=>el.includeEntities.length),504);
    assert.equal(await source.evaluate(el=>el.allowCustomEntity),false);
    assert.equal(await source.evaluate(el=>el.entityFilter({entity_id:"sensor.temperature"})),false);
    await setNative(source,"sensor.temperature");
    assert.equal(await nativeValue(source),"sensor.lixee_irms1");
    await setNative(source,"sensor.lixee_other");
    await page.waitForTimeout(1700);
    assert.equal(await nativeValue(source),"sensor.lixee_other");
    await page.getByRole("button",{name:"Enregistrer les sources",exact:true}).click();
    await page.waitForFunction(()=>window.entry.source_entities.l1==="sensor.lixee_other");
    await setNative(source,"sensor.lixee_irms1");
    await page.getByRole("button",{name:"Enregistrer les sources",exact:true}).click();
    await page.waitForFunction(()=>window.entry.source_entities.l1==="sensor.lixee_irms1");
    assert.ok(await page.getByText("v"+version,{exact:true}).isVisible());
    assert.equal(await page.getByRole("link",{name:"Paramétrage"}).getAttribute("href"),"/config/integrations/integration/charging_station_simulator");
    const l1 = page.locator('.metric[data-phase="l1"]');
    const l3 = page.locator('.metric[data-phase="l3"]');
    assert.equal(await l1.locator("strong").innerText(), "12,5 A");
    assert.equal(await l1.locator(".phase-real").innerText(), "Réel : 12,5 A");
    assert.equal(await l1.locator(".phase-simulated").innerText(), "Simulé : 0,0 A");
    assert.equal(await l1.locator(".phase-source").innerText(), "sensor.lixee_irms1");
    assert.equal(await l3.locator("strong").innerText(), "Indisponible");
    assert.ok(await l3.evaluate(e=>e.classList.contains("unavailable")));
    await page.evaluate(()=>{
      window.entry.real_currents.l1=20;
      window.entry.simulated_currents.l1=16;
      window.entry.totals.l1=36;
      window.entry.source_status.l1="retained";
      window.entry.source_entities.l3=null;
      window.entry.source_status.l3="none";
      window.entry.real_currents.l3=0;
      window.entry.totals.l3=0;
    });
    await l1.getByText("36,0 A",{exact:true}).waitFor();
    assert.equal(await l1.locator(".phase-simulated").innerText(), "Simulé : 16,0 A");
    assert.equal(await l1.locator(".phase-real").innerText(), "Réel : 20,0 A · dernière valeur");
    assert.ok(await l1.evaluate(e=>e.classList.contains("retained")));
    await l3.getByText("Sans capteur réel",{exact:true}).waitFor();
    assert.equal(await page.locator("tbody tr").count(), 20);
    const tableFits = await page.locator(".scroll").evaluate(el => el.scrollWidth <= el.clientWidth + 1);
    assert.ok(tableFits, "Table should fit the supplied desktop reference width");
    const factor = page.getByRole("spinbutton", {name: "Facteur multiplicateur du temps"});
    const mode = page.getByRole("combobox", {name: "Raccordement borne 01"});
    const demand = page.getByRole("spinbutton", {name: "Demande VE borne 01 (A)"});
    const energy = page.getByRole("spinbutton", {name: "Énergie cible borne 01 (kWh)"});
    const consigne = page.getByRole("spinbutton", {name: "Consigne borne 01 (A)"});
    const row = page.locator("tbody tr").first();
    assert.equal(await factor.inputValue(), "10");
    assert.ok(await consigne.isDisabled());
    await mode.selectOption("l2");
    await page.waitForFunction(() => window.entry.rows[0].mode === "l2");
    await demand.fill("18");
    await demand.press("Tab");
    await page.waitForFunction(() => window.entry.rows[0].demand === 18);
    await row.getByRole("button", {name: "Démarrer"}).click();
    await row.getByRole("button", {name: "Arrêter"}).waitFor();
    assert.ok(await demand.isDisabled());
    assert.ok(await page.getByRole("button",{name:"Random",exact:true}).isDisabled());
    assert.ok(await energy.isDisabled());
    assert.ok(await mode.isDisabled());
    assert.ok(await consigne.isEnabled());
    assert.ok(await page.locator("tbody tr").nth(1).getByRole("button", {name: "Démarrer"}).isEnabled());
    await consigne.fill("12");
    await consigne.press("Tab");
    await page.waitForFunction(() => window.entry.rows[0].setpoint === 12);
    await factor.fill("20");
    await factor.press("Tab");
    await page.waitForFunction(() => window.entry.time_factor === 20);
    // Refresh continues while the user is editing; polling must not erase the draft.
    await factor.fill("25");
    await page.evaluate(() => {window.entry.rows[0].actual = 12; window.entry.rows[0].power_kw = 2.76});
    await row.getByText("12,0 A", {exact:true}).waitFor();
    assert.equal(await factor.inputValue(), "25");
    await factor.press("Tab");
    await page.waitForFunction(() => window.entry.time_factor === 25);
    await consigne.fill("7");
    await consigne.press("Tab");
    await page.getByRole("alert").getByText("Consigne refusée").waitFor();
    await page.waitForFunction(() => document.querySelector("charging-station-simulator-panel").shadowRoot.querySelector('input[aria-label="Consigne borne 01 (A)"]').value === "12");
    await row.getByRole("button", {name:"Arrêter"}).click();
    await row.getByRole("button", {name:"Démarrer"}).waitFor();
    assert.ok(await mode.isEnabled());
    await page.getByRole("button", {name:"Exécuter"}).click();
    await page.waitForFunction(() => window.entry.rows.every(c => c.state === "charging"));
    await page.getByRole("button", {name:"Stop",exact:true}).click();
    await page.waitForFunction(() => window.entry.rows.every(c => c.state === "idle"));
    const random = page.getByRole("button",{name:"Random",exact:true});
    const quantity = page.getByRole("spinbutton",{name:"Quantité de bornes aléatoires"});
    await random.waitFor();
    assert.ok(await random.isEnabled());
    await quantity.fill("6");
    await page.waitForTimeout(1700);
    assert.equal(await quantity.inputValue(),"6");
    page.once("dialog", dialog=>dialog.dismiss());
    await random.click();
    assert.equal(await page.locator("tbody tr").count(),20);
    page.once("dialog", dialog=>dialog.accept());
    await random.click();
    await page.waitForFunction(()=>window.entry.rows.length===6);
    await page.waitForFunction(()=>document.querySelector("charging-station-simulator-panel").shadowRoot.querySelectorAll("tbody tr").length===6);
    assert.equal(await demand.inputValue(),"48");
    assert.equal(await energy.inputValue(),"120");
    assert.equal(await quantity.inputValue(),"6");
    assert.equal(await page.locator("tbody tr").first().getByRole("button",{name:"Démarrer"}).isEnabled(),true);
    await page.setViewportSize({width:390,height:844});
    await page.evaluate(() => {document.querySelector("aside").remove();document.querySelector("article").style.marginLeft="0"});
    assert.ok(await page.locator(".scroll").evaluate(el => el.scrollWidth > el.clientWidth));
    assert.deepEqual(errors, []);
    console.log("Dashboard browser test passed (20 stations, desktop/mobile, settings and commands).");
  } finally {
    await browser.close();
  }
})().catch(err => {console.error(err); process.exitCode = 1;});
