"use strict";
const test=require("node:test"), assert=require("node:assert/strict");
const fs=require("node:fs"), path=require("node:path"), os=require("node:os"), vm=require("node:vm");
const {EventEmitter}=require("node:events");
const {placement,readState,saveState}=require("./window-state");
const {DesktopChat}=require("./backend");
const {Element,controllerDOM}=require("./renderer-test.cjs");
const read=p=>fs.readFileSync(path.join(__dirname,p),"utf8");
const primary={workArea:{x:0,y:0,width:1600,height:900}};
const left={workArea:{x:-1280,y:40,width:1280,height:730}};

test("normal bounds follow current displays in DIPs, including negative origins",()=>{
  const place=saved=>placement([primary,left],primary,saved);
  assert.deepEqual(place().bounds,{x:160,y:50,width:1280,height:800,minWidth:620,minHeight:440});
  assert.deepEqual(place({x:-1500,y:15,width:1100,height:900,maximized:true}),
    {bounds:{x:-1280,y:40,width:1100,height:730,minWidth:620,minHeight:440},maximized:true});
  assert.equal(place({x:5000,y:5000,width:1000,height:640}).bounds.x,300);
  assert.deepEqual(place({x:"bad",y:0,width:1,height:1}),place());
  const small={workArea:{x:80,y:88,width:480,height:300}};
  assert.deepEqual(placement([small],small).bounds,{x:80,y:88,width:480,height:300,minWidth:480,minHeight:300});
});

test("bounds persistence recovers from corruption and ignores oversized files",t=>{
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),"jarvis-window-"));t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  assert.equal(readState(dir),undefined);
  const value={x:50,y:80,width:960,height:720};
  saveState(dir,value,true);assert.deepEqual(readState(dir),{...value,maximized:true});
  for(const s of ["{bad-json"," ".repeat(520)]) {
    fs.writeFileSync(path.join(dir,"window-state.json"),s);
    assert.equal(readState(dir),undefined);
  }
});

test("dashboard uses local allowlisted assets, one composer and accessible fallbacks",()=>{
  const html=read("renderer/index.html"),layout=read("renderer/hud.css"),theme=read("renderer/themes/aurora-hud.css");
  assert.match(html,/connect-src 'none'/);assert.match(html,/<textarea id="prompt"/);
  const ids=[...html.matchAll(/\bid="([^"]+)"/g)].map(m=>m[1]);assert.equal(new Set(ids).size,ids.length);
  for(const [,asset] of html.matchAll(/(?:src|href)="([^"]+)"/g)) {
    assert.match(asset,/^[\w/-]+\.(css|js)$/);assert.ok(fs.statSync(path.join(__dirname,"renderer",asset)).isFile());
    if(asset!=="hud.js" && asset!=="hud.css") assert.ok(read("windows/build.py").includes('"renderer/'+asset+'"'));
  }
  for (const token of ["bg-primary","accent-primary","text-primary","border-color","panel-radius","glow-strength"]) assert.ok(theme.includes("--jarvis-"+token));
  assert.match(theme,/prefers-reduced-motion:reduce/);assert.match(theme,/forced-colors:active/);assert.match(layout,/max-width:680px/);
  assert.match(layout,/scrollbar-gutter:stable/);assert.match(layout,/background:Canvas/);
  assert.match(read("renderer/themes/LICENSE-Aurora.txt"),/fls-dev/);
});

test("theme registry falls back to packaged Aurora and reports missing assets without IPC",()=>{
  const nodes=new Map(),get=id=>{if(!nodes.has(id))nodes.set(id,{dataset:{},addEventListener(){}});return nodes.get(id);};
  const link=get("theme");let href="themes/aurora-hud.css";
  Object.assign(link,{getAttribute:()=>href,setAttribute:(_,v)=>href=v,sheet:{}});
  const ctx={document:{getElementById:get,documentElement:{dataset:{theme:"untrusted"}},body:{dataset:{}},querySelectorAll:()=>[]}};
  vm.runInNewContext(read("renderer/dashboard.js")+';Dashboard.selectTheme("https://example.invalid/evil.css");',ctx);
  assert.equal(href,"themes/aurora-hud.css");assert.equal(get("theme-name").textContent,"Aurora HUD");
  link.sheet=null;vm.runInNewContext('Dashboard.selectTheme("aurora-hud")',ctx);assert.equal(get("theme-name").textContent,"System fallback");
});

