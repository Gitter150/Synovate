import NeonGlyphs from "./NeonGlyphs.js";
import {renderProgress, renderReport, element, button, labels} from "./views.js";

/* ══════════════════════════════════════════════════════════════════
   NEON GLYPHS BACKGROUND + WARP TRANSITION + SPA ROUTING
   ══════════════════════════════════════════════════════════════════ */

const isExtract   = location.pathname.startsWith("/extract");
const landingEl   = document.getElementById("landing-page");
const extractorEl = document.getElementById("extractor-page");
const glyphsCanvas = document.getElementById("neon-glyphs-canvas");

const neonGlyphs = glyphsCanvas
  ? new NeonGlyphs(glyphsCanvas, {
      colors: ["#a6f3fa", "#ea6fe0", "#6fd6f7", "#d351b6", "#5aaef0"],
      cellSize: 16,
      depth: 12,
      tilt: 25,
      turn: 0,
      perspective: 60,
      sway: 0.5,
      density: 0.1,
      speed: 0.15,
      trails: 0.25,
      glow: 0.75,
      scramble: 0.5,
      fade: 0.75,
      aberration: 0.5,
      mouseInteraction: true,
      burstOnClick: true,
    })
  : null;

let isTransitioning = false;
const prefersReducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function showLanding() {
  isTransitioning = false;
  document.body.dataset.page = "landing";
  extractorEl.classList.remove("is-entering");
  extractorEl.hidden = true;
  landingEl.classList.remove("is-leaving");
  landingEl.hidden = false;
}

function showExtractorImmediate() {
  isTransitioning = false;
  document.body.dataset.page = "extract";
  landingEl.classList.remove("is-leaving");
  landingEl.hidden = true;
  extractorEl.classList.remove("is-entering");
  extractorEl.hidden = false;
}

function runExtractorTransition(afterComplete) {
  if (isTransitioning) return;
  if (prefersReducedMotion()) {
    showExtractorImmediate();
    history.pushState({}, "", "/extract");
    if (afterComplete) afterComplete();
    return;
  }

  isTransitioning = true;
  document.body.dataset.page = "extract";
  if (neonGlyphs) neonGlyphs.triggerWarp(750);

  landingEl.classList.add("is-leaving");

  setTimeout(() => {
    landingEl.hidden = true;
    landingEl.classList.remove("is-leaving");

    extractorEl.classList.add("is-entering");
    extractorEl.hidden = false;

    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        extractorEl.classList.remove("is-entering");
      });
    });

    history.pushState({}, "", "/extract");
    setTimeout(() => {
      isTransitioning = false;
      if (afterComplete) afterComplete();
    }, 380);
  }, 340);
}

function resetToSubmit() {
  clearTimeout(timer);
  run = null;
  reusedResult = false;
  revision = "";
  showAvailable = false;
  generation++;
  clearPending();
  if (get("file")) get("file").value = "";
  updateFile();
  if (get("constraints")) get("constraints").value = "";
  if (get("fresh")) get("fresh").checked = false;
  alertMsg();
  showQueue(false);
  display("submit");
  history.replaceState(null, "", "/extract");
}

/* SPA navigation */
document.addEventListener("click", (e) => {
  const lh = getL("landing-history");
  if (lh && !lh.hidden && !lh.contains(e.target) && e.target !== getL("landing-queue-btn")) {
    lh.hidden = true;
    getL("landing-queue-btn")?.setAttribute("aria-expanded", "false");
  }
  const eh = get("history");
  if (eh && !eh.hidden && !eh.contains(e.target) && e.target !== get("queue")) {
    showQueue(false);
  }

  const a = e.target.closest("a[href]");
  if (!a) return;
  const href = a.getAttribute("href");
  if (href === "/extract") {
    e.preventDefault();
    if (isTransitioning) return;
    if (!extractorEl.hidden) {
      resetToSubmit();
      return;
    }
    runExtractorTransition();
  } else if (href === "/") {
    e.preventDefault();
    if (isTransitioning) return;
    if (neonGlyphs) neonGlyphs.triggerWarp(550);
    history.pushState({}, "", "/");
    showLanding();
    run = null;
    generation = 0;
  }
});

document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  const lh = getL("landing-history");
  if (lh && !lh.hidden) {
    lh.hidden = true;
    getL("landing-queue-btn")?.setAttribute("aria-expanded", "false");
    getL("landing-queue-btn")?.focus();
  }
  const eh = get("history");
  if (eh && !eh.hidden) {
    showQueue(false);
    get("queue")?.focus();
  }
});

window.addEventListener("popstate", () => {
  if (isTransitioning) return;
  if (location.pathname.startsWith("/extract")) showExtractorImmediate();
  else showLanding();
});


/* ══════════════════════════════════════════════════════════════════
   LANDING PAGE LOGIC
   ══════════════════════════════════════════════════════════════════ */

