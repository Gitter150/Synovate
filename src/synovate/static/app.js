import {renderLoading, renderProgress, renderReport, element, button, labels, statusTone} from "./views.js";

const get = (id) => document.getElementById(id);
let file;
let run = new URLSearchParams(location.search).get("run");
let generation = 0;
let timer;
let revision = "";
let view = "submit";
let showAvailable = false;
let reusedResult = false;
const pendingKey = "synovate.pending-upload";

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
get("new-evaluation").addEventListener("click", clearPending);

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
  view = name;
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
function select(id, reused = false) {
  if (!/^[a-f0-9]{32}$/.test(id || "")) return;
  run = id;
  reusedResult = reused;
  revision = "";
  showAvailable = false;
  history.replaceState(null, "", "/?run=" + run);
  showQueue(false);
  renderLoading(get("progress"));
  display("progress");
  poll(++generation);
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
get("demo").addEventListener("click", async () => {
  const control = get("demo");
  control.disabled = true;
  const current = generation;
  const form = new FormData();
  form.set("request_id", demoId);
  try {
    const data = await api("/api/demo", {method: "POST", body: form});
    demoId = crypto.randomUUID();
    if (current === generation) select(data.id);
  } catch (error) {
    if (current === generation) alert(error.message);
  } finally { control.disabled = false; }
});
function showQueue(open) {
  get("history").hidden = !open;
  get("queue").setAttribute("aria-expanded", String(open));
}
get("queue").addEventListener("click", async () => {
  const open = get("history").hidden;
  showQueue(open);
  if (!open) return;
  const panel = get("history");
  panel.replaceChildren(element("h2", "Evaluations"), element("p", "Loading…", "muted"));
  try {
    const items = await api("/api/queue");
    const list = element("ul", "", "queue-list");
    for (const item of items) {
      const row = element("li");
      if (item.id === run) row.classList.add("queue-active");
      const control = button(item.filename, () => select(item.id), "plain");
      if (item.id === run) control.setAttribute("aria-current", "true");
      const meta = element("span", "", "queue-meta");
      const labelText = item.deferred ? "Deferred" : (labels[item.status] || item.status);
      const tone = item.deferred ? "caution" : statusTone(item.status);
      meta.append(element("span", labelText, "result-badge tone-" + tone));
      if (item.demo) meta.append(element("small", "Demo"));
      row.append(control, meta);
      list.append(row);
    }
    panel.lastChild.replaceWith(items.length ? list : element("p", "No evaluations yet.", "muted"));
  } catch (error) { panel.lastChild.textContent = error.message; }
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
      } else {
        renderProgress(get("progress"), data, action, () => toggleResults(true));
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
if (run) select(run);
