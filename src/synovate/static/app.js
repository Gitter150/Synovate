import {renderProgress, renderReport, element, button, labels} from "./views.js";

/* ══════════════════════════════════════════════════════════════════
   SMOOTH SOLID PAPER + AUTO & CURSOR SAND DISINTEGRATION
   + TEXT-TO-SAND 7-SECOND CINEMATIC TRANSITION
   ──────────────────────────────────────────────────────────────────
   States:
     SOLID       – Smooth, flat, opaque document sheet on load.
                   Automatically begins gently disintegrating after ~0.9s.
     ACTIVE      – High-density sand breaks away from the paper & swirls
                   around the cursor (~3,800+ grains).
     SETTLING    – Cursor idle ≥2.5 s; particles settle back.
     TRANSITION  – 7s cinematic sequence: actual landing words ("Synovate",
                   tagline, features, buttons) + paper disintegrate into
                   ~5,500+ sand grains, swirl densely, and reconstruct the
                   solid opaque evaluation interface.
     FROZEN      – Evaluation UI materialized; particles stopped.
══════════════════════════════════════════════════════════════════ */

class PaperParticleSystem {
  constructor(canvas) {
    this.canvas     = canvas;
    this.ctx        = canvas.getContext("2d");
    this.paperBuf   = document.createElement("canvas");
    this.paperCtx   = this.paperBuf.getContext("2d");
    this.textBuf    = document.createElement("canvas");
    this.textCtx    = this.textBuf.getContext("2d");
    this.W          = 0;
    this.H          = 0;
    this.mouse      = { x: 0, y: 0, vx: 0, vy: 0 };
    this.hasMouse   = false;
    this.lastMove   = 0;
    this.loadTime   = performance.now();
    this.state      = "SOLID";   // SOLID | ACTIVE | SETTLING | TRANSITION | FROZEN
    this.frozen     = false;
    this.time       = 0;
    this.particles  = [];
    this.raf        = null;

    // Transition state
    this.txStart    = 0;
    this.txDuration = 7000;
    this.txTargets  = [];
    this.txOnComplete = null;
    this.txPreparedReveal = false;

    this._onResize = () => {
      this.resize();
      if (this.state === "SOLID") this.renderSmoothPaper();
    };
    window.addEventListener("resize", this._onResize);
    this.resize();
    this.renderSmoothPaper();
  }

  /* ── geometry & smooth solid paper ───────────────────────────── */

  resize() {
    this.W = this.canvas.width  = this.paperBuf.width  = this.textBuf.width  = window.innerWidth;
    this.H = this.canvas.height = this.paperBuf.height = this.textBuf.height = window.innerHeight;
    const stage = document.getElementById("paper-stage")?.getBoundingClientRect();
    if (stage && stage.width > 80 && stage.height > 80) {
      const pgW = Math.min(220, stage.width * 0.92);
      const pgH = pgW * 1.32;
      this.page = {
        x: stage.left + (stage.width - pgW) / 2,
        y: stage.top + (stage.height - pgH) / 2,
        w: pgW,
        h: pgH,
      };
    } else {
      this.page = { x: 0, y: 0, w: 0, h: 0 };
    }
  }

  renderSmoothPaper() {
    const { paperCtx: ctx, W, H, page } = this;
    ctx.clearRect(0, 0, W, H);
    const { x, y, w, h } = page;
    if (w <= 0 || h <= 0) return;

    // Warm parchment ground — archival ink world
    ctx.fillStyle = "#e8e4d9";
    ctx.fillRect(x, y, w, h);

    const border = Math.max(12, w * 0.08);
    const barW   = w - border * 2;
    const barH   = Math.max(7, w * 0.048);
    const barCount = 5;
    const topStart = y + border + h * 0.05;
    const spanY    = h - border * 2 - h * 0.1 - barH;

    // Verdigris accent bars — the page's ruled lines
    ctx.fillStyle = "#2d9b7f";
    for (let b = 0; b < barCount; b++) {
      const by = topStart + (b / (barCount - 1)) * spanY;
      const bw = b === barCount - 1 ? barW * 0.58 : barW;
      ctx.fillRect(x + border, by, bw, barH);
    }
  }

