// The light of the lamp once more, written in JavaScript from the description alone.
// node tests/light.mjs docs/vectors.json   prints every value that is not exactly the same, exit code 1 if there is one
import { readFileSync } from "node:fs";

const v = JSON.parse(readFileSync(process.argv[2], "utf8"));
const WARM = [255, 179, 71];
const limit = (x, low, high) => Math.min(Math.max(x, low), high);

function kelvin(temperature) {
  const t = limit(temperature, 1000, 12000) / 100;
  return [
    t <= 66 ? 255 : 329.7 * (t - 60) ** -0.1332,
    t <= 66 ? 99.47 * Math.log(t) - 161.1 : 288.1 * (t - 60) ** -0.0755,
    t >= 66 ? 255 : t <= 19 ? 0 : 138.5 * Math.log(t - 10) - 305,
  ].map((c) => Math.round(limit(c, 0, 255)));
}

function noise(t, seed = 0) {
  const corner = (i) => {
    const x = Math.sin((i + seed * 57) * 127.1) * 43758.5453;
    return x - Math.floor(x);
  };
  const i = Math.floor(t);
  let f = t - i;
  f = f * f * (3 - 2 * f);
  return corner(i) * (1 - f) + corner(i + 1) * f;
}

function hue(h) {
  const part = (n) => {
    const k = (n + h * 6) % 6;
    return 1 - Math.max(0, Math.min(k, 4 - k, 1));
  };
  return [part(5), part(3), part(1)];
}

function light(mode, t, brightness = 90, colour = WARM) {
  let level = brightness / 100;
  let rgb = colour.map((c) => c / 255);
  if (mode === "fade") level = (90 + (10 - 90) * limit(t / 60, 0, 1)) / 100;
  if (mode === "party") rgb = hue(noise(Math.floor(t * 2), 3));
  if (mode === "rainbow") rgb = hue((t / 12) % 1);
  if (mode === "breathe") level *= 0.15 + 0.85 * (0.5 - 0.5 * Math.cos((2 * Math.PI * t) / 5));
  if (mode === "fire") {
    const flame = 0.55 + 0.45 * (0.6 * noise(t * 5) + 0.4 * noise(t * 13, 1));
    rgb = [1, 0.32 + 0.25 * flame, 0.06];
    level *= flame;
  }
  if (mode === "sunset" || mode === "sunrise") {
    let x = limit(t / 60, 0, 1);
    if (mode === "sunset") x = 1 - x;
    rgb = kelvin(1000 + 4000 * x).map((c) => c / 255);
    level *= x ** 1.5;
  }
  return rgb.map((c) => Math.round(255 * c * level));
}

const pairs = [
  ...v.light.map((row) => [row, row.light, light(row.mode, row.seconds)]),
  ...v.white.map((row) => [row, row.light, light("", 0, row.brightness, [255, 255, 255])]),
  ...v.kelvin.map((row) => [row, row.rgb, kelvin(row.kelvin)]),
];
const wrong = pairs.filter(([, want, got]) => String(want) !== String(got));
for (const [row, , got] of wrong) console.log(JSON.stringify(row), "here", got);
console.log(`${pairs.length - wrong.length} of ${pairs.length} the same`);
process.exit(wrong.length ? 1 : 0);
