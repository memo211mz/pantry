// Node 22, local Chromium, Python env; fixture-only browser acceptance.
import assert from "node:assert/strict";
import fs from "node:fs/promises";
import path from "node:path";
import {spawn} from "node:child_process";
import {setTimeout as wait} from "node:timers/promises";
import {fileURLToPath} from "node:url";
const root=path.dirname(fileURLToPath(import.meta.url));
const [python,out,chrome="C:/Program Files/Google/Chrome/Application/chrome.exe"]=process.argv.slice(2);
assert.ok(python && out,"Supply isolated Python and QA output folder");
const dest=path.resolve(out), port=41981, url="http://127.0.0.1:"+port;
await fs.mkdir(dest,{recursive:true});const profile=await fs.mkdtemp(path.join(dest,"browser-profile-"));
const db=path.join(profile,"fixture.sqlite3");
const env={...process.env,PYTHONDONTWRITEBYTECODE:"1",PYTHONUTF8:"1"};
delete env.PANTRY_DATABASE_URL;delete env.PANTRY_SECRET_KEY;delete env.VERCEL;
let svc,browser,ws,sequence=0,waiting=new Map(),errors=[],checks=0;
const verify=(condition,label)=>{assert.ok(condition,label);checks++;console.log("PASS "+label)};
async function loop(fn,n=50){for(let i=0;i<n;i++){try{const x=await fn();if(x)return x}catch{}await wait(150)}throw Error("Wait timed out")}
const run="import sys; from app import create_app,seed_demo_data,g; a=create_app({'DATABASE':sys.argv[1],'HOSTED':False,'DATABASE_URL':''}); ctx=a.app_context(); ctx.push(); g.db_path=a.config['DATABASE']; seed_demo_data(); ctx.pop(); a.run(host='127.0.0.1',port=41981,debug=False,use_reloader=False)";
function cdp(method,params={}){return new Promise((resolve,reject)=>{const id=++sequence;waiting.set(id,{resolve,reject});ws.send(JSON.stringify({id,method,params}));setTimeout(()=>{if(waiting.delete(id))reject(Error("CDP timeout "+method))},7000).unref()})}
async function evalPage(expression){const r=await cdp("Runtime.evaluate",{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.text);return r.result.value}
const snapshot=()=>evalPage("({path:location.pathname, ready:document.readyState, text:document.body?.innerText||''})");
async function goto(p){await cdp("Page.navigate",{url:url+p});await loop(async()=>{let s=await snapshot();return s.path===p.split("?")[0]&&s.ready==="complete"});}
async function text(){return (await snapshot()).text}
async function set(sel,val){await evalPage("(()=>{const e=document.querySelector("+JSON.stringify(sel)+");if(!e)throw Error('missing field');e.value="+JSON.stringify(val)+";e.dispatchEvent(new Event('input',{bubbles:true}));})()")}
async function click(sel){await evalPage("document.querySelector("+JSON.stringify(sel)+").click()")}
async function size(w,h){await cdp("Emulation.setDeviceMetricsOverride",{width:w,height:h,deviceScaleFactor:1,mobile:false});await wait(160)}
async function photo(name){const r=await cdp("Page.captureScreenshot",{format:"png",captureBeyondViewport:false});await fs.writeFile(path.join(dest,name),Buffer.from(r.data,"base64"))}
try{
  let occupied=false;try{await fetch(url,{signal:AbortSignal.timeout(500)});occupied=true}catch{}assert.ok(!occupied,"Port occupied");
  svc=spawn(python,["-c",run,db],{cwd:root,env,windowsHide:true,stdio:["ignore","ignore","pipe"]});svc.stderr.on("data",()=>{});
  await loop(async()=>{if(svc.exitCode!==null)throw Error("Python exited");return (await fetch(url)).ok});
  browser=spawn(chrome,["--headless=new","--disable-sync","--disable-extensions","--no-first-run","--disable-background-networking","--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1","--remote-debugging-port=0","--user-data-dir="+profile,"about:blank"],{windowsHide:true,stdio:"ignore"});
  const dev=await loop(async()=> (await fs.readFile(path.join(profile,"DevToolsActivePort"),"utf8")).split(/\r?\n/)[0]);
  const targets=await fetch("http://127.0.0.1:"+dev+"/json").then(r=>r.json());
  ws=new WebSocket(targets.find(t=>t.type==="page").webSocketDebuggerUrl);
  await new Promise((resolve,reject)=>{ws.onopen=resolve;ws.onerror=reject});
  ws.onmessage=ev=>{const m=JSON.parse(ev.data);if(m.id){const w=waiting.get(m.id);if(w){waiting.delete(m.id);m.error?w.reject(Error(m.error.message)):w.resolve(m.result)}}else if(m.method==="Runtime.exceptionThrown"){errors.push(m.params.exceptionDetails.text)}else if(m.method==="Log.entryAdded"&&m.params.entry.level==="error"&&!m.params.entry.text.includes("favicon")){errors.push({text:m.params.entry.text,url:m.params.entry.url})}};
  await cdp("Page.enable");await cdp("Runtime.enable");await cdp("Log.enable");await size(1440,1000);await goto("/");
  verify((await text()).includes("Your kitchen, at a glance."),"dashboard rendered");
  verify(await evalPage("document.querySelectorAll('.list-row').length===13"),"13 fictional inventory items");await photo("desktop-inventory.png");
  await click(".topbar a");await loop(async()=> (await snapshot()).path==="/items/new");
  await set("input[name=name]","Fixture cranberries");await set("input[name=quantity]","1");await set("input[name=minimum_quantity]","2");await click("form.item-form button[type=submit]");
  await loop(async()=> (await snapshot()).path==="/"&&(await text()).includes("Fixture cranberries"));
  verify(await evalPage("Array.from(document.querySelectorAll('.list-row')).some(x=>x.innerText.includes('Fixture cranberries'))"),"added fictional item through UI");
  await evalPage("Array.from(document.querySelectorAll('.list-row')).find(x=>x.innerText.includes('Fixture cranberries')).querySelector('button[value=\"1\"]').click()");
  await loop(async()=>await evalPage("Array.from(document.querySelectorAll('.list-row')).find(x=>x.innerText.includes('Fixture cranberries'))?.querySelector('.quantity-control strong').innerText==='2'"));
  verify(true,"quantity adjustment submitted and shown");await goto("/shopping");verify((await text()).includes("Fixture cranberries"),"shopping list follows inventory");
  await evalPage("(()=>{let row=[...document.querySelectorAll('.shopping-item')].find(x=>x.innerText.includes('Fixture cranberries'));row.querySelector('input[name=purchased]').value='4';row.querySelector('button').click()})()");
  await loop(async()=>await evalPage("!Array.from(document.querySelectorAll('.shopping-item')).some(x=>x.innerText.includes('Fixture cranberries'))"));
  verify(true,"actual bought quantity clears low-stock state");
  await goto("/?q=Fixture+cranberries");verify(await evalPage("document.querySelectorAll('.list-row').length===1 && document.querySelector('.quantity-control strong').innerText==='6'"),"search and quantity verified");
  await goto("/meals");verify((await text()).includes("3/3 names matched"),"meal matches based on stock");await photo("desktop-meals.png");await click(".recipe-details summary");verify(await evalPage("document.querySelector('details.recipe-details').open"),"recipe method expands");
  await goto("/use-first");verify((await text()).includes("Review past dates")&&(await text()).includes("Greek yogurt"),"date reminder separates past dates");
  await goto("/import");const csv=path.join(dest,"fictional-import.csv");await fs.writeFile(csv,"Name,Category,Quantity,Unit,Minimum quantity,Expires on,Location,Notes\nFixture lentils,Grains,300,g,100,,Pantry,\n");
  const doc=await cdp("DOM.getDocument");const fid=await cdp("DOM.querySelector",{nodeId:doc.root.nodeId,selector:"input[type=file]"});await cdp("DOM.setFileInputFiles",{nodeId:fid.nodeId,files:[csv]});await click("form.item-form button");await loop(async()=> (await snapshot()).path==="/"&&(await text()).includes("Fixture lentils"));
  verify(true,"actual file import submitted");
  verify(await evalPage("fetch('/export').then(r=>r.text()).then(t=>t.includes('Fixture lentils'))"),"CSV export contains imported item");
  verify(await evalPage("fetch('/shopping.txt').then(r=>r.text()).then(t=>t.includes('Pantry shopping list'))"),"downloadable shopping list responds");
  for(const w of [360,390,768,1024,1440]){await size(w,900);for(const p of ["/","/shopping","/meals","/use-first","/import","/items/new"]){await goto(p);verify(await evalPage("document.documentElement.scrollWidth<=window.innerWidth+1"),"no horizontal overflow "+w+" "+p);if(w===390&&p==="/")await photo("mobile-inventory.png");if(w===390&&p==="/meals")await photo("mobile-meals.png")}}
  if(errors.length)console.log("BROWSER_ERRORS "+JSON.stringify(errors));verify(errors.length===0,"no browser exceptions or error console entries");await fs.writeFile(path.join(dest,"BROWSER-QA.json"),JSON.stringify({passed:checks,errors,viewportWidths:[360,390,768,1024,1440],pages:6,mode:"fictional isolated Chromium and SQLite",database:db,profile},null,2));console.log("BROWSER_QA_OK "+checks);
} finally { if(ws)ws.close();if(browser&&!browser.killed)browser.kill();if(svc&&!svc.killed)svc.kill(); }
