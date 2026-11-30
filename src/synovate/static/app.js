import NeonGlyphs from "./NeonGlyphs.js";
import {renderLoading, renderProgress, renderReport, element, button, labels, statusTone} from "./views.js";

const get = (id) => document.getElementById(id);
const landing = get("landing-page");
const workspace = get("extractor-page");
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
let glyphs;
let file;
let run = null;
let generation = 0;
let timer;
let submitTimer;
let revision = "";
let view = "submit";
let showAvailable = false;
let reusedResult = false;
const pendingKey = "synovate.pending-upload";

function updateBackground() {
  if (reducedMotion.matches) {
    glyphs?.destroy();
    glyphs = undefined;
    get("neon-glyphs-canvas").hidden = true;
  } else if (!glyphs) {
    const canvas = get("neon-glyphs-canvas");
    canvas.hidden = false;
    glyphs = new NeonGlyphs(canvas, {
      colors: ["#a6f3fa", "#ea6fe0", "#6fd6f7", "#d351b6", "#5aaef0"],
      cellSize: 16, depth: 12, tilt: 25, turn: 0, perspective: 60,
      sway: 0.5, density: 0.1, speed: 0.15, trails: 0.25, glow: 0.75,
      scramble: 0.5, fade: 0.75, aberration: 0.5, mouseInteraction: true, burstOnClick: true,
    });
  }
}
reducedMotion.addEventListener("change", updateBackground);
updateBackground();

function showWorkspace(open, animate = false) {
  if (workspace.hidden !== open) return;
  workspace.hidden = !open;
  landing.hidden = open;
  get("skip-link").href = open ? "#main" : "#landing-main";
  if (animate && !reducedMotion.matches) {
    glyphs?.triggerWarp(open ? 750 : 550);
    (open ? workspace : landing).animate(
      [{opacity: 0, transform: "translateY(10px) scale(1.01)", filter: "blur(4px)"},
        {opacity: 1, transform: "none", filter: "none"}],
      {duration: 580, easing: "cubic-bezier(0.16, 1, 0.3, 1)"},
    );
  }
}

function uploadToken(selected, constraints) {
  const fingerprint = JSON.stringify([selected.name, selected.size, selected.lastModified, constraints]);
  try {
    const saved = JSON.parse(sessionStorage.getItem(pendingKey) || "null");
    if (saved?.fingerprint === fingerprint) return saved.id;
    const id = crypto.randomUUID();
    sessionStorage.setItem(pendingKey, JSON.stringify({id, fingerprint}));
    return id;
  } catch { return crypto.randomUUID(); }
}

function clearPending() {
  try { sessionStorage.removeItem(pendingKey); } catch { /* Storage may be unavailable. */ }
}

function resetRun() {
  clearTimeout(timer);
  clearTimeout(submitTimer);
  generation++;
  run = null;
  revision = "";
  showAvailable = false;
  reusedResult = false;
  showQueue(false);
  showQueue(false, true);
  alert();
}

function goSubmit() {
  resetRun();
  display("submit");
  refreshActiveBanner();
}

