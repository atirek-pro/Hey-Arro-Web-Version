// Canvas marks drawn over the screenshot, one step at a time.
//
// The visual language follows HeyArro v0.1's Qt overlay (app/final_response/marks.py):
// one accent colour with a soft glow, a 0.55 s draw-in, pulses for marks that keep
// moving, and a dark handwriting board for written notes. Boxes arrive in screenshot
// pixels as [left, top, right, bottom] and are scaled to the displayed image here.

const ACCENT = "#ff5c3a";
const INK = "rgba(255,255,255,0.94)";
const GLASS = "rgba(22,24,34,0.92)";
const OK = "#3ddc84";
const BAD = "#ff5d6c";
const DRAW_IN_MS = 550;
const PULSE_MS = 1400;
const MARGIN = 8;
const HAND_FONT = '"Segoe Print", "Bradley Hand", "Comic Sans MS", "Chalkboard SE", cursive';

export const MARKS = [
  "point", "circle", "rectangle", "highlight", "underline", "arrow",
  "cursor_click", "check", "cross", "callout", "spotlight", "write",
];

const ease = (t) => 1 - Math.pow(1 - Math.min(Math.max(t, 0), 1), 3);

// "$\frac{a}{b}$" style TeX from the planner, made readable without a TeX engine.
export function plainMath(line) {
  return String(line)
    .replace(/\\frac\{([^}]*)\}\{([^}]*)\}/g, "($1)/($2)")
    .replace(/\\sqrt\{([^}]*)\}/g, "√($1)")
    .replace(/\\times/g, "×").replace(/\\cdot/g, "·").replace(/\\pi/g, "π")
    .replace(/\\sum/g, "Σ").replace(/\\le/g, "≤").replace(/\\ge/g, "≥")
    .replace(/\^2/g, "²").replace(/\^3/g, "³")
    .replace(/[{}$]/g, "");
}

export class Overlay {
  constructor(canvas, stage) {
    this.canvas = canvas;
    this.stage = stage;
    this.ctx = canvas.getContext("2d");
    this.screen = { width: 1, height: 1 };
    this.step = null;
    this.started = 0;
    this.frame = null;
    this.view = { x: 0, y: 0, w: 1, h: 1, scale: 1 };
    new ResizeObserver(() => this.layout()).observe(stage);
  }

  // Fit the canvas exactly over the visible picture (the media uses object-fit: contain).
  layout(media) {
    this.media = media || this.media;
    const el = this.media;
    if (!el) return;
    const natW = el.naturalWidth || el.videoWidth || this.screen.width;
    const natH = el.naturalHeight || el.videoHeight || this.screen.height;
    const box = el.getBoundingClientRect();
    const host = this.stage.getBoundingClientRect();
    if (!natW || !natH || !box.width) return;
    const fit = Math.min(box.width / natW, box.height / natH);
    const w = natW * fit, h = natH * fit;
    const x = box.left - host.left + (box.width - w) / 2;
    const y = box.top - host.top + (box.height - h) / 2;
    const dpr = window.devicePixelRatio || 1;
    Object.assign(this.canvas.style, { left: `${x}px`, top: `${y}px`, width: `${w}px`, height: `${h}px` });
    this.canvas.width = Math.round(w * dpr);
    this.canvas.height = Math.round(h * dpr);
    this.view = { x, y, w, h, dpr, scale: w / this.screen.width };
    this.draw();
  }

  setScreen(width, height) {
    this.screen = { width: width || 1, height: height || 1 };
    this.layout();
  }

  show(step) {
    this.step = step;
    this.started = performance.now();
    if (!this.frame) this.frame = requestAnimationFrame(this.tick);
  }

  clear() {
    this.step = null;
    if (this.frame) cancelAnimationFrame(this.frame);
    this.frame = null;
    this.ctx.setTransform(1, 0, 0, 1, 0, 0);
    this.ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
  }

  tick = () => {
    this.frame = null;
    if (!this.step) return;
    this.draw();
    this.frame = requestAnimationFrame(this.tick);
  };

