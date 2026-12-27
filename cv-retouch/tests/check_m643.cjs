const { chromium } = require("playwright-core");
const { pathToFileURL, fileURLToPath } = require("node:url");
const fs = require("node:fs");
const assert = require("node:assert/strict");
(async function check() {
  const browser = await chromium.launch({channel:"msedge", headless:true});
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    page.setDefaultTimeout(8000);
    await page.goto(pathToFileURL(process.argv[2]).href);
    const active = page.locator("article:visible");
    assert.equal(await active.count(),48);
    for (const url of await page.locator("a,img").evaluateAll(els => els.map(e=>e.href || e.src))) {
      assert(fs.existsSync(fileURLToPath(url)),url);
    }
    await page.selectOption('select[name=group]', 'selected');
    assert.equal(await active.count(),4);
    await page.selectOption('select[name=state]', 'candidate');
    assert.equal(await active.count(),2);
    const first = active.first();
    await first.locator("img").first().evaluate(img=>img.decode());
    const note = first.locator('textarea');
    await note.fill("temporary test");
    const [download] = await Promise.all([page.waitForEvent('download'),page.click('#save')]);
    const file = await download.path();
    const payload = JSON.parse(fs.readFileSync(file,'utf8'));
    assert.equal(payload.labels.length,48);
    assert(payload.labels.every(row => row.decision === null));
    await note.fill("");
    await page.setInputFiles('#load', {name:"test.json", mimeType:"application/json",buffer:fs.readFileSync(file)});
    await page.waitForFunction(()=> document.querySelector('article:not([hidden]) textarea').value==="temporary test");
    await page.setViewportSize({width:390,height:780});
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    assert.deepEqual(errors,[]);
    console.log("48 cards, links, filters, blank ratings, export + re-import and mobile width passed");
  } finally {
    await browser.close();
  }
})().catch(e=>{console.error(e);process.exitCode=1});
