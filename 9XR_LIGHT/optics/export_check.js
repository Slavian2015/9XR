// export_check.js — из расчёта страницы для самопроверки CAD (check_module2.py): углы стёкол, линза, нормали деталей, лучи картинки.
// Запуск из 9XR_LIGHT: node optics/export_check.js module2_fit.json build/module2_check.json
// Всё — в осях очков (как Module2.FCStd). Лучи — обратным ходом из зрачка по направлениям внутри прямоугольника картинки (шаг 2°).
const fs = require('fs'), L = require('./light_engine.js');
const GEO = new Function(fs.readFileSync('optics/geometry.js', 'utf8') + '; return GEO;')();
const P = JSON.parse(fs.readFileSync(process.argv[2] || 'module2_fit.json', 'utf8'));
const S = L.chain(GEO, P, [[1, ['G1', 'D1']], [-1, ['G2', 'D2']]]);
const at = (G, a, t) => L.add(G.c, L.add(L.mul(G.ea, a), L.mul(G.eb, G.lb * t)));
const plates = S.glasses.map(G => (G.lo ? [[G.lo[0], 0], [G.hi[0], 0], [G.hi[1], 1], [G.lo[1], 1]] : [[0, 0], [G.la, 0], [G.la, 1], [0, 1]])
  .map(([a, t]) => at(G, a, t)));
const C = S.common, ex = C.ext || [0, 0];
const map = L.fovMap(S, 42, 0.5), r = L.pictureRect(map), rays = [];
for (let az = r.az0 + 0.25; az <= r.az1; az += 2) for (let ax = r.ax0 + 0.25; ax <= r.ax1; ax += 2) {
  const tr = L.trace(S, S.eye.P, L.dir(S, ax, az));
  if (tr.ok) rays.push(tr.pts);
}
const f = [0, 1].map(d => { const k = map.cells.filter(c => c.disp === d);
  const q = L.focus(S, k.reduce((s, c) => s + c.ax, 0) / k.length, k.reduce((s, c) => s + c.az, 0) / k.length); return [q.Vt, q.Vs]; });
const t = d => Math.tan(d * Math.PI / 360);
fs.writeFileSync(process.argv[3] || 'build/module2_check.json', JSON.stringify({
  plates, lens: { center: L.add(C.c, L.mul(C.U, C.v || 0)), axis: C.a, U: C.U, height: 2 * C.h + ex[0] + ex[1] },
  displays: S.displays.map(D => ({ n: D.n })), rays,
  picture: { wall_cm: [200 * t(r.w - 0.5), 200 * t(r.h - 0.5)], focus: f } }));
console.log(`лучей ${rays.length}; картинка ${(200 * t(r.w - 0.5)).toFixed(0)} × ${(200 * t(r.h - 0.5)).toFixed(0)} см`);
