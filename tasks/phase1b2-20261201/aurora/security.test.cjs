"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const {EventEmitter} = require("node:events");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const vm = require("node:vm");
const {pathToFileURL} = require("node:url");
const {Element,controllerDOM} = require("./renderer-test.cjs");
const {DesktopChat} = require("./backend");

function run(name, modules, globals = {}) {
  const code = fs.readFileSync(path.join(__dirname, name), "utf8");
  vm.runInNewContext(code, {require: id => Object.hasOwn(modules, id) ? modules[id] : require(id),
    __dirname, ...globals}, {filename: name});
}

test("preload permits only named actions and strips IPC event objects", async () => {
  let api;
  const ipc = new EventEmitter(), calls = [];
  ipc.invoke = async (...args) => calls.push(args);
  run("preload.js", {electron: {ipcRenderer: ipc, contextBridge: {exposeInMainWorld: (_, value) => { api = value; }}}});
  assert.deepEqual(Object.keys(api).sort(), ["history","onMessage","sendMessage","stop"]);
  await api.sendMessage("question");
  await api.history();
  await api.stop();
  assert.deepEqual(calls, [["chat:send","question"],["chat:history"],["chat:stop"]]);
  let events = [];
  const off = api.onMessage((...args) => events.push(args));
  ipc.emit("chat:event", {sender: "private"}, {type: "idle"});
  off();
  ipc.emit("chat:event", {}, {});
  assert.deepEqual(events, [[{type: "idle"}]]);
});

test("window isolates renderer and rejects untrusted IPC, popup, navigation, media and download", async () => {
  const app = new EventEmitter(), ses = new EventEmitter(), handlers = new Map();
  const environment = {JARVIS_API_TOKEN: "disposable-test-value"};
  let sandboxed, win, request, check, device, displayMedia, called = 0;
  Object.assign(app, {whenReady: () => Promise.resolve(), enableSandbox: () => sandboxed = true, getPath: () => "/tmp"});
  Object.assign(ses, {setPermissionRequestHandler: cb => request = cb, setPermissionCheckHandler: cb => check = cb,
    setDevicePermissionHandler: cb => device = cb, setDisplayMediaRequestHandler: cb => displayMedia = cb});
  class Window extends EventEmitter {
    constructor(opts) {
      super(); win = this; this.prefs = opts.webPreferences; this.options=opts;
      this.webContents = Object.assign(new EventEmitter(), {setWindowOpenHandler: cb => this.popup = cb});
    }
    loadFile(file) { this.webContents.mainFrame = {url: pathToFileURL(file).href}; this.webContents.emit("did-finish-load"); }
    isDestroyed() { return false; }
  }
  class Backend { start() {} send() { called++; return true; } stop() { called++; } restore() { called++; } }
  run("main.js", {electron: {app, BrowserWindow: Window, ipcMain: {handle: (c,cb) => handlers.set(c,cb)},
    screen:{getPrimaryDisplay:()=>({workArea:{x:0,y:0,width:1920,height:1080}}),getAllDisplays:()=>[]},
    session: {defaultSession: ses}}, "./window-state":{...require("./window-state"),readState:()=>null}, "./backend": {DesktopChat: Backend}}, {process: {env: environment, argv:["electron"]}});
  await new Promise(r => setImmediate(r));
  assert(sandboxed && win.prefs.sandbox && win.prefs.contextIsolation && win.prefs.webSecurity);
  assert.equal(win.options.frame,true);assert.equal(win.options.resizable,true);assert.equal(win.options.transparent,false);
  assert.equal(win.options.alwaysOnTop,false);assert.equal(win.options.width,1280);assert.equal(win.options.height,800);
  assert(!win.prefs.nodeIntegration && !win.prefs.webviewTag && !environment.JARVIS_API_TOKEN);
  const good = {sender: win.webContents, senderFrame: win.webContents.mainFrame};
  assert(handlers.get("chat:send")(good, "test"));
  for (const bad of [{...good, sender: {}}, {...good, senderFrame: {url: good.senderFrame.url}}]) {
    assert.equal(handlers.get("chat:send")(bad, "test"), false);
    handlers.get("chat:history")(bad);
    handlers.get("chat:stop")(bad);
  }
  good.senderFrame.url = "https://example.invalid/";
  assert.equal(handlers.get("chat:send")(good, "test"), false);
  assert.equal(called, 1);
  assert.equal(win.popup().action, "deny");
  let prevented = 0;
  for (const [emitter, ev] of [[win.webContents,"will-attach-webview"], [win.webContents,"will-navigate"], [ses,"will-download"]])
    emitter.emit(ev, {preventDefault: () => prevented++});
  assert.equal(prevented, 3);
  let grants = [];
  for (const permission of ["media", "geolocation", "clipboard-read"]) {
    request({}, permission, allowed => grants.push(allowed));
    assert.equal(check({}, permission), false);
  }
  assert.deepEqual(grants, [false,false,false]);
  assert.equal(device({}), false);
  displayMedia({}, grant => assert.equal(Object.keys(grant).length, 0));
});

