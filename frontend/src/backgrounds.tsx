import { useEffect, useRef } from "react";
import fundoAguas from "./assets/fundo-aguas.webp";
import fundoAmanhecer from "./assets/fundo-amanhecer.webp";
import fundoOliveira from "./assets/fundo-oliveira.webp";
import fundoVitral from "./assets/fundo-vitral.webp";

/**
 * Catálogo de fundos da plataforma (v0.8.0).
 *
 * Os 14 fundos do protótipo foram restaurados (4 imagens estáticas
 * recriadas como assets próprios gerados para este projeto, 6 animações
 * em canvas com a riqueza de parâmetros original e 4 sólidos) e novos
 * fundos foram criados em código próprio (canvas 2D, sem dependência
 * nova e sem copiar código ou assets de terceiros).
 *
 * IDs antigos salvos em data/ continuam válidos: "vitral" segue sendo o
 * vitral animado (agora "Vitral vivo"), "aguas" segue sendo as ondas
 * animadas, "aurora" virou "Aurora serena" e "ondas" (nome do
 * protótipo) é aceito como apelido de "aguas".
 */

export type BackgroundKind = "animated" | "static" | "solid";

export interface BackgroundMeta {
  id: string;
  label: string;
  kind: BackgroundKind;
  mood: string;
  /** Véu mínimo recomendado para a letra ler bem sobre este fundo. */
  minVeil: number;
  image?: string;
  solid?: string;
}

export const BACKGROUNDS: BackgroundMeta[] = [
  // Animados restaurados do protótipo
  { id: "particulas", label: "Partículas douradas", kind: "animated", mood: "Oração", minVeil: 18 },
  { id: "raios", label: "Raios de luz", kind: "animated", mood: "Louvor", minVeil: 22 },
  { id: "nuvens", label: "Nuvens em movimento", kind: "animated", mood: "Palavra", minVeil: 34 },
  { id: "aguas", label: "Águas tranquilas", kind: "animated", mood: "Oração", minVeil: 22 },
  { id: "gradiente", label: "Gradiente que respira", kind: "animated", mood: "Louvor", minVeil: 24 },
  { id: "estrelas", label: "Céu estrelado", kind: "animated", mood: "Natal", minVeil: 14 },
  // Animados novos em código próprio
  { id: "gloria", label: "Glória dourada", kind: "animated", mood: "Louvor", minVeil: 26 },
  { id: "veu", label: "Véu de adoração", kind: "animated", mood: "Louvor", minVeil: 24 },
  { id: "aurora", label: "Aurora serena", kind: "animated", mood: "Oração", minVeil: 20 },
  { id: "vitral", label: "Vitral vivo", kind: "animated", mood: "Palavra", minVeil: 30 },
  { id: "cruz", label: "Cruz em luz", kind: "animated", mood: "Ceia", minVeil: 22 },
  { id: "chama", label: "Chama serena", kind: "animated", mood: "Oração", minVeil: 20 },
  { id: "neve", label: "Neve de Natal", kind: "animated", mood: "Natal", minVeil: 18 },
  { id: "ressurreicao", label: "Amanhecer da ressurreição", kind: "animated", mood: "Páscoa", minVeil: 34 },
  { id: "ceia", label: "Mesa da ceia", kind: "animated", mood: "Ceia", minVeil: 26 },
  // Estáticos restaurados do protótipo (assets próprios)
  { id: "vitral-luz", label: "Luz no vitral", kind: "static", mood: "Palavra", minVeil: 16, image: fundoVitral },
  { id: "amanhecer", label: "Amanhecer nas montanhas", kind: "static", mood: "Páscoa", minVeil: 38, image: fundoAmanhecer },
  { id: "oliveira", label: "Oliveira", kind: "static", mood: "Oração", minVeil: 24, image: fundoOliveira },
  { id: "aguas-luz", label: "Luz sobre as águas", kind: "static", mood: "Oração", minVeil: 30, image: fundoAguas },
  { id: "pergaminho", label: "Pergaminho da palavra", kind: "static", mood: "Palavra", minVeil: 20 },
  // Sólidos restaurados do protótipo
  { id: "azul", label: "Azul profundo", kind: "solid", mood: "Palavra", minVeil: 0, solid: "linear-gradient(150deg,#16265c,#0d1b3e 55%,#050a1c)" },
  { id: "vinho", label: "Vinho", kind: "solid", mood: "Ceia", minVeil: 0, solid: "linear-gradient(150deg,#571631,#3d0f22 55%,#170510)" },
  { id: "oliva", label: "Verde oliva", kind: "solid", mood: "Oração", minVeil: 0, solid: "linear-gradient(150deg,#2e4423,#22331a 55%,#0c1408)" },
  { id: "preto", label: "Preto", kind: "solid", mood: "Oração", minVeil: 0, solid: "#000" },
];

const ALIASES: Record<string, string> = {
  ondas: "aguas",
  "vitral-suave": "vitral",
  "aurora-dourada": "aurora",
  "nuvens-do-ceu": "nuvens",
  "gradiente-sereno": "gradiente",
};

export function normalizeBackgroundId(id: string): string {
  return ALIASES[id] ?? id;
}

export function backgroundMeta(id: string): BackgroundMeta | undefined {
  const normalized = normalizeBackgroundId(id);
  return BACKGROUNDS.find((bg) => bg.id === normalized);
}

export function isImageBackground(id: string): boolean {
  return id.startsWith("/") || id.startsWith("http") || id.startsWith("data:");
}

/** Véu efetivo: o do operador, nunca abaixo do mínimo do fundo. */
export function effectiveVeil(id: string, veil: number): number {
  const meta = backgroundMeta(id);
  return Math.max(veil, meta?.minVeil ?? 0);
}

export const BACKGROUND_GROUPS: { kind: BackgroundKind; label: string }[] = [
  { kind: "animated", label: "Animados" },
  { kind: "static", label: "Estáticos" },
  { kind: "solid", label: "Sólidos" },
];

/* ------------------------------------------------------------------ */
/* Motor de desenho em canvas 2D (código próprio)                      */
/* ------------------------------------------------------------------ */

type Ctx = CanvasRenderingContext2D;

function rng(seed: number) {
  let value = seed >>> 0;
  return () => {
    value = (value * 1664525 + 1013904223) >>> 0;
    return value / 4294967296;
  };
}

interface Dot { x: number; y: number; r: number; phase: number; speed: number }
function makeDots(seed: number, count: number): Dot[] {
  const random = rng(seed);
  return Array.from({ length: count }, () => ({
    x: random(), y: random(), r: 0.6 + random() * 2.4,
    phase: random() * Math.PI * 2, speed: 0.4 + random() * 1.4,
  }));
}

