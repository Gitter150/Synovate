import {renderProgress, renderReport, element, button, labels} from "./views.js";

/* ══════════════════════════════════════════════════════════════════
   SAND MURMURATION PARTICLE SYSTEM  v4
   ──────────────────────────────────────────────────────────────────
   Fine glowing sand grains that continuously flow like a murmuration:
     PAGE     – sand grains form the document/page icon (thick outer
                border + horizontal text bars, last bar shorter) while
                continuously shimmering with organic wave motion.
     BURST    – cursor moved; sand lifts off the page in a swirling wave
                toward the cursor.
     FOLLOW   – sand streams and swirls around the cursor like a living
                murmuration flock / wind-blown sand.
     RETURN   – cursor idle ≥2.5 s; sand flows back in curving streams
                into the page design.
══════════════════════════════════════════════════════════════════ */

class PaperParticleSystem {
  constructor(canvas) {
    this.canvas    = canvas;
    this.ctx       = canvas.getContext("2d");
    this.W         = 0;
    this.H         = 0;
    this.mouse     = { x: 0, y: 0, vx: 0, vy: 0 };
    this.hasMouse  = false;
    this.lastMove  = 0;
    this.state     = "PAGE";   // PAGE | BURST | FOLLOW | RETURN
    this.burstTick = 0;
    this.time      = 0;
    this.particles = [];
    this.raf       = null;

    this._onResize = () => { this.resize(); this.rebuildTargets(); };
    window.addEventListener("resize", this._onResize);
    this.resize();
    this.buildPageTargets();
    this.spawn();
  }

  /* ── geometry ───────────────────────────────────────────────── */

  resize() {
    this.W = this.canvas.width  = window.innerWidth;
    this.H = this.canvas.height = window.innerHeight;
  }

  /* Build sand target positions matching the document/page icon:
     - Thick outer border frame
     - 5 thick horizontal bars inside (5th bar ~62% width)
     Positioned on the right-center on wide screens so it sits cleanly
     beside the hero description.                                      */
  buildPageTargets() {
    const W = this.W, H = this.H;
    const pgW = Math.min(280, Math.max(180, W * 0.25));
    const pgH = pgW * 1.28;
    const pgX = W > 900 ? W * 0.69 - pgW / 2 : W / 2 - pgW / 2;
    const pgY = H / 2 - pgH / 2;

    this.page = { x: pgX, y: pgY, w: pgW, h: pgH };
    this.pageTargets = [];

    const borderT = Math.max(10, pgW * 0.055);
    const addBand = (x0, y0, w, h, count) => {
      for (let i = 0; i < count; i++) {
        this.pageTargets.push({
          x: x0 + Math.random() * w,
          y: y0 + Math.random() * h,
        });
      }
    };

    // Outer frame (top, bottom, left, right)
    addBand(pgX, pgY, pgW, borderT, 180);
    addBand(pgX, pgY + pgH - borderT, pgW, borderT, 180);
    addBand(pgX, pgY + borderT, borderT, pgH - borderT * 2, 210);
    addBand(pgX + pgW - borderT, pgY + borderT, borderT, pgH - borderT * 2, 210);

    // Inner horizontal text bars (matching the uploaded page icon)
    const padX   = borderT + pgW * 0.11;
    const innerW = pgW - padX * 2;
    const barH   = Math.max(8, pgW * 0.048);
    const barCount = 5;
    const topStart = pgY + borderT + pgH * 0.11;
    const spanY    = pgH - borderT * 2 - pgH * 0.22 - barH;

    for (let b = 0; b < barCount; b++) {
      const by = topStart + (b / (barCount - 1)) * spanY;
      const bw = b === barCount - 1 ? innerW * 0.62 : innerW;
      const grains = b === barCount - 1 ? 105 : 155;
      addBand(pgX + padX, by, bw, barH, grains);
    }
  }

  rebuildTargets() {
    this.buildPageTargets();
    const tgts = this.pageTargets;
    this.particles.forEach((p, i) => {
      const t = tgts[i % tgts.length];
      p.homeX = t.x; p.homeY = t.y;
    });
  }

  /* ── factory helpers ─────────────────────────────────────────── */

  makeColor() {
    const palette = [
      [255, 255, 255],  // bright white sand
      [219, 234, 254],  // blue-100
      [191, 219, 254],  // blue-200
      [147, 197, 253],  // blue-300
      [96, 165, 250],   // blue-400
    ];
    const [r, g, b] = palette[Math.floor(Math.random() * palette.length)];
    return { r, g, b, baseAlpha: 0.45 + Math.random() * 0.5 };
  }

  spawn() {
    this.particles = this.pageTargets.map((t) => ({
      x: t.x + (Math.random() - 0.5) * this.W * 0.85,
      y: t.y + (Math.random() - 0.5) * this.H * 0.85,
      vx: (Math.random() - 0.5) * 2,
      vy: (Math.random() - 0.5) * 2,
      homeX: t.x,
      homeY: t.y,
      color: this.makeColor(),
      size: 1.2 + Math.random() * 1.4,     // fine sand grain size
      alpha: 0,
      phase: Math.random() * Math.PI * 2,
      freq: 0.6 + Math.random() * 1.1,
      swirlDir: Math.random() < 0.5 ? 1 : -1,
      followRadius: 14 + Math.random() * 105,
      lag: 0.018 + Math.random() * 0.045,
    }));
  }

