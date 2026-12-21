// Browser smoke/regression test for the actual custom element with a fake HA WebSocket.
// Run: npm install --no-save playwright && npx playwright install chromium
//      node tests/test_dashboard_frontend.cjs
const assert = require("node:assert/strict");
const path = require("node:path");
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
    await page.setContent('<style>body{margin:0}aside{width:252px;position:fixed;inset:0 auto 0 0}article{margin-left:252px}</style><aside>Home Assistant</aside><article><charging-station-simulator-panel></charging-station-simulator-panel></article>');
    await page.addScriptTag({path: path.resolve(__dirname, "../custom_components/charging_station_simulator/frontend/panel.js")});
    await page.evaluate(() => {
      const rows = Array.from({length: 20}, (_, i) => ({
        id: i + 1, name: String(i + 1).padStart(2, "0"), mode: "tri",
        demand: 16, setpoint: 16, actual: 0, target: 10, remaining: 10,
        delivered: 0, state: "idle", hardware_min: 6, hardware_max: 32,
        configuration_locked: false, can_start: true, can_stop: false,
        currents: {l1:0,l2:0,l3:0}, power_kw: 0
      }));
      const entry = {id:"test",name:"Parking simulé",rows,time_factor:10,
        totals:{l1:0,l2:0,l3:0},limits:{l1:100,l2:100,l3:100},tripped:false,power_kw:0};
      window.commands = [];
      window.entry = entry;
      document.querySelector("charging-station-simulator-panel").hass = {
        callWS: async msg => {
          if (msg.type.endsWith("/dashboard")) return structuredClone([entry]);
          window.commands.push(msg);
          if (msg.action === "time_factor") entry.time_factor = msg.time_factor;
          const selected = rows.filter(c => msg.charger === undefined || c.id === msg.charger);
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
    });
    await page.getByText("Parking simulé").waitFor();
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
    await page.setViewportSize({width:390,height:844});
    await page.evaluate(() => {document.querySelector("aside").remove();document.querySelector("article").style.marginLeft="0"});
    assert.ok(await page.locator(".scroll").evaluate(el => el.scrollWidth > el.clientWidth));
    assert.deepEqual(errors, []);
    console.log("Dashboard browser test passed (20 stations, desktop/mobile, settings and commands).");
  } finally {
    await browser.close();
  }
})().catch(err => {console.error(err); process.exitCode = 1;});
