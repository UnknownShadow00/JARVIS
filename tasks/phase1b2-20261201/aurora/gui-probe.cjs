// The test driver lives in Electron's main process. The production preload is unchanged.
"use strict";
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {createHash} = require("node:crypto");
const {app, BrowserWindow} = require("electron");
const {setTimeout: pause} = require("node:timers/promises");
require("./main");
const digest = text => createHash("sha256").update(text).digest("hex");
async function waitFor(check, millis = 240000) {
  const until = Date.now() + millis;
  while (Date.now() < until) {
    const result = await check();
    if (result) return result;
    await pause(30);
  }
  throw new Error("Desktop condition timed out");
}

app.whenReady().then(async () => {
  const win = await waitFor(() => BrowserWindow.getAllWindows()[0]);
  const js = code => win.webContents.executeJavaScript(code);
  await waitFor(() => js('document.readyState === "complete" && !!document.getElementById("chat") && !!window.jarvis'));
  const prefs = win.webContents.getLastWebPreferences();
  assert(win.isVisible() && prefs.sandbox && prefs.contextIsolation && prefs.webSecurity && !prefs.nodeIntegration);
  const pid = win.webContents.getOSProcessId();
  assert(Number.isSafeInteger(pid) && pid > 0 && pid !== process.pid);
  if (process.platform === "win32") {
    const renderer = app.getAppMetrics().find(metric => metric.pid === pid && metric.type === "Tab");
    assert(renderer?.sandboxed === true && ["low", "untrusted"].includes(renderer.integrityLevel),
      "Windows renderer sandbox or integrity level unavailable");
    assert(!process.env.JARVIS_API_TOKEN, "Main did not clear the inherited bearer");
  } else {
    const status = readFileSync(`/proc/${pid}/status`, "utf8");
    assert(/^NoNewPrivs:\s+1$/m.test(status) && /^Seccomp:\s+2$/m.test(status));
  }
  assert.equal(await js('typeof window.require + "/" + typeof window.process'), "undefined/undefined");
  assert.equal(await js('Object.keys(window.jarvis).sort().join(",")'), "history,onMessage,sendMessage,stop");
  assert.equal(await js('navigator.permissions.query({name:"microphone"}).then(x=>x.state)'), "denied");
  if (process.argv.includes("--window-check")) {
    if (process.platform === "win32") {
      const original = win.getNormalBounds(), maximized = win.isMaximized();
      try {
        win.unmaximize();
        for (const [width,height] of [[1280,800],[640,510]]) {
          win.setSize(width,height);
          await waitFor(() => js(`new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => {
            const form=document.querySelector("#chat").getBoundingClientRect();
            const stop=document.querySelector("#stop").getBoundingClientRect();
            const theme=document.querySelector("#theme");
            resolve(document.readyState==="complete" && theme.sheet &&
              getComputedStyle(document.documentElement).getPropertyValue("--jarvis-panel-bg").trim().length>0 &&
              form.width>150 && form.bottom<=innerHeight+1 && stop.right<=innerWidth+1 &&
              document.documentElement.scrollWidth<=innerWidth+1);
          })))`),4000);
        }
      } finally {
        win.setBounds(original);
        if (maximized) win.maximize();
      }
    }
    console.log(JSON.stringify({phase:"sandboxed_window"}));
    app.quit();
    return;
  }
  await waitFor(() => js('document.getElementById("status")?.textContent === "Connected"'));
  let expected = process.env.JARVIS_PROBE_ANSWER_HASH;
  if (!process.argv.includes("--recover")) {
    await js(`window.observed = {deltas:[], count:0, visible:true, cancel:false};
      window.jarvis.onMessage(e => {
        const o=window.observed, el=document.querySelector("#message");
        if (e.type !== "delta") return;
        if (o.cancel) { document.querySelector("#stop").click(); o.stopped=true; return; }
        o.deltas.push(e.text); o.count++;
        o.visible &&= el.innerText===o.deltas.join("") && el.getBoundingClientRect().height>0 && getComputedStyle(el).visibility==="visible";
      });
      document.querySelector("#prompt").value=${JSON.stringify(process.env.JARVIS_PROBE_PROMPT)};
      document.querySelector("#chat").requestSubmit()`);
    await waitFor(() => js('window.observed.count && !document.querySelector("#submit").disabled'));
    const normal = await js('({...window.observed, answer:document.querySelector("#message").innerText})');
    assert(normal.visible && normal.answer.trim());
    expected = digest(normal.answer);
    const command = new Promise(resolve => process.stdin.once("data", resolve));
    console.log(JSON.stringify({phase:"completed", gui:true, chunks:normal.count, stream_deltas:normal.deltas, answer_sha256:expected}));
    assert.equal((await command).toString().trim(), "cancel");
    process.stdin.pause();
    await js(`window.observed.cancel=true;document.querySelector("#prompt").value="Explain how friction produces heat, giving several detailed examples.";
      document.querySelector("#chat").requestSubmit()`);
    await waitFor(() => js('window.observed.stopped && !document.querySelector("#submit").disabled'));
    console.log(JSON.stringify({phase:"cancelled", gui:true}));
    await waitFor(() => js('document.querySelector("#status").textContent.startsWith("Disconnected")'));
    await waitFor(() => js('document.querySelector("#status").textContent==="Connected"'));
  }
  await js('document.querySelector("#message").textContent="";document.querySelector("#history").click()');
  await waitFor(() => js('document.querySelector("#message").textContent && document.querySelector("#turn-status").textContent==="Last turn interrupted"'));
  assert.equal(digest(await js('document.querySelector("#message").textContent')), expected);
  console.log(JSON.stringify({phase:"recovered", gui:true}));
  app.quit();
}).catch(() => { console.error("Desktop check failed"); app.exit(1); });