  /* ── mouse input ─────────────────────────────────────────────── */

  trackMouse(x, y) {
    this.mouse.vx = (x - this.mouse.x) * 0.35;
    this.mouse.vy = (y - this.mouse.y) * 0.35;
    this.mouse.x = x;
    this.mouse.y = y;
    this.lastMove = performance.now();

    if (!this.hasMouse) {
      this.hasMouse = true;
      if (this.state === "PAGE") this._startBurst();
    }
    if (this.state === "RETURN" || this.state === "PAGE") this._startBurst();
    this.state = "BURST";
  }

  leave() {
    this.hasMouse = false;
  }

  _startBurst() {
    const cx = this.page.x + this.page.w / 2;
    const cy = this.page.y + this.page.h / 2;
    for (const p of this.particles) {
      const dx = p.x - cx, dy = p.y - cy;
      const len = Math.sqrt(dx * dx + dy * dy) || 1;
      const swirlX = -dy / len;
      const swirlY = dx / len;
      const force = 1.5 + Math.random() * 3.5;
      p.vx += (dx / len) * force + swirlX * force * 0.8 * p.swirlDir;
      p.vy += (dy / len) * force + swirlY * force * 0.8 * p.swirlDir;
    }
    this.burstTick = 0;
  }

  /* ── update loop ─────────────────────────────────────────────── */

  update() {
    this.time += 0.025;
    const now    = performance.now();
    const idleMs = 2500;
    const mx = this.mouse.x, my = this.mouse.y;

    this.mouse.vx *= 0.9;
    this.mouse.vy *= 0.9;

    if (this.state === "BURST") {
      this.burstTick++;
      if (this.burstTick > 16) this.state = "FOLLOW";
    }

    const idle = this.hasMouse && (now - this.lastMove) > idleMs;
    if (!this.hasMouse || idle) {
      if (this.state === "FOLLOW" || this.state === "BURST") {
        this.state = "RETURN";
      }
    }

    const t = this.time;

    for (const p of this.particles) {
      if (this.state === "FOLLOW" || this.state === "BURST") {
        /* ── Murmuration flow around cursor ── */
        const dx = p.x - mx;
        const dy = p.y - my;
        const dist = Math.sqrt(dx * dx + dy * dy) || 1;

        // Flow angle creates curving murmuration ribbons around cursor
        const angle = Math.atan2(dy, dx) + p.swirlDir * 0.045;
        const wave  = Math.sin(t * p.freq + p.phase) * 22;
        const targetR = p.followRadius + wave;
        const tx = mx + Math.cos(angle) * targetR + this.mouse.vx * 1.4;
        const ty = my + Math.sin(angle) * targetR + this.mouse.vy * 1.4;

        p.vx += (tx - p.x) * p.lag;
        p.vy += (ty - p.y) * p.lag;

        // Organic curl turbulence so grains stream like sand
        p.vx += Math.cos(p.y * 0.015 + t * 1.4 + p.phase) * 0.22;
        p.vy += Math.sin(p.x * 0.015 + t * 1.2 + p.phase) * 0.22;

        // Slight repulsion if too tightly packed at cursor center
        if (dist < 14) {
          p.vx += (dx / dist) * 0.6;
          p.vy += (dy / dist) * 0.6;
        }

        p.vx *= 0.87;
        p.vy *= 0.87;
        p.alpha += (p.color.baseAlpha * 0.85 - p.alpha) * 0.08;

      } else {
        /* ── PAGE or RETURN: murmuration stream back into page design ── */
        const stiffness = this.state === "PAGE" ? 0.065 : 0.05;
        const damping   = this.state === "PAGE" ? 0.78  : 0.84;

        // Continuous living sand shimmer around home point
        const rippleX = Math.sin(t * p.freq + p.homeY * 0.03 + p.phase) * 2.2;
        const rippleY = Math.cos(t * p.freq + p.homeX * 0.03 + p.phase) * 2.2;
        const tx = p.homeX + rippleX;
        const ty = p.homeY + rippleY;

        p.vx += (tx - p.x) * stiffness;
        p.vy += (ty - p.y) * stiffness;

        // While returning, add gentle murmuration curve
        if (this.state === "RETURN") {
          p.vx += Math.cos(p.y * 0.012 + t + p.phase) * 0.16;
          p.vy += Math.sin(p.x * 0.012 + t + p.phase) * 0.16;
        }

        p.vx *= damping;
        p.vy *= damping;

        p.alpha += (p.color.baseAlpha - p.alpha) * 0.06;
      }

      p.x += p.vx;
      p.y += p.vy;
    }

    if (this.state === "RETURN") {
      const settled = this.particles.filter(
        p => Math.abs(p.x - p.homeX) < 12 && Math.abs(p.y - p.homeY) < 12
      ).length;
      if (settled > this.particles.length * 0.78) this.state = "PAGE";
    }
  }