test("desktop stores only an opaque profile ID and rejects malformed credentials or endpoints", t => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "jarvis-profile-"));
  t.after(() => fs.rmSync(directory, {recursive:true, force:true}));
  const opts = {directory, publish: () => {}, token: "disposable-test-value", port: 8000};
  for (const overrides of [{token:" "},{token:"a\nb"}, {port:"host:8000"}, {port:65536}, {port:0}])
    assert.throws(() => new DesktopChat({...opts,...overrides}));
  assert.deepEqual(fs.readdirSync(directory), []);
  const client = new DesktopChat(opts);
  assert.equal(client.url.hostname, "127.0.0.1");
  assert.equal(new DesktopChat(opts).session, client.session);
  const file = path.join(directory, "conversation-8000");
  assert.equal(fs.readFileSync(file,"utf8"), client.session);
  if (process.getuid) assert.equal(fs.statSync(file).mode & 0o777, 0o600);
  fs.writeFileSync(file, "broken");
  assert.throws(() => new DesktopChat(opts), /Invalid desktop session/);
});

test("renderer displays text deltas, completion, recovery and stop without interpreting markup", async () => {
  const elements = new Map(), calls = [];
  const element = id => {
    if (!elements.has(id)) elements.set(id, new Element());
    return elements.get(id);
  };
  let emit;
  const jarvis = {onMessage: cb => emit = cb, sendMessage: async text => {calls.push(text); return true;},
    stop: () => calls.push("stop"), history: () => calls.push("history")};
  run("renderer/hud.js", {}, {...controllerDOM(element),window:{jarvis}});
  emit({type:"status",text:"Connected"});
  element("prompt").value = "question";
  await element("chat").onsubmit({preventDefault(){}});
  emit({type:"delta",text:"partial"});
  assert.equal(element("message").textContent, "partial");
  emit({type:"delta",text:" <tag>"});
  assert.equal(element("message").textContent, "partial <tag>");
  emit({type:"complete",text:"final"});
  emit({type:"idle"});
  assert.equal(element("message").textContent,"final");
  assert(element("stop").disabled);
  element("history").onclick();
  emit({type:"history",text:"restored"});
  assert.equal(element("message").textContent, "restored");
  element("stop").onclick();
  assert.deepEqual(calls, ["question","history","stop"]);
});