  draw() {
    const { ctx, view } = this;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
    const step = this.step;
    if (!step) return;
    ctx.setTransform(view.dpr || 1, 0, 0, view.dpr || 1, 0, 0);

    const elapsed = performance.now() - this.started;
    const progress = ease(elapsed / DRAW_IN_MS);
    const phase = (elapsed % PULSE_MS) / PULSE_MS;
    const s = view.scale;
    const rect = step.box
      ? { x: step.box[0] * s, y: step.box[1] * s, w: (step.box[2] - step.box[0]) * s, h: (step.box[3] - step.box[1]) * s }
      : null;
    const centre = step.centre ? { x: step.centre[0] * s, y: step.centre[1] * s } : rect && { x: rect.x + rect.w / 2, y: rect.y + rect.h / 2 };
    const canvas = { w: view.w, h: view.h };

    let mark = step.mark;
    if (mark && !MARKS.includes(mark)) mark = "circle"; // any other original mark
    if (rect && mark && mark !== "write") {
      ctx.save();
      (DRAW[mark] || DRAW.circle)(ctx, rect, centre, progress, phase, canvas, step);
      ctx.restore();
    }
    if (step.write || mark === "write") {
      ctx.save();
      drawBoard(ctx, rect, canvas, step.write, ease((elapsed - (mark === "write" ? 0 : 250)) / 900));
      ctx.restore();
    }
  }
}

// --- helpers ------------------------------------------------------------------

function glow(ctx, width, color = ACCENT, alpha = 1) {
  ctx.strokeStyle = color;
  ctx.lineWidth = width;
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  ctx.globalAlpha = alpha;
  ctx.shadowColor = color;
  ctx.shadowBlur = 12;
}

function grow(r, m = MARGIN) {
  return { x: r.x - m, y: r.y - m, w: r.w + 2 * m, h: r.h + 2 * m };
}

function roundRect(ctx, r, radius = 8) {
  ctx.beginPath();
  ctx.roundRect(r.x, r.y, r.w, r.h, Math.min(radius, r.w / 2, r.h / 2));
}

// Stroke the current path partially: dash trick, length grows with progress.
function partialStroke(ctx, length, progress) {
  ctx.setLineDash([length * progress, length]);
  ctx.stroke();
  ctx.setLineDash([]);
}

function arrowHead(ctx, tip, angle, size = 14) {
  ctx.beginPath();
  ctx.moveTo(tip.x, tip.y);
  ctx.lineTo(tip.x - size * Math.cos(angle - 0.45), tip.y - size * Math.sin(angle - 0.45));
  ctx.moveTo(tip.x, tip.y);
  ctx.lineTo(tip.x - size * Math.cos(angle + 0.45), tip.y - size * Math.sin(angle + 0.45));
  ctx.stroke();
}

function cursorPath(ctx, tip, size = 22) {
  const k = size / 22;
  ctx.beginPath();
  ctx.moveTo(tip.x, tip.y);
  ctx.lineTo(tip.x, tip.y + 18 * k);
  ctx.lineTo(tip.x + 4.5 * k, tip.y + 14 * k);
  ctx.lineTo(tip.x + 8 * k, tip.y + 21 * k);
  ctx.lineTo(tip.x + 11 * k, tip.y + 19.5 * k);
  ctx.lineTo(tip.x + 7.5 * k, tip.y + 12.5 * k);
  ctx.lineTo(tip.x + 13 * k, tip.y + 12.5 * k);
  ctx.closePath();
}

function ripple(ctx, c, phase, base = 10, spread = 26) {
  for (const offset of [0, 0.5]) {
    const t = (phase + offset) % 1;
    ctx.beginPath();
    ctx.arc(c.x, c.y, base + spread * t, 0, Math.PI * 2);
    glow(ctx, 2.5, ACCENT, 1 - t);
    ctx.stroke();
  }
  ctx.globalAlpha = 1;
}

// The side of the target with the most free canvas, for arrows and labels.
function openSide(r, canvas) {
  const space = { left: r.x, right: canvas.w - (r.x + r.w), top: r.y, bottom: canvas.h - (r.y + r.h) };
  return Object.entries(space).sort((a, b) => b[1] - a[1])[0][0];
}

function card(ctx, x, y, w, h) {
  ctx.shadowColor = "rgba(0,0,0,0.5)";
  ctx.shadowBlur = 16;
  ctx.fillStyle = GLASS;
  ctx.beginPath();
  ctx.roundRect(x, y, w, h, 10);
  ctx.fill();
  ctx.shadowBlur = 0;
  ctx.strokeStyle = "rgba(255,92,58,0.65)";
  ctx.lineWidth = 1.5;
  ctx.stroke();
}

function besideRect(r, size, canvas, gap = 16) {
  const side = openSide(r, canvas);
  let x, y;
  if (side === "right") { x = r.x + r.w + gap; y = r.y + r.h / 2 - size.h / 2; }
  else if (side === "left") { x = r.x - gap - size.w; y = r.y + r.h / 2 - size.h / 2; }
  else if (side === "bottom") { x = r.x + r.w / 2 - size.w / 2; y = r.y + r.h + gap; }
  else { x = r.x + r.w / 2 - size.w / 2; y = r.y - gap - size.h; }
  x = Math.max(8, Math.min(canvas.w - size.w - 8, x));
  y = Math.max(8, Math.min(canvas.h - size.h - 8, y));
  return { x, y, w: size.w, h: size.h };
}