  /* ── render ──────────────────────────────────────────────────── */

  draw() {
    const { ctx, W, H } = this;
    ctx.clearRect(0, 0, W, H);

    // Subtle page ambient glow behind the sand formation
    if (this.state === "PAGE" || this.state === "RETURN") {
      const { x, y, w, h } = this.page;
      const cx = x + w / 2, cy = y + h / 2;
      const grd = ctx.createRadialGradient(cx, cy, w * 0.15, cx, cy, h * 0.75);
      grd.addColorStop(0, "rgba(59,130,246,0.10)");
      grd.addColorStop(1, "rgba(59,130,246,0)");
      ctx.fillStyle = grd;
      ctx.fillRect(x - w * 0.4, y - h * 0.3, w * 1.8, h * 1.6);
    }

    // Draw sand grains
    for (const p of this.particles) {
      const { r, g, b } = p.color;
      ctx.fillStyle = `rgba(${r},${g},${b},${p.alpha})`;
      ctx.fillRect(p.x, p.y, p.size, p.size);
    }

    // Soft cursor glow while swarming
    if ((this.state === "FOLLOW" || this.state === "BURST") && this.hasMouse) {
      const mx = this.mouse.x, my = this.mouse.y;
      const grd = ctx.createRadialGradient(mx, my, 0, mx, my, 70);
      grd.addColorStop(0, "rgba(96,165,250,0.14)");
      grd.addColorStop(1, "rgba(96,165,250,0)");
      ctx.beginPath();
      ctx.arc(mx, my, 70, 0, Math.PI * 2);
      ctx.fillStyle = grd;
      ctx.fill();
    }
  }

  /* ── lifecycle ───────────────────────────────────────────────── */

  loop() {
    this.update();
    this.draw();
    this.raf = requestAnimationFrame(() => this.loop());
  }

  start() { if (!this.raf) this.loop(); }

  stop() { if (this.raf) { cancelAnimationFrame(this.raf); this.raf = null; } }

  destroy() {
    this.stop();
    window.removeEventListener("resize", this._onResize);
  }
}


/* ══════════════════════════════════════════════════════════════════
   PAGE ROUTING  (SPA: "/" → landing, "/extract" → extractor)
══════════════════════════════════════════════════════════════════ */

const isExtract = location.pathname.startsWith("/extract");

const landingEl   = document.getElementById("landing-page");
const extractorEl = document.getElementById("extractor-page");

let landingSystem = null;
let extractSystem = null;

function attachMouse(system, source) {
  /* source = an element that spans the full page so we capture all moves */
  document.body.onmousemove  = (e) => system.trackMouse(e.clientX, e.clientY);
  document.body.onmouseleave = () => system.leave();
}

function showLanding() {
  landingEl.hidden   = false;
  extractorEl.hidden = true;
  if (!landingSystem) {
    landingSystem = new PaperParticleSystem(document.getElementById("paper-canvas"));
    landingSystem.start();
  } else {
    landingSystem.start();
    // Reset to PAGE state so particles re-assemble
    landingSystem.state = "RETURN";
    landingSystem.hasMouse = false;
  }
  if (extractSystem) extractSystem.stop();
  attachMouse(landingSystem);
}

function showExtractor() {
  landingEl.hidden   = true;
  extractorEl.hidden = false;
  if (!extractSystem) {
    extractSystem = new PaperParticleSystem(document.getElementById("extract-canvas"));
    extractSystem.start();
  } else {
    extractSystem.start();
    extractSystem.state = "RETURN";
    extractSystem.hasMouse = false;
  }
  if (landingSystem) landingSystem.stop();
  attachMouse(extractSystem);
}

/* SPA navigation */
document.addEventListener("click", (e) => {
  const a = e.target.closest("a[href]");
  if (!a) return;
  const href = a.getAttribute("href");
  if (href === "/extract") {
    e.preventDefault();
    history.pushState({}, "", "/extract");
    showExtractor();
  } else if (href === "/") {
    e.preventDefault();
    history.pushState({}, "", "/");
    showLanding();
    run = null; generation = 0;
  }
});

window.addEventListener("popstate", () => {
  if (location.pathname.startsWith("/extract")) showExtractor();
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
        showExtractor();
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
  history.pushState({}, "", "/extract");
  showExtractor();
  const form = new FormData();
  form.set("request_id", crypto.randomUUID());
  try {
    const data = await api("/api/demo", { method: "POST", body: form });
    setTimeout(() => select(data.id), 60);
  } catch (error) {
    setTimeout(() => alertMsg(error.message), 60);
  } finally { control.disabled = false; }
});


/* ══════════════════════════════════════════════════════════════════
   EXTRACTOR PAGE LOGIC  (original app.js logic, preserved)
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
      } else {
        renderProgress(get("progress"), data, action, () => toggleResults(true));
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
  showExtractor();
  if (run) setTimeout(() => select(run), 60);
} else {
  showLanding();
}