test("profile corruption, links and public modes fail closed without altering existing data", t => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "jarvis-damaged-"));
  t.after(() => fs.rmSync(directory, {recursive:true, force:true}));
  const opts = {directory, publish: () => {}, token:"test-value", port:8000};
  const file = path.join(directory, "conversation-8000");
  const original = new DesktopChat(opts).session;
  if (process.getuid) {
    fs.chmodSync(file, 0o644);
    assert.throws(() => new DesktopChat(opts));
    fs.chmodSync(file, 0o600);
  }
  const saved = path.join(directory, "original");
  fs.renameSync(file, saved);
  fs.linkSync(saved, file);
  assert.throws(() => new DesktopChat(opts));
  fs.unlinkSync(file);
  if (process.platform !== "win32") {
    fs.symlinkSync(saved, file);
    assert.throws(() => new DesktopChat(opts));
    fs.unlinkSync(file);
  }
  fs.writeFileSync(file, "x".repeat(1024 * 1024), {mode: 0o600});
  assert.throws(() => new DesktopChat(opts));
  assert.equal(fs.readFileSync(saved, "utf8"), original);
  assert.equal(fs.statSync(file).size, 1024 * 1024);
});

test("late turn frames and malformed HUD data cannot replace a cancelled answer", t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "jarvis-frames-"));
  t.after(() => fs.rmSync(dir,{recursive:true,force:true}));
  const events = [], sockets = [];
  const client = new DesktopChat({port:8000, token:"fixture", directory:dir, publish:e=>events.push(e)});
  client.socket = () => {
    const ws = Object.assign(new EventEmitter(), {send(data){this.frame=JSON.parse(data);}, terminate(){this.stopped=true;}});
    sockets.push(ws);
    return ws;
  };
  client.restore = () => {};
  client.start();
  const [hud] = sockets;
  hud.emit("open");
  for (const input of ["null", "5", '{"type":"boot","message":{"toString":1}}']) hud.emit("message", input);
  assert.equal(events.length,1);
  assert(client.send("question"));
  const ws = sockets[1];
  ws.emit("open");
  ws.emit("message",'{"type":"delta","text":"one"}');
  client.stop();
  ws.emit("message",'{"type":"delta","text":"late"}');
  ws.emit("message",JSON.stringify({type:"complete",request_id:ws.frame.request_id,reply:"late"}));
  ws.emit("close");
  assert.deepEqual(events.map(e=>e.type),["status","delta","error","idle"]);
  assert(client.send("second question"));
  client.stop();
  sockets[2].emit("open");
  assert.equal(sockets[2].frame,undefined);
  client.close();
});

test("renderer recovers its input and controls when sending IPC fails", async () => {
  const nodes = new Map(), get = id => {
    if (!nodes.has(id)) nodes.set(id,new Element());
    return nodes.get(id);
  };
  let emit, count=0, reject;
  run("renderer/hud.js", {}, {...controllerDOM(get), window:{jarvis:{
    onMessage:fn=>emit=fn, sendMessage:()=>{ count++; return new Promise((_, fail)=>reject=fail); },
    stop:async()=>{throw new Error("disconnected");}, history:async()=>{throw new Error("disconnected");}
  }}});
  emit({type:"status",text:"Connected"});
  emit({type:"history",text:"old answer",state:"interrupted"});
  assert.equal(get("turn-status").textContent,"Last turn interrupted");
  get("prompt").value="question";
  const event={preventDefault(){}};
  const pending=get("chat").onsubmit(event);
  await get("chat").onsubmit(event);
  reject(new Error("disconnected"));
  await pending;
  assert.equal(count,1);
  assert.equal(get("prompt").value,"question");
  assert.equal(get("message").textContent,"old answer");
  assert.equal(get("submit").disabled,false);
  assert.equal(get("turn-status").textContent,"Last turn interrupted");
  await get("stop").onclick();
  assert.equal(get("status").textContent,"Could not stop the turn");
  await get("history").onclick();
  assert.equal(get("status").textContent,"Could not restore history");
});