function edgePoint(r, toward) {
  const cx = r.x + r.w / 2, cy = r.y + r.h / 2;
  const dx = toward.x - cx, dy = toward.y - cy;
  if (!dx && !dy) return { x: cx, y: cy };
  const t = Math.min(Math.abs((r.w / 2) / (dx || 1e-9)), Math.abs((r.h / 2) / (dy || 1e-9)));
  return { x: cx + dx * t, y: cy + dy * t };
}

// --- the marks ----------------------------------------------------------------

const DRAW = {
  point(ctx, r, c, p, phase) {
    ripple(ctx, c, phase, 8, 22);
    const tip = { x: c.x + 4, y: c.y + 4 };
    ctx.globalAlpha = p;
    cursorPath(ctx, tip, 26);
    ctx.shadowColor = ACCENT;
    ctx.shadowBlur = 14;
    ctx.fillStyle = ACCENT;
    ctx.fill();
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = "#fff";
    ctx.stroke();
  },

  circle(ctx, r, c, p) {
    const rx = r.w / 2 + MARGIN + 4, ry = r.h / 2 + MARGIN + 4;
    ctx.beginPath();
    ctx.ellipse(c.x, c.y, rx, ry, 0, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * p);
    glow(ctx, 4);
    ctx.stroke();
  },

  rectangle(ctx, r, c, p) {
    const g = grow(r);
    roundRect(ctx, g, 8);
    glow(ctx, 3.5);
    partialStroke(ctx, 2 * (g.w + g.h), p);
  },

  highlight(ctx, r, c, p) {
    const g = grow(r, 4);
    roundRect(ctx, g, 8);
    ctx.fillStyle = `rgba(255,92,58,${0.24 * p})`;
    ctx.fill();
    glow(ctx, 2, ACCENT, p);
    ctx.stroke();
  },

  underline(ctx, r, c, p) {
    const y = r.y + r.h + 5;
    ctx.beginPath();
    ctx.moveTo(r.x, y);
    // A slightly hand-drawn line.
    const steps = 24;
    for (let i = 1; i <= steps * p; i++) {
      const x = r.x + (r.w * i) / steps;
      ctx.lineTo(x, y + Math.sin(i * 1.7) * 1.2);
    }
    glow(ctx, 4);
    ctx.stroke();
  },

  arrow(ctx, r, c, p, phase, canvas) {
    const side = openSide(r, canvas);
    const length = 130;
    const dir = { left: [-1, 0], right: [1, 0], top: [0, -1], bottom: [0, 1] }[side];
    const tip = edgePoint(grow(r, 6), { x: c.x + dir[0] * 1000, y: c.y + dir[1] * 1000 });
    const bob = Math.sin(phase * Math.PI * 2) * 4;
    const start = { x: tip.x + dir[0] * (length + bob), y: tip.y + dir[1] * (length + bob) };
    const end = { x: start.x + (tip.x - start.x) * p, y: start.y + (tip.y - start.y) * p };
    ctx.beginPath();
    ctx.moveTo(start.x, start.y);
    ctx.lineTo(end.x, end.y);
    glow(ctx, 5);
    ctx.stroke();
    if (p > 0.6) arrowHead(ctx, end, Math.atan2(tip.y - start.y, tip.x - start.x), 18);
  },

  cursor_click(ctx, r, c, p, phase) {
    const from = { x: c.x + 90, y: c.y + 70 };
    const at = { x: from.x + (c.x - from.x) * p, y: from.y + (c.y - from.y) * p };
    if (p >= 0.99) {
      ripple(ctx, c, phase, 6, 20);
      const g = grow(r, 4);
      roundRect(ctx, g, 6);
      glow(ctx, 2, ACCENT, 0.8);
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
    cursorPath(ctx, at, 28);
    ctx.shadowColor = "rgba(0,0,0,0.6)";
    ctx.shadowBlur = 8;
    ctx.fillStyle = "#fff";
    ctx.fill();
    ctx.shadowBlur = 0;
    ctx.strokeStyle = "#111";
    ctx.lineWidth = 1.5;
    ctx.stroke();
  },

  check(ctx, r, c, p, phase, canvas) {
    const g = grow(r, 4);
    roundRect(ctx, g, 6);
    glow(ctx, 2, OK, 0.7 * p);
    ctx.stroke();
    const size = Math.max(18, Math.min(34, r.h));
    // Beside the element, or inside its right end when it reaches the canvas edge.
    let x = r.x + r.w + 14;
    if (x + size > canvas.w - 4) x = r.x + r.w - size - 14;
    const y = c.y;
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x + size * 0.35, y + size * 0.4);
    ctx.lineTo(x + size, y - size * 0.55);
    glow(ctx, 5, OK);
    partialStroke(ctx, size * 2.2, p);
  },

  cross(ctx, r, c, p) {
    const g = grow(r, 2);
    glow(ctx, 5, BAD);
    ctx.beginPath();
    ctx.moveTo(g.x, g.y);
    ctx.lineTo(g.x + g.w * Math.min(1, p * 2), g.y + g.h * Math.min(1, p * 2));
    ctx.stroke();
    if (p > 0.5) {
      const q = (p - 0.5) * 2;
      ctx.beginPath();
      ctx.moveTo(g.x + g.w, g.y);
      ctx.lineTo(g.x + g.w - g.w * q, g.y + g.h * q);
      ctx.stroke();
    }
  },

  callout(ctx, r, c, p, phase, canvas, step) {
    DRAW.rectangle(ctx, r, c, p);
    const label = (step.label || step.target || "Here").slice(0, 40);
    ctx.font = "600 15px system-ui, sans-serif";
    const size = { w: ctx.measureText(label).width + 24, h: 34 };
    const box = besideRect(grow(r), size, canvas, 22);
    ctx.globalAlpha = p;
    const from = edgePoint(grow(r), { x: box.x + box.w / 2, y: box.y + box.h / 2 });
    const to = edgePoint(box, from);
    ctx.beginPath();
    ctx.moveTo(from.x, from.y);
    ctx.lineTo(to.x, to.y);
    glow(ctx, 2, ACCENT, p);
    ctx.stroke();
    ctx.shadowBlur = 0;
    card(ctx, box.x, box.y, box.w, box.h);
    ctx.fillStyle = INK;
    ctx.textBaseline = "middle";
    ctx.fillText(label, box.x + 12, box.y + box.h / 2 + 1);
  },

  spotlight(ctx, r, c, p, phase, canvas) {
    const g = grow(r, 10);
    ctx.beginPath();
    ctx.rect(0, 0, canvas.w, canvas.h);
    ctx.roundRect(g.x, g.y, g.w, g.h, 12);
    ctx.fillStyle = `rgba(5,6,10,${0.62 * p})`;
    ctx.fill("evenodd");
    roundRect(ctx, g, 12);
    glow(ctx, 2.5, ACCENT, p);
    ctx.stroke();
  },
};

