// export_edges.js — формы стёкол и общей линзы из расчёта (EDGE, диск линзы) для CAD: module2.py строит детали ровно такими же.
// Запуск из 9XR_LIGHT: node optics/export_edges.js module2.json build/module2_edges.json
// Пишет в осях окуляра (u, y, z): стёкла — края по u у острия «V» (t = 0) и у дальнего конца (t = 1); линза — контур (точки в её
// плоскости); след лучей картинки внутри держателя по u (чтобы стенка у виска не перекрыла свет); параметры, по которым считалось.
const fs = require('fs'), L = require('./light_engine.js');
const GEO = new Function(fs.readFileSync('optics/geometry.js', 'utf8') + '; return GEO;')();
const P = JSON.parse(fs.readFileSync(process.argv[2] || 'module2.json', 'utf8'));
const S = L.chain(GEO, P, [[1, ['G1', 'D1']], [-1, ['G2', 'D2']]]);
const loc = q => L.local(GEO, q).map(v => +v.toFixed(4));
const at = (G, a, t) => L.add(G.c, L.add(L.mul(G.ea, a), L.mul(G.eb, G.lb * t)));
const plates = S.glasses.map(G => G.lo
  ? { lo: [0, 1].map(t => loc(at(G, G.lo[t], t))[0]), hi: [0, 1].map(t => loc(at(G, G.hi[t], t))[0]) }
  : { lo: [0, 1].map(t => loc(at(G, 0, t))[0]), hi: [0, 1].map(t => loc(at(G, G.la, t))[0]) });
// контур линзы — как на странице (light_ui.js lensOutline): углы по проёму, пересечённые с кругом диска вокруг оптического центра
const C = S.common, corners = (C.lo ? [[C.lo[0] - C.w, -1], [C.hi[0] - C.w, -1], [C.hi[1] - C.w, 1], [C.lo[1] - C.w, 1]] : [[-C.w, -1], [C.w, -1], [C.w, 1], [-C.w, 1]])
  .map(([a, b]) => L.add(C.c, L.add(L.mul(C.H, a), L.mul(C.U, b * C.h))));
const o = L.add(C.c, L.mul(C.U, C.v || 0)), pl = corners.map(p => [L.dot(L.sub(p, o), C.H), L.dot(L.sub(p, o), C.U)]), lens = [];
for (let k = 0; k < (C.r ? 120 : 0); k++) {
  const th = 2 * Math.PI * k / 120, d = [Math.cos(th), Math.sin(th)];
  let t = C.r;
  pl.forEach((a, i) => { const b = pl[(i + 1) % pl.length], e = [b[0] - a[0], b[1] - a[1]], den = d[0] * e[1] - d[1] * e[0];
    if (Math.abs(den) < 1e-12) return;
    const s = (a[0] * e[1] - a[1] * e[0]) / den, w = (a[0] * d[1] - a[1] * d[0]) / den;
    if (s > 0 && w >= 0 && w <= 1) t = Math.min(t, s); });
  lens.push(loc(L.add(o, L.add(L.mul(C.H, t * d[0]), L.mul(C.U, t * d[1])))));
}
// след лучей картинки (прямоугольник на карте) глубже задней стороны оправы — по u: держатель там не должен перекрывать свет
const m = L.fovMap(S, 42, 0.5), r = L.pictureRect(m);
let u0 = Infinity, u1 = -Infinity;
for (const c of m.cells) {
  if (c.disp < 0 || c.ax < r.ax0 || c.ax > r.ax1 || c.az < r.az0 || c.az > r.az1) continue;
  const tr = L.trace(S, S.eye.P, L.dir(S, c.ax, c.az));
  for (let i = 1; i < tr.pts.length; i++) for (let s = 0; s <= 1; s += 0.1) {
    const q = loc(L.add(tr.pts[i - 1], L.mul(L.sub(tr.pts[i], tr.pts[i - 1]), s)));
    if (q[1] > S.lid) { u0 = Math.min(u0, q[0]); u1 = Math.max(u1, q[0]); }
  }
}
const out = { params: P, plates, lens: lens.length ? lens : corners.map(loc), rays_u: [+u0.toFixed(2), +u1.toFixed(2)], lens_center: loc(o) };
fs.writeFileSync(process.argv[3] || 'build/module2_edges.json', JSON.stringify(out));
console.log('стёкла (u у острия → у конца):', plates.map((p, i) => `${i + 1}: ${p.lo[0].toFixed(1)}…${p.hi[0].toFixed(1)} → ${p.lo[1].toFixed(1)}…${p.hi[1].toFixed(1)}`).join('; '),
  '| линза u', Math.min(...out.lens.map(p => p[0])).toFixed(1), '…', Math.max(...out.lens.map(p => p[0])).toFixed(1), '| лучи в держателе u', out.rays_u.join('…'));