document.addEventListener("click", (event) => {
  const link = event.target.closest("a[href]");
  if (!link || event.defaultPrevented || event.button !== 0 ||
    event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  const target = link.getAttribute("href");
  if (target !== "/" && target !== "/extract") return;
  event.preventDefault();
  if (link.id === "new-evaluation") clearPending();
  if (location.pathname + location.search !== target) history.pushState(null, "", target);
  route(true);
  get(target === "/" ? "landing-main" : "main").focus({preventScroll: true});
});

function route(animate = false) {
  const target = new URLSearchParams(location.search).get("run");
  const validRun = /^[a-f0-9]{32}$/.test(target || "");
  if (validRun) {
    if (target !== run) select(target, false, false);
  } else if (location.pathname === "/extract" || target) {
    showWorkspace(true, animate);
    goSubmit();
  } else {
    resetRun();
    showWorkspace(false, animate);
  }
}
window.addEventListener("popstate", () => route());

async function api(path, options = {}) {
  const response = await fetch(path, {signal: AbortSignal.timeout(15000), ...options});
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw Error(typeof body.detail === "string" ? body.detail : "The local request failed.");
  return body;
}
function alert(text = "") {
  get("alert").hidden = !text;
  get("alert").textContent = text;
}
function display(name) {
  if (view !== name) workspace.scrollTop = 0;
  view = name;
  workspace.dataset.view = name;
  for (const id of ["submit", "progress", "results"]) get(id).hidden = id !== name;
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
  get("start").disabled = !file;
  if (file) {
    get("filename").textContent = file.name;
    get("size").textContent = file.size < 1024 ? file.size + " bytes" : Math.round(file.size / 1024) + " KB";
  }
}
get("file").addEventListener("change", (event) => updateFile(event.target.files[0]));
get("remove").addEventListener("click", () => {
  get("file").value = "";
  updateFile();
  get("file").focus();
});
for (const name of ["dragover", "dragleave", "drop"]) {
  get("drop").addEventListener(name, (event) => {
    event.preventDefault();
    get("drop").classList.toggle("over", name === "dragover");
    if (name !== "drop" || get("file").disabled) return;
    if (event.dataTransfer.files.length === 1) updateFile(event.dataTransfer.files[0]);
    else {
      updateFile();
      get("error").textContent = "Choose one synopsis for this evaluation.";
    }
  });
}
function select(id, reused = false, push = true) {
  if (!/^[a-f0-9]{32}$/.test(id || "")) return;
  showWorkspace(true, push);
  clearTimeout(submitTimer);
  run = id;
  reusedResult = reused;
  revision = "";
  showAvailable = false;
  const targetUrl = "/extract?run=" + run;
  if (push && (location.pathname !== "/extract" || new URLSearchParams(location.search).get("run") !== run)) {
    history.pushState({run}, "", targetUrl);
  }
  showQueue(false);
  showQueue(false, true);
  renderLoading(get("progress"));
  display("progress");
  poll(++generation);
}

async function refreshActiveBanner() {
  clearTimeout(submitTimer);
  const banner = get("active-banner");
  if (workspace.hidden || view !== "submit") return;
  const current = generation;
  try {
    const items = await api("/api/queue");
    if (current !== generation) return;
    const active = items.filter((item) => ["running", "queued", "waiting_retry"].includes(item.status));
    if (!active.length) {
      banner.hidden = true;
      banner.replaceChildren();
      return;
    }
    const header = element("div", "", "active-banner-head");
    header.append(
      element("strong", `${active.length} active evaluation${active.length === 1 ? "" : "s"} running in background`),
      element("small", "You can submit another synopsis or return to any live progress view.", "muted"),
    );
    const list = element("ul", "", "active-banner-list");
    for (const item of active) {
      const row = element("li");
      const info = element("div", "", "active-banner-info");
      const labelText = item.deferred ? "Deferred" : (labels[item.status] || item.status);
      const stagePart = item.status === "running" && item.stage_label ? " · " + item.stage_label : "";
      const badge = element("span", labelText + stagePart, "result-badge tone-" + (item.deferred ? "caution" : statusTone(item.status)));
      info.append(element("span", item.filename, "active-banner-name"), badge);
      const viewBtn = button("View progress", () => select(item.id), "button");
      row.append(info, viewBtn);
      list.append(row);
    }
    banner.replaceChildren(header, list);
    banner.hidden = false;
  } catch {
    /* Banner refresh is opportunistic on the submit page. */
  } finally {
    if (current === generation) submitTimer = setTimeout(refreshActiveBanner, 4000);
  }
}
get("upload").addEventListener("submit", async (event) => {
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
    const data = await api("/api/evaluations", {method: "POST", body: form});
    if (current === generation) {
      clearPending();
      select(data.id, data.reused);
    }
  } catch (error) {
    if (current === generation) get("error").textContent = error.message;
  } finally {
    for (const id of ["file", "remove", "constraints", "fresh"]) get(id).disabled = false;
    get("start").disabled = !file;
  }
});
let demoId = crypto.randomUUID();
const demoControls = [get("demo"), get("landing-demo-btn")];
async function startDemo() {
  const message = get("landing-alert");
  message.hidden = true;
  for (const control of demoControls) control.disabled = true;
  const current = generation;
  const form = new FormData();
  form.set("request_id", demoId);
  try {
    const data = await api("/api/demo", {method: "POST", body: form});
    demoId = crypto.randomUUID();
    if (current === generation) select(data.id);
  } catch (error) {
    if (current !== generation) return;
    if (landing.hidden) alert(error.message);
    else {
      message.textContent = error.message;
      message.hidden = false;
    }
  } finally {
    for (const control of demoControls) control.disabled = false;
  }
}
for (const control of demoControls) control.addEventListener("click", startDemo);

