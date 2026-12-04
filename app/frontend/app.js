"use strict";

const COLORS = { dapt: "#3b82c4", sft: "#d9922b", dpo: "#2f7d4f" };
const SUGGESTIONS = [  // each one was run on the final DPO model and gave an accurate, complete answer
  { icon: "🌾", q: "What is crop rotation and why is it important?" },
  { icon: "🧪", q: "Why is soil pH important for crops?" },
  { icon: "🍃", q: "What are the symptoms of nitrogen deficiency in plants?" },
  { icon: "🐛", q: "What are common pests that attack apple trees?" },
  { icon: "💧", q: "What is drip irrigation and what are its benefits?" },
  { icon: "🌿", q: "What is mulching and what are its benefits?" },
];
const $ = (id) => document.getElementById(id);
let MODELS = [];
let selected = "dpo";

/* ---------- helpers ---------- */
function el(tag, props = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") n.className = v;
    else if (k === "style") Object.assign(n.style, v);
    else n[k] = v; // textContent only: model output is untrusted, never innerHTML
  }
  kids.forEach((c) => n.append(c));
  return n;
}
const setVar = (node, color) => node.style.setProperty("--c", color);

async function api(path, body) {
  const res = await fetch("/api" + path, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!res.ok) {
    let d = res.statusText;
    try { const j = await res.json(); d = typeof j.detail === "string" ? j.detail : j.detail.map((x) => x.msg).join("; "); } catch (_) {}
    throw new Error(d);
  }
  return res.json();
}
const stats = (r) => `${r.new_tokens} tokens · ${(r.latency_ms / 1000).toFixed(1)}s · ${r.tokens_per_second} tok/s`;
const labelOf = (k) => (MODELS.find((m) => m.key === k) || {}).label || "LaYRA-" + k.toUpperCase();  // fallback if the model list has not loaded yet
function bindRange(i, o, fmt = (v) => v) { const a = $(i), b = $(o); const f = () => (b.textContent = fmt(a.value)); a.addEventListener("input", f); f(); }

/* ---------- navigation ---------- */
function show(view) {
  document.querySelectorAll(".navbtn").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === "view-" + view));
  $("chat-settings").style.display = view === "chat" ? "" : "none";
  if (view === "eval") loadEval();
  history.replaceState(null, "", "#" + view);
}
document.querySelectorAll(".navbtn").forEach((b) => b.addEventListener("click", () => show(b.dataset.view)));
window.addEventListener("hashchange", () => { const v = location.hash.slice(1); if ($("view-" + v)) show(v); });  // back/forward buttons and direct links

/* ---------- startup ---------- */
async function init() {
  $("chips").replaceChildren(...SUGGESTIONS.map(({ icon, q }) => el("button", { class: "chip", type: "button", onclick: () => ask(q) },
    el("span", { class: "chip-icon", textContent: icon }), q)));
  try {
    const [health, models] = await Promise.all([api("/health"), api("/models")]);
    MODELS = models;
    const badge = $("engine-badge");
    badge.textContent = health.engine === "mock" ? "Demo mode (mock)" : `Live · ${health.engine} · ${health.device}`;
    badge.className = "pill " + (health.engine === "mock" ? "mock" : "real");
    badge.title = health.engine_note;
    if (health.engine === "mock") { $("banner").hidden = false; $("banner").textContent = "Demo mode: " + health.engine_note; }
    renderModels();
  } catch (e) { $("engine-badge").textContent = "backend unreachable"; }
  show(location.hash.slice(1) && $("view-" + location.hash.slice(1)) ? location.hash.slice(1) : "chat");
}

function renderModels() {
  $("model-list").replaceChildren(...MODELS.map((m) => {
    const lab = el("label", { class: "model" + (m.key === selected ? " sel" : "") + (m.available ? "" : " off") },
      el("input", { type: "radio", name: "model", value: m.key, checked: m.key === selected, disabled: !m.available }),
      el("b", { textContent: `${m.label}` }),
      el("span", { textContent: m.available ? m.description : "weights not found" }));
    setVar(lab, COLORS[m.key]);
    lab.addEventListener("click", () => { if (m.available) { selected = m.key; renderModels(); } });
    return lab;
  }));
}
bindRange("set-temp", "set-temp-o", (v) => Number(v).toFixed(1));
bindRange("set-max", "set-max-o");

/* ---------- chat (streaming) ---------- */
function scrollDown() { const s = $("chat-scroll"); s.scrollTop = s.scrollHeight; }
let busy = false;