const PARTICLES = makeDots(101, 120);
const STARS = makeDots(202, 210);
const SNOW = makeDots(303, 200);
const EMBERS = makeDots(404, 70);
const DUST = makeDots(505, 90);

function clamp01(value: number): number {
  return Math.min(1, Math.max(0, value));
}

function vertical(ctx: Ctx, w: number, h: number, stops: [number, string][]) {
  const gradient = ctx.createLinearGradient(0, 0, 0, h);
  for (const [offset, color] of stops) gradient.addColorStop(offset, color);
  ctx.fillStyle = gradient;
  ctx.fillRect(0, 0, w, h);
}

function glow(
  ctx: Ctx, x: number, y: number, radius: number,
  color: string, alpha: number,
) {
  const gradient = ctx.createRadialGradient(x, y, 0, x, y, radius);
  gradient.addColorStop(0, color);
  gradient.addColorStop(1, "rgba(0,0,0,0)");
  ctx.save();
  ctx.globalAlpha = clamp01(alpha);
  ctx.fillStyle = gradient;
  ctx.fillRect(x - radius, y - radius, radius * 2, radius * 2);
  ctx.restore();
}

/** Vinheta + centro mais calmo para a letra ler bem. */
function finish(ctx: Ctx, w: number, h: number, center = 0.16) {
  const shade = ctx.createRadialGradient(
    w / 2, h * 0.46, Math.min(w, h) * 0.18,
    w / 2, h * 0.5, Math.max(w, h) * 0.72,
  );
  shade.addColorStop(0, `rgba(3,5,16,${center})`);
  shade.addColorStop(0.62, "rgba(3,5,16,0)");
  shade.addColorStop(1, "rgba(2,3,10,0.42)");
  ctx.fillStyle = shade;
  ctx.fillRect(0, 0, w, h);
}

function hills(ctx: Ctx, w: number, h: number, base: number, amp: number, color: string, seed = 1) {
  ctx.beginPath();
  ctx.moveTo(0, h);
  for (let x = 0; x <= w; x += Math.max(8, w / 60)) {
    const y = h * base
      + Math.sin((x / w) * 5.1 + seed * 1.7) * h * amp
      + Math.sin((x / w) * 11.3 + seed * 4.1) * h * amp * 0.45;
    ctx.lineTo(x, y);
  }
  ctx.lineTo(w, h);
  ctx.closePath();
  ctx.fillStyle = color;
  ctx.fill();
}