  /* ── automatic + cursor disintegration ────────────────────────── */

  trackMouse(x, y) {
    if (this.frozen || this.state === "TRANSITION") return;

    const dx = x - this.mouse.x;
    const dy = y - this.mouse.y;
    const speed = Math.hypot(dx, dy);
    this.mouse.vx = dx * 0.38;
    this.mouse.vy = dy * 0.38;
    this.mouse.x = x;
    this.mouse.y = y;
    this.lastMove = performance.now();

    if (!this.hasMouse) {
      this.hasMouse = true;
      return;
    }
    if (speed < 1.2) return;

    this.state = "ACTIVE";
    this._erodeAndSpawn(x, y, speed, false);
  }

  leave() {
    if (this.frozen || this.state === "TRANSITION") return;
    this.hasMouse = false;
  }

  _autoDisintegrateStep() {
    const { x, y, w, h } = this.page;
    if (w <= 0 || h <= 0 || this.particles.length >= 2200) return;

    // Pick points along the paper edges & bars to naturally peel into sand
    for (let k = 0; k < 2; k++) {
      const side = Math.floor(Math.random() * 4);
      let ex, ey;
      if (side === 0)      { ex = x + Math.random() * w; ey = y + Math.random() * 14; }
      else if (side === 1) { ex = x + w - Math.random() * 14; ey = y + Math.random() * h; }
      else if (side === 2) { ex = x + Math.random() * w; ey = y + h - Math.random() * 14; }
      else                 { ex = x + Math.random() * 14; ey = y + Math.random() * h; }

      const pctx = this.paperCtx;
      pctx.save();
      pctx.globalCompositeOperation = "destination-out";
      pctx.beginPath();
      pctx.arc(ex, ey, 7 + Math.random() * 7, 0, Math.PI * 2);
      pctx.fill();
      pctx.restore();

      for (let i = 0; i < 14; i++) {
        const px = ex + (Math.random() - 0.5) * 14;
        const py = ey + (Math.random() - 0.5) * 14;
        const isBar = Math.random() < 0.25;
        const col = isBar ? [45, 155, 127] : [232, 228, 217];
        this.particles.push({
          x: px, y: py,
          homeX: px, homeY: py,
          vx: (Math.random() - 0.5) * 1.4,
          vy: -0.3 - Math.random() * 0.9,
          r: col[0], g: col[1], b: col[2],
          size: 1.1 + Math.random() * 1.1,
          alpha: 0.75 + Math.random() * 0.25,
          phase: Math.random() * Math.PI * 2,
          swirlDir: Math.random() < 0.5 ? 1 : -1,
          orbitR: 16 + Math.random() * 120,
          lag: 0.02 + Math.random() * 0.045,
          autoDrift: true,
        });
      }
    }
  }

