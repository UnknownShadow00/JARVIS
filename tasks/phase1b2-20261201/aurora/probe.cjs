// Native transport path, exercised inside the isolated qualification namespace.
"use strict";
const assert = require("node:assert/strict");
const {createHash} = require("node:crypto");
const {DesktopChat} = require("./backend");
const digest = value => createHash("sha256").update(value).digest("hex");
let phase = process.argv.includes("--recover") ? "restore" : "start";
const deltas = [], wire = [], rendered = [];
const fixed = process.env.JARVIS_FIXED_RESPONSE_PROBE === "1";
let render, get, renderedSize = 0, wireId;
if (fixed) {
  const {Element, controllerDOM} = require("./renderer-test.cjs");
  const nodes = new Map();
  get = id => { if (!nodes.has(id)) nodes.set(id,new Element()); return nodes.get(id); };
  const ctx = controllerDOM(get);
  ctx.window = {jarvis:{onMessage:fn=>render=fn,sendMessage:async text=>client.send(text)}};
  require("node:vm").runInNewContext(require("node:fs").readFileSync(__dirname+"/renderer/hud.js","utf8"),ctx);
}
let answer, stat, disconnected = false, firstDelta, started;
const result = info => console.log(JSON.stringify(info));
const client = new DesktopChat({port: process.env.JARVIS_DESKTOP_PORT, token: process.env.JARVIS_API_TOKEN,
  directory: "/scratch/profile", publish(event) {
    if (fixed) {
      render(event);
      if (event.type==="delta" && phase==="generate") {
        const text=get("message").textContent;
        rendered.push(text.slice(renderedSize)); renderedSize=text.length;
      }
    }
    if (event.type === "status" && event.text.startsWith("Disconnected")) disconnected = true;
    if (event.type === "status" && event.text === "Connected" && phase === "start") {
      phase = "generate";
      started = performance.now();
      if (fixed) {
        get("prompt").value=process.env.JARVIS_PROBE_PROMPT;
        get("chat").onsubmit({preventDefault(){}});
      } else assert(client.send(process.env.JARVIS_PROBE_PROMPT));
    }
    if (event.type === "delta" && phase === "generate") {
      firstDelta ??= performance.now();
      deltas.push(event.text);
    } else if (event.type === "delta" && phase === "cancel") {
      phase = "stopping";
      client.stop();
    }
    if (event.type === "complete") {
      assert.equal(phase, "generate");
      assert(deltas.length > 0 && event.text.trim());
      answer = digest(event.text);
      stat = {phase: "completed", chunks: deltas.length, stream_deltas: deltas, answer_sha256: answer,
        timings:event.timings, reported_model:event.model, first_delta_ms: firstDelta-started, duration_ms: performance.now()-started};
      if (fixed) {
        assert.equal(wireId,event.turnId);
        Object.assign(stat,{request_id:wireId,wire_deltas:wire,rendered_deltas:rendered});
      }
      phase = "complete";
    }
    if (event.type === "idle" && phase === "complete") {
      phase = "command";
      process.stdin.once("data", command => {
        process.stdin.pause();
        assert.equal(command.toString().trim(), "cancel");
        phase = "cancel";
        assert(client.send("Explain how friction produces heat, giving several detailed examples."));
      });
      result(stat);
    } else if (event.type === "idle" && phase === "stopping") {
      phase = "restart";
      result({phase: "cancelled", session: client.session});
    }
    if (event.type === "history" && (phase === "restore" || (phase === "restart" && disconnected))) {
      assert.equal(event.state, "interrupted");
      assert.equal(digest(event.text), answer || process.env.JARVIS_PROBE_ANSWER_HASH);
      result({phase: "recovered", session: client.session});
      client.close();
    }
    if (event.type === "error" && phase !== "stopping") {
      result({phase:"failed"});
      client.close();
    }
  }});
if (fixed) {
  const open=client.socket.bind(client);
  client.socket=route=>{
    const ws=open(route);
    if (route.startsWith("/ws/chat")) ws.on("message",data=>{
      const frame=JSON.parse(data);
      if (phase==="generate" && frame.type==="delta") wire.push(frame.text);
      if (phase==="generate" && frame.type==="complete") wireId=frame.request_id;
    });
    return ws;
  };
}
client.start();
