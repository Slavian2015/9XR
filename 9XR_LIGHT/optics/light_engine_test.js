// Самопроверка light_engine.js: node optics/light_engine_test.js
// 1) плоское зеркало: картинка дисплея — за зеркалом на том же расстоянии, фокус 1000 / (глаз→зеркало + зеркало→дисплей) дптр;
// 2) сферическое вогнутое зеркало R 80 под углом 20°: фокусы по Коддингтону f·cos θ (меридиональный) и f / cos θ (сагиттальный);
// 3) Френель при нормальном падении, n 1.5 — 4 %.
const L = require('./light_engine.js');
const near = (a, b, tol, what) => { if (!(Math.abs(a - b) <= tol)) throw new Error(`${what}: ${a} вместо ${b}`); };

function scene(surface, th, e, s) {
  const F = L.mul([0, Math.cos(th), Math.sin(th)], -1);          // глаз смотрит на вершину зеркала под углом th к нормали
  const out = [0, Math.cos(th), -Math.sin(th)];                   // отражённый главный луч
  const eb = [0, Math.sin(th), Math.cos(th)], W = 10, H = 10;      // дисплей поперёк луча в s от зеркала
  const c = L.add(L.mul(out, s), L.add([-W / 2, 0, 0], L.mul(eb, -H / 2)));
  const H_ = [1, 0, 0], U = L.cross(F, H_);
  return { lens: surface, seq: ['lens'], glasses: [], P: {},
           displays: [L.strip(c, [1, 0, 0], W, eb, H, L.mul(out, -1))],
           eye: { P: L.mul(F, -e), F, H: H_, U, r: 0.5 } };
}

const big = [[-50, -50], [50, -50], [50, 50], [-50, 50]];
const flat = L.polyLens([0, 0, 0, 0, Math.tan(L.rad(10)), 0, 0], big);   // плоскость, наклонённая на 10° вокруг X
{
  const S = scene(flat, 0, 20, 30);           // глаз смотрит вдоль −Y, зеркало наклонено → луч уходит под 20°
  S.eye.F = [0, -1, 0]; S.eye.U = [0, 0, 1]; S.eye.P = [0, 20, 0];
  const out = [0, Math.cos(L.rad(20)), -Math.sin(L.rad(20))], eb = [0, Math.sin(L.rad(20)), Math.cos(L.rad(20))];
  S.displays = [L.strip(L.add(L.mul(out, 30), L.add([-5, 0, 0], L.mul(eb, -5))), [1, 0, 0], 10, eb, 10, L.mul(out, -1))];
  const f = L.focus(S, 0, 0);
  near(f.Vt, 20, 0.02, 'плоское зеркало, меридиональный');
  near(f.Vs, 20, 0.02, 'плоское зеркало, сагиттальный');
  const r = L.trace(S, S.eye.P, [0, -1, 0]);
  near(r.a, 5, 1e-6, 'главный луч в центре дисплея (a)');
  near(r.b, 5, 1e-6, 'главный луч в центре дисплея (b)');
}
{
  const R = 80, th = L.rad(20), e = 20, s = 30;
  const sphere = { f: (x, z) => R - Math.sqrt(R * R - x * x - z * z), fx: (x, z) => x / Math.sqrt(R * R - x * x - z * z),
                   fz: (x, z) => z / Math.sqrt(R * R - x * x - z * z), inside: () => true };
  const S = scene(sphere, th, e, s);
  const V = f => 1000 / (-1 / (1 / f - 1 / s) + e);                // картинка мнимая: за зеркалом на |s'|
  const f = L.focus(S, 0, 0);
  near(f.Vt, V(R / 2 * Math.cos(th)), 0.05, 'сфера, меридиональный фокус');
  near(f.Vs, V(R / 2 / Math.cos(th)), 0.05, 'сфера, сагиттальный фокус');
}
{
  // плоское зеркало + тонкая линза +10 дптр у глаза (5 мм перед зрачком): картинка в 50 мм от зрачка → 45 мм от линзы,
  // сквозь линзу вергенция 1000/45 − 10 = 12.22 дптр у линзы → у зрачка 1000 / (1000/12.22 + 5)
  const S = scene(flat, 0, 20, 30);
  S.eye.F = [0, -1, 0]; S.eye.U = [0, 0, 1]; S.eye.P = [0, 20, 0];
  const out = [0, Math.cos(L.rad(20)), -Math.sin(L.rad(20))], eb = [0, Math.sin(L.rad(20)), Math.cos(L.rad(20))];
  S.displays = [L.strip(L.add(L.mul(out, 30), L.add([-5, 0, 0], L.mul(eb, -5))), [1, 0, 0], 10, eb, 10, L.mul(out, -1))];
  S.common = { c: [0, 15, 0], a: [0, -1, 0], H: [1, 0, 0], U: [0, 0, 1], ph: 0.01, pv: 0.01, w: 20, h: 20 };
  const Vl = 1000 / 45 - 10, f = L.focus(S, 0, 0);
  near(f.Vt, 1000 / (1000 / Vl + 5), 0.02, 'линза у глаза, меридиональный');
  near(f.Vs, 1000 / (1000 / Vl + 5), 0.02, 'линза у глаза, сагиттальный');
}
near(L.fresnel(0, 1.5), 0.04, 1e-9, 'Френель');
{ // прямоугольник картинки: поле 11 × 11 клеток по 1°, видна зона 5 × 3
  const n = 11, cells = [];
  for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) cells.push({ disp: i >= 2 && i <= 6 && j >= 4 && j <= 6 ? 0 : -1 });
  const r = L.pictureRect({ n, step: 1, range: 5, cells });
  near(r.w, 5, 0, 'прямоугольник: ширина'); near(r.h, 3, 0, 'прямоугольник: высота'); near(r.ax0, -3.5, 0, 'прямоугольник: левый край');
}
{ // EDGE: стёкла от края до края проёма — у острия «V» края общие, к виску не ближе 0.3 мм к линзе очков, внутри проёма
  const fs = require('fs'), path = require('path');
  const GEO = new Function(fs.readFileSync(path.join(__dirname, 'geometry.js'), 'utf8') + '; return GEO;')();
  const P = new Function(fs.readFileSync(path.join(__dirname, 'module2_fit.js'), 'utf8') + '; return MODULE2;')();
  const S = L.chain(GEO, { ...P, EDGE: 1 }, [[1, ['G1', 'D1']], [-1, ['G2', 'D2']]]);
  const u = q => L.local(GEO, q)[0], [g1, g2] = S.glasses, at = (G, a, t) => L.add(G.c, L.add(L.mul(G.ea, a), L.mul(G.eb, G.lb * t)));
  near(u(at(g1, g1.lo[0], 0)), u(at(g2, g2.lo[0], 0)), 1e-6, 'EDGE: у острия края у носа общие');
  near(u(at(g1, g1.hi[0], 0)), u(at(g2, g2.hi[0], 0)), 1e-6, 'EDGE: у острия края у виска общие');
  for (const G of S.glasses) for (let t = 0; t <= 1; t += 0.1) for (const side of ['lo', 'hi']) {
    const q = at(G, G[side][0] + (G[side][1] - G[side][0]) * t, t);
    if (S.lens.inside(q[0], q[2]) ? q[1] < S.lens.f(q[0], q[2]) + 0.29 : L.local(GEO, q)[1] < S.lid + 3.29)
      throw new Error('EDGE: край стекла в линзе очков или в оправе');
  }
}
console.log('light_engine: все проверки прошли');
