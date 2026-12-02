// One fixed, opt-in Windows measurement through the installed renderer and SSH tunnel.
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const {setTimeout: pause} = require("node:timers/promises");
const {performance} = require("node:perf_hooks");
const {app, BrowserWindow} = require("electron");
require("./main");

const counters = ["router_ms","router_calls","dispatch_ms","prompt_chars","prompt_tokens","content_ms",
  "frame_ms","load_ms","prefill_ms","decode_ms","output_tokens","ws_first_ms","ws_gap_ms","handshake_ms",
  "main_first_ms","main_gap_ms","total_ms","renderer_first_ms","render_gap_ms","paint_ms","next_frame_ms","deltas"];
async function until(check, timeout) {
  const deadline = performance.now() + timeout;
  while (performance.now() < deadline) {
    if (await check()) return true;
    await pause(100);
  }
  return false;
}

app.whenReady().then(async () => {
  const report = {version:1, platform:"win32", status:"connection_timeout"};
  try {
    let win;
    if (!(await until(() => {
      win = BrowserWindow.getAllWindows()[0];
      return win && win.webContents.executeJavaScript('document.querySelector("#status")?.textContent==="Connected"');
    }, 15000))) return;
    const js = source => win.webContents.executeJavaScript(source);
    await js(`window.responseSample={text:"", visible:true, reason:null};
    window.jarvis.onMessage(e => {
      if(e.type==="delta") {
        window.responseSample.text+=e.text;
        const el=document.querySelector("#message");
        window.responseSample.visible &&= el.textContent===window.responseSample.text && el.getBoundingClientRect().height>0 && !el.closest("[hidden]");
      }
      if(e.type==="error") window.responseSample.reason=e.errorCode;
      if(e.turnId) window.responseCheckId=e.turnId;
      if(e.type==="error" || e.type==="complete") window.responseCheckEnd=e.type;
    });
    document.querySelector("#prompt").value="Explain what friction is in two short sentences.";
    document.querySelector("#chat").requestSubmit();`);
    const ended = await until(() => js('Boolean(window.responseCheckEnd)'), 50000);
    if (!ended) {
      await js('document.querySelector("#stop").click()');
      await until(() => js('Boolean(window.responseCheckEnd)'), 2000);
    }
    await pause(200);
    const observation = await js(`({
      id:window.responseCheckId, status:window.responseCheckEnd, reason:window.responseSample.reason,
      visible:window.responseSample.text.length>0 && window.responseSample.visible, chars:window.responseSample.text.length,
      echo:(window.responseSample.text.toLowerCase().split("in two short sentences").length-1)>=3,
      rows:Object.fromEntries(${JSON.stringify(counters)}.map(key=>[key,measurement?.[key]]))
    })`);
    report.status = ended ? (observation.status === "complete" ? "complete" : "interrupted") : "diagnostic_deadline";
    report.visible_stream_matches = observation.visible === true;
    report.repeated_prompt_fragment = observation.echo === true;
    if (Number.isSafeInteger(observation.chars) && observation.chars >= 0 && observation.chars <= 32768)
      report.characters = observation.chars;
    if (["model_prompt_loop","model_output_limit","model_generation_timeout","turn_interrupted"].includes(observation.reason))
      report.reason = observation.reason;
    if (/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/.test(observation.id))
      report.request_id = observation.id;
    for (const key of counters) {
      const value = observation.rows[key];
      if (Number.isFinite(value) && value >= 0 && value <= 1e9) report[key] = Math.round(value);
    }
  } catch {
    report.status = "desktop_check_failed";
  } finally {
    const folder = path.join(process.env.LOCALAPPDATA, "JarvisV2", "Diagnostics");
    fs.mkdirSync(folder, {recursive:true});
    fs.writeFileSync(path.join(folder, "response-latest.json"), JSON.stringify(report,null,2)+"\n");
    app.quit();
  }
}).catch(() => app.exit(1));
