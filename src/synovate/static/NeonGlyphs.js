/* ══════════════════════════════════════════════════════════════════
   NeonGlyphs — Vanilla ES Module 3D Perspective Glyph Field
   Implements the full NeonGlyphs parameter set on HTML5 Canvas:
   colors, cellSize, depth, tilt, turn, perspective, sway, density,
   speed, trails, glow, scramble, fade, aberration, mouseInteraction,
   burstOnClick, plus triggerWarp() for route transitions.
   ══════════════════════════════════════════════════════════════════ */

const GLYPHS = "∑∂∫λΔΩ∞≈≠≡∈⊂∇⊕⊗αβγθμσφψ0123456789ABCDEF";

function hexToRgb(hex) {
  const clean = hex.replace("#", "");
  const num = parseInt(clean.length === 3
    ? clean.split("").map((c) => c + c).join("")
    : clean, 16);
  return {
    r: (num >> 16) & 255,
    g: (num >> 8) & 255,
    b: num & 255,
  };
}

export default class NeonGlyphs {
  constructor(canvas, options = {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");

    this.opts = {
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
      ...options,
    };

    this.palette = this.opts.colors.map(hexToRgb);
    this.W = 0;
    this.H = 0;
    this.dpr = 1;
    this.time = 0;
    this.lastTime = performance.now();
    this.raf = null;
    this.reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    this.mouse = { nx: 0, ny: 0, x: -9999, y: -9999, active: false };
    this.smoothMouse = { nx: 0, ny: 0 };
    this.bursts = [];
    this.warpBoost = 0;

    this.nodes = [];
    this._onResize = () => this.resize();
    this._onMouseMove = (e) => {
      if (!this.opts.mouseInteraction) return;
      this.mouse.x = e.clientX;
      this.mouse.y = e.clientY;
      this.mouse.nx = (e.clientX / Math.max(1, this.W)) * 2 - 1;
      this.mouse.ny = (e.clientY / Math.max(1, this.H)) * 2 - 1;
      this.mouse.active = true;
    };
    this._onMouseLeave = () => {
      this.mouse.active = false;
      this.mouse.nx = 0;
      this.mouse.ny = 0;
    };
    this._onClick = (e) => {
      if (!this.opts.burstOnClick) return;
      if (e.target.closest("a, button, input, textarea, summary, details, label")) return;
      this.triggerBurst(e.clientX, e.clientY);
    };

    window.addEventListener("resize", this._onResize);
    window.addEventListener("mousemove", this._onMouseMove, { passive: true });
    window.addEventListener("mouseleave", this._onMouseLeave);
    window.addEventListener("click", this._onClick);

    this.resize();
    this._initNodes();
    if (this.reducedMotion) {
      this.draw();
    } else {
      this.start();
    }
  }

  resize() {
    this.dpr = Math.min(2, window.devicePixelRatio || 1);
    this.W = window.innerWidth;
    this.H = window.innerHeight;
    this.canvas.width = Math.floor(this.W * this.dpr);
    this.canvas.height = Math.floor(this.H * this.dpr);
    this.ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    this._initNodes();
  }

  _initNodes() {
    const { cellSize, depth, density } = this.opts;
    const area = Math.max(1, this.W * this.H);
    const gridCells = area / (cellSize * cellSize);
    const targetCount = Math.min(420, Math.max(70, Math.floor(gridCells * density * 0.28)));

    this.nodes = [];
    for (let i = 0; i < targetCount; i++) {
      this.nodes.push(this._makeNode(Math.random()));
    }
  }

  _makeNode(zProgress = 0) {
    const { depth } = this.opts;
    const spread = 1.65;
    const color = this.palette[Math.floor(Math.random() * this.palette.length)];
    return {
      x: (Math.random() * 2 - 1) * spread,
      y: (Math.random() * 2 - 1) * spread,
      z: zProgress * depth,
      char: GLYPHS[Math.floor(Math.random() * GLYPHS.length)],
      trailChars: [
        GLYPHS[Math.floor(Math.random() * GLYPHS.length)],
        GLYPHS[Math.floor(Math.random() * GLYPHS.length)],
      ],
      color,
      phase: Math.random() * Math.PI * 2,
      scrambleTimer: Math.random(),
      speedMul: 0.7 + Math.random() * 0.7,
      alpha: 0.4 + Math.random() * 0.6,
    };
  }

  triggerBurst(x = this.W / 2, y = this.H / 2, strength = 1) {
    if (this.reducedMotion) return;
    this.bursts.push({
      x,
      y,
      radius: 10,
      maxRadius: Math.hypot(this.W, this.H) * 0.65,
      alpha: 0.9 * strength,
      speed: 9 + strength * 5,
    });
  }

  triggerWarp(durationMs = 700) {
    if (this.reducedMotion) return;
    this.warpBoost = 1;
    this.triggerBurst(this.W / 2, this.H / 2, 1.35);
    const start = performance.now();
    const decay = (now) => {
      const p = Math.min(1, (now - start) / durationMs);
      this.warpBoost = Math.max(0, 1 - p * p);
      if (p < 1) requestAnimationFrame(decay);
    };
    requestAnimationFrame(decay);
  }

  update(dt) {
    const { speed, depth, scramble } = this.opts;
    const effectiveSpeed = speed * (1 + this.warpBoost * 5.5);
    this.time += dt * effectiveSpeed;

    // Smooth mouse parallax
    this.smoothMouse.nx += (this.mouse.nx - this.smoothMouse.nx) * 0.06;
    this.smoothMouse.ny += (this.mouse.ny - this.smoothMouse.ny) * 0.06;

    // Update glyphs in 3D space
    for (let i = 0; i < this.nodes.length; i++) {
      const n = this.nodes[i];
      n.z -= dt * effectiveSpeed * 6.5 * n.speedMul;
      n.scrambleTimer += dt * (0.4 + scramble * 2.8 + this.warpBoost * 6);
      if (n.scrambleTimer >= 1) {
        n.scrambleTimer = 0;
        n.trailChars[1] = n.trailChars[0];
        n.trailChars[0] = n.char;
        n.char = GLYPHS[Math.floor(Math.random() * GLYPHS.length)];
      }
      if (n.z <= 0.15) {
        const fresh = this._makeNode(1);
        fresh.z = depth;
        this.nodes[i] = fresh;
      }
    }

    // Update click bursts
    for (let i = this.bursts.length - 1; i >= 0; i--) {
      const b = this.bursts[i];
      b.radius += b.speed * (dt * 60);
      b.alpha *= 0.955;
      if (b.alpha < 0.02 || b.radius > b.maxRadius) {
        this.bursts.splice(i, 1);
      }
    }
  }

  draw() {
    const { ctx, W, H } = this;
    const { cellSize, depth, tilt, turn, perspective, sway, trails, glow, fade, aberration } = this.opts;

    ctx.clearRect(0, 0, W, H);

    const cx = W * 0.5;
    const cy = H * 0.5;
    const fov = Math.max(240, perspective * 11);

    // Compute 3D rotation angles from tilt, turn, sway, and mouse parallax
    const swayX = Math.sin(this.time * 1.1) * sway * 7;
    const swayY = Math.cos(this.time * 0.85) * sway * 7;
    const rx = ((tilt + swayX + this.smoothMouse.ny * 8) * Math.PI) / 180;
    const ry = ((turn + swayY + this.smoothMouse.nx * 10) * Math.PI) / 180;

    const cosX = Math.cos(rx), sinX = Math.sin(rx);
    const cosY = Math.cos(ry), sinY = Math.sin(ry);

    ctx.textAlign = "center";
    ctx.textBaseline = "middle";

    // Sort back-to-front by Z
    const sorted = this.nodes.slice().sort((a, b) => b.z - a.z);

    for (const n of sorted) {
      // Normalized world coordinates
      const wx = n.x * W * 0.42;
      const wy = n.y * H * 0.42;
      const wz = (n.z - depth * 0.45) * 42;

      // Rotate Y then X
      const x1 = wx * cosY - wz * sinY;
      const z1 = wx * sinY + wz * cosY;
      const y2 = wy * cosX - z1 * sinX;
      const z2 = wy * sinX + z1 * cosX + depth * 28;

      if (z2 <= 40) continue;

      const scale = fov / (fov + z2);
      const sx = cx + x1 * scale;
      const sy = cy + y2 * scale;

      if (sx < -60 || sx > W + 60 || sy < -60 || sy > H + 60) continue;

      // Atmospheric depth fade + edge fade
      const depthNorm = Math.max(0, Math.min(1, 1 - n.z / depth));
      const edgeDist = Math.hypot((sx - cx) / Math.max(1, cx), (sy - cy) / Math.max(1, cy));
      const edgeFade = Math.max(0, 1 - Math.max(0, edgeDist - 0.55) * fade * 1.1);

      // Mouse proximity & burst excitation
      let excite = 0;
      if (this.mouse.active) {
        const md = Math.hypot(sx - this.mouse.x, sy - this.mouse.y);
        if (md < 180) excite += (1 - md / 180) * 0.75;
      }
      for (const b of this.bursts) {
        const bd = Math.abs(Math.hypot(sx - b.x, sy - b.y) - b.radius);
        if (bd < 75) excite += (1 - bd / 75) * b.alpha * 0.9;
      }

      const alpha = Math.min(0.95, (0.14 + depthNorm * 0.46 + excite * 0.5) * n.alpha * edgeFade);
      if (alpha <= 0.02) continue;

      const fontSize = Math.max(9, Math.round(cellSize * (0.65 + scale * 0.85)));
      ctx.font = `500 ${fontSize}px "Cascadia Code", "Fira Code", Consolas, monospace`;

      const { r, g, b } = n.color;

      // Trails behind glyph
      if (trails > 0) {
        const trailSteps = 2;
        for (let t = 1; t <= trailSteps; t++) {
          const tAlpha = alpha * trails * (0.55 / t);
          if (tAlpha <= 0.01) continue;
          ctx.shadowBlur = 0;
          ctx.fillStyle = `rgba(${r}, ${g}, ${b}, ${tAlpha.toFixed(3)})`;
          ctx.fillText(n.trailChars[t - 1], sx, sy - t * fontSize * 0.9);
        }
      }

      // Chromatic aberration split
      if (aberration > 0) {
        const offset = (1.1 + excite * 2.5 + this.warpBoost * 3) * aberration;
        ctx.shadowBlur = 0;
        ctx.fillStyle = `rgba(111, 214, 247, ${(alpha * 0.42).toFixed(3)})`;
        ctx.fillText(n.char, sx - offset, sy);
        ctx.fillStyle = `rgba(234, 111, 224, ${(alpha * 0.42).toFixed(3)})`;
        ctx.fillText(n.char, sx + offset, sy);
      }

      // Main glowing glyph
      ctx.shadowColor = `rgba(${r}, ${g}, ${b}, ${Math.min(0.85, alpha * glow).toFixed(3)})`;
      ctx.shadowBlur = glow * (8 + excite * 12);
      ctx.fillStyle = `rgba(${r}, ${g}, ${b}, ${alpha.toFixed(3)})`;
      ctx.fillText(n.char, sx, sy);
    }

    ctx.shadowBlur = 0;
  }

  loop(now) {
    const dt = Math.min(0.05, Math.max(0.001, (now - this.lastTime) / 1000));
    this.lastTime = now;
    this.update(dt);
    this.draw();
    this.raf = requestAnimationFrame((t) => this.loop(t));
  }

  start() {
    if (!this.raf) {
      this.lastTime = performance.now();
      this.raf = requestAnimationFrame((t) => this.loop(t));
    }
  }

  stop() {
    if (this.raf) {
      cancelAnimationFrame(this.raf);
      this.raf = null;
    }
  }

  destroy() {
    this.stop();
    window.removeEventListener("resize", this._onResize);
    window.removeEventListener("mousemove", this._onMouseMove);
    window.removeEventListener("mouseleave", this._onMouseLeave);
    window.removeEventListener("click", this._onClick);
  }
}