  _erodeAndSpawn(mx, my, speed) {
    const { x, y, w, h } = this.page;
    if (w <= 0 || h <= 0) return;
    const nearX = Math.max(x, Math.min(x + w, mx));
    const nearY = Math.max(y, Math.min(y + h, my));
    const distToPaper = Math.hypot(mx - nearX, my - nearY);

    const erX = distToPaper < 75 ? nearX : nearX + (Math.random() - 0.5) * 34;
    const erY = distToPaper < 75 ? nearY : nearY + (Math.random() - 0.5) * 34;
    const radius = distToPaper < 75 ? Math.min(34, 14 + speed * 0.45) : 14;

    const pctx = this.paperCtx;
    pctx.save();
    pctx.globalCompositeOperation = "destination-out";
    pctx.beginPath();
    pctx.arc(erX, erY, radius, 0, Math.PI * 2);
    pctx.fill();
    pctx.restore();

    // Large quantity of sand particles around the cursor
    const maxParticles = 3800;
    const spawnCount = Math.min(75, Math.max(24, Math.floor(speed * 1.4)));
    if (this.particles.length >= maxParticles) return;

    for (let i = 0; i < spawnCount; i++) {
      const a = Math.random() * Math.PI * 2;
      const r = Math.random() * radius;
      const px = erX + Math.cos(a) * r;
      const py = erY + Math.sin(a) * r;
      if (px < x || px > x + w || py < y || py > y + h) continue;

      const isBar = Math.random() < 0.32;
      const col = isBar ? [45, 155, 127] : [232, 228, 217];

      this.particles.push({
        x: px, y: py,
        homeX: px, homeY: py,
        vx: (mx - px) * 0.06 + (Math.random() - 0.5) * 3.2,
        vy: (my - py) * 0.06 + (Math.random() - 0.5) * 3.2,
        r: col[0], g: col[1], b: col[2],
        size: 1.0 + Math.random() * 1.1,
        alpha: 0.85 + Math.random() * 0.15,
        phase: Math.random() * Math.PI * 2,
        swirlDir: Math.random() < 0.5 ? 1 : -1,
        orbitR: 12 + Math.random() * 115,
        lag: 0.025 + Math.random() * 0.045,
        autoDrift: false,
      });
    }
  }

  /* ── Render landing page words into offscreen buffer & sample pixels ── */

  _captureLandingTextToBuffer(landingEl) {
    const { textCtx: ctx, W, H } = this;
    ctx.clearRect(0, 0, W, H);

    // Draw all visible text nodes from the landing page at exact positions
    const textTargets = landingEl.querySelectorAll(
      ".brand-pill span, .pill-btn, .hero-title, .hero-tagline, .hero-manifest-label, .hf-num, .hero-features strong, .hero-features span, .cta-btn, .cta-ghost-btn, .landing-footer span, .footer-brand"
    );

    textTargets.forEach((el) => {
      const rect = el.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const cs = getComputedStyle(el);

      // For buttons, draw their pill outline/fill too
      if (el.classList.contains("cta-btn") || el.classList.contains("primary-pill")) {
        ctx.fillStyle = "#2d9b7f";
        ctx.beginPath();
        ctx.roundRect(rect.left, rect.top, rect.width, rect.height, 999);
        ctx.fill();
      } else if (el.classList.contains("cta-ghost-btn") || el.classList.contains("ghost")) {
        ctx.strokeStyle = "rgba(45, 155, 127, 0.45)";
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.roundRect(rect.left, rect.top, rect.width, rect.height, 999);
        ctx.stroke();
      }

      // Draw text lines using Range rects for accurate wrapping
      ctx.font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
      ctx.fillStyle = cs.color;
      ctx.textBaseline = "top";

      const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      let node;
      while ((node = walker.nextNode())) {
        const text = node.textContent;
        if (!text || !text.trim()) continue;
        // Split into words to handle multi-line wrapping cleanly
        let offset = 0;
        const words = text.split(/(\s+)/);
        for (const w of words) {
          if (w.trim().length > 0) {
            const range = document.createRange();
            range.setStart(node, offset);
            range.setEnd(node, offset + w.length);
            const r = range.getBoundingClientRect();
            if (r.width > 0 && r.height > 0) {
              ctx.fillText(w, r.left, r.top);
            }
          }
          offset += w.length;
        }
      }
    });
  }

  /* ── 7-second cinematic Start Evaluation transition ───────────── */