test("window preflight waits for the loaded HUD and rejects a missing sandbox", async () => {
  for (const [sandbox, seccomp] of [[true, 2], [false, 2], [true, 0]]) {
    const markers = [];
    let finish;
    const done = new Promise(resolve => { finish = resolve; });
    const app = {whenReady: async () => {}, quit: () => finish(0), exit: finish};
    const contents = {
      getOSProcessId: () => 107,
      getLastWebPreferences: () => ({sandbox, contextIsolation: true, webSecurity: true, nodeIntegration: false}),
      executeJavaScript: async code => {
        new vm.Script(code);
        if (code.includes("document.readyState")) return true;
        if (code.includes("window.require")) return "undefined/undefined";
        if (code.includes("Object.keys(window.jarvis)")) return "history,onMessage,sendMessage,stop";
        if (code.includes("navigator.permissions")) return "denied";
        throw new Error("Window preflight attempted a backend operation");
      },
    };
    const window = {isVisible: () => true, webContents: contents};
    const procfs = {readFileSync: file => {
      assert.equal(file, "/proc/107/status");
      return "NoNewPrivs:\t1\nSeccomp:\t" + seccomp + "\n";
    }};
    run("gui-probe.cjs", {"node:fs": procfs, electron: {app, BrowserWindow: {getAllWindows: () => [window]}}, "./main": {}},
      {process: {argv: ["electron", "--window-check"]}, console: {log: text => markers.push(text), error: () => {}}});
    assert.equal(await done, sandbox && seccomp === 2 ? 0 : 1);
    assert.deepEqual(markers, sandbox && seccomp === 2 ? ['{"phase":"sandboxed_window"}'] : []);
  }
});

test("Windows GUI preflight requires OS sandbox and restricted integrity for the actual renderer PID", async () => {
  for (const [pid, sandboxed, integrityLevel, accepted] of [
    [127, true, "low", true], [127, true, "untrusted", true], [128, true, "low", false],
    [127, false, "low", false], [127, true, "medium", false],
  ]) {
    let finish;
    const done = new Promise(resolve => { finish = resolve; });
    const app = {whenReady: async () => {}, getAppMetrics: () => [{pid, type: "Tab", sandboxed, integrityLevel}],
      quit: () => finish(0), exit: finish};
    const contents = {getOSProcessId: () => 127,
      getLastWebPreferences: () => ({sandbox:true,contextIsolation:true,webSecurity:true,nodeIntegration:false}),
      executeJavaScript: async code => {
        new vm.Script(code);
        if (code.includes("document.readyState")) return true;
        if (code.includes("window.require")) return "undefined/undefined";
        if (code.includes("Object.keys(window.jarvis)")) return "history,onMessage,sendMessage,stop";
        if (code.includes("navigator.permissions")) return "denied";
        throw new Error("Unexpected renderer operation");
      }};
    run("gui-probe.cjs", {electron:{app, BrowserWindow:{getAllWindows:()=>[{isVisible:()=>true,webContents:contents,getNormalBounds:()=>({}),
        isMaximized:()=>false,unmaximize(){},setSize(){},setBounds(){}}]}},
      "./main":{}, "node:fs":{readFileSync:()=>{throw new Error("Windows attempted procfs");}}},
      {process:{platform:"win32",pid:128,env:{},argv:["electron","--window-check"]}, console:{log(){},error(){}}});
    assert.equal(await done, accepted ? 0 : 1);
  }
});

test("an invalid bearer leaves a visible error and stops reconnecting with the rejected secret", t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(),"jarvis-refused-"));
  t.after(() => fs.rmSync(dir,{force:true,recursive:true}));
  const events=[], socket=new EventEmitter();
  socket.terminate=()=>socket.emit("close");
  const chat=new DesktopChat({port:18180,token:"fixture",directory:dir,publish:e=>events.push(e)});
  chat.socket=()=>socket;
  chat.start();
  socket.emit("unexpected-response", {}, {statusCode:403,resume(){}});
  assert.match(events.at(-1).text,/Access refused/);
  assert.equal(chat.ready,false);
  assert.equal(chat.retry,undefined);
});
