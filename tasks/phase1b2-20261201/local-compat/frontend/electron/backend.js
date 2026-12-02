"use strict";
const fs = require("node:fs");
const path = require("node:path");
const http = require("node:http");
const { randomUUID } = require("node:crypto");
const WebSocket = require("ws");

const BASE = "ws://127.0.0.1:8000/ws";
const uuid4 = /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/;

function sessionId(dir, port) {
  const file = path.join(dir, "conversation-" + port);
  const id = randomUUID();
  try {
    fs.writeFileSync(file, id, {flag: "wx", mode: 0o600});
    return id;
  } catch (error) {
    if (error.code !== "EEXIST") throw error;
  }
  const {O_RDONLY, O_NOFOLLOW, O_NONBLOCK} = fs.constants;
  const fd = fs.openSync(file, O_RDONLY | (O_NOFOLLOW || 0) | (O_NONBLOCK || 0));
  try {
    const info = fs.fstatSync(fd);
    const privateOwner = !process.getuid || (info.uid === process.getuid() && !(info.mode & 0o077));
    if (!info.isFile() || info.size !== 36 || info.nlink !== 1 || !privateOwner || fs.lstatSync(file).isSymbolicLink()) {
      throw new Error("Invalid desktop session file");
    }
    const bytes = Buffer.alloc(37);
    if (fs.readSync(fd, bytes, 0, bytes.length, 0) !== 36) throw new Error("Invalid desktop session file");
    const saved = bytes.toString("utf8", 0, 36);
    if (!uuid4.test(saved)) throw new Error("Invalid desktop session file");
    return saved;
  } finally {
    fs.closeSync(fd);
  }
}

class DesktopChat {
  constructor({port, token, directory, publish, ephemeralSession = false}) {
    if (!/^[1-9][0-9]{0,4}$/.test(String(port)) || Number(port) > 65535) throw new Error("Invalid backend port");
    if (typeof token !== "string" || !token.trim() || /[^\x21-\x7e]/.test(token)) throw new Error("Set JARVIS_API_TOKEN");
    this.url = new URL(BASE);
    this.url.port = port;
    this.headers = {Authorization: "Bearer " + token};
    this.session = ephemeralSession ? randomUUID() : sessionId(directory, port);
    this.publish = publish;
    this.attempt = 0;
    this.closed = false;
    this.ready = false;
  }

  socket(route) {
    const url = new URL(route, this.url);
    return new WebSocket(url, {headers: this.headers, followRedirects: false, handshakeTimeout: 4000,
      perMessageDeflate: false, maxPayload: 65536});
  }

  start() {
    if (this.closed || this.hud) return;
    const hud = this.socket("/ws");
    this.hud = hud;
    hud.once("open", () => {
      this.attempt = 0;
      this.ready = true;
      this.publish({type: "status", text: "Connected"});
      this.restore();
    });
    hud.on("message", data => {
      let event;
      try { event = JSON.parse(data); } catch { return; }
      if (!event || typeof event !== "object") return;
      if (event.type === "boot" && typeof event.message === "string")
        this.publish({type: "hud", text: event.message.slice(0, 200)});
      if (event.type === "listening" && typeof event.active === "boolean")
        this.publish({type: "hud", text: event.active ? "Listening" : "Connected"});
    });
    let authenticationRefused = false;
    hud.on("unexpected-response", (req, res) => {
      res.resume();
      authenticationRefused = res.statusCode === 401 || res.statusCode === 403;
      this.publish({type: "status", text: authenticationRefused
        ? "Access refused. Close the desktop and check the Nexus bearer." : "Backend refused connection"});
      hud.terminate();
    });
    hud.on("error", () => {});
    hud.once("close", () => {
      this.hud = null;
      this.ready = false;
      this.recovery?.destroy();
      this.recovery = null;
      if (this.closed || authenticationRefused) return;
      this.publish({type: "status", text: "Disconnected. Reconnecting…"});
      this.retry = setTimeout(() => this.start(), Math.min(8000, 250 * 2 ** Math.min(5, this.attempt++)));
    });
  }