  startTransition(landingEl, prepareExtractorFn, getExtractorTargetsFn, onCompleteFn) {
    if (this.state === "TRANSITION") return;
    this.state = "TRANSITION";
    this.frozen = false;
    this.hasMouse = false;
    this.txStart = performance.now();
    this.txPreparedReveal = false;
    this.txPrepareFn = prepareExtractorFn;
    this.txGetTargetsFn = getExtractorTargetsFn;
    this.txOnComplete = onCompleteFn;
    this.txTargets = [];

    // Capture exact pixels of "Synovate" and all landing words
    this._captureLandingTextToBuffer(landingEl);

    // Sample thousands of sand particles directly from the text buffer & paper buffer
    const newParticles = [];
    const sampleBuffer = (bufCtx, step, maxCount) => {
      const img = bufCtx.getImageData(0, 0, this.W, this.H).data;
      const hits = [];
      for (let py = 0; py < this.H; py += step) {
        for (let px = 0; px < this.W; px += step) {
          const idx = (py * this.W + px) * 4;
          if (img[idx + 3] > 60) {
            hits.push([px, py, img[idx], img[idx + 1], img[idx + 2]]);
          }
        }
      }
      // Subsample or keep up to maxCount
      const stride = Math.max(1, hits.length / maxCount);
      for (let i = 0; i < hits.length; i += stride) {
        const h = hits[Math.floor(i)];
        newParticles.push(this._makeTxParticle(h[0], h[1], [h[2], h[3], h[4]]));
      }
    };

    sampleBuffer(this.textCtx, 3, 3200);   // ~3,200 grains from words ("Synovate", tagline, etc.)
    sampleBuffer(this.paperCtx, 4, 2400);  // ~2,400 grains from the solid paper

    // Keep any already-floating sand particles and convert them into transition particles
    for (const pt of this.particles) {
      newParticles.push(this._makeTxParticle(pt.x, pt.y, [pt.r, pt.g, pt.b]));
    }

    this.particles = newParticles;

    // Immediately hide DOM text so our crisp pixel-accurate textBuf takes over seamlessly
    landingEl.classList.add("is-capturing");
    const hero = landingEl.querySelector(".landing-hero");
    const bar  = landingEl.querySelector(".landing-pill-bar");
    const foot = landingEl.querySelector(".landing-footer");
    if (hero) hero.style.opacity = "0";
    if (bar)  bar.style.opacity  = "0";
    if (foot) foot.style.opacity = "0";

    this.start();
  }

  _makeTxParticle(px, py, col) {
    const cx = this.W / 2, cy = this.H / 2;
    const dx = px - cx, dy = py - cy;
    const len = Math.hypot(dx, dy) || 1;
    return {
      x: px, y: py,
      originX: px, originY: py,
      targetX: cx, targetY: cy,
      vx: (dx / len) * (0.4 + Math.random() * 1.6) + (Math.random() - 0.5) * 1.6,
      vy: (dy / len) * (0.4 + Math.random() * 1.6) - Math.random() * 1.2,
      r: col[0], g: col[1], b: col[2],
      size: 1.1 + Math.random() * 1.2,
      alpha: 0.95,
      phase: Math.random() * Math.PI * 2,
      swirlDir: Math.random() < 0.5 ? 1 : -1,
      delay: Math.random() * 0.75,
    };
  }

  freeze() {
    this.frozen = true;
    this.state = "FROZEN";
    this.hasMouse = false;
  }

  resetToSolid() {
    this.frozen = false;
    this.state = "SOLID";
    this.hasMouse = false;
    this.loadTime = performance.now();
    this.particles = [];
    this.textCtx.clearRect(0, 0, this.W, this.H);
    this.renderSmoothPaper();
  }

  /* ── update loop ─────────────────────────────────────────────── */