// --- the handwriting board ------------------------------------------------------

function drawBoard(ctx, rect, canvas, write, p) {
  if (!write || !write.lines || !write.lines.length || p <= 0) return;
  const lines = write.lines.slice(0, 3).map(plainMath);
  const fontSize = Math.max(15, Math.min(22, canvas.w / 48));
  ctx.font = `${fontSize}px ${HAND_FONT}`;
  const width = Math.max(...lines.map((l) => ctx.measureText(l).width)) + 36;
  const size = { w: Math.min(width, canvas.w - 16), h: lines.length * fontSize * 1.45 + 28 };
  const box = rect ? besideRect(grow(rect, 10), size, canvas, 28) : { x: canvas.w - size.w - 16, y: 16, ...size };

  ctx.globalAlpha = Math.min(1, p * 2);
  if (rect) {
    const from = edgePoint(grow(rect, 6), { x: box.x + box.w / 2, y: box.y + box.h / 2 });
    const to = edgePoint(box, from);
    ctx.beginPath();
    ctx.setLineDash([5, 5]);
    ctx.moveTo(from.x, from.y);
    ctx.lineTo(to.x, to.y);
    glow(ctx, 2, ACCENT, Math.min(1, p * 2));
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.shadowBlur = 0;
  }
  card(ctx, box.x, box.y, box.w, box.h);

  // Reveal the writing left to right, line by line, like it is being written.
  ctx.fillStyle = INK;
  ctx.textBaseline = "top";
  ctx.font = `${fontSize}px ${HAND_FONT}`;
  lines.forEach((line, i) => {
    const local = Math.min(1, Math.max(0, p * lines.length - i));
    if (local <= 0) return;
    const x = box.x + 18, y = box.y + 14 + i * fontSize * 1.45;
    ctx.save();
    ctx.beginPath();
    ctx.rect(x - 2, y - 4, (box.w - 30) * local + 4, fontSize * 1.45 + 4);
    ctx.clip();
    ctx.fillText(line, x, y);
    ctx.restore();
  });
}
