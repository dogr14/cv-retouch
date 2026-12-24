const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:960}});
  page.setDefaultTimeout(20000);
  const errors=[];
  page.on('pageerror',e=>{console.log(e.message);errors.push(e.message);});
  const [source,target]=process.argv.slice(2);
  for(const url of [source,target])assert.match(url,/^http:\/\/127\.0\.0\.1:\d+\/p\/[0-9a-f]{32}\/$/);
  await page.route('**/api/agent-links',route=>route.fulfill({json:{}}));
  await page.goto(source);
  await page.waitForFunction(()=>assets&&!busy&&!refining);
  const sha=await page.evaluate(()=>item.sha256);
  await page.locator('[aria-label^="管理照片工程"]').click();
  const event=page.waitForEvent('download');
  await page.getByRole('button',{name:'导出工程包',exact:true}).click();
  const download=await event;
  assert(download.suggestedFilename().endsWith('.cvproj'));
  const path=await download.path();
  await page.goto(target);
  await page.waitForSelector('.emptyStart');
  await page.locator('#projects').click();
  const chooser=page.waitForEvent('filechooser');
  await page.getByRole('button',{name:'导入工程包',exact:true}).click();
  await (await chooser).setFiles({name:'test.cvproj',mimeType:'application/octet-stream',
       buffer:require('node:fs').readFileSync(path)});
  await page.waitForFunction(()=>assets&&!busy&&!refining);
  assert.equal(await page.evaluate(()=>item.sha256),sha);
  assert.equal(await page.evaluate(()=>assets.pipeline.layers.length),1);
  await page.reload();
  await page.waitForFunction(()=>assets&&!busy&&!refining);
  assert.equal(await page.evaluate(()=>assets.pipeline.revision),1);
  assert.deepEqual(errors,[]);
  console.log('Edge download, import, layers and reload OK');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