const queueControls = [get("queue"), get("landing-queue-btn")];
function showQueue(open, onLanding = false) {
  const control = queueControls[Number(onLanding)];
  get(control.getAttribute("aria-controls")).hidden = !open;
  control.setAttribute("aria-expanded", String(open));
}
async function toggleQueue(event) {
  const control = event.currentTarget;
  const panel = get(control.getAttribute("aria-controls"));
  const open = panel.hidden;
  showQueue(open, control.id === "landing-queue-btn");
  if (!open) return;
  panel.replaceChildren(element("h2", "Evaluations"), element("p", "Loading…", "muted"));
  try {
    const items = await api("/api/queue");
    const list = element("ul", "", "queue-list");
    for (const item of items) {
      const row = element("li");
      if (item.id === run) row.classList.add("queue-active");
      const control = button(item.filename, () => {
        select(item.id);
        get("main").focus({preventScroll: true});
      }, "plain");
      if (item.id === run) control.setAttribute("aria-current", "true");
      const meta = element("span", "", "queue-meta");
      const labelText = item.deferred ? "Deferred" : (labels[item.status] || item.status);
      const stagePart = item.status === "running" && item.stage_label ? " · " + item.stage_label : "";
      const tone = item.deferred ? "caution" : statusTone(item.status);
      meta.append(element("span", labelText + stagePart, "result-badge tone-" + tone));
      if (item.demo) meta.append(element("small", "Demo"));
      row.append(control, meta);
      list.append(row);
    }
    panel.lastChild.replaceWith(items.length ? list : element("p", "No evaluations yet.", "muted"));
  } catch (error) { panel.lastChild.textContent = error.message; }
}
for (const control of queueControls) control.addEventListener("click", toggleQueue);
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  const onLanding = workspace.hidden;
  const control = queueControls[Number(onLanding)];
  if (control.getAttribute("aria-expanded") !== "true") return;
  showQueue(false, onLanding);
  control.focus();
});
async function action(name, control) {
  control.disabled = true;
  const id = run;
  try {
    await api("/api/evaluations/" + id + "/actions/" + name, {method: "POST"});
    if (id === run) toggleResults(false);
  } catch (error) {
    if (id === run) alert(error.message);
    control.disabled = false;
  }
}
function toggleResults(active) {
  showAvailable = active;
  revision = "";
  poll(++generation);
}
function announce(text) {
  const status = get("live-status");
  if (status.textContent !== text) status.textContent = text;
}
async function poll(current) {
  clearTimeout(timer);
  const id = run;
  if (!id || current !== generation) return;
  try {
    const data = await api("/api/evaluations/" + id);
    if (current !== generation) return;
    const results = data.status === "completed" || showAvailable;
    const key = [data.updated, data.status, data.stage, data.current_pass, data.reading_progress?.pages_inspected,
      data.pending_action, data.sources_found, data.sources_inspected, data.formats.join(),
      data.usage.model_attempts, results ? "" : Math.floor((data.server_time - data.created) / 60)].join("|");
    if (view !== (results ? "results" : "progress") || key !== revision) {
      if (results) {
        const report = await api("/api/evaluations/" + id + "/report");
        if (current !== generation) return;
        renderReport(get("results"), report, data, () => toggleResults(false), action, alert);
        if (reusedResult) get("results").prepend(element("p",
          "Opened the matching completed evaluation. Choose a fresh evaluation on the upload form to run it again.", "notice"));
        announce(data.filename + " evaluation report ready.");
      } else {
        renderProgress(get("progress"), data, action, () => toggleResults(true));
        const stage = data.stages?.find((item) => item.id === data.stage)?.label;
        announce(data.filename + ": " + (labels[data.status] || data.status) + (stage ? " · " + stage : ""));
      }
      display(results ? "results" : "progress");
      revision = key;
    }
    alert();
    if (["completed", "cancelled"].includes(data.status)) return;
  } catch (error) {
    if (current !== generation) return;
    alert(error.message);
  }
  if (current === generation) timer = setTimeout(() => poll(current), 2000);
}
route();