const getL = (id) => document.getElementById(id);

getL("landing-queue-btn")?.addEventListener("click", async () => {
  const panel = getL("landing-history");
  const open  = panel.hidden;
  panel.hidden = !open;
  getL("landing-queue-btn").setAttribute("aria-expanded", String(open));
  if (!open) return;
  panel.replaceChildren(element("h2", "Evaluations"), element("p", "Loading…", "muted"));
  try {
    const items = await api("/api/queue");
    const list  = element("ul", "", "queue-list");
    for (const item of items) {
      const row     = element("li");
      const control = button(item.filename, () => {
        history.pushState({}, "", "/extract");
        showExtractorImmediate();
        setTimeout(() => select(item.id), 60);
      }, "plain");
      row.append(control, element("small", (item.deferred ? "Deferred" : labels[item.status]) +
        (item.demo ? " · Offline demo" : "")));
      list.append(row);
    }
    panel.lastChild.replaceWith(items.length ? list : element("p", "No evaluations yet.", "muted"));
  } catch (err) { panel.lastChild.textContent = err.message; }
});

getL("landing-demo-btn")?.addEventListener("click", async () => {
  const control = getL("landing-demo-btn");
  control.disabled = true;
  const form = new FormData();
  form.set("request_id", crypto.randomUUID());
  try {
    const data = await api("/api/demo", { method: "POST", body: form });
    runExtractorTransition(() => select(data.id));
  } catch (error) {
    showExtractorImmediate();
    history.pushState({}, "", "/extract");
    setTimeout(() => alertMsg(error.message), 60);
  } finally { control.disabled = false; }
});


/* ══════════════════════════════════════════════════════════════════
   EXTRACTOR PAGE LOGIC
   ══════════════════════════════════════════════════════════════════ */

const get = (id) => document.getElementById(id);
let file;
let run = new URLSearchParams(location.search).get("run");
let generation = 0;
let timer;
let revision = "";
let view = "submit";
let showAvailable = false;
let reusedResult  = false;
const pendingKey  = "synovate.pending-upload";

function uploadToken(selected, constraints) {
  const fingerprint = JSON.stringify([selected.name, selected.size, selected.lastModified, constraints]);
  try {
    const saved = JSON.parse(sessionStorage.getItem(pendingKey) || "null");
    if (saved?.fingerprint === fingerprint) return saved.id;
    const id = crypto.randomUUID();
    sessionStorage.setItem(pendingKey, JSON.stringify({ id, fingerprint }));
    return id;
  } catch { return crypto.randomUUID(); }
}
function clearPending() {
  try { sessionStorage.removeItem(pendingKey); } catch { /* unavailable */ }
}
get("new-evaluation")?.addEventListener("click", clearPending);

