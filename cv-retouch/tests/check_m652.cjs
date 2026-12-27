// Export only to a disposable browser context. Real photographs are plan-only.
const {chromium}=require("playwright-core");
const assert=require("node:assert/strict");
const {execFileSync}=require("node:child_process");
const {pathToFileURL,fileURLToPath}=require("node:url");
const fs=require("node:fs");
const path=require("node:path");

(async()=>{
  const job=path.resolve(process.argv[2]),work=path.join(job,"work");
  const url=pathToFileURL(path.join(work,"review.html")).href;
  const browser=await chromium.launch({channel:"msedge",headless:true});
  try{
    const p=await browser.newPage({viewport:{width:1440,height:930}});
    p.setDefaultTimeout(7500);
    const errors=[];
    p.on("pageerror",err=>errors.push(err.message));
    const decode=async id=>p.locator("#"+id).evaluate(img=>img.decode());
    const mark=v=>p.click('#actions [data-mark="'+v+'"]');
    const file=async selector=>{
      const [d]=await Promise.all([p.waitForEvent("download"),p.click(selector)]);
      const temp=await d.path();
      return {path:temp,body:JSON.parse(fs.readFileSync(temp,"utf8"))};
    };
    const upload=body=>p.setInputFiles("#load",{name:"test.json",mimeType:"application/json",
        buffer:Buffer.from(JSON.stringify(body))});
    const plan=filename=>JSON.parse(execFileSync("local/env/.venv/Scripts/python.exe",
      ["-I","-B","-X","utf8","examples/select_m652.py",job,"--labels",filename,"--plan-only"],
      {encoding:"utf8",stdio:"pipe"}));
    await p.goto(url);
    const {faces,blank}=JSON.parse(await p.textContent("#payload"));
    assert.equal(faces.length,5);
    assert.equal(blank.length,48);
    assert(blank.every(r=>!r.preference&&!r.note&&!r.spots.some(Boolean)));
    assert(fs.existsSync(path.join(work,"apply.cmd")));
    let count=0;
    for(const f of faces){
      await p.click('[data-round="'+f.round+'"]');
      assert.equal(await p.locator("#picker button").count(),f.points.length);
      for(let i=0;i<f.points.length;i++){
        await p.locator("#picker button").nth(i).click();
        for(const k of ["light","strong","balanced"]){
          await p.click('[data-level="'+k+'"]');
          await decode("before");await decode("after");
          assert.equal(await p.getAttribute("#after","src"),f.points[i].preview[k].src);
          assert.equal(await p.getAttribute("#face","src"),f.root+k+".png");
        }
        count++;
      }
    }
    assert.equal(count,12);
    await p.click("#pins");assert(await p.isHidden("#markers"));await p.click("#pins");
    await p.focus("#hold");await p.keyboard.down("Space");assert(await p.isHidden("#after"));
    await p.keyboard.up("Space");assert(await p.isVisible("#after"));
    await p.click("#area");
    assert(await p.locator("#coverage").evaluate(c=>c.getContext("2d").getImageData(0,0,256,256).data.some(Boolean)));
    await p.click("#area");
    await p.click("#order");
    assert(await p.isDisabled("#export"));await p.click("#close");
    await p.click('[data-round="025-skin25"]');await mark("soften");
    assert((await p.textContent("#summary")).includes("3 张试修图"));
    await mark("soften");assert((await p.textContent("#summary")).includes("0 张试修图"));
    await mark("soften");await p.selectOption("#output","original");
    assert((await p.textContent("#message")).includes("整张跳过"));
    await p.click("#next");
    assert.equal(await p.textContent("#name"),"DSC_2692.png");
    await mark("uncertain");
    await p.click('[data-round="029-skin29"]');
    await mark("soften");await p.click("#next");await mark("keep");await p.click("#next");await mark("soften");
    await p.selectOption("#output","light");
    await p.click('[data-level="strong"]');
    assert.equal(await p.inputValue("#output"),"light");
    assert((await p.textContent("#summary")).includes("1 张试修图"));
    const draft=await file("#draft");
    assert.throws(()=>plan(draft.path));
    await p.reload();await upload(draft.body);
    await p.waitForFunction(()=>document.querySelector("#summary").textContent.includes("2 处待淡化"));
    await p.click("#check");
    assert.equal(await p.locator("#items li").count(),1);
    const selection=await file("#export");
    const items=[{round:"029-skin29",points:[1,3],levels:["light"]}];
    assert.deepEqual(selection.body.selection.items,items);
    assert.deepEqual(plan(selection.path),items);
    await p.click("#close");
    await p.reload();await upload(selection.body);
    await p.waitForFunction(()=>document.querySelector("#summary").textContent.includes("1 张试修图"));
    const legacy={version:"M6.5.1",labels:selection.body.labels};
    await upload(legacy);
    await p.waitForFunction(()=>document.querySelector("#load").value==="");
    selection.body.selection.audit_sha256="stale";
    const event=p.waitForEvent("dialog"),pending=upload(selection.body);
    const alert=await event;assert.equal(alert.type(),"alert");await alert.accept();await pending;
    assert((await p.textContent("#summary")).includes("1 张试修图"));
    await p.setViewportSize({width:390,height:780});
    await p.click('[data-round="029-skin29"]');
    assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    if(process.argv[3]){
      await p.goto(pathToFileURL(process.argv[3]).href);
      assert.equal(await p.locator("article").count(),12);
      for(const url of await p.locator("img,a").evaluateAll(els=>els.map(el=>el.src||el.href)))
        assert(fs.existsSync(fileURLToPath(url)));
      await p.locator("img").first().evaluate(img=>img.decode());
      assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    }
    assert.deepEqual(errors,[]);
    console.log("12 spots at 3 levels, blank, veto, undo, draft, import, stale rejection, exact plan via Python and mobile passed");
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