function risingParticles(
  ctx: Ctx, w: number, h: number, t: number, intensity: number,
  dots: Dot[], color: string, rise: number, sway: number,
) {
  for (const dot of dots) {
    const cycle = ((dot.y - t * rise * dot.speed) % 1 + 1) % 1;
    const x = (dot.x + Math.sin(t * 0.35 * dot.speed + dot.phase) * sway) * w;
    const y = cycle * h;
    const twinkle = 0.45 + 0.55 * (0.5 + 0.5 * Math.sin(t * dot.speed * 2 + dot.phase));
    const edge = Math.min(1, cycle * 6, (1 - cycle) * 6);
    ctx.save();
    ctx.globalAlpha = clamp01(twinkle * edge * intensity);
    ctx.fillStyle = color;
    ctx.shadowColor = color;
    ctx.shadowBlur = dot.r * 4;
    ctx.beginPath();
    ctx.arc(x, y, dot.r * (h / 720 + 0.4), 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }
}

function beams(
  ctx: Ctx, w: number, h: number, t: number, intensity: number,
  count: number, spread: number, color: string,
) {
  const originX = w / 2;
  const originY = -h * 0.16;
  ctx.save();
  ctx.globalCompositeOperation = "screen";
  for (let i = 0; i < count; i += 1) {
    const base = count === 1 ? 0 : (i / (count - 1) - 0.5) * spread;
    const angle = base + Math.sin(t * 0.11 + i * 1.37) * 0.028;
    const width = 0.028 + 0.02 * Math.sin(i * 2.3) ** 2;
    const pulse = 0.55 + 0.45 * Math.sin(t * 0.32 + i * 1.91);
    const length = h * 1.45;
    const gradient = ctx.createLinearGradient(originX, originY, originX, h);
    gradient.addColorStop(0, color);
    gradient.addColorStop(1, "rgba(0,0,0,0)");
    ctx.globalAlpha = clamp01((0.05 + 0.13 * pulse) * intensity);
    ctx.fillStyle = gradient;
    ctx.beginPath();
    ctx.moveTo(originX, originY);
    ctx.lineTo(originX + Math.tan(angle - width) * length, originY + length);
    ctx.lineTo(originX + Math.tan(angle + width) * length, originY + length);
    ctx.closePath();
    ctx.fill();
  }
  ctx.restore();
}

function mistBands(ctx: Ctx, w: number, h: number, t: number, intensity: number, color = "190,205,240") {
  for (let i = 0; i < 4; i += 1) {
    const y = h * (0.58 + i * 0.11);
    const offset = Math.sin(t * 0.05 + i * 1.8) * w * 0.05;
    const gradient = ctx.createRadialGradient(
      w / 2 + offset, y, 0, w / 2 + offset, y, w * 0.55,
    );
    gradient.addColorStop(0, `rgba(${color},${0.10 * intensity})`);
    gradient.addColorStop(1, `rgba(${color},0)`);
    ctx.fillStyle = gradient;
    ctx.save();
    ctx.translate(w / 2 + offset, y);
    ctx.scale(1, 0.16);
    ctx.beginPath();
    ctx.arc(0, 0, w * 0.55, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }
}

function drawParticulas(ctx: Ctx, w: number, h: number, t: number, k: number) {
  vertical(ctx, w, h, [[0, "#101830"], [0.55, "#0b1020"], [1, "#1c1508"]]);
  glow(ctx, w / 2, h * 1.08, w * 0.62, "rgba(217,164,65,0.55)", 0.5 * k);
  glow(ctx, w * 0.16, h * 0.1, w * 0.3, "rgba(70,90,200,0.35)", 0.4 * k);
  risingParticles(ctx, w, h, t, 0.9 * k, PARTICLES, "#e8c460", 0.008, 0.012);
  finish(ctx, w, h, 0.2);
}

function drawRaios(ctx: Ctx, w: number, h: number, t: number, k: number) {
  vertical(ctx, w, h, [[0, "#141a33"], [0.5, "#0a1122"], [1, "#070a16"]]);
  glow(ctx, w / 2, -h * 0.12, w * 0.55, "rgba(253,224,171,0.8)", 0.55 * k);
  beams(ctx, w, h, t, k, 9, 1.5, "rgba(240,205,110,1)");
  risingParticles(ctx, w, h, t, 0.35 * k, DUST, "#f3d98b", 0.005, 0.008);
  mistBands(ctx, w, h, t, 0.7 * k);
  finish(ctx, w, h, 0.18);
}

function drawNuvens(ctx: Ctx, w: number, h: number, t: number, k: number) {
  vertical(ctx, w, h, [[0, "#16264c"], [0.55, "#3d548c"], [0.82, "#8a7350"], [1, "#a98a58"]]);
  glow(ctx, w * 0.78, h * 0.86, w * 0.5, "rgba(253,224,171,0.95)", 0.75 * k);
  const random = rng(777);
  for (let i = 0; i < 16; i += 1) {
    const speed = 0.004 + random() * 0.006;
    const x = (((random() + t * speed) % 1.35) - 0.18) * w;
    const y = (0.08 + random() * 0.62) * h;
    const width = (0.16 + random() * 0.3) * w;
    const warm = i % 3 === 0;
    for (let puff = 0; puff < 5; puff += 1) {
      const px = x + (puff - 2) * width * 0.18;
      const py = y + Math.sin(puff * 1.7 + i) * h * 0.018;
      glow(
        ctx, px, py, width * 0.34,
        warm ? "rgba(255,214,170,0.85)" : "rgba(225,235,255,0.8)",
        (warm ? 0.42 : 0.34) * k,
      );
    }
  }
  hills(ctx, w, h, 0.92, 0.02, "rgba(10,16,36,0.55)", 3);
  finish(ctx, w, h, 0.3);
}

function drawAguas(ctx: Ctx, w: number, h: number, t: number, k: number) {
  vertical(ctx, w, h, [[0, "#0a1a33"], [0.45, "#103c5f"], [1, "#071a2c"]]);
  glow(ctx, w / 2, h * 0.16, w * 0.42, "rgba(160,210,255,0.55)", 0.5 * k);
  glow(ctx, w / 2, h * 0.52, w * 0.3, "rgba(253,224,171,0.5)", 0.55 * k);
  glow(ctx, w * 0.8, h * 0.18, w * 0.14, "rgba(220,238,255,0.9)", 0.55 * k);
  ctx.save();
  ctx.fillStyle = "#eef6ff";
  ctx.shadowColor = "#bfdbfe";
  ctx.shadowBlur = h * 0.035;
  ctx.beginPath();
  ctx.arc(w * 0.8, h * 0.18, h * 0.035, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
  const horizon = ctx.createLinearGradient(0, h * 0.42, 0, h * 0.58);
  horizon.addColorStop(0, "rgba(125,190,235,0)");
  horizon.addColorStop(0.5, `rgba(150,210,245,${0.22 * k})`);
  horizon.addColorStop(1, "rgba(125,190,235,0)");
  ctx.fillStyle = horizon;
  ctx.fillRect(0, h * 0.42, w, h * 0.16);
  // Coluna de reflexo cintilante sob a luz.
  for (let i = 0; i < 46; i += 1) {
    const y = h * (0.5 + (i / 46) * 0.48);
    const width = w * (0.012 + (i / 46) * 0.075)
      * (0.7 + 0.3 * Math.sin(t * 1.7 + i * 2.39));
    ctx.save();
    ctx.globalAlpha = clamp01((0.1 + 0.22 * Math.abs(Math.sin(t * 0.9 + i))) * k);
    ctx.fillStyle = "#f3d98b";
    ctx.fillRect(w / 2 - width / 2 + Math.sin(i * 7.1) * w * 0.008, y, width, Math.max(1.4, h * 0.004));
    ctx.restore();
  }
  for (let layer = 0; layer < 5; layer += 1) {
    const base = 0.55 + layer * 0.1;
    ctx.beginPath();
    ctx.moveTo(0, h);
    for (let x = 0; x <= w; x += Math.max(6, w / 90)) {
      const y = h * base
        + Math.sin(x / w * 9 + t * (0.35 + layer * 0.09) + layer * 1.6) * h * 0.016
        + Math.sin(x / w * 23 - t * 0.5 + layer) * h * 0.007;
      ctx.lineTo(x, y);
    }
    ctx.lineTo(w, h);
    ctx.closePath();
    ctx.fillStyle = `rgba(${8 + layer * 5},${34 + layer * 8},${66 + layer * 9},${0.34 + layer * 0.13})`;
    ctx.fill();
    ctx.strokeStyle = `rgba(190,230,255,${(0.34 - layer * 0.045) * k})`;
    ctx.lineWidth = Math.max(1, h * 0.0022);
    ctx.stroke();
  }
  finish(ctx, w, h, 0.22);
}

function drawGradiente(ctx: Ctx, w: number, h: number, t: number, k: number) {
  const hue = Math.sin(t * (Math.PI * 2 / 39)) * 18;
  const gradient = ctx.createLinearGradient(0, 0, w, h);
  gradient.addColorStop(0, `hsl(${252 + hue} 62% 15%)`);
  gradient.addColorStop(0.48, `hsl(${292 + hue} 58% ${17 + Math.sin(t * 0.16) * 3}%)`);
  gradient.addColorStop(1, `hsl(${36 + hue * 0.4} 72% 17%)`);
  ctx.fillStyle = gradient;
  ctx.fillRect(0, 0, w, h);
  glow(ctx, w * (0.5 + Math.sin(t * 0.07) * 0.22), h * (0.42 + Math.cos(t * 0.05) * 0.16),
    w * 0.42, "rgba(255,196,110,0.5)", 0.42 * k);
  glow(ctx, w * (0.2 + Math.cos(t * 0.045) * 0.1), h * 0.85, w * 0.4,
    "rgba(110,80,230,0.55)", 0.45 * k);
  glow(ctx, w * 0.88, h * 0.12, w * 0.34, "rgba(60,150,220,0.4)", 0.45 * k);
  silkRibbon(ctx, w, h, t, k, 0.3, 0.05, "rgba(190,130,255,0.7)", 0.5, 0.7);
  silkRibbon(ctx, w, h, t, k, 0.62, 0.06, "rgba(255,190,110,0.65)", 0.45, 2.8);
  risingParticles(ctx, w, h, t, 0.3 * k, DUST, "#f3d98b", 0.004, 0.008);
  finish(ctx, w, h, 0.2);
}

function starField(ctx: Ctx, w: number, h: number, t: number, k: number, count = 190) {
  for (const star of STARS.slice(0, count)) {
    const twinkle = 0.35 + 0.65 * (0.5 + 0.5 * Math.sin(t * star.speed * 1.6 + star.phase));
    ctx.save();
    ctx.globalAlpha = clamp01(twinkle * k);
    ctx.fillStyle = star.phase > 4.6 ? "#f3d98b" : "#dbeafe";
    ctx.shadowColor = "#bfdbfe";
    ctx.shadowBlur = star.r * 3;
    ctx.beginPath();
    ctx.arc(star.x * w, star.y * h * 0.86, star.r * (h / 900 + 0.35), 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }
}

function drawEstrelas(ctx: Ctx, w: number, h: number, t: number, k: number) {
  vertical(ctx, w, h, [[0, "#060b24"], [0.6, "#101736"], [1, "#241436"]]);
  // Faixa da Via Láctea em diagonal suave.
  ctx.save();
  ctx.translate(w / 2, h * 0.34);
  ctx.rotate(-0.42);
  const band = ctx.createLinearGradient(0, -h * 0.16, 0, h * 0.16);
  band.addColorStop(0, "rgba(160,190,255,0)");
  band.addColorStop(0.5, `rgba(170,200,255,${0.14 * k})`);
  band.addColorStop(1, "rgba(160,190,255,0)");
  ctx.fillStyle = band;
  ctx.fillRect(-w * 0.75, -h * 0.16, w * 1.5, h * 0.32);
  ctx.restore();
  starField(ctx, w, h, t, k);
  // Estrela cadente ocasional (ciclo de ~17s).
  const cycle = (t % 17) / 17;
  if (cycle < 0.045) {
    const p = cycle / 0.045;
    const x = w * (0.72 - p * 0.3);
    const y = h * (0.12 + p * 0.2);
    const tail = ctx.createLinearGradient(x, y, x + w * 0.09, y - h * 0.06);
    tail.addColorStop(0, `rgba(255,255,255,${0.85 * k})`);
    tail.addColorStop(1, "rgba(255,255,255,0)");
    ctx.strokeStyle = tail;
    ctx.lineWidth = Math.max(1.4, h * 0.003);
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x + w * 0.09, y - h * 0.06);
    ctx.stroke();
  }
  glow(ctx, w * 0.86, h * 0.16, w * 0.12, "rgba(220,232,255,0.8)", 0.5 * k);
  hills(ctx, w, h, 0.9, 0.028, "#05070f", 2);
  hills(ctx, w, h, 0.95, 0.018, "#02030a", 5);
  finish(ctx, w, h, 0.14);
}

function drawGloria(ctx: Ctx, w: number, h: number, t: number, k: number) {
  vertical(ctx, w, h, [[0, "#1b1430"], [0.45, "#101830"], [1, "#241806"]]);
  glow(ctx, w / 2, h * 0.3, w * 0.46, "rgba(255,214,140,0.95)", 0.72 * k);
  glow(ctx, w / 2, h * 0.3, w * 0.2, "rgba(255,244,214,1)", 0.8 * k);
  beams(ctx, w, h, t, 1.25 * k, 13, 1.9, "rgba(255,220,150,1)");
  // Anel de halo respirando ao redor do centro de luz.
  ctx.save();
  ctx.globalAlpha = clamp01((0.16 + 0.07 * Math.sin(t * 0.4)) * k);
  ctx.strokeStyle = "#f7dc9a";
  ctx.lineWidth = Math.max(1.5, h * 0.004);
  ctx.shadowColor = "#f7dc9a";
  ctx.shadowBlur = h * 0.03;
  ctx.beginPath();
  ctx.arc(w / 2, h * 0.3, h * (0.3 + Math.sin(t * 0.4) * 0.012), 0, Math.PI * 2);
  ctx.stroke();
  ctx.restore();
  risingParticles(ctx, w, h, t, 0.65 * k, PARTICLES, "#f3d98b", 0.007, 0.01);
  mistBands(ctx, w, h, t, k, "240,214,160");
  hills(ctx, w, h, 0.94, 0.016, "rgba(8,6,14,0.72)", 4);
  finish(ctx, w, h, 0.24);
}

function silkRibbon(
  ctx: Ctx, w: number, h: number, t: number, k: number,
  baseY: number, amp: number, color: string, alpha: number, phase: number,
) {
  ctx.beginPath();
  const points: [number, number][] = [];
  for (let x = -0.05; x <= 1.051; x += 0.025) {
    const y = baseY
      + Math.sin(x * 5.2 + t * 0.22 + phase) * amp
      + Math.sin(x * 9.7 - t * 0.13 + phase * 2) * amp * 0.42;
    points.push([x * w, y * h]);
  }
  ctx.moveTo(points[0][0], points[0][1]);
  for (const [x, y] of points.slice(1)) ctx.lineTo(x, y);
  for (const [x, y] of [...points].reverse()) {
    ctx.lineTo(x, y + h * 0.16 + Math.sin(x / w * 4 + phase) * h * 0.03);
  }
  ctx.closePath();
  const gradient = ctx.createLinearGradient(0, h * (baseY - 0.1), 0, h * (baseY + 0.28));
  gradient.addColorStop(0, color);
  gradient.addColorStop(1, "rgba(0,0,0,0)");
  ctx.save();
  ctx.globalAlpha = clamp01(alpha * k);
  ctx.globalCompositeOperation = "screen";
  ctx.fillStyle = gradient;
  ctx.fill();
  ctx.restore();
  // Fio dourado na crista da fita.
  ctx.save();
  ctx.globalAlpha = clamp01(0.32 * k);
  ctx.strokeStyle = "#f3d98b";
  ctx.lineWidth = Math.max(1, h * 0.0024);
  ctx.shadowColor = "#f3d98b";
  ctx.shadowBlur = h * 0.012;
  ctx.beginPath();
  ctx.moveTo(points[0][0], points[0][1]);
  for (const [x, y] of points.slice(1)) ctx.lineTo(x, y);
  ctx.stroke();
  ctx.restore();
}

function drawVeu(ctx: Ctx, w: number, h: number, t: number, k: number) {
  vertical(ctx, w, h, [[0, "#0d1230"], [0.55, "#1b1440"], [1, "#0a0d20"]]);
  glow(ctx, w * 0.72, h * 0.14, w * 0.42, "rgba(150,110,255,0.5)", 0.5 * k);
  glow(ctx, w * 0.18, h * 0.9, w * 0.4, "rgba(217,164,65,0.45)", 0.45 * k);
  silkRibbon(ctx, w, h, t, k, 0.24, 0.055, "rgba(150,120,255,0.9)", 0.72, 0);
  silkRibbon(ctx, w, h, t, k, 0.42, 0.07, "rgba(240,190,90,0.85)", 0.62, 2.1);
  silkRibbon(ctx, w, h, t, k, 0.6, 0.06, "rgba(80,170,245,0.85)", 0.6, 4.2);
  silkRibbon(ctx, w, h, t, k, 0.78, 0.045, "rgba(220,120,205,0.75)", 0.52, 1.2);
  risingParticles(ctx, w, h, t, 0.4 * k, DUST, "#e9ddff", 0.005, 0.01);
  finish(ctx, w, h, 0.26);
}

function drawAurora(ctx: Ctx, w: number, h: number, t: number, k: number) {
  vertical(ctx, w, h, [[0, "#050b22"], [0.55, "#0b1a38"], [1, "#071426"]]);
  starField(ctx, w, h, t, 0.75 * k, 150);
  const curtains: [string, number, number][] = [
    ["rgba(52,230,180,0.75)", 0.2, 0],
    ["rgba(80,180,255,0.65)", 0.32, 1.8],
    ["rgba(250,205,110,0.5)", 0.44, 3.6],
  ];
  ctx.save();
  ctx.globalCompositeOperation = "screen";
  for (const [color, baseY, phase] of curtains) {
    ctx.beginPath();
    for (let x = -0.05; x <= 1.051; x += 0.02) {
      const y = baseY + Math.sin(x * 4.4 + t * 0.16 + phase) * 0.07
        + Math.sin(x * 9.1 - t * 0.1 + phase) * 0.028;
      if (x < 0) ctx.moveTo(x * w, y * h); else ctx.lineTo(x * w, y * h);
    }
    for (let x = 1.05; x >= -0.051; x -= 0.02) {
      const y = baseY + 0.3 + Math.sin(x * 3.7 + t * 0.12 + phase) * 0.05;
      ctx.lineTo(x * w, y * h);
    }
    ctx.closePath();
    const gradient = ctx.createLinearGradient(0, h * (baseY - 0.06), 0, h * (baseY + 0.36));
    gradient.addColorStop(0, color);
    gradient.addColorStop(1, "rgba(0,0,0,0)");
    ctx.globalAlpha = clamp01(0.52 * k);
    ctx.fillStyle = gradient;
    ctx.fill();
  }
  ctx.restore();
  hills(ctx, w, h, 0.88, 0.03, "#040812", 6);
  glow(ctx, w / 2, h * 1.02, w * 0.5, "rgba(52,200,170,0.4)", 0.35 * k);
  finish(ctx, w, h, 0.18);
}

function drawVitral(ctx: Ctx, w: number, h: number, t: number, k: number) {
  vertical(ctx, w, h, [[0, "#0a0f28"], [1, "#05070f"]]);
  const cx = w / 2;
  const cy = h * 0.44;
  const radius = h * 0.52;
  const colors = ["#2748c8", "#7e22ce", "#d97706", "#0f766e", "#b91c4d", "#2563eb"];
  ctx.save();
  ctx.translate(cx, cy);
  // Rosácea: anéis segmentados girando quase imperceptivelmente.
  for (let ring = 3; ring >= 1; ring -= 1) {
    const outer = radius * (0.42 + ring * 0.19);
    const inner = radius * (0.42 + (ring - 1) * 0.19);
    const segments = 8 + ring * 4;
    const rotation = t * 0.008 * (ring % 2 ? 1 : -1);
    for (let i = 0; i < segments; i += 1) {
      const start = rotation + (i / segments) * Math.PI * 2;
      const end = rotation + ((i + 0.92) / segments) * Math.PI * 2;
      ctx.beginPath();
      ctx.arc(0, 0, outer, start, end);
      ctx.arc(0, 0, inner, end, start, true);
      ctx.closePath();
      ctx.globalAlpha = clamp01((0.34 + 0.14 * Math.sin(t * 0.3 + i * 1.3 + ring)) * k);
      ctx.fillStyle = colors[(i + ring * 2) % colors.length];
      ctx.fill();
      ctx.globalAlpha = clamp01(0.5 * k);
      ctx.strokeStyle = "#0a0c1c";
      ctx.lineWidth = Math.max(1.5, h * 0.004);
      ctx.stroke();
    }
  }
  // Pétalas centrais.
  for (let i = 0; i < 8; i += 1) {
    const angle = (i / 8) * Math.PI * 2 + t * 0.006;
    ctx.save();
    ctx.rotate(angle);
    ctx.globalAlpha = clamp01(0.5 * k);
    ctx.fillStyle = colors[i % colors.length];
    ctx.beginPath();
    ctx.ellipse(radius * 0.24, 0, radius * 0.17, radius * 0.075, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }
  ctx.globalAlpha = clamp01(0.85 * k);
  ctx.fillStyle = "#f7dc9a";
  ctx.shadowColor = "#f7dc9a";
  ctx.shadowBlur = h * 0.05;
  ctx.beginPath();
  ctx.arc(0, 0, radius * 0.075, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
  // Lancetas laterais sugeridas.
  for (const side of [-1, 1]) {
    const x = cx + side * w * 0.4;
    const gradient = ctx.createLinearGradient(0, h * 0.05, 0, h * 0.95);
    gradient.addColorStop(0, "rgba(39,72,200,0.5)");
    gradient.addColorStop(0.55, "rgba(217,119,6,0.42)");
    gradient.addColorStop(1, "rgba(15,118,110,0.4)");
    ctx.save();
    ctx.globalAlpha = clamp01(0.72 * k);
    ctx.fillStyle = gradient;
    ctx.beginPath();
    ctx.moveTo(x - w * 0.045, h * 0.96);
    ctx.lineTo(x - w * 0.045, h * 0.3);
    ctx.quadraticCurveTo(x, h * 0.02, x + w * 0.045, h * 0.3);
    ctx.lineTo(x + w * 0.045, h * 0.96);
    ctx.closePath();
    ctx.fill();
    ctx.strokeStyle = "rgba(5,7,18,0.8)";
    ctx.lineWidth = Math.max(2, h * 0.006);
    ctx.stroke();
    ctx.restore();
  }
  beams(ctx, w, h, t, 0.55 * k, 7, 1.2, "rgba(255,226,160,1)");
  finish(ctx, w, h, 0.34);
}

function crossPath(ctx: Ctx, cx: number, top: number, height: number, bar: number) {
  const stem = height * 0.085;
  const armY = top + height * 0.3;
  ctx.beginPath();
  ctx.rect(cx - stem / 2, top, stem, height);
  ctx.rect(cx - bar / 2, armY - stem / 2, bar, stem);
}

function drawCruz(ctx: Ctx, w: number, h: number, t: number, k: number) {
  vertical(ctx, w, h, [[0, "#0c1230"], [0.55, "#18224e"], [0.8, "#4a3418"], [1, "#120c06"]]);
  glow(ctx, w / 2, h * 0.42, w * 0.4, "rgba(255,214,140,0.9)", 0.66 * k);
  beams(ctx, w, h, t, 0.8 * k, 9, 1.5, "rgba(255,226,160,1)");
  hills(ctx, w, h, 0.8, 0.022, "#0a0d1e", 7);
  hills(ctx, w, h, 0.88, 0.016, "#05070f", 9);
  // Cruz em silhueta com contorno de luz.
  ctx.save();
  ctx.shadowColor = "rgba(255,220,150,0.95)";
  ctx.shadowBlur = h * 0.045 * k;
  ctx.fillStyle = "#05060d";
  crossPath(ctx, w / 2, h * 0.2, h * 0.62, w * 0.17);
  ctx.fill();
  ctx.restore();
  ctx.save();
  ctx.globalAlpha = clamp01(0.5 * k);
  ctx.strokeStyle = "#f7dc9a";
  ctx.lineWidth = Math.max(1.2, h * 0.0026);
  crossPath(ctx, w / 2, h * 0.2, h * 0.62, w * 0.17);
  ctx.stroke();
  ctx.restore();
  risingParticles(ctx, w, h, t, 0.45 * k, DUST, "#f3d98b", 0.006, 0.009);
  mistBands(ctx, w, h, t, 0.8 * k);
  finish(ctx, w, h, 0.2);
}

function flame(
  ctx: Ctx, x: number, baseY: number, height: number,
  t: number, k: number, phase = 0,
) {
  const flicker = 1 + Math.sin(t * 7 + phase) * 0.05 + Math.sin(t * 11.3 + phase * 2) * 0.035;
  const sway = Math.sin(t * 2.6 + phase) * height * 0.05;
  const layers: [number, string, number][] = [
    [1, "rgba(249,115,22,0.55)", 0.55],
    [0.72, "rgba(251,191,36,0.75)", 0.75],
    [0.44, "rgba(254,243,199,0.95)", 0.95],
  ];
  for (const [scale, color, alpha] of layers) {
    const fh = height * scale * flicker;
    const fw = height * 0.34 * scale;
    ctx.save();
    ctx.globalAlpha = clamp01(alpha * k);
    ctx.fillStyle = color;
    ctx.shadowColor = "rgba(251,191,36,0.9)";
    ctx.shadowBlur = height * 0.35 * k;
    ctx.beginPath();
    ctx.moveTo(x - fw / 2, baseY);
    ctx.bezierCurveTo(
      x - fw * 0.62, baseY - fh * 0.42,
      x - fw * 0.18 + sway * 0.4, baseY - fh * 0.72,
      x + sway, baseY - fh,
    );
    ctx.bezierCurveTo(
      x + fw * 0.2 + sway * 0.4, baseY - fh * 0.7,
      x + fw * 0.62, baseY - fh * 0.4,
      x + fw / 2, baseY,
    );
    ctx.quadraticCurveTo(x, baseY + fh * 0.08, x - fw / 2, baseY);
    ctx.fill();
    ctx.restore();
  }
}

function drawChama(ctx: Ctx, w: number, h: number, t: number, k: number) {
  vertical(ctx, w, h, [[0, "#120a18"], [0.55, "#1c0f14"], [1, "#0a0508"]]);
  glow(ctx, w / 2, h * 0.62, w * 0.42, "rgba(249,150,50,0.65)", 0.62 * k);
  glow(ctx, w * 0.14, h * 0.2, w * 0.26, "rgba(110,70,200,0.4)", 0.4 * k);
  // Vela sugerida na base.
  const candleW = w * 0.05;
  const candleTop = h * 0.72;
  const body = ctx.createLinearGradient(w / 2 - candleW, 0, w / 2 + candleW, 0);
  body.addColorStop(0, "#3a2c20");
  body.addColorStop(0.5, "#e8dcc4");
  body.addColorStop(1, "#2c2118");
  ctx.fillStyle = body;
  ctx.beginPath();
  ctx.roundRect(w / 2 - candleW / 2, candleTop, candleW, h * 0.28, candleW * 0.18);
  ctx.fill();
  flame(ctx, w / 2, candleTop - h * 0.012, h * 0.44, t, k);
  risingParticles(ctx, w, h, t, 0.7 * k, EMBERS, "#fbbf24", 0.016, 0.014);
  hills(ctx, w, h, 0.97, 0.008, "rgba(4,2,4,0.85)", 11);
  finish(ctx, w, h, 0.22);
}

function pine(ctx: Ctx, x: number, baseY: number, height: number, color: string) {
  ctx.fillStyle = color;
  for (let i = 0; i < 3; i += 1) {
    const width = height * (0.42 - i * 0.1);
    const y = baseY - height * (0.32 + i * 0.26);
    ctx.beginPath();
    ctx.moveTo(x - width / 2, y);
    ctx.lineTo(x, y - height * 0.42);
    ctx.lineTo(x + width / 2, y);
    ctx.closePath();
    ctx.fill();
  }
  ctx.fillRect(x - height * 0.025, baseY - height * 0.12, height * 0.05, height * 0.12);
}

function drawNeve(ctx: Ctx, w: number, h: number, t: number, k: number) {
  vertical(ctx, w, h, [[0, "#07122e"], [0.6, "#12244c"], [1, "#1b2c52"]]);
  glow(ctx, w * 0.82, h * 0.16, w * 0.16, "rgba(226,238,255,0.9)", 0.6 * k);
  ctx.save();
  ctx.fillStyle = "#eef4ff";
  ctx.shadowColor = "#dbeafe";
  ctx.shadowBlur = h * 0.04;
  ctx.beginPath();
  ctx.arc(w * 0.82, h * 0.16, h * 0.045, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
  starField(ctx, w, h, t, 0.5 * k, 110);
  hills(ctx, w, h, 0.84, 0.025, "#16264a", 12);
  hills(ctx, w, h, 0.92, 0.018, "#0c1836", 13);
  const random = rng(909);
  for (let i = 0; i < 26; i += 1) {
    const x = random() * w;
    const size = h * (0.07 + random() * 0.13);
    pine(ctx, x, h * (0.9 + random() * 0.09), size, i % 2 ? "#060d20" : "#081226");
  }
  // Janelinhas quentes ao longe.
  for (let i = 0; i < 9; i += 1) {
    const x = (0.08 + random() * 0.84) * w;
    const y = h * (0.86 + random() * 0.07);
    glow(ctx, x, y, h * 0.03, "rgba(251,191,36,0.9)", 0.55 * k);
  }
  for (const flake of SNOW) {
    const cycle = ((flake.y + t * 0.018 * flake.speed) % 1 + 1) % 1;
    const x = (flake.x + Math.sin(t * 0.6 * flake.speed + flake.phase) * 0.016) * w;
    ctx.save();
    ctx.globalAlpha = clamp01((0.35 + flake.r * 0.22) * k);
    ctx.fillStyle = "#ffffff";
    ctx.shadowColor = "#dbeafe";
    ctx.shadowBlur = flake.r * 2.4;
    ctx.beginPath();
    ctx.arc(x, cycle * h, flake.r * (h / 760 + 0.3), 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  }
  finish(ctx, w, h, 0.2);
}

function drawRessurreicao(ctx: Ctx, w: number, h: number, t: number, k: number) {
  vertical(ctx, w, h, [[0, "#1b2350"], [0.42, "#5b3a63"], [0.66, "#c96f3b"], [0.8, "#e9a44e"], [1, "#2a1a10"]]);
  const sunY = h * (0.72 - Math.sin(Math.min(1, (t % 90) / 90) * Math.PI) * 0.03);
  glow(ctx, w / 2, sunY, w * 0.52, "rgba(255,214,140,0.95)", 0.8 * k);
  ctx.save();
  ctx.fillStyle = "#fff3d6";
  ctx.shadowColor = "#fbbf24";
  ctx.shadowBlur = h * 0.09;
  ctx.beginPath();
  ctx.arc(w / 2, sunY, h * 0.055, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
  beams(ctx, w, h, t, 0.55 * k, 9, 1.7, "rgba(255,226,160,1)");
  hills(ctx, w, h, 0.76, 0.02, "rgba(43,28,52,0.75)", 14);
  hills(ctx, w, h, 0.85, 0.018, "#1c1226", 15);
  hills(ctx, w, h, 0.93, 0.014, "#0d0814", 16);
  // Pássaros ao longe.
  ctx.save();
  ctx.strokeStyle = `rgba(20,14,30,${0.75 * k})`;
  ctx.lineWidth = Math.max(1.2, h * 0.0026);
  for (let i = 0; i < 6; i += 1) {
    const x = ((i * 0.17 + t * 0.006) % 1.2 - 0.1) * w;
    const y = h * (0.2 + (i % 3) * 0.055) + Math.sin(t * 0.8 + i * 2) * h * 0.008;
    const wing = h * 0.018 * (0.7 + 0.3 * Math.sin(t * 5 + i * 1.7));
    ctx.beginPath();
    ctx.moveTo(x - wing, y);
    ctx.quadraticCurveTo(x - wing * 0.3, y - wing * 0.55, x, y);
    ctx.quadraticCurveTo(x + wing * 0.3, y - wing * 0.55, x + wing, y);
    ctx.stroke();
  }
  ctx.restore();
  mistBands(ctx, w, h, t, 0.9 * k, "255,214,170");
  finish(ctx, w, h, 0.3);
}

function drawCeia(ctx: Ctx, w: number, h: number, t: number, k: number) {
  vertical(ctx, w, h, [[0, "#170d16"], [0.55, "#241019"], [1, "#0d0608"]]);
  glow(ctx, w / 2, h * 0.34, w * 0.44, "rgba(217,164,65,0.5)", 0.5 * k);
  // Mesa em silhueta na base.
  const tableY = h * 0.8;
  const table = ctx.createLinearGradient(0, tableY, 0, h);
  table.addColorStop(0, "#3a2114");
  table.addColorStop(0.08, "#241209");
  table.addColorStop(1, "#0a0503");
  ctx.fillStyle = table;
  ctx.fillRect(0, tableY, w, h - tableY);
  ctx.save();
  ctx.globalAlpha = clamp01(0.55 * k);
  ctx.fillStyle = "#f3d98b";
  ctx.fillRect(0, tableY, w, Math.max(1.4, h * 0.004));
  ctx.restore();
  // Cálice à direita, com vinho e contorno dourado.
  const cx = w * 0.76;
  const cupTop = h * 0.52;
  const cupW = w * 0.085;
  const cupH = h * 0.17;
  ctx.save();
  ctx.shadowColor = "rgba(251,191,36,0.65)";
  ctx.shadowBlur = h * 0.03 * k;
  const gold = ctx.createLinearGradient(cx - cupW / 2, 0, cx + cupW / 2, 0);
  gold.addColorStop(0, "#6b4a12");
  gold.addColorStop(0.45, "#e8c460");
  gold.addColorStop(1, "#5c3d0e");
  ctx.fillStyle = gold;
  ctx.beginPath();
  ctx.moveTo(cx - cupW / 2, cupTop);
  ctx.bezierCurveTo(cx - cupW / 2, cupTop + cupH * 0.72, cx - cupW * 0.2, cupTop + cupH, cx, cupTop + cupH);
  ctx.bezierCurveTo(cx + cupW * 0.2, cupTop + cupH, cx + cupW / 2, cupTop + cupH * 0.72, cx + cupW / 2, cupTop);
  ctx.closePath();
  ctx.fill();
  ctx.fillRect(cx - cupW * 0.045, cupTop + cupH, cupW * 0.09, h * 0.07);
  ctx.beginPath();
  ctx.ellipse(cx, tableY - h * 0.004, cupW * 0.42, h * 0.016, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
  ctx.save();
  ctx.fillStyle = "#6d1029";
  ctx.beginPath();
  ctx.ellipse(cx, cupTop + h * 0.006, cupW * 0.46, h * 0.014, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
  // Pão à esquerda.
  const breadX = w * 0.22;
  ctx.save();
  ctx.shadowColor = "rgba(217,164,65,0.5)";
  ctx.shadowBlur = h * 0.025 * k;
  const bread = ctx.createRadialGradient(
    breadX - w * 0.02, tableY - h * 0.07, h * 0.01,
    breadX, tableY - h * 0.03, w * 0.09,
  );
  bread.addColorStop(0, "#d9a45c");
  bread.addColorStop(0.65, "#9a6224");
  bread.addColorStop(1, "#4c2c0e");
  ctx.fillStyle = bread;
  ctx.beginPath();
  ctx.ellipse(breadX, tableY - h * 0.035, w * 0.075, h * 0.052, 0, Math.PI, Math.PI * 2);
  ctx.closePath();
  ctx.fill();
  ctx.strokeStyle = "rgba(70,40,14,0.8)";
  ctx.lineWidth = Math.max(1.4, h * 0.004);
  for (let i = -1; i <= 1; i += 1) {
    ctx.beginPath();
    ctx.moveTo(breadX + i * w * 0.032 - w * 0.012, tableY - h * 0.078);
    ctx.lineTo(breadX + i * w * 0.032 + w * 0.012, tableY - h * 0.052);
    ctx.stroke();
  }
  ctx.restore();
  // Velas dos dois lados.
  for (const [x, phase] of [[w * 0.09, 0], [w * 0.91, 2.4]] as [number, number][]) {
    glow(ctx, x, h * 0.58, w * 0.16, "rgba(251,170,60,0.75)", 0.55 * k);
    ctx.fillStyle = "#e8dcc4";
    ctx.beginPath();
    ctx.roundRect(x - w * 0.011, h * 0.64, w * 0.022, tableY - h * 0.64, w * 0.005);
    ctx.fill();
    flame(ctx, x, h * 0.632, h * 0.13, t, k, phase);
  }
  risingParticles(ctx, w, h, t, 0.4 * k, EMBERS, "#f3d98b", 0.01, 0.01);
  finish(ctx, w, h, 0.26);
}

function drawPergaminho(ctx: Ctx, w: number, h: number, _t: number, k: number) {
  const base = ctx.createRadialGradient(w / 2, h * 0.42, h * 0.1, w / 2, h / 2, w * 0.72);
  base.addColorStop(0, "#6e5228");
  base.addColorStop(0.55, "#4a3719");
  base.addColorStop(1, "#241708");
  ctx.fillStyle = base;
  ctx.fillRect(0, 0, w, h);
  // Fibras e manchas do papel (determinísticas).
  const random = rng(2024);
  for (let i = 0; i < 900; i += 1) {
    const x = random() * w;
    const y = random() * h;
    const length = 4 + random() * 26;
    ctx.save();
    ctx.globalAlpha = (0.05 + random() * 0.1) * k;
    ctx.strokeStyle = random() > 0.5 ? "#e8cf9e" : "#1c1206";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x + length, y + (random() - 0.5) * 5);
    ctx.stroke();
    ctx.restore();
  }
  for (let i = 0; i < 14; i += 1) {
    glow(ctx, random() * w, random() * h, w * (0.05 + random() * 0.12),
      "rgba(120,84,36,0.5)", 0.22 * k);
  }
  // Moldura dupla dourada discreta.
  ctx.save();
  ctx.globalAlpha = clamp01(0.5 * k);
  ctx.strokeStyle = "#c9a24d";
  ctx.lineWidth = Math.max(1.4, h * 0.0035);
  ctx.strokeRect(w * 0.035, h * 0.055, w * 0.93, h * 0.89);
  ctx.globalAlpha = clamp01(0.28 * k);
  ctx.strokeRect(w * 0.047, h * 0.075, w * 0.906, h * 0.85);
  ctx.restore();
  glow(ctx, w / 2, h * 0.4, w * 0.4, "rgba(255,226,170,0.5)", 0.32 * k);
  finish(ctx, w, h, 0.3);
}

const DRAWERS: Record<string, (ctx: Ctx, w: number, h: number, t: number, k: number) => void> = {
  particulas: drawParticulas,
  raios: drawRaios,
  nuvens: drawNuvens,
  aguas: drawAguas,
  gradiente: drawGradiente,
  estrelas: drawEstrelas,
  gloria: drawGloria,
  veu: drawVeu,
  aurora: drawAurora,
  vitral: drawVitral,
  cruz: drawCruz,
  chama: drawChama,
  neve: drawNeve,
  ressurreicao: drawRessurreicao,
  ceia: drawCeia,
  pergaminho: drawPergaminho,
};

/* ------------------------------------------------------------------ */
/* Componentes                                                         */
/* ------------------------------------------------------------------ */

interface CanvasProps {
  id: string;
  speed: number;
  intensity: number;
  thumbnail?: boolean;
}

function BackgroundCanvas({ id, speed, intensity, thumbnail = false }: CanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const speedRef = useRef(speed);
  const intensityRef = useRef(intensity);
  speedRef.current = speed;
  intensityRef.current = intensity;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const drawer = DRAWERS[id] ?? drawEstrelas;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const still = thumbnail || reduced || id === "pergaminho";
    let raf = 0;
    let last = 0;
    let phase = 14;
    let visible = true;
    let disposed = false;

    const draw = () => {
      const { width, height } = canvas;
      if (width > 0 && height > 0) {
        drawer(ctx, width, height, phase, intensityRef.current);
      }
    };

    const resize = () => {
      const rect = canvas.getBoundingClientRect();
      if (rect.width < 2 || rect.height < 2) return;
      // Resolução interna limitada: datashow 1080p nítido sem pesar.
      const cap = thumbnail ? 640 : 1440;
      const scale = Math.min(window.devicePixelRatio || 1, 1.5, cap / rect.width);
      canvas.width = Math.round(rect.width * scale);
      canvas.height = Math.round(rect.height * scale);
      draw();
    };

    const loop = (now: number) => {
      if (disposed) return;
      raf = window.requestAnimationFrame(loop);
      if (!visible || document.hidden) { last = now; return; }
      if (now - last < 1000 / 30) return; // teto de 30 fps
      const delta = Math.min(0.1, (now - last) / 1000 || 0.016);
      last = now;
      phase += delta * Math.max(0, speedRef.current);
      draw();
    };

    const resizeObserver = new ResizeObserver(resize);
    resizeObserver.observe(canvas);
    resize();
    let intersection: IntersectionObserver | undefined;
    if (!still) {
      intersection = new IntersectionObserver((entries) => {
        visible = entries[0]?.isIntersecting ?? true;
      });
      intersection.observe(canvas);
      raf = window.requestAnimationFrame(loop);
    }
    return () => {
      disposed = true;
      window.cancelAnimationFrame(raf);
      resizeObserver.disconnect();
      intersection?.disconnect();
    };
  }, [id, thumbnail]);

  return <canvas ref={canvasRef} className="background-canvas" aria-hidden="true" />;
}

interface LayerProps {
  background: string;
  speed?: number;
  intensity?: number;
  thumbnail?: boolean;
}

/** Camada de fundo do palco/miniatura: imagem, sólido ou canvas. */
export function BackgroundLayer({
  background, speed = 0.8, intensity = 1, thumbnail = false,
}: LayerProps) {
  if (isImageBackground(background)) {
    return (
      <div
        className="background-layer"
        style={{
          backgroundImage: `url(${background})`,
          backgroundSize: "cover",
          backgroundPosition: "center",
        }}
        aria-hidden="true"
      />
    );
  }
  const meta = backgroundMeta(background);
  if (meta?.image) {
    return (
      <div
        className="background-layer"
        style={{
          backgroundImage: `url(${meta.image})`,
          backgroundSize: "cover",
          backgroundPosition: "center",
        }}
        aria-hidden="true"
      />
    );
  }
  if (meta?.solid) {
    return (
      <div className="background-layer" style={{ background: meta.solid }} aria-hidden="true" />
    );
  }
  return (
    <div className="background-layer" aria-hidden="true">
      <BackgroundCanvas
        id={meta?.id ?? "estrelas"}
        speed={speed}
        intensity={intensity}
        thumbnail={thumbnail}
      />
    </div>
  );
}

/** Opções agrupadas para os seletores de fundo (slides/letras/versículos). */
export function BackgroundSelectOptions({
  media,
}: {
  media: { id: number; name: string; url: string }[];
}) {
  return (
    <>
      {BACKGROUND_GROUPS.map((group) => (
        <optgroup key={group.kind} label={group.label}>
          {BACKGROUNDS.filter((bg) => bg.kind === group.kind).map((bg) => (
            <option key={bg.id} value={bg.id}>
              {bg.label} · {bg.mood}
            </option>
          ))}
        </optgroup>
      ))}
      {media.length > 0 && (
        <optgroup label="Meus fundos">
          {media.map((item) => (
            <option key={item.id} value={item.url}>{item.name}</option>
          ))}
        </optgroup>
      )}
    </>
  );
}