test("keyboard submits one turn, manual scroll wins, interrupted text survives",async()=>{
  const nodes=new Map(),get=id=>{if(!nodes.has(id))nodes.set(id,new Element());return nodes.get(id);};
  let emit,sends=0;
  const ctx=controllerDOM(get),raf=[];ctx.requestAnimationFrame=cb=>raf.push(cb);
  ctx.window={jarvis:{onMessage:cb=>emit=cb,sendMessage:async()=>{sends++;return true;}}};
  vm.runInNewContext(read("renderer/hud.js"),ctx);
  assert.equal(get("submit").disabled,true);
  emit({type:"status",text:"Connected"});
  get("chat").requestSubmit=()=>get("chat").onsubmit({preventDefault(){}});
  const press=(key,ctrlKey,repeat=false)=>get("prompt").onkeydown({key,ctrlKey,repeat,preventDefault(){}});
  get("prompt").value="sample";press("Enter",false);press("Enter",true,true);assert.equal(sends,0);
  press("Enter",true);press("Enter",true);await Promise.resolve();assert.equal(sends,1);
  assert.equal(get("user-message").textContent,"sample");
  Object.assign(get("timeline"),{scrollHeight:900,clientHeight:300,scrollTop:30});get("timeline").onscroll();
  emit({type:"delta",text:"a"});emit({type:"delta",text:" b"});raf.splice(0).forEach(cb=>cb());
  assert.equal(get("timeline").scrollTop,30);
  emit({type:"error",text:"Turn interrupted"});emit({type:"idle"});
  assert.equal(get("message").textContent,"a b");assert.equal(get("turn-status").textContent,"Turn interrupted");
  emit({type:"status",text:"Disconnected. Reconnecting…"});assert.equal(get("submit").disabled,true);
  emit({type:"status",text:"Connected"});assert.equal(get("submit").disabled,false);
});

test("completed turns expose only bounded numeric diagnostics and validated model identity",t=>{
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),"jarvis-telemetry-"));t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  const events=[],chat=new DesktopChat({directory:dir,port:18180,token:"fixture",publish:e=>events.push(e)});
  const sock=new EventEmitter();let request;
  sock.send=body=>request=JSON.parse(body).request_id;chat.socket=()=>sock;chat.ready=true;
  assert.ok(chat.send("test"));sock.emit("open");sock.emit("message",JSON.stringify({type:"delta",text:"a"}));
  sock.emit("message",JSON.stringify({type:"complete",reply:"a",request_id:request,model:"smollm2:test",
    timings:{router_ms:2,prompt_chars:"private",ws_gap_ms:-1,unknown:"private",frame_ms:Infinity}}));
  const e=events.at(-1);assert.equal(e.turnId,request);assert.equal(e.model,"smollm2:test");assert.equal(e.timings.router_ms,2);
  assert.ok(e.timings.main_first_ms>=0 && e.timings.total_ms>=0);assert.ok(!JSON.stringify(e).includes("private"));
});

test("restoring a completed reply preserves the interrupted turn and restores its original question",()=>{
  const nodes=new Map(),get=id=>{if(!nodes.has(id))nodes.set(id,new Element());return nodes.get(id);};
  const ctx=controllerDOM(get);let emit;
  ctx.window={jarvis:{onMessage:cb=>emit=cb}};
  vm.runInNewContext(read("renderer/hud.js"),ctx);
  const previous=new Element();
  previous.dataset.turnId="first";
  previous.querySelector=sel=>sel===".turn.user p"?{textContent:"original question"}:null;
  get("archive").append(previous);
  get("user-card").hidden=false;get("assistant-card").hidden=false;
  get("message").textContent="partial reply";get("user-message").textContent="interrupted question";
  emit({type:"history",text:"original answer",turnId:"first",state:"interrupted"});
  assert.equal(get("archive").childElementCount,1);
  assert.equal(get("archive").firstElementChild.children.length,2);
  assert.equal(get("user-message").textContent,"original question");
  assert.equal(get("message").textContent,"original answer");
  emit({type:"history",text:"original answer",turnId:"first",state:"interrupted"});
  assert.equal(get("archive").childElementCount,1);
});