  restore() {
    if (!this.ready || this.closed || this.turn || this.recovery) return;
    const req = http.get({hostname: "127.0.0.1", port: this.url.port, path: "/chat/sessions/" + this.session + "/latest",
      headers: this.headers, agent: false}, res => {
      let size = 0;
      const chunks = [];
      res.on("error", () => {});
      res.on("data", part => {
        size += part.length;
        if (size > 65536) req.destroy();
        else chunks.push(part);
      });
      res.once("end", () => {
        if (req !== this.recovery || this.turn || this.closed) return;
        if (res.statusCode === 404) return;
        if (res.statusCode !== 200) { this.publish({type: "status", text: "History unavailable"}); return; }
        try {
          const last = JSON.parse(Buffer.concat(chunks));
          if (!["pending", "interrupted", "completed"].includes(last.state) || !uuid4.test(last.request_id) ||
              (last.state === "completed" && last.completed?.request_id !== last.request_id)) throw new Error();
          if (last.completed !== null) {
            const answer = last.completed;
            if (!uuid4.test(answer.request_id) || typeof answer.reply !== "string" ||
                Buffer.byteLength(answer.reply) > 32768) throw new Error();
          }
          this.publish({type: "history", text: last.completed?.reply ?? "", state: last.state, turnId:last.completed?.request_id});
        } catch { this.publish({type: "status", text: "Invalid history response"}); }
      });
    });
    this.recovery = req;
    req.setTimeout(4000, () => req.destroy());
    req.on("error", () => {
      if (req === this.recovery && this.ready && !this.closed) this.publish({type: "status", text: "History unavailable"});
    });
    req.once("close", () => { if (req === this.recovery) this.recovery = null; });
  }

  send(message) {
    if (typeof message !== "string" || !message.trim() || Buffer.byteLength(message) > 8192 ||
        !this.ready || this.turn || this.closed) return false;
    this.recovery?.destroy();
    this.recovery = null;
    const start = performance.now();
    let lastDelta, handshake;
    const timings = {};
    const socket = this.socket("/ws/chat?timing=1");
    const request = randomUUID();
    this.turn = socket;
    let settled = false, received = 0;
    socket.once("open", () => {
      handshake = Math.round(performance.now() - start);
      if (!this.stopping && !this.closed) socket.send(JSON.stringify({message, session_id: this.session, request_id: request}));
    });
    socket.on("message", data => {
      if (this.closed || this.stopping || settled) return;
      try {
        const frame = JSON.parse(data);
        for (const key of ["router_ms","router_calls","prompt_chars","prompt_tokens","dispatch_ms","frame_ms","content_ms",
          "load_ms","prefill_ms","decode_ms","output_tokens","ws_first_ms","ws_gap_ms"]) {
          const value = frame.timings?.[key];
          if (Number.isSafeInteger(value) && value >= 0 && value <= 1e9) timings[key] = value;
        }
        if (frame.type === "delta" && typeof frame.text === "string" && frame.text.length) {
          received += Buffer.byteLength(frame.text);
          if (received <= 32768) {
            const now = performance.now();
            if (lastDelta === undefined) timings.main_first_ms = Math.round(now-start);
            else timings.main_gap_ms = Math.max(timings.main_gap_ms || 0, Math.round(now-lastDelta));
            lastDelta = now;
            this.publish({type:"delta", text:frame.text, turnId:request});
            return;
          }
        }
        if (frame.type === "complete" && frame.request_id === request && typeof frame.reply === "string" && Buffer.byteLength(frame.reply) <= 32768) {
          settled = true;
          timings.total_ms = Math.round(performance.now()-start);
          timings.handshake_ms = handshake;
          const model = typeof frame.model === "string" && /^[a-zA-Z0-9_.:/-]{1,128}$/.test(frame.model) ? frame.model : null;
          this.publish({type:"complete", text:frame.reply, turnId:request, timings, model});
          return;
        }
        if (frame.type === "error") {
          settled = true;
          const reasons = new Map([
            ["model_prompt_loop","Model repeated the question. Generation stopped."],
            ["model_output_limit","Model reached its output limit. This reply is partial."],
            ["model_generation_timeout","Model exceeded the turn deadline. This reply is partial."]
          ]);
          this.publish({type:"error", text:reasons.get(frame.error) || "Turn interrupted or unavailable",
            errorCode:reasons.has(frame.error) ? frame.error : "turn_interrupted",
            turnId:request, timings:{...timings,total_ms:Math.round(performance.now()-start)}});

          return;
        }
      } catch { /* invalid backend frame */ }
      socket.terminate();
    });
    socket.on("error", () => {});
    socket.once("close", () => {
      this.turn = null;
      this.stopping = false;
      if (this.closed) return;
      if (!settled) this.publish({type:"error", text:"Turn interrupted. Check session history.",
        turnId:request, timings:{...timings,total_ms:Math.round(performance.now()-start)}});
      this.publish({type: "idle"});
    });
    return true;
  }

  stop() {
    if (this.turn && !this.stopping) {
      this.stopping = true;
      this.turn.terminate();
    }
  }

  close() {
    this.closed = true;
    clearTimeout(this.retry);
    this.recovery?.destroy();
    this.hud?.terminate();
    this.stop();
  }
}

module.exports = {DesktopChat};
