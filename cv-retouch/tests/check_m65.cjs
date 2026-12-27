// Exercise the generated M6.5 gallery over file://, without saving ratings.
const { chromium } = require("playwright-core");
const { pathToFileURL, fileURLToPath } = require("node:url");
const fs = require("node:fs");
const assert = require("node:assert/strict");

(async function check() {
  const browser = await chromium.launch({channel:"msedge", headless:true});
  try {
    const page = await browser.newPage({viewport:{width:1440,height:970}});
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    page.setDefaultTimeout(10000);
    await page.goto(pathToFileURL(process.argv[2]).href);
    const gallery = page.locator("#gallery button:visible");
    const select = (name, value) => page.selectOption("#"+name, value);
    const decoded = async (name, target) => {
      const img = page.locator("#"+name);
      assert((await img.getAttribute("src")).endsWith(target), target);
      await img.evaluate(i => i.decode());
    };
    const exportNotes = async () => {
      const [file] = await Promise.all([page.waitForEvent("download"), page.click("#save")]);
      return JSON.parse(fs.readFileSync(await file.path(), "utf8"));
    };
    const importNotes = data => page.setInputFiles("#load", {
      name:"test.json", mimeType:"application/json", buffer:Buffer.from(JSON.stringify(data))
    });
    const records = JSON.parse(await page.textContent("#records"));
    assert.equal(records.length,48);
    assert.equal(await gallery.count(),48);
    for (const row of records) {
      const names = ["subjects"];
      if (row.state==="candidate") {
        names.push("original","maps","light","balanced","strong",
                   "portrait_light","portrait_balanced","portrait_strong");
        assert(fs.existsSync(fileURLToPath(new URL(row.previous,page.url()))));
      }
      for (const name of names) {
        const url = new URL(row.root+name+".png",page.url());
        assert(fs.existsSync(fileURLToPath(url)),url.href);
      }
    }
    const blank = await exportNotes();
    assert.equal(blank.labels.length,48);
    assert(blank.labels.every(v=>!v.note && !v.decision && !v.preference &&
           Object.values(v.rating).every(val=>val===null)));
    await select("state","candidate");
    assert.equal(await gallery.count(),22);
    await page.click('[data-round="029-skin29"]');
    await decoded("original","/original.png");
    await decoded("candidate","/balanced.png");
    if (process.argv[3]) await page.screenshot({path:process.argv[3]});
    await page.locator("#split").press("End");
    assert.equal(await page.locator("#stage").evaluate(s=>s.style.getPropertyValue("--cut")),"100%");
    await select("base","previous");
    await decoded("original","comparison/029-skin29.png");
    assert(await page.isVisible("#priorMetrics"));
    await page.click("#mode-pair");
    assert((await page.textContent("#hint")).includes("M6.4.3"));
    await page.click("#mode-map");
    await decoded("original","/maps.png");
    assert(await page.isHidden("#candidate"));
    await page.click("#level-strong");
    await decoded("candidate","/strong.png");
    await decoded("original","comparison/029-skin29.png");
    await page.click("#zoom");
    await page.waitForFunction(()=>document.querySelector("#original").clientWidth===
                                  document.querySelector("#original").naturalWidth);
    await page.click("#zoom");
    await select("state","spot");
    assert.equal(await gallery.count(),1);
    await decoded("spotBefore","041-skin41/result/original.png");
    await decoded("spotAfter","041-skin41/result/strong.png");
    assert(await page.isVisible("#detail"));
    if (process.argv[4]) await page.locator("#detail").screenshot({path:process.argv[4]});
    await select("state","candidate");
    await select("group","selected");
    assert.equal(await gallery.count(),2);
    assert(await page.isHidden("#detail"));
    await select("base","original");
    await decoded("original","046-skin46/result/original.png");
    await select("rating","weak");
    await page.click("#level-light");
    assert.equal(await page.inputValue("#rating"),"");
    await select("rating","natural");
    await select("preference","light");
    await page.fill("#note","temporary browser test");
    assert((await page.getAttribute("#full","href")).endsWith("portrait_light.png"));
    await select("state","skip");
    assert.equal(await gallery.count(),2);
    assert(await page.isHidden("#numbers"));
    assert(await page.isHidden("#baseLabel"));
    await decoded("original","/subjects.png");
    await select("decision","uncertain");
    const notes = await exportNotes();
    assert.equal(notes.labels.filter(r=>r.decision==="uncertain").length,1);
    const proof = notes.labels.find(r=>r.round==="046-skin46");
    assert.deepEqual(proof.rating,{light:"natural",balanced:null,strong:"weak"});
    await page.reload();
    await importNotes(notes);
    await page.waitForFunction(()=>document.querySelector("#progress").textContent.includes("2 / 48"));
    await page.click('[data-round="046-skin46"]');
    assert.equal(await page.inputValue("#note"),"temporary browser test");
    assert.equal(await page.inputValue("#preference"),"light");
    proof.input_sha256 = "wrong";
    const alert = page.waitForEvent("dialog");
    const attempt = importNotes(notes);
    const dialog = await alert;
    assert.equal(dialog.type(),"alert");
    await dialog.accept();
    await attempt;
    assert.equal(await page.inputValue("#note"),"temporary browser test");
    await page.setViewportSize({width:390,height:780});
    await page.click("#mode-pair");
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    assert.deepEqual(errors,[]);
    console.log("48 records, assets, filters, zoom, wipe, M6.4.3, maps, ratings, import safeguards and mobile width passed");
  } finally {
    await browser.close();
  }
})().catch(e=>{console.error(e);process.exitCode=1});