test("deadline reports keep partial timings, repeated deltas, and ephemeral diagnostic session isolation",t=>{
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),"jarvis-response-"));t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  const events=[], options={directory:dir,port:18180,token:"fixture",ephemeralSession:true,publish:e=>events.push(e)};
  const chat=new DesktopChat(options), sock=new EventEmitter();
  assert.notEqual(chat.session,new DesktopChat(options).session);
  assert.deepEqual(fs.readdirSync(dir),[]);
  sock.send=()=>{};chat.socket=()=>sock;chat.ready=true;
  chat.send("fixed");sock.emit("open");
  for(const text of ["go ","go "]) sock.emit("message",JSON.stringify({type:"delta",text,timings:{content_ms:11,private:"secret"}}));
  sock.emit("message",JSON.stringify({type:"error",error:"model_generation_timeout"}));
  assert.deepEqual(events.filter(e=>e.type==="delta").map(e=>e.text),["go ","go "]);
  const end=events.at(-1);
  assert.match(end.text,/deadline/);assert.equal(end.timings.content_ms,11);
  assert.equal(end.turnId,events[0].turnId);assert.ok(!JSON.stringify(end).includes("secret"));
});

test("Windows fixed diagnostic drives the HUD and exports bounded counters without conversation text",async()=>{
  const nodes=new Map(), get=id=>{if(!nodes.has(id))nodes.set(id,new Element());return nodes.get(id);};
  const page=controllerDOM(get), callbacks=[];
  page.document.querySelector=q=>get(q.slice(1));
  get("message").getBoundingClientRect=()=>({height:40});get("message").closest=()=>null;
  const fixed="Explain what friction is in two short sentences.";
  const id="c23a56d0-c4df-42ca-98d7-9ee613e09577";
  const emit=e=>callbacks.forEach(fn=>fn(e));
  page.window={jarvis:{onMessage:fn=>callbacks.push(fn),sendMessage:async text=>{
    assert.equal(text,fixed);
    emit({type:"delta",text:"private ",turnId:id});emit({type:"delta",text:"sample",turnId:id});
    emit({type:"complete",text:"private sample",turnId:id,timings:{content_ms:7}});
    return true;
  }}};
  vm.createContext(page);vm.runInContext(read("renderer/hud.js"),page);
  get("chat").requestSubmit=()=>get("chat").onsubmit({preventDefault(){}});
  emit({type:"status",text:"Connected"});
  const win={webContents:{executeJavaScript:code=>Promise.resolve(vm.runInContext(code,page))}};
  let finish, report;
  const ended=new Promise(resolve=>finish=resolve);
  const app={whenReady:()=>Promise.resolve(),quit:()=>finish(),exit:()=>finish()};
  const imports={"./main":{},"electron":{app,BrowserWindow:{getAllWindows:()=>[win]}},
    "node:fs":{mkdirSync(){},writeFileSync:(_,text)=>report=JSON.parse(text)},
    "node:timers/promises":{setTimeout:async()=>{}}};
  vm.runInNewContext(read("response-check.cjs"),{require:key=>imports[key]||require(key),process:{env:{LOCALAPPDATA:"test"}}});
  await ended;
  assert.equal(report.status,"complete");assert.equal(report.request_id,id);assert.equal(report.characters,14);
  assert.equal(report.visible_stream_matches,true);assert.equal(report.deltas,2);assert.equal(report.content_ms,7);
  assert.equal(report.repeated_prompt_fragment,false);
  assert.ok(!JSON.stringify(report).includes("private"));assert.ok(!JSON.stringify(report).includes(fixed));
});
