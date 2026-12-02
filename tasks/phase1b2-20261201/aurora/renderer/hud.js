"use strict";
const element = id => document.getElementById(id);
const timeline = element("timeline"), promptBox = element("prompt");
let connected = false, busy = false, follow = true, scrollScheduled = false;
let turnId = null, measurement = null, streamNode = null, sequence = 0;
// Chromium Element Timing reports actual text presentation when available.
// Keep the observation local and associate it with only the active turn.
const canObservePaint = window.PerformanceObserver?.supportedEntryTypes?.includes("element");
if (canObservePaint) {
  const observer = new PerformanceObserver(list => {
    for (const entry of list.getEntries()) {
      const m = measurement;
      if (m && entry.identifier === m.paintId && entry.renderTime >= m.firstUpdate) {
        m.paint_ms = entry.renderTime - m.firstUpdate;
        if (m.finished) Dashboard.timings(m,m.model);
      }
    }
  });
  observer.observe({type:"element"});
}
function controls(active) {
  busy = active;
  element("submit").disabled = active || !connected;
  element("stop").disabled = !active;
  element("history").disabled = active || !connected;
}
function stage(state, label) {
  document.body.dataset.generation = state;
  element("generation").textContent = label;
}
timeline.onscroll = () => {
  follow = timeline.scrollHeight - timeline.scrollTop - timeline.clientHeight < 48;
};
function keepVisible() {
  if (!follow || scrollScheduled) return;
  scrollScheduled = true;
  requestAnimationFrame(() => {
    scrollScheduled = false;
    if (follow) timeline.scrollTop = timeline.scrollHeight;
  });
}
function showAnswer() {
  element("welcome").hidden = true;
  element("assistant-card").hidden = false;
}
function archive() {
  if (element("assistant-card").hidden) return null;
  const pair = document.createElement("div");
  for (const id of ["user-card","assistant-card"]) {
    const card = element(id);
    if (card.hidden) continue;
    const copy = card.cloneNode(true);
    copy.removeAttribute("id");
    for (const child of copy.querySelectorAll("[id],[role],[tabindex]")) {
      child.removeAttribute("id");child.removeAttribute("role");child.removeAttribute("tabindex");
    }
    pair.append(copy);
  }
  if (turnId) pair.dataset.turnId=turnId;
  element("archive").append(pair);
  return pair;
}
function boundHistory() {
  const list = element("archive");
  while (list.childElementCount > 24) list.firstElementChild.remove();
}
function displayStatus(text) {element("status").textContent=text; element("mobile-status").textContent=text;}
window.jarvis.onMessage(event => {
  const message = element("message");
  if (event.type === "status") {
    displayStatus(event.text);
    if (event.text === "Connected" || /Disconnected|Access refused|refused connection|desktop token/.test(event.text)) {
      connected = event.text === "Connected";
      document.body.dataset.connection = connected ? "connected" : "offline";
      element("session").textContent = connected ? "Session connected" : "Session offline";
      controls(busy);
    }
  } else if (event.type === "delta") {
    showAnswer();
    if (measurement) {
      const now = performance.now(), m = measurement;
      if (!m.deltas) {
        m.firstUpdate = now; m.renderer_first_ms = now-m.start;
        requestAnimationFrame(() => { m.next_frame_ms=performance.now()-now; if(m.finished && measurement===m) Dashboard.timings(m,m.model); });
        stage("streaming","Streaming");
      } else m.render_gap_ms=Math.max(m.render_gap_ms,now-m.last);
      m.last=now; m.deltas++;
    }
    if (canObservePaint && measurement) {
      if (!streamNode) {
        const span=document.createElement("span");
        span.setAttribute("elementtiming",measurement.paintId);
        streamNode=document.createTextNode("");
        span.append(streamNode);message.replaceChildren(span);
      }
      streamNode.appendData(event.text);
    } else if (message.lastChild) message.lastChild.appendData(event.text);
    else message.append(document.createTextNode(event.text));
    keepVisible();
  } else if (event.type === "complete") {
    turnId = event.turnId;
    showAnswer();if (message.textContent !== event.text) message.textContent=event.text;
    if (event.model) {element("last-model").hidden=false;element("last-model").textContent=event.model;}
    if (measurement) {
      Object.assign(measurement,event.timings);
      measurement.finished=true;measurement.model=event.model;
      Dashboard.timings(measurement,event.model);
    }
    stage("completed","Reply complete");keepVisible();
  } else if (event.type === "error") {
    if (measurement && event.timings) {
      Object.assign(measurement,event.timings);
      measurement.finished=true;
      Dashboard.timings(measurement,null);
    }
    showAnswer();element("turn-status").textContent=event.text;
    stage("interrupted","Turn interrupted");keepVisible();
  } else if (event.type === "history" && !busy) {
    if (turnId !== event.turnId || !turnId) {
      const matches = Array.from(element("archive").children).find(pair =>
        event.turnId && pair.dataset.turnId === event.turnId);
      if (!element("user-card").hidden) archive();
      const earlierPrompt = matches?.querySelector(".turn.user p")?.textContent;
      element("user-card").hidden = !earlierPrompt;
      element("user-message").textContent = earlierPrompt || "";
      matches?.remove();
      boundHistory();
    }
    showAnswer();
    turnId=event.turnId;message.textContent=event.text;
    element("turn-status").textContent=["pending","interrupted"].includes(event.state) ? "Last turn "+event.state : "";
    stage("restored",event.text ? "Latest completed reply restored" : "Session restored");
    keepVisible();
  } else if (event.type === "idle") controls(false);
});
element("chat").onsubmit = async event => {
  event.preventDefault();
  if (busy || !connected || !promptBox.value.trim()) return;
  const text=promptBox.value, previousId=turnId, previousState=element("turn-status").textContent;
  const saved = ["welcome","user-card","assistant-card"].map(id=>element(id).hidden);
  const previous = element("message").textContent, previousUser=element("user-message").textContent;
  const previousStage = [document.body.dataset.generation,element("generation").textContent];
  const lastMeasurement=measurement;
  const archived=archive();turnId=null;
  streamNode=null;measurement = {start:performance.now(),deltas:0,render_gap_ms:0,paintId:"reply-"+(++sequence)};
  controls(true);stage("processing","Generating…");showAnswer();
  element("user-card").hidden=false;element("user-message").textContent=text;
  element("turn-status").textContent="";element("message").textContent="";
  follow=true;keepVisible();
  let sent=false;
  try {sent=await window.jarvis.sendMessage(text);} catch {}
  if (sent) {
    if(promptBox.value===text) promptBox.value="";
    boundHistory();
  } else {
    archived?.remove();turnId=previousId;measurement=lastMeasurement;
    ["welcome","user-card","assistant-card"].forEach((id,i)=>{element(id).hidden=saved[i];});
    element("message").textContent=previous;element("user-message").textContent=previousUser;
    element("turn-status").textContent=previousState;stage(...previousStage);
    controls(false);displayStatus("Message was not sent");
  }
};
element("stop").onclick=async()=>{
  try {await window.jarvis.stop();} catch {displayStatus("Could not stop the turn");}
};
element("history").onclick=async()=>{
  try {await window.jarvis.history();} catch {displayStatus("Could not restore history");}
};
promptBox.onkeydown=event=>{
  if (event.key==="Enter" && (event.ctrlKey || event.metaKey) && !event.isComposing && !event.repeat) {
    event.preventDefault();element("chat").requestSubmit();
  }
};
controls(false);
