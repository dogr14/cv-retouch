// Exercise the 48 real trials in an isolated browser. Downloads stay temporary.
const {chromium} = require("playwright-core");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {execFileSync} = require("node:child_process");
const {pathToFileURL,fileURLToPath} = require("node:url");

(async()=>{
  const job=path.resolve(process.argv[2]);
  const browser=await chromium.launch({channel:"msedge",headless:true});
  try{
    const p=await browser.newPage({viewport:{width:1480,height:960}});
    const errors=[];
    p.on("pageerror",e=>errors.push(e.message));
    p.setDefaultTimeout(9000);
    const url=pathToFileURL(path.join(job,"work","review.html")).href;
    const cards=p.locator("#gallery button:visible");
    const select=(id,value)=>p.selectOption("#"+id,value);
    const decode=async(id,end)=>{
      assert((await p.getAttribute("#"+id,"src")).endsWith(end));
      await p.locator("#"+id).evaluate(img=>img.decode());
    };
    const download=async()=>{
      const [file]=await Promise.all([p.waitForEvent("download"),p.click("#save")]);
      const filename=await file.path();
      const measured=JSON.parse(execFileSync("local/env/.venv/Scripts/python.exe",
        ["-I","-B","-X","utf8","examples/feedback_m651.py",job,"--labels",filename],{encoding:"utf8"}));
      return {file:JSON.parse(fs.readFileSync(filename,"utf8")),measured};
    };
    const upload=data=>p.setInputFiles("#load",{name:"fixture.json",mimeType:"application/json",
                                               buffer:Buffer.from(JSON.stringify(data))});
    await p.goto(url);
    const {rows,prefix=""}=JSON.parse(await p.textContent("#records"));
    const enhanced=!!prefix;
    if(enhanced){
      assert.equal(await p.inputValue("#state"),"spot");
      await select("state","");
    }
    assert.equal(await cards.count(),48);
    for(const r of rows){
      const assets=[r.root+"subjects.png"];
      if(r.state==="candidate"){
        assets.push(r.root+"original.png",r.root+"maps.png");
        for(const level of ["light","balanced","strong"]){
          assets.push(r.root+level+".png",r.root+"portrait_"+level+".png",prefix+"paired/"+r.round+"-"+level+".png");
          if(enhanced)for(const point of r.points)if(!point.applied)assets.push(point.preview[level].src);
        }
      }
      for(const asset of assets)assert(fs.existsSync(fileURLToPath(new URL(asset,url))),asset);
    }
    const blank=await download();
    assert.equal(blank.measured.unique_sources,0);
    assert.equal(blank.measured.default,"balanced");
    assert(blank.file.labels.every(x=>!x.note&&!x.preference&&!x.decision&&
      !x.spots.some(Boolean)&&!Object.values(x.rating).some(Boolean)));
    await select("state","candidate");
    assert.equal(await cards.count(),22);
    await p.click('[data-round="002-skin2"]');
    await select("base","previous");
    await decode("original","paired/002-skin2-balanced.png");
    await p.click("#level-strong");
    await decode("original","paired/002-skin2-strong.png");
    await decode("candidate","/strong.png");
    await p.focus("#hold");await p.keyboard.down("Space");
    assert(await p.isHidden("#candidate"));
    await p.keyboard.up("Space");
    assert(await p.isVisible("#candidate"));
    await p.locator("#split").press("End");
    assert.equal(await p.locator("#stage").evaluate(el=>el.style.getPropertyValue("--cut")),"100%");
    await p.locator("#split").press("Home");
    await p.click("#mode-pair");
    assert((await p.textContent("#hint")).includes("M6.5 加强"));
    await p.click("#level-balanced");
    await select("state","spot");
    const flagged=rows.filter(r=>r.points.length);
    assert.equal(await cards.count(),flagged.length);
    let seen=0;
    for(const r of flagged){
      await p.click('[data-round="'+r.round+'"]');
      await p.click("#locate");
      await decode("original","/maps.png");
      assert(await p.isVisible("#pin"));
      for(let i=0;i<r.points.length;i++){
        if(i)await p.click("#spotNext");
        assert.equal(await p.inputValue("#mark"),"");
        await decode("spotBefore","/original.png");
        await decode("spotAfter","/balanced.png");
        if(enhanced&&!r.points[i].applied){
          for(const level of ["light","strong","balanced"]){
            await p.click("#level-"+level);
            await decode("trialImage",r.points[i].preview[level].src);
            await decode("trialBase","/"+level+".png");
          }
          await p.focus("#localHold");await p.keyboard.down("Space");
          assert(await p.isHidden("#trialImage"));
          assert(await p.isVisible("#trialBase"));
          await p.keyboard.up("Space");
          assert(await p.isVisible("#trialImage"));
          if(r.points[i].preview.balanced.runs?.length){
            await p.click("#showArea");
            assert(await p.isVisible("#coverage"));
            assert(await p.locator("#coverage").evaluate(c=>c.getContext("2d").getImageData(0,0,136,136).data.some(Boolean)));
            await p.click("#showArea");
            assert(await p.isHidden("#coverage"));
          }
          assert.equal(await p.inputValue("#mark"),"");
        }
        if(!i)await select("mark","keep");
        if(process.argv[3])await p.evaluate(enhanced=>{
          let collection=document.getElementById("collected");
          if(!collection){
            collection=document.createElement("div");collection.id="collected";
            collection.style.cssText=enhanced?"display:grid;grid-template-columns:repeat(3,426px);width:1278px":
              "display:grid;grid-template-columns:repeat(4,290px);width:1160px";
            document.body.append(collection);
          }
          const el=document.createElement("div");
          el.style.cssText="display:flex;flex-wrap:wrap;gap:4px;padding:4px";
          const title=document.createElement("small");title.style.width="100%";
          title.textContent=document.querySelector("#name").textContent+" · "+document.querySelector("#spotIndex").textContent;
          el.append(title);
          for(const f of document.querySelectorAll("#detail figure:not([hidden])")){
            const copy=f.cloneNode(true);
            copy.querySelector("#trialBase")?.remove();
            copy.querySelector("canvas")?.remove();
            copy.removeAttribute("id");
            for(const node of copy.querySelectorAll("[id]"))node.removeAttribute("id");
            copy.style.setProperty("--ring",document.querySelector("#detail").style.getPropertyValue("--ring"));
            el.append(copy);
          }
          collection.append(el);
        },enhanced);
        seen++;
      }
    }
    assert.equal(seen,blank.measured.spots.unrated);
    if(process.argv[3]){
      await p.locator("#collected").screenshot({path:process.argv[3]});
      await p.locator("#collected").evaluate(el=>el.remove());
    }
    await p.click('[data-round="029-skin29"]');
    await p.click("#locate");await decode("original","/maps.png");
    await p.click("#zoom");
    await p.waitForFunction(()=>document.querySelector("#original").clientWidth===document.querySelector("#original").naturalWidth);
    await p.click("#zoom");
    await p.click("#level-light");await select("rating","natural");
    await p.click("#level-strong");assert.equal(await p.inputValue("#rating"),"");
    await select("preference","light");await p.fill("#note","roundtrip test");
    await select("group","selected");
    assert(await p.isVisible("#empty"));
    await select("state","skip");
    assert.equal(await cards.count(),2);
    assert(await p.isHidden("#detail"));
    assert(await p.isHidden("#numbers"));
    await select("decision","uncertain");
    const {file,measured}=await download();
    assert.equal(measured.spots.keep,flagged.length);
    assert.equal(measured.unique_sources,1);
    assert.equal(measured.status,"insufficient");
    await p.reload();await upload(file);
    await p.waitForFunction(()=>document.querySelector("#progress").textContent!=="已标注 0 / 48");
    await p.click('[data-round="029-skin29"]');
    assert.equal(await p.inputValue("#note"),"roundtrip test");
    assert.equal(await p.inputValue("#mark"),"keep");
    file.labels.find(r=>r.spots.length).spots.pop();
    const event=p.waitForEvent("dialog"), attempt=upload(file);
    const dialog=await event;
    assert.equal(dialog.type(),"alert");await dialog.accept();await attempt;
    assert.equal(await p.inputValue("#note"),"roundtrip test");
    await p.setViewportSize({width:390,height:780});
    await p.click("#mode-pair");
    assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    if(enhanced){
      await p.click("#nextPoint");
      assert.equal(await p.inputValue("#mark"),"");
      assert(await p.isVisible("#trial"));
      await p.setViewportSize({width:1280,height:900});
      await p.reload();
      const candidates=blank.file.labels.filter(x=>x.state==="candidate");
      for(const x of candidates.slice(0,8))x.preference="light";
      await upload(blank.file);
      await p.waitForSelector('#voteStatus[data-status="recommended"]');
      const {measured:result}=await download();
      assert.equal(result.unique_sources,8);
      assert.equal(result.status,"recommended");
      assert.equal(result.default,"light");
      assert.equal(await p.getAttribute("#level-balanced","aria-pressed"),"true");
      await p.click("#tryLevel");
      assert.equal(await p.getAttribute("#level-light","aria-pressed"),"true");
      assert.equal(await p.inputValue("#rating"),"");
      assert.equal(await p.inputValue("#mark"),"");
      await p.reload();
      for(const x of candidates.slice(0,4))x.preference="original";
      await upload(blank.file);
      await p.waitForSelector('#voteStatus[data-status="inconclusive"]');
      const mixed=(await download()).measured;
      assert.equal(mixed.status,"inconclusive");
      assert.equal(mixed.votes.original,4);
      assert(await p.isHidden("#tryLevel"));
      const dedup=await p.evaluate(v=>summarize([...v,v[0],{...v[0],preference:"none"}],8),candidates);
      assert.equal(dedup.n,8);
      assert.equal(dedup.conflicts,1);
      assert.equal(dedup.votes.original,3);
    }
    assert.deepEqual(errors,[]);
    console.log("48 records, all assets, matched versions, zoom, "+seen+" points, mobile, label roundtrip and CLI validation passed");
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