async function api(path, options = {}) {
  const response = await fetch(path, { signal: AbortSignal.timeout(15000), ...options });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw Error(typeof body.detail === "string" ? body.detail : "The local request failed.");
  return body;
}
function alertMsg(text = "") {
  const el = get("alert");
  if (!el) return;
  el.hidden = !text;
  el.textContent = text;
}
function display(name) {
  view = name;
  for (const id of ["submit", "progress", "results"]) {
    const el = get(id);
    if (el) el.hidden = id !== name;
  }
}
function updateFile(next) {
  get("error").textContent = "";
  file = next;
  if (next && (!/\.(pdf|docx|txt|md)$/i.test(next.name) || !next.size || next.size > 8388608)) {
    get("error").textContent = "Choose a non-empty PDF, DOCX, TXT or Markdown file up to 8 MB.";
    file = undefined;
    get("file").value = "";
  }
  get("selection").hidden = !file;
  get("start").disabled   = !file;
  if (file) {
    get("filename").textContent = file.name;
    get("size").textContent = file.size < 1024
      ? file.size + " bytes"
      : Math.round(file.size / 1024) + " KB";
  }
}
get("file")?.addEventListener("change", (e) => updateFile(e.target.files[0]));
get("remove")?.addEventListener("click", () => {
  get("file").value = ""; updateFile(); get("file").focus();
});
for (const name of ["dragover", "dragleave", "drop"]) {
  get("drop")?.addEventListener(name, (event) => {
    event.preventDefault();
    get("drop").classList.toggle("over", name === "dragover");
    if (name !== "drop" || get("file").disabled) return;
    if (event.dataTransfer.files.length === 1) updateFile(event.dataTransfer.files[0]);
    else { updateFile(); get("error").textContent = "Choose one synopsis for this evaluation."; }
  });
}
function select(id, reused = false) {
  if (!/^[a-f0-9]{32}$/.test(id || "")) return;
  run = id; reusedResult = reused; revision = ""; showAvailable = false;
  history.replaceState(null, "", "/extract?run=" + run);
  showQueue(false);
  if (get("progress")) get("progress").replaceChildren(element("h1", "Loading evaluation"));
  display("progress");
  poll(++generation);
}
get("upload")?.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!file || get("start").disabled) return;
  const form = new FormData();
  const constraints = get("constraints").value;
  form.set("file", file);
  form.set("request_id", uploadToken(file, constraints + "|fresh=" + get("fresh").checked));
  form.set("constraints", constraints);
  form.set("fresh", String(get("fresh").checked));
  const current = generation;
  for (const id of ["start", "file", "remove", "constraints", "fresh"]) get(id).disabled = true;
  get("error").textContent = "";
  try {
    const data = await api("/api/evaluations", { method: "POST", body: form });
    if (current === generation) { clearPending(); select(data.id, data.reused); }
  } catch (error) {
    if (current === generation) get("error").textContent = error.message;
  } finally {
    for (const id of ["file", "remove", "constraints", "fresh"]) get(id).disabled = false;
    get("start").disabled = !file;
  }
});
let demoId = crypto.randomUUID();
get("demo")?.addEventListener("click", async () => {
  const control = get("demo");
  control.disabled = true;
  const current = generation;
  const form = new FormData();
  form.set("request_id", demoId);
  try {
    const data = await api("/api/demo", { method: "POST", body: form });
    demoId = crypto.randomUUID();
    if (current === generation) select(data.id);
  } catch (error) {
    if (current === generation) alertMsg(error.message);
  } finally { control.disabled = false; }
});
function showQueue(open) {
  const h = get("history"), q = get("queue");
  if (h) h.hidden = !open;
  if (q) q.setAttribute("aria-expanded", String(open));
}
get("queue")?.addEventListener("click", async () => {
  const open = get("history").hidden;
  showQueue(open);
  if (!open) return;
  const panel = get("history");
  panel.replaceChildren(element("h2", "Evaluations"), element("p", "Loading…", "muted"));
  try {
    const items = await api("/api/queue");
    const list  = element("ul", "", "queue-list");
    for (const item of items) {
      const row = element("li");
      const control = button(item.filename, () => select(item.id), "plain");
      row.append(control, element("small",
        (item.deferred ? "Deferred" : labels[item.status]) + (item.demo ? " · Offline demo" : "")));
      list.append(row);
    }
    panel.lastChild.replaceWith(items.length ? list : element("p", "No evaluations yet.", "muted"));
  } catch (error) { panel.lastChild.textContent = error.message; }
});
async function action(name, control) {
  control.disabled = true;
  const id = run;
  try {
    await api("/api/evaluations/" + id + "/actions/" + name, { method: "POST" });
    if (id === run) toggleResults(false);
  } catch (error) {
    if (id === run) alertMsg(error.message);
    control.disabled = false;
  }
}
function toggleResults(active) {
  showAvailable = active; revision = ""; poll(++generation);
}
function announce(text) {
  const el = document.getElementById("live-status");
  if (el && el.textContent !== text) el.textContent = text;
}
async function poll(current) {
  clearTimeout(timer);
  const id = run;
  if (!id || current !== generation) return;
  try {
    const data = await api("/api/evaluations/" + id);
    if (current !== generation) return;
    const results = data.status === "completed" || showAvailable;
    const key = [data.updated, data.status, data.pending_action, data.sources_found,
      data.sources_inspected, data.formats.join(), data.usage.model_attempts,
      results ? "" : Math.floor((data.server_time - data.created) / 60)].join("|");
    if (view !== (results ? "results" : "progress") || key !== revision) {
      if (results) {
        const report = await api("/api/evaluations/" + id + "/report");
        if (current !== generation) return;
        renderReport(get("results"), report, data, () => toggleResults(false), action, alertMsg);
        if (reusedResult) get("results").prepend(element("p",
          "Opened the matching completed evaluation. Choose a fresh evaluation on the upload form to run it again.", "notice"));
        announce(data.filename + " evaluation report ready.");
      } else {
        renderProgress(get("progress"), data, action, () => toggleResults(true));
        const activeStage = data.stages?.find((s) => s.id === data.stage)?.label || data.stage;
        announce(data.filename + ": " + (labels[data.status] || data.status) + (activeStage ? " — " + activeStage : ""));
      }
      display(results ? "results" : "progress");
      revision = key;
    }
    alertMsg();
    if (["completed", "cancelled"].includes(data.status)) return;
  } catch (error) {
    if (current !== generation) return;
    alertMsg(error.message);
  }
  if (current === generation) timer = setTimeout(() => poll(current), 2000);
}


/* ══════════════════════════════════════════════════════════════════
   BOOT
   ══════════════════════════════════════════════════════════════════ */

if (isExtract || run) {
  showExtractorImmediate();
  if (run) setTimeout(() => select(run), 60);
} else {
  showLanding();
}