async function ask(question) {
  question = question.trim();
  if (!question || busy) return;
  busy = true; $("send").disabled = true;
  $("empty").style.display = "none";
  const model = selected;

  $("messages").append(el("div", { class: "msg user" }, el("div", { class: "bubble", textContent: question })));
  const who = el("div", { class: "who", textContent: labelOf(model) }); setVar(who, COLORS[model]);
  const body = el("div", { class: "body" }, el("span", { class: "dots" }, el("i"), el("i"), el("i")));
  const status = el("div", { class: "status", textContent: "Loading the model and writing an answer… the first reply can take a minute on CPU." });
  const meta = el("div", { class: "meta" });
  const bubble = el("div", { class: "bubble" }, who, status, body, meta);
  $("messages").append(el("div", { class: "msg bot" }, el("div", { class: "avatar", textContent: "🌾" }), bubble));
  scrollDown();

  try {
    const res = await fetch("/api/generate/stream", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model, question, temperature: Number($("set-temp").value), max_new_tokens: Number($("set-max").value) }),
    });
    if (!res.ok) throw new Error((await res.json()).detail || res.statusText);
    const reader = res.body.getReader(), dec = new TextDecoder();
    let buf = "", first = true;
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf("\n\n")) >= 0) {
        const line = buf.slice(0, i).trim(); buf = buf.slice(i + 2);
        if (!line.startsWith("data:")) continue;
        const ev = JSON.parse(line.slice(5));
        if (ev.token) {
          if (first) { body.textContent = ""; body.classList.add("typing"); status.remove(); first = false; }
          body.textContent += ev.token; scrollDown();
        } else if (ev.done) {
          if (ev.off_topic) { bubble.classList.add("scope"); meta.textContent = ""; }  // scope note, not a model answer
          else meta.textContent = stats(ev);
        }
        else if (ev.error) throw new Error(ev.error);
      }
    }
    if (first) { body.textContent = "(no answer)"; status.remove(); }
  } catch (e) {
    status.remove(); body.textContent = ""; body.append(el("span", { class: "err", textContent: e.message }));
  } finally {
    body.classList.remove("typing"); busy = false; $("send").disabled = false; scrollDown(); $("chat-input").focus();
  }
}

const input = $("chat-input");
input.addEventListener("input", () => { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 160) + "px"; });
input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("composer").requestSubmit(); } });
$("composer").addEventListener("submit", (e) => { e.preventDefault(); const q = input.value; input.value = ""; input.style.height = "auto"; ask(q); });

/* ---------- compare ---------- */
async function randomSample(targetInput) {
  try {
    const { samples } = await api("/samples");
    if (!samples.length) throw new Error("No evaluation CSV found on the server.");
    $(targetInput).value = samples[0].question;
    return samples[0];
  } catch (e) { alert(e.message); }
}
$("cmp-rand").addEventListener("click", async () => {
  const s = await randomSample("cmp-q");
  const r = $("cmp-ref");
  if (s) { r.hidden = false; r.replaceChildren(el("b", { textContent: "Reference answer: " }), s.reference); }
});
$("cmp-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const question = $("cmp-q").value.trim();
  if (!question) return $("cmp-q").focus();
  const btn = $("cmp-go"), out = $("cmp-out"), wait = $("cmp-wait");
  btn.disabled = true;
  out.replaceChildren(...["dapt", "sft", "dpo"].map((k) => {
    const c = el("div", { class: "card" }, el("h3", { textContent: labelOf(k) }), el("div", { class: "sk" }), el("div", { class: "sk" }), el("div", { class: "sk" }));
    setVar(c, COLORS[k]); return c;
  }));
  const t0 = Date.now(); wait.hidden = false;
  const tick = setInterval(() => (wait.textContent = `Running the three models one after another… ${Math.round((Date.now() - t0) / 1000)}s elapsed (about a minute per model on CPU)`), 500);
  try {
    const data = await api("/compare", { question });
    if (data.off_topic) { out.replaceChildren(el("div", { class: "scope-note", textContent: data.message })); return; }
    out.replaceChildren(...data.results.map((r) => {
      const spec = MODELS.find((m) => m.key === r.model) || {};
      const c = el("div", { class: "card" }, el("h3", { textContent: r.label }), el("div", { class: "sub", textContent: spec.description || "" }),
        r.error ? el("div", { class: "err", textContent: r.error }) : el("div", { class: "body", textContent: r.answer || "(empty)" }),
        r.error ? "" : el("div", { class: "meta", textContent: stats(r) }));
      setVar(c, COLORS[r.model]); return c;
    }));
  } catch (err) { out.replaceChildren(el("div", { class: "err", textContent: err.message })); }
  finally { clearInterval(tick); wait.hidden = true; btn.disabled = false; }
});

/* ---------- evaluation ---------- */
const METRICS = [["bertscore", "BERTScore F1"], ["rouge1", "ROUGE-1"], ["rouge2", "ROUGE-2"], ["rougeL", "ROUGE-L"]];
let evalDone = false;
async function loadEval() {
  if (evalDone) return;
  try {
    const { models } = await api("/metrics");
    if (!models.length) { $("eval-chart").textContent = "No metrics CSV found on the server."; return; }
    $("eval-chart").replaceChildren(...METRICS.map(([k, name]) => {
      const box = el("div", { class: "metric" }, el("h4", { textContent: name }));
      const top = Math.max(...models.map((m) => m.scores[k]), 1e-9); // bars scaled to the best score in this chart
      models.forEach((m) => {
        const row = el("div", { class: "bar" }, el("span", { textContent: m.model.toUpperCase() }),
          el("span", { class: "track" }, el("span", { class: "fill", style: { width: (m.scores[k] / top) * 100 + "%" } })),
          el("span", { class: "pct", textContent: m.scores[k].toFixed(3) }));
        setVar(row, COLORS[m.model]); box.append(row);
      });
      return box;
    }));
    const best = Object.fromEntries(METRICS.map(([k]) => [k, Math.max(...models.map((m) => m.scores[k]))]));
    $("eval-table").replaceChildren(
      el("tr", {}, el("th", { textContent: "Model" }), ...METRICS.map(([, n]) => el("th", { textContent: n }))),
      ...models.map((m) => el("tr", {}, el("td", { textContent: m.label }),
        ...METRICS.map(([k]) => el("td", { class: m.scores[k] === best[k] ? "best" : "", textContent: m.scores[k].toFixed(4) })))));
    evalDone = true;
  } catch (e) { $("eval-chart").textContent = e.message; }
}

init();