  update() {
    this.time += 0.025;
    const now = performance.now();

    /* ── Automatic gentle disintegration after ~0.8s on landing page ── */
    if (this.state === "SOLID") {
      if (now - this.loadTime > 800) {
        this._autoDisintegrateStep();
      }
      // Update any auto-drifting sand grains
      for (const pt of this.particles) {
        pt.vx += Math.cos(pt.y * 0.018 + this.time + pt.phase) * 0.08;
        pt.vy += Math.sin(pt.x * 0.018 + this.time + pt.phase) * 0.06 - 0.015;
        pt.vx *= 0.96;
        pt.vy *= 0.96;
        pt.x += pt.vx;
        pt.y += pt.vy;
      }
      return;
    }

    /* ── Cinematic 7-second Start Evaluation Transition ── */
    if (this.state === "TRANSITION") {
      const elapsed = now - this.txStart;
      const p = Math.min(1, elapsed / this.txDuration);

      // 0–1.5s: Erode textBuf ("Synovate" + words) & paperBuf organically into sand
      if (elapsed <= 1600) {
        for (const bufCtx of [this.textCtx, this.paperCtx]) {
          bufCtx.save();
          bufCtx.globalCompositeOperation = "destination-out";
          // Organic sand-bite erosion across the screen
          for (let i = 0; i < 45; i++) {
            const ex = Math.random() * this.W;
            const ey = Math.random() * this.H;
            bufCtx.beginPath();
            bufCtx.arc(ex, ey, 14 + Math.random() * 28, 0, Math.PI * 2);
            bufCtx.fill();
          }
          if (elapsed > 1300) {
            bufCtx.fillStyle = "rgba(0,0,0,0.25)";
            bufCtx.fillRect(0, 0, this.W, this.H);
          }
          bufCtx.restore();
        }
      } else if (elapsed < 1750) {
        this.textCtx.clearRect(0, 0, this.W, this.H);
        this.paperCtx.clearRect(0, 0, this.W, this.H);
      }

      // At 3.3s: mount extractor UI (hidden clip-path) and measure panel targets
      if (elapsed >= 3300 && !this.txPreparedReveal) {
        this.txPreparedReveal = true;
        if (this.txPrepareFn) this.txPrepareFn();
        this.txTargets = this.txGetTargetsFn ? this.txGetTargetsFn() : [];
        const tgts = this.txTargets;
        if (tgts.length) {
          this.particles.forEach((pt, idx) => {
            const tgt = tgts[idx % tgts.length];
            pt.targetX = tgt.x;
            pt.targetY = tgt.y;
          });
        }
      }

      // 3.6s–6.2s: Progressively materialize solid opaque extractor page & panels
      if (elapsed >= 3600) {
        const rp = Math.min(1, (elapsed - 3600) / 2500);
        const ease = 1 - Math.pow(1 - rp, 3);
        const extractorEl = document.getElementById("extractor-page");
        if (extractorEl) {
          extractorEl.style.opacity = String(Math.min(1, ease * 1.4));
        }
        const insetV = ((1 - ease) * 50).toFixed(2);
        const insetH = ((1 - ease) * 42).toFixed(2);
        const panels = document.querySelectorAll("#extractor-page .glass-panel, #extractor-page .extract-pill-bar, #extractor-page .extract-footer");
        panels.forEach((panel) => {
          if (rp >= 0.995) {
            panel.style.clipPath = "none";
            panel.style.opacity  = "1";
          } else {
            panel.style.clipPath = `inset(${insetV}% ${insetH}% ${insetV}% ${insetH}% round 18px)`;
            panel.style.opacity  = String(Math.min(1, ease * 1.15));
          }
        });
      }

      const t = this.time;
      for (const pt of this.particles) {
        if (elapsed < 1500) {
          const localP = Math.max(0, (elapsed / 1500) - pt.delay * 0.55);
          if (localP > 0) {
            pt.vx += Math.cos(pt.y * 0.02 + t + pt.phase) * 0.16;
            pt.vy += Math.sin(pt.x * 0.02 + t + pt.phase) * 0.16 - 0.04;
            pt.x += pt.vx;
            pt.y += pt.vy;
          }
        } else if (elapsed < 3500) {
          const cx = this.W / 2, cy = this.H / 2;
          const dx = pt.x - cx, dy = pt.y - cy;
          const angle = Math.atan2(dy, dx) + pt.swirlDir * 0.018;
          const dist  = Math.hypot(dx, dy);
          pt.vx += -Math.sin(angle) * 0.48 * pt.swirlDir + Math.cos(pt.y * 0.012 + t * 1.5 + pt.phase) * 0.24;
          pt.vy +=  Math.cos(angle) * 0.48 * pt.swirlDir + Math.sin(pt.x * 0.012 + t * 1.3 + pt.phase) * 0.24;
          if (dist > Math.min(this.W, this.H) * 0.48) {
            pt.vx -= dx * 0.0016;
            pt.vy -= dy * 0.0016;
          }
          pt.vx *= 0.94;
          pt.vy *= 0.94;
          pt.x += pt.vx;
          pt.y += pt.vy;
        } else if (elapsed < 5600) {
          const convP = (elapsed - 3500) / 2100;
          const pull = 0.022 + convP * 0.068;
          pt.vx += (pt.targetX - pt.x) * pull;
          pt.vy += (pt.targetY - pt.y) * pull;
          pt.vx += Math.cos(pt.y * 0.015 + t + pt.phase) * (0.14 * (1 - convP));
          pt.vy += Math.sin(pt.x * 0.015 + t + pt.phase) * (0.14 * (1 - convP));
          pt.vx *= 0.85;
          pt.vy *= 0.85;
          pt.x += pt.vx;
          pt.y += pt.vy;
        } else {
          const settleP = Math.min(1, (elapsed - 5600) / 1400);
          pt.vx += (pt.targetX - pt.x) * 0.08;
          pt.vy += (pt.targetY - pt.y) * 0.08;
          pt.vx *= 0.78;
          pt.vy *= 0.78;
          pt.x += pt.vx;
          pt.y += pt.vy;
          pt.alpha = Math.max(0, 0.95 * (1 - settleP));
        }
      }

      if (p >= 1) {
        this.particles = [];
        this.freeze();
        if (this.txOnComplete) this.txOnComplete();
      }
      return;
    }

    /* ── FROZEN state ── */
    if (this.state === "FROZEN") {
      for (let i = this.particles.length - 1; i >= 0; i--) {
        const pt = this.particles[i];
        pt.vx *= 0.88;
        pt.vy *= 0.88;
        pt.x += pt.vx;
        pt.y += pt.vy;
        pt.alpha -= 0.03;
        if (pt.alpha <= 0) this.particles.splice(i, 1);
      }
      return;
    }

    /* ── ACTIVE / SETTLING on landing page ── */
    if (this.state === "ACTIVE") {
      // Also continue gentle auto-disintegration so paper keeps feeding sand
      if (this.particles.length < 3600 && Math.random() < 0.45) {
        this._autoDisintegrateStep();
      }
      if (!this.hasMouse || now - this.lastMove > 2600) {
        this.state = "SETTLING";
      }
    }

    const mx = this.mouse.x, my = this.mouse.y;
    const t  = this.time;

    if (this.state === "ACTIVE") {
      for (const pt of this.particles) {
        const angle = Math.atan2(pt.y - my, pt.x - mx) + pt.swirlDir * 0.05;
        const tx = mx + Math.cos(angle) * pt.orbitR + this.mouse.vx;
        const ty = my + Math.sin(angle) * pt.orbitR + this.mouse.vy;
        pt.vx += (tx - pt.x) * pt.lag;
        pt.vy += (ty - pt.y) * pt.lag;
        pt.vx += Math.cos(pt.y * 0.02 + t + pt.phase) * 0.2;
        pt.vy += Math.sin(pt.x * 0.02 + t + pt.phase) * 0.2;
        pt.vx *= 0.86;
        pt.vy *= 0.86;
        pt.x += pt.vx;
        pt.y += pt.vy;
      }
    } else if (this.state === "SETTLING") {
      let settled = 0;
      for (const pt of this.particles) {
        pt.vx += (pt.homeX - pt.x) * 0.075;
        pt.vy += (pt.homeY - pt.y) * 0.075;
        pt.vx *= 0.8;
        pt.vy *= 0.8;
        pt.x += pt.vx;
        pt.y += pt.vy;
        if (Math.hypot(pt.homeX - pt.x, pt.homeY - pt.y) < 3) settled++;
      }
      if (this.particles.length === 0 || settled > this.particles.length * 0.88) {
        this.state = "SOLID";
        this.loadTime = performance.now();
        this.particles = [];
        this.renderSmoothPaper();
      }
    }
  }

