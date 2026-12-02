"use strict";
// Only packaged stylesheets may be registered. hud.css supplies the system-color fallback.
const Dashboard = (() => {
  const el = id => document.getElementById(id);
  const views = {conversation:"Conversation",diagnostics:"Diagnostics",settings:"Settings"};
  const themes = Object.freeze({"aurora-hud":{name:"Aurora HUD",css:"themes/aurora-hud.css"}});
  function selectTheme(id) {
    const selected = Object.hasOwn(themes,id) ? id : "aurora-hud";
    document.documentElement.dataset.theme=selected;
    theme.dataset.themeId=selected;
    if (theme.getAttribute("href")!==themes[selected].css) theme.setAttribute("href",themes[selected].css);
    themeStatus();
  }
  const theme = el("theme");
  function themeStatus() {
    const name = themes[theme.dataset.themeId]?.name;
    el("theme-name").textContent = theme.sheet && name ? name : "System fallback";
  }
  theme.addEventListener("error",themeStatus);
  theme.addEventListener("load",themeStatus);
  selectTheme(document.documentElement.dataset.theme);
  for (const starter of document.querySelectorAll("[data-starter]")) {
    starter.onclick = () => {
      const prompt = el("prompt");
      if (!prompt.value) prompt.value = starter.dataset.starter;
      prompt.focus();
    };
  }
  for (const button of document.querySelectorAll("nav [data-view]")) {
    button.onclick = () => {
      const selected = button.dataset.view;
      for (const key of Object.keys(views)) el(key).hidden = key !== selected;
      for (const link of document.querySelectorAll("nav [data-view]")) link.removeAttribute("aria-current");
      button.setAttribute("aria-current","page");
      el("location").textContent = views[selected];
      el(selected).querySelector("h1").focus();
    };
  }
  for (const [id,attr,on,off] of [["motion","motion","reduced","system"],["larger","large","true","false"]]) {
    const input = el(id);
    try { input.checked = localStorage.getItem("appearance-"+id) === "on"; } catch {}
    const apply = () => { document.body.dataset[attr] = input.checked ? on : off; };
    apply();
    input.onchange = () => {
      apply();
      try { localStorage.setItem("appearance-"+id,input.checked ? "on" : "off"); } catch {}
    };
  }
  const labels = {
    router_ms:"Routing", router_calls:"Router model calls", prompt_chars:"Assembled prompt characters", prompt_tokens:"Ollama prompt tokens",
    dispatch_ms:"Model dispatch after backend admission", frame_ms:"First Ollama frame after dispatch", load_ms:"Ollama model load",
    content_ms:"Ollama first content after dispatch", prefill_ms:"Ollama prompt evaluation", decode_ms:"Ollama generation", output_tokens:"Ollama output tokens",
    ws_first_ms:"Backend first delta after admission", ws_gap_ms:"Longest backend delta gap",
    handshake_ms:"Desktop chat socket open", main_first_ms:"First delta at desktop main", main_gap_ms:"Longest main-process delta gap",
    total_ms:"Desktop main completion", renderer_first_ms:"First renderer update after submit", render_gap_ms:"Longest renderer delta gap",
    paint_ms:"First update to Chromium text presentation", next_frame_ms:"First update to next animation frame", deltas:"Received deltas"
  };
  function timings(values, model) {
    if (model) el("model").textContent = model;
    const rows=el("timing-rows");
    rows.replaceChildren();
    for (const [key,label] of Object.entries(labels)) {
      const n=values[key];
      if (!Number.isFinite(n) || n<0) continue;
      const term=document.createElement("dt"), value=document.createElement("dd");
      term.textContent=label;value.textContent=Math.round(n)+(key.endsWith("_ms") ? " ms" : "");
      rows.append(term,value);
    }
  }
  return Object.freeze({timings,selectTheme});
})();
