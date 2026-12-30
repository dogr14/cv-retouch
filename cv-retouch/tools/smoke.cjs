const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");

async function check(url, image) {
  const browser = await chromium.launch({channel: "msedge", headless: true});
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("response", r => {
      if (r.status() >= 400 && r.url().includes("/api/")) errors.push([r.status(), r.url()]);
    });
    await page.goto(url);
    const [picker] = await Promise.all([
      page.waitForEvent("filechooser"),
      page.locator("#portraitOpen").click()
    ]);
    await picker.setFiles(image);
    await page.locator("#portraitDesk[open] #ptStart:enabled").waitFor();
    assert.equal(await page.locator("#ptPhoto option").count(), 1);
    assert.deepEqual(errors, []);
    console.log("PASS Edge import and portrait controls");
  } finally {
    await browser.close();
  }
}

check(...process.argv.slice(2)).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