  /* ── render ──────────────────────────────────────────────────── */

  draw() {
    const { ctx, W, H } = this;
    ctx.clearRect(0, 0, W, H);

    if (this.state !== "FROZEN") {
      ctx.drawImage(this.paperBuf, 0, 0);
    }
    if (this.state === "TRANSITION") {
      ctx.drawImage(this.textBuf, 0, 0);
    }

    for (const pt of this.particles) {
      if (pt.alpha <= 0.01) continue;
      ctx.fillStyle = `rgba(${pt.r},${pt.g},${pt.b},${pt.alpha})`;
      ctx.fillRect(pt.x, pt.y, pt.size, pt.size);
    }
  }

  /* ── lifecycle ───────────────────────────────────────────────── */

  loop() {
    this.update();
    this.draw();
    this.raf = requestAnimationFrame(() => this.loop());
  }

  start() { if (!this.raf) this.loop(); }
  stop()  { if (this.raf) { cancelAnimationFrame(this.raf); this.raf = null; } }
  destroy() {
    this.stop();
    window.removeEventListener("resize", this._onResize);
  }
}


/* ══════════════════════════════════════════════════════════════════
   PAGE ROUTING & CINEMATIC TRANSITION
══════════════════════════════════════════════════════════════════ */

const isExtract = location.pathname.startsWith("/extract");
const landingEl   = document.getElementById("landing-page");
const extractorEl = document.getElementById("extractor-page");

