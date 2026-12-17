// The automatic layout of "Modell zeichnen" (app/static/model.js: layered, parts, auto) on random models: variables
// never overlap, the parts of a model (no relation between them) never share room, a relation without a direction
// stands side by side, every waypoint of a long arrow lies in a column between its two ends and on no variable, the
// drawing keeps to the width; and a bound on the time for large models (audit 2026-10-11, N15; layout 2026-12-17).
// Run by tests/analysis/test_model_auto.py: node tests/model_auto_cases.js <model.js>; prints JSON.
"use strict";
const fs = require("fs");
const src = fs.readFileSync(process.argv[2], "utf8");
const W = 200, H = 64, GRID = 8, WIDTH = 1400, layout = {};
function snap(v) { return Math.round(v / GRID) * GRID; }
let EDGES = [];
function reaches(from, to, arrows) {
  const seen = {}, todo = [from];
  while (todo.length) {
    const v = todo.pop();
    if (v === to) return true;
    if (seen[v]) continue;
    seen[v] = true;
    arrows.forEach(function (p) { if (p[0] === v) todo.push(p[1]); });
  }
  return false;
}
const budget = src.match(/var BUDGET = ([0-9.e]+);/);
const auto = new Function("BUDGET", "W", "H", "GRID", "layout", "snap", "links", "reaches", "area", "zoom",
  '"use strict";' + src.slice(src.indexOf("  var GAP_X"), src.indexOf("  function snap(v)")) + "; return auto;")(
  budget ? +budget[1] : Infinity, W, H, GRID, layout, snap, () => EDGES, reaches, { clientWidth: WIDTH + 2 }, 1);
let seed = 7;
function rnd() { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; }
function partsOf(codes, edges) {
  const part = {};
  codes.forEach(function (c, i) { part[c] = i; });
  for (let k = 0; k < codes.length; k++) edges.forEach(function (e) { const m = Math.min(part[e[0]], part[e[1]]); part[e[0]] = part[e[1]] = m; });
  return part;
}
const faults = [];
let models = 0, pairs = 0, waypoints = 0;
for (let t = 0; t < 400; t++) {
  const nv = 2 + Math.floor(rnd() * 18), codes = [...Array(nv).keys()].map(function (i) { return "v" + i; }), edges = [];
  const ne = Math.floor(rnd() * 22);
  for (let k = 0; k < ne; k++) {
    let a = Math.floor(rnd() * nv), b = Math.floor(rnd() * nv);
    if (a === b) continue;
    if (a > b && rnd() < 0.8) [a, b] = [b, a];
    edges.push(["v" + a, "v" + b, rnd() < 0.6]);
  }
  EDGES = edges;
  models += 1;
  const out = auto(codes), at = out.at, part = partsOf(codes, edges);
  codes.forEach(function (a, i) {
    codes.slice(i + 1).forEach(function (b) {
      if (Math.abs(at[a][0] - at[b][0]) < W + 16 && Math.abs(at[a][1] - at[b][1]) < H + 16) faults.push(["overlap", t, a, b]);
    });
  });
  const box = {};
  codes.forEach(function (c) {
    const p = part[c], b = box[p] = box[p] || [Infinity, Infinity, -Infinity, -Infinity];
    b[0] = Math.min(b[0], at[c][0] - W / 2); b[1] = Math.min(b[1], at[c][1] - H / 2);
    b[2] = Math.max(b[2], at[c][0] + W / 2); b[3] = Math.max(b[3], at[c][1] + H / 2);
  });
  const boxes = Object.values(box);
  boxes.forEach(function (p, i) {
    boxes.slice(i + 1).forEach(function (q) {
      if (p[0] < q[2] && q[0] < p[2] && p[1] < q[3] && q[1] < p[3]) faults.push(["parts share room", t]);
    });
    if (p[2] - p[0] < WIDTH - 200 && p[2] > WIDTH) faults.push(["wider than the area", t]);
  });
  codes.forEach(function (c) {  // a pair joined only by a relation without a direction: side by side
    const mine = edges.filter(function (e) { return e[0] === c || e[1] === c; });
    if (mine.length !== 1 || mine[0][2] || mine[0][0] !== c) return;
    const other = mine[0][1];
    if (edges.filter(function (e) { return e[0] === other || e[1] === other; }).length !== 1) return;
    pairs += 1;
    if (at[c][1] !== at[other][1] || at[other][0] <= at[c][0]) faults.push(["pair not side by side", t, c, other]);
  });
  Object.keys(out.bends).forEach(function (k) {
    const ends = k.split("|"), lo = Math.min(at[ends[0]][0], at[ends[1]][0]), hi = Math.max(at[ends[0]][0], at[ends[1]][0]);
    out.bends[k].via.forEach(function (v) {
      waypoints += 1;
      if (v[0] <= lo || v[0] >= hi) faults.push(["waypoint outside its columns", t, k]);
      codes.forEach(function (c) {
        if (Math.abs(at[c][0] - v[0]) < W / 2 && Math.abs(at[c][1] - v[1]) < H / 2) faults.push(["waypoint on a variable", t, k, c]);
      });
    });
  });
}
// large: 20 mediations over 6/6/6 variables, and ten columns of six
const heavy = [];
{
  const codes = [], edges = [];
  for (let i = 0; i < 6; i++) codes.push("x" + i, "m" + i, "y" + i);
  for (let i = 0; i < 20; i++) {
    const x = "x" + (i % 6), m = "m" + ((i * 5 + 1) % 6), y = "y" + ((i * 7 + 2) % 6);
    edges.push([x, m, true], [m, y, true], [x, y, true]);
  }
  heavy.push([codes, edges]);
}
{
  const codes = [], edges = [];
  for (let d = 0; d < 10; d++) for (let i = 0; i < 6; i++) codes.push("c" + d + "_" + i);
  for (let k = 0; k < 60; k++) { const d = k % 9; edges.push(["c" + d + "_" + (k % 6), "c" + (d + 1) + "_" + ((k * 5 + 1) % 6), true]); }
  heavy.push([codes, edges]);
}
const ms = heavy.map(function (h) {
  EDGES = h[1];
  auto(h[0]);  // warm
  const t0 = process.hrtime.bigint();
  auto(h[0]);
  return Number(process.hrtime.bigint() - t0) / 1e6;
});
console.log(JSON.stringify({ models: models, pairs: pairs, waypoints: waypoints, faults: faults.slice(0, 20), heavy_ms: ms }));