let landingSystem   = null;
let isTransitioning = false;

function ensureSystem() {
  if (!landingSystem) {
    landingSystem = new PaperParticleSystem(document.getElementById("paper-canvas"));
    landingSystem.start();
  }
  return landingSystem;
}

function attachLandingMouse() {
  const sys = ensureSystem();
  document.body.onmousemove  = (e) => sys.trackMouse(e.clientX, e.clientY);
  document.body.onmouseleave = () => sys.leave();
}

function restoreLandingDOM() {
  landingEl.hidden = false;
  landingEl.classList.remove("is-stationary", "is-capturing");
  const hero = landingEl.querySelector(".landing-hero");
  const bar  = landingEl.querySelector(".landing-pill-bar");
  const foot = landingEl.querySelector(".landing-footer");
  if (hero) { hero.style.opacity = "1"; hero.style.transform = ""; }
  if (bar)  bar.style.opacity = "1";
  if (foot) foot.style.opacity = "1";
}

function showLanding() {
  isTransitioning = false;
  document.body.classList.remove("is-transitioning");
  extractorEl.hidden = true;
  extractorEl.style.pointerEvents = "";
  extractorEl.style.opacity = "";
  restoreLandingDOM();
  const sys = ensureSystem();
  sys.resetToSolid();
  sys.start();
  attachLandingMouse();
}

function showExtractorImmediate() {
  isTransitioning = false;
  document.body.classList.remove("is-transitioning");
  landingEl.hidden = true;
  extractorEl.hidden = false;
  extractorEl.style.pointerEvents = "auto";
  extractorEl.style.opacity = "1";
  document.querySelectorAll("#extractor-page .glass-panel, #extractor-page .extract-pill-bar, #extractor-page .extract-footer")
    .forEach((p) => { p.style.clipPath = "none"; p.style.opacity = "1"; });
  const sys = ensureSystem();
  sys.freeze();
}

function runCinematicTransition(afterComplete) {
  if (isTransitioning) return;
  isTransitioning = true;
  document.body.classList.add("is-transitioning");

  const sys = ensureSystem();

  const prepareExtractor = () => {
    extractorEl.hidden = false;
    extractorEl.style.pointerEvents = "none";
    extractorEl.style.opacity = "0";
    document.querySelectorAll("#extractor-page .glass-panel, #extractor-page .extract-pill-bar, #extractor-page .extract-footer")
      .forEach((p) => {
        p.style.clipPath = "inset(50% 42% 50% 42% round 18px)";
        p.style.opacity = "0";
      });
  };

  const getExtractorTargets = () => {
    const targets = [];
    const panels = document.querySelectorAll("#extractor-page .glass-panel, #extractor-page .extract-pill-bar, #extractor-page .extract-footer");
    panels.forEach((panel) => {
      const r = panel.getBoundingClientRect();
      if (!r.width || !r.height) return;
      const count = panel.classList.contains("glass-panel") ? 1800 : 600;
      for (let i = 0; i < count; i++) {
        const edge = Math.random() < 0.45;
        let tx, ty;
        if (edge) {
          const s = Math.floor(Math.random() * 4);
          if (s === 0)      { tx = r.left + Math.random() * r.width; ty = r.top + Math.random() * 6; }
          else if (s === 1) { tx = r.right - Math.random() * 6; ty = r.top + Math.random() * r.height; }
          else if (s === 2) { tx = r.left + Math.random() * r.width; ty = r.bottom - Math.random() * 6; }
          else              { tx = r.left + Math.random() * 6; ty = r.top + Math.random() * r.height; }
        } else {
          tx = r.left + Math.random() * r.width;
          ty = r.top  + Math.random() * r.height;
        }
        targets.push({ x: tx, y: ty });
      }
    });
    return targets;
  };

  const onComplete = () => {
    isTransitioning = false;
    document.body.classList.remove("is-transitioning");
    const hint = document.getElementById("transition-skip-hint");
    if (hint) hint.hidden = true;
    // Hide landing page completely so no background text bleeds behind extractor
    landingEl.hidden = true;
    extractorEl.hidden = false;
    extractorEl.style.pointerEvents = "auto";
    extractorEl.style.opacity = "1";
    document.querySelectorAll("#extractor-page .glass-panel, #extractor-page .extract-pill-bar, #extractor-page .extract-footer")
      .forEach((p) => { p.style.clipPath = "none"; p.style.opacity = "1"; });
    history.pushState({}, "", "/extract");
    if (afterComplete) afterComplete();
  };

  // Honor prefers-reduced-motion immediately
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    isTransitioning = false;
    document.body.classList.remove("is-transitioning");
    showExtractorImmediate();
    history.pushState({}, "", "/extract");
    if (afterComplete) afterComplete();
    return;
  }

  const hint = document.getElementById("transition-skip-hint");
  if (hint) hint.hidden = false;

  const skipTransition = (ev) => {
    if (!isTransitioning) return;
    if (ev.type === "keydown" && !["Escape", "Enter", " "].includes(ev.key)) return;
    ev.preventDefault();
    window.removeEventListener("keydown", skipTransition);
    window.removeEventListener("pointerdown", skipTransition);
    sys.particles = [];
    sys.freeze();
    onComplete();
  };
  setTimeout(() => {
    if (!isTransitioning) return;
    window.addEventListener("keydown", skipTransition);
    window.addEventListener("pointerdown", skipTransition);
  }, 150);

  sys.startTransition(landingEl, prepareExtractor, getExtractorTargets, () => {
    window.removeEventListener("keydown", skipTransition);
    window.removeEventListener("pointerdown", skipTransition);
    onComplete();
  });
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
  // Close history drawers on outside click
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
    runCinematicTransition();
  } else if (href === "/") {
    e.preventDefault();
    if (isTransitioning) return;
    history.pushState({}, "", "/");
    showLanding();
    run = null; generation = 0;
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
  history.pushState({}, "", "/extract");
  showExtractorImmediate();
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
