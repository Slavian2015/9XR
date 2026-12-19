// opt_angles.js — подбор углов стёкол и дисплеев варианта 2 (и длин стёкол, вершины V, силы линзы), чтобы фокус обеих половин
// картинки был около TARGET дптр по вертикали и по горизонтали. Детали держатся внутри разреза «где можно» — его пишет module2.py
// (build/module2_allowed.json: оправа, лицо с запасом под стенку держателя, ширина контура под дисплей со стенками).
// Запуск из 9XR_LIGHT:  CENTER=1 node optics/opt_angles.js 4000 module2_fit.json build/opt_best.json
//   CENTER=1 — фокус в центре тяжести каждой половины (так подобраны углы 13.12); без него — 6 точек в средней части половины.
// Потом: лучшее → module2.json с "FIXED": 1 (module2.py строит «как есть», без укорачивания) → QT_QPA_PLATFORM=offscreen freecad module2.py.
const fs = require('fs'), L = require('./light_engine.js');
const GEO = new Function(fs.readFileSync('optics/geometry.js', 'utf8') + '; return GEO;')();
const FREE = process.env.FREE;   // FREE=1 — без оправы и держателя: самая большая картинка при хорошем фокусе (потом вписывать)
const SOLVE = process.env.SOLVE;   // SOLVE=1 (с FREE) — силу линзы не перебирать: под каждое положение деталей та, что даёт фокус TARGET (в среднем по половинам)
const SIZE = process.env.SIZE;   // SIZE=1 (с FREE) — только размер картинки, без линзы и без фокуса: фокус потом подбирается линзой у глаза
// MASK=1 (с FREE) — ещё и разрез «где можно» от module2.py в режиме BEYOND: оправа, линза очков и лицо по всей ширине деталей
const AL = FREE && !process.env.MASK ? null : JSON.parse(fs.readFileSync('build/module2_allowed.json', 'utf8'));
const base = JSON.parse(fs.readFileSync(process.argv[3] || 'module2_fit.json', 'utf8'));
const sides = [[1, ['G1', 'D1']], [-1, ['G2', 'D2']]];
// GRID=0.5 — карта для размера картинки с этим шагом (по умолчанию 2°: быстро, но завышает на 2–3° — не видит щелей по шву половин);
// размер — по крайним хорошим лучам (без полуклеток по краям)
const GRID = +(process.env.GRID || 2), RNG = GRID < 2 ? 42 : 50;
const TARGET = 0.5, lid = GEO.cad.RIM_DEPTH, rad = Math.PI / 180;
const SCREEN = [13.5, 1.9];   // стекло дисплея по скату и толщина модели (корпус — за экраном, к глазу)
const DISP = process.env.DISP && process.env.DISP.split('x').map(Number);   // DISP=34x13.5 — «а если дисплей больше»: светящаяся часть ш × в, мм
if (DISP) { SCREEN[0] = GEO.screen[0] = DISP[1] + 2.5; GEO.screen[1] = DISP[0]; }   // стекло на 2.5 мм длиннее светящейся части, как у нынешнего
const VARS = FREE
  ? { G1_A: [0, 60], G2_A: [0, 60], D1_A: [-90, 40], D2_A: [-90, 40], G1_L: [5, 30], G2_L: [5, 30], C_Y: [-4, 12], C_Z: [-10, 10], ...(SIZE || SOLVE ? {} : { LENS_D: [0, +(process.env.LMAX || 20)] }),
      ...(process.env.GAPS ? { D1_GAP: [0.3, 3], D2_GAP: [0.3, 3] } : {}) }   // GAPS=1 — и зазор дисплея от конца стекла
  : { G1_A: [0, 50], G2_A: [0, 50], D1_A: [-80, 10], D2_A: [-80, 10], G1_L: [6, 16.5], G2_L: [6, 16.5], C_Y: [-5, 8], C_Z: [-6, 4], LENS_D: [0, 16] };   // 19.12: стёкла от 6, глубина от −5 (нынешние 8 и −2.85 были за краем)

if (process.env.GL) { delete VARS.G1_L; delete VARS.G2_L; }
if (process.env.DY) Object.assign(VARS, { D1_Y: [-1.5, 3], D2_Y: [-1.5, 3], LENS_OFF: [1, 4] });   // DY=1 — и дисплеи к глазу/к линзе очков, и линза от устья к глазу
if (process.env.FIXZ) delete VARS.C_Z;
if (process.env.FIXD) delete VARS.LENS_D;   // FIXD=1 — сила линзы задана (своя линза пользователя), не подбирать
if (process.env.CYL) VARS.LENS_C = [-6, 6];   // CYL=1 — и цилиндр общей линзы (добавка по вертикали): против астигматизма
if (process.env.CZR) VARS.C_Z = [base.C_Z - +process.env.CZR, base.C_Z + +process.env.CZR];   // CZR=1.5 — высота модуля только около заданной   // FIXZ=1 — высоту модуля в оправе не трогать (её задал пользователь)   // GL=13 GW=50 — стёкла заданного размера, как в макетах (не подбирать)

function inside(y, z, mask = 'maskP') {   // mask1, mask2 — для дисплеев на их месте; maskP — стёкла и линза
  const i = Math.round((y - AL.y0) / AL.step), j = Math.round((z - AL.z0) / AL.step);
  return i >= 0 && i < AL.ny && j >= 0 && j < AL.nz && AL[mask][i * AL.nz + j] === '1';
}
const eyeN = g => { const n = [-g[1], g[0]]; return n[0] > 0 ? n : [-n[0], -n[1]]; };
const add = (a, b, k = 1) => [a[0] + k * b[0], a[1] + k * b[1]];

// FULLW=1 — стёкла и общая линза от края до края проёма линзы очков (на своей высоте, вид спереди); стёкла во всю ширину —
// не ближе 0.3 мм к линзе очков (по её задней поверхности). Разрезы «где можно» тогда — только для дисплеев.
const FULLW = process.env.FULLW, LENS0 = L.build(GEO, base).lens;
const OPEN = GEO.lens_outline.map(([x, z]) => { const l = L.local(GEO, [x, LENS0.f(x, z), z]); return [l[0], l[2]]; });
function openAt(z) {   // проём линзы очков на высоте z (оси окуляра): [от, до] по u
  const us = [];
  OPEN.forEach((p, i) => { const q = OPEN[(i + 1) % OPEN.length]; if ((p[1] - z) * (q[1] - z) <= 0 && p[1] !== q[1]) us.push(p[0] + (q[0] - p[0]) * (z - p[1]) / (q[1] - p[1])); });
  return us.length ? [Math.min(...us), Math.max(...us)] : null;
}
function openOver(z0, z1) {   // общий для всех высот z0…z1
  let lo = -Infinity, hi = Infinity;
  for (let z = Math.min(z0, z1); z <= Math.max(z0, z1) + 1e-9; z += 0.5) { const r = openAt(z); if (!r) return null; lo = Math.max(lo, r[0]); hi = Math.min(hi, r[1]); }
  return hi > lo ? [lo, hi] : null;
}
function fullWidths(P) {   // ширины и сдвиги стёкол и линзы — от края до края проёма; false — не влезает
  const u0 = GEO.u_mid + (P.C_U || 0), A = [lid + P.C_Y, P.C_Z], E = {};
  for (const [k, s] of [['1', 1], ['2', -1]]) {
    const a = P[`G${k}_A`] * rad;
    E[k] = [A[0] + Math.sin(a) * P[`G${k}_L`], A[1] + s * Math.cos(a) * P[`G${k}_L`]];
    const r = openOver(A[1], E[k][1]);
    if (!r) return false;
    P[`G${k}_W`] = r[1] - r[0]; P[`G${k}_U`] = (r[0] + r[1]) / 2 - u0;
  }
  const r = openOver(E['1'][1], E['2'][1]);
  if (!r) return false;
  P.LENS_W = r[1] - r[0]; P.LENS_U = (r[0] + r[1]) / 2 - u0 - (P.G1_U + P.G2_U) / 2;
  const S = L.chain(GEO, P, sides);   // стёкла во всю ширину не заходят в линзу очков
  return S.glasses.every(G => { for (let i = 0; i <= 8; i++) for (let j = 0; j <= 10; j++) {
    const q = L.add(G.c, L.add(L.mul(G.ea, G.la * i / 8), L.mul(G.eb, G.lb * j / 10)));
    if (LENS0.inside(q[0], q[2]) && q[1] < LENS0.f(q[0], q[2]) + 0.3) return false;
  } return true; });
}

function fits(P) {   // разрез модуля: вершина, стёкла, дисплеи (стекло экрана и корпус за ним), линза — внутри «где можно»
  const A = [lid + P.C_Y, P.C_Z], pts = [], dpts = { 1: [], 2: [] }, E = {}, own = { 1: [], 2: [], F: [] };   // own — по маске своей детали
  for (const [k, s] of [['1', 1], ['2', -1]]) {
    const g = [Math.sin(P[`G${k}_A`] * rad), s * Math.cos(P[`G${k}_A`] * rad)], d = [Math.sin(P[`D${k}_A`] * rad), s * Math.cos(P[`D${k}_A`] * rad)];
    E[k] = add(A, g, P[`G${k}_L`]);
    for (let t = 0; t <= 1.0001; t += 0.1) { const p = add(A, g, t * P[`G${k}_L`]); (AL.maskG1 ? own[k] : pts).push(p, add(p, eyeN(g), 1)); }
    const off = Math.max(0, (SCREEN[0] - P[`D${k}_L`]) / 2) + (P[`D${k}_GAP`] ?? 0.3);   // стекло дисплея — за концом стекла с зазором
    const mid = add(add(E[k], d, off + P[`D${k}_L`] / 2), [P[`D${k}_Y`] || 0, 0]), n = eyeN(d);   // _Y — сдвиг дисплея к глазу
    for (let t = -0.5; t <= 0.5001; t += 0.1) { const p = add(mid, d, t * SCREEN[0]); dpts[k].push(p, add(p, n, SCREEN[1])); }
  }
  const m = [E['1'][0] - E['2'][0], E['1'][1] - E['2'][1]], ml = Math.hypot(...m), mu = [m[0] / ml, m[1] / ml], n = eyeN(mu);
  for (let t = 0; t <= 1.0001; t += 0.1) { const p = add(add(E['2'], mu, t * ml), n, P.LENS_OFF ?? 1.5); (AL.maskF ? own.F : pts).push(add(p, n, -1), add(p, n, 1)); }
  if (process.env.WHY) console.log('  вне разреза: середина', pts.filter(p => !inside(p[0], p[1])).length, '| дисплей 1', dpts[1].filter(p => !inside(p[0], p[1], 'mask1')).map(p => p.map(v => v.toFixed(1)).join(',')).slice(0, 4).join(' '),
    '| дисплей 2', dpts[2].filter(p => !inside(p[0], p[1], 'mask2')).map(p => p.map(v => v.toFixed(1)).join(',')).slice(0, 4).join(' '));
  return pts.every(p => inside(p[0], p[1])) && dpts[1].every(p => inside(p[0], p[1], 'mask1')) && dpts[2].every(p => inside(p[0], p[1], 'mask2')) &&
    (FULLW || P.EDGE || own[1].every(p => inside(p[0], p[1], 'maskG1')) && own[2].every(p => inside(p[0], p[1], 'maskG2')) && own.F.every(p => inside(p[0], p[1], 'maskF')));
}

// свободно: детали за линзой очков, перед лицом, не ближе FREE_EYE мм к роговице и не касаются друг друга (в разрезе)
const FREE_EYE = 10;
const sectionOf = (q, F = GEO.frame) => { const r = [q[0] - F.o[0], q[1] - F.o[1], q[2] - F.o[2]]; return [r[0] * F.ey[0] + r[1] * F.ey[1] + r[2] * F.ey[2], r[0] * F.ez[0] + r[1] * F.ez[1] + r[2] * F.ez[2]]; };
const B0 = L.build(GEO, base);
const LENS_SEC = L.lensSection(GEO, GEO.u_mid + (base.C_U || 0)).sort((a, b) => a[1] - b[1]);
const FACE_SEC = B0.face.map(q => sectionOf(q)).sort((a, b) => a[1] - b[1]);
const CORNEA = sectionOf(B0.eye.cornea);
function interpY(sec, z) {
  if (z <= sec[0][1]) return sec[0][0];
  if (z >= sec[sec.length - 1][1]) return sec[sec.length - 1][0];
  for (let i = 1; i < sec.length; i++) if (sec[i][1] >= z) { const t = (z - sec[i - 1][1]) / (sec[i][1] - sec[i - 1][1]); return sec[i - 1][0] + t * (sec[i][0] - sec[i - 1][0]); }
}
function quadsTouch(A, B) {   // выпуклые многоугольники пересекаются — нет разделяющей оси
  for (const Q of [A, B]) for (let i = 0; i < Q.length; i++) {
    const p = Q[i], q = Q[(i + 1) % Q.length], ax = [q[1] - p[1], p[0] - q[0]];
    const pr = R => R.map(r => r[0] * ax[0] + r[1] * ax[1]);
    const a = pr(A), b = pr(B);
    if (Math.max(...a) < Math.min(...b) || Math.max(...b) < Math.min(...a)) return false;
  }
  return true;
}
function freeFits(P) {
  const A = [lid + P.C_Y, P.C_Z], E = {}, quads = {}, pts = [];
  for (const [k, s] of [['1', 1], ['2', -1]]) {
    const g = [Math.sin(P[`G${k}_A`] * rad), s * Math.cos(P[`G${k}_A`] * rad)], d = [Math.sin(P[`D${k}_A`] * rad), s * Math.cos(P[`D${k}_A`] * rad)];
    E[k] = add(A, g, P[`G${k}_L`]);
    const ng = eyeN(g);
    quads['G' + k] = [A, E[k], add(E[k], ng, 1), add(A, ng, 1)];
    const off = Math.max(0, (SCREEN[0] - P[`D${k}_L`]) / 2) + (P[`D${k}_GAP`] ?? 0.3);
    const mid = add(E[k], d, off + P[`D${k}_L`] / 2), n = eyeN(d), a0 = add(mid, d, -SCREEN[0] / 2), a1 = add(mid, d, SCREEN[0] / 2);
    quads['D' + k] = [a0, a1, add(a1, n, SCREEN[1]), add(a0, n, SCREEN[1])];
  }
  const m = [E['1'][0] - E['2'][0], E['1'][1] - E['2'][1]], ml = Math.hypot(...m), mu = [m[0] / ml, m[1] / ml], n = eyeN(mu);
  if (ml < +(process.env.MOUTH || 0)) return false;   // MOUTH — окно (устье между концами стёкол) не меньше, мм
  for (const [a, b] of [['D1', 'G1'], ['D2', 'G2'], ['D1', 'D2'], ['D1', 'G2'], ['D2', 'G1']]) if (quadsTouch(quads[a], quads[b])) return false;
  let ok = false;   // линза в устье — укорачивается с краёв, пока не перестанет касаться стёкол и дисплеев (как в module2.py)
  for (let sh = 1; sh <= 4.001 && !ok; sh += 0.25) {
    const f1 = add(add(E['1'], n, P.LENS_OFF ?? 1.5), mu, -sh), f2 = add(add(E['2'], n, P.LENS_OFF ?? 1.5), mu, sh);
    quads.F = [add(f1, n, -1), add(f2, n, -1), add(f2, n, 1), add(f1, n, 1)];
    ok = !['G1', 'G2', 'D1', 'D2'].some(q => quadsTouch(quads.F, quads[q]));
  }
  if (!ok) return false;
  for (const Q of Object.values(quads)) for (let i = 0; i < 4; i++) for (let t = 0; t <= 1.0001; t += 0.1) {
    const p = add(Q[i], [Q[(i + 1) % 4][0] - Q[i][0], Q[(i + 1) % 4][1] - Q[i][1]], t);
    if (p[0] < interpY(LENS_SEC, p[1]) + 0.5 || p[0] > interpY(FACE_SEC, p[1]) - 2 || Math.hypot(p[0] - CORNEA[0], p[1] - CORNEA[1]) < FREE_EYE) return false;
  }
  return true;
}

function lensFor(P) {   // сила линзы у глаза (дптр), при которой средний фокус в центре половин = TARGET; секущие
  const g = D => {
    const S = L.chain(GEO, Object.assign({}, P, { LENS_D: D }), sides), m = L.fovMap(S, 50, 4);
    let v = 0;
    for (let d = 0; d < 2; d++) {
      const k = m.cells.filter(c => c.disp === d);
      if (k.length < 3) return NaN;
      const f = L.focus(S, k.reduce((a, c) => a + c.ax, 0) / k.length, k.reduce((a, c) => a + c.az, 0) / k.length);
      v += f.V / 2;
    }
    return v - TARGET;
  };
  let d0 = P.LENS_D || 0, d1 = d0 + 4, g0 = g(d0), g1 = g(d1);
  for (let i = 0; i < 4 && isFinite(g0) && isFinite(g1) && Math.abs(g1) > 0.2; i++) {
    const d2 = d1 - g1 * (d1 - d0) / (g1 - g0);
    [d0, g0, d1] = [d1, g1, Math.max(-20, Math.min(+(process.env.LCAP || 25), d2))];   // сильнее 25 дптр (f 40 мм) Френель шириной ~5 см не сделать; LCAP — «а если можно»
    g1 = g(d1);
  }
  return isFinite(g1) && Math.abs(g1) < 1 ? d1 : NaN;
}

const centred = r => r && GRID < 2 ? Object.assign(r, { w: r.w - GRID, h: r.h - GRID }) : r;   // по крайним хорошим лучам
function score(P) {
  const why = t => { if (process.env.WHY) console.log('нет:', t); return null; };   // WHY=1 — почему вариант не подходит
  if (FULLW && !fullWidths(P)) return why('стёкла во всю ширину заходят в линзу очков');
  if (FREE && !freeFits(P)) return why('детали касаются друг друга, линзы очков в середине или лица');
  if (AL && !fits(P)) return why('вне разреза «где можно»');
  if (SOLVE) { const D = lensFor(P); if (!isFinite(D)) return why('нет силы линзы под фокус'); P.LENS_D = D; }
  const S = L.chain(GEO, P, sides), map = L.fovMap(S, RNG, GRID), out = { cells: 0, f: [] }, minCells = 160 / GRID / GRID;
  let err = 0;
  if (SIZE) {
    if ([0, 1].some(d => map.cells.filter(c => c.disp === d).length < minCells)) return null;
    const pic = centred(L.pictureRect(map));
    if (!pic) return null;
    return { pic: [pic.w, pic.h, +pic.diag.toFixed(1)], J: -pic.w * pic.h / 50 };
  }
  for (let d = 0; d < 2; d++) {
    const k = map.cells.filter(c => c.disp === d);
    if (k.length < minCells) return why(`половина ${d + 1} слишком мала`);   // каждая половина — не меньше ~160 кв. град
    const xs = k.map(c => c.ax), zs = k.map(c => c.az);
    const x0 = Math.min(...xs), x1 = Math.max(...xs), z0 = Math.min(...zs), z1 = Math.max(...zs);
    // фокус по полю: 3 точки по ширине × 2 по высоте внутри половины; где пучок не доходит — штраф как за сильную расфокусировку
    let e = 0, n = 0, fc = null;
    const cx = xs.reduce((a, b) => a + b) / k.length, cz = zs.reduce((a, b) => a + b) / k.length;   // центр тяжести половины
    const PTS = process.env.CENTER ? [[cx, cz]] : [[0.35, 0.35], [0.5, 0.35], [0.65, 0.35], [0.35, 0.65], [0.5, 0.65], [0.65, 0.65]].map(([fx, fz]) => [x0 + fx * (x1 - x0), z0 + fz * (z1 - z0)]);
    for (const [px, pz] of PTS) {
      const fx = px === cx ? 0.5 : 0;
      const f = L.focus(S, px, pz);
      e += isFinite(f.Vt) && isFinite(f.Vs) ? Math.min(25, (f.Vt - TARGET) ** 2 + (f.Vs - TARGET) ** 2) : 25;
      n++;
      if (fx === 0.5) fc = fc || f;
    }
    err += e / n;
    out.cells += k.length;
    out.f.push([fc && +fc.Vt.toFixed(2), fc && +fc.Vs.toFixed(2), z0, z1]);
  }
  out.err = err;
  const pic = centred(L.pictureRect(map));
  out.pic = pic ? [pic.w, pic.h, +pic.diag.toFixed(1)] : null;
  out.J = FREE ? (pic ? -pic.w * pic.h / 50 : 0) + (+(process.env.FW || 4)) * err      // свободно: площадь картинки при хорошем фокусе
               : err - (pic ? (+(process.env.HW ?? 1)) * (0.08 * pic.h + 0.01 * pic.w) : 0);   // при равном фокусе — выше сплошная картинка (ширину задаёт дисплей)
  return out;
}

const start = Object.assign({}, base, FREE && !process.env.KEEPW ? { G1_W: 60, G2_W: 60, G1_U: 0, G2_U: 0, D1_U: 0, D2_U: 0, LENS_W: 60, LENS_U: 0, LENS_MOUTH: 1 } : {}, SIZE ? { LENS_D: 0, LENS_C: 0 } : {}, DISP ? { D1_W: DISP[0], D2_W: DISP[0], D1_L: DISP[1], D2_L: DISP[1] } : {},
  process.env.GL ? { G1_L: +process.env.GL, G2_L: +process.env.GL } : {}, process.env.GW ? { G1_W: +process.env.GW, G2_W: +process.env.GW, G1_U: 0, G2_U: 0 } : {},
  process.env.DY ? { D1_Y: base.D1_Y || 0, D2_Y: base.D2_Y || 0, LENS_OFF: base.LENS_OFF ?? 1.5 } : {});
console.log('старт:', JSON.stringify(score(start)), 'влезает:', (FREE ? freeFits : fits)(start));
let best = { P: start, s: score(start) };
const N = +(process.argv[2] || 3000);
let seedRnd = +(process.env.SEED || 12345);
const rnd = () => {   // mulberry32 (прежний ЛКГ в double терял младшие биты — разные SEED давали один и тот же поиск)
  let t = (seedRnd = (seedRnd + 0x6D2B79F5) | 0);
  t = Math.imul(t ^ (t >>> 15), t | 1);
  t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
};
const STEPK = +(process.env.STEPK || 1);   // STEPK=0.2 — мелкие шаги: «чуть-чуть сдвинуть» от исходного
const STARTS = +(process.env.STARTS || 1), M = Math.ceil(N / STARTS);   // STARTS>1 — несколько поисков из случайных мест (влезающих)
if (!best.s && process.env.SEEK) {   // SEEK=1 — старт не подходит: ищем подходящий рядом (±SEEK доли диапазона каждой величины)
  const k = +process.env.SEEK;
  for (let t = 0; t < 20000 && !best.s; t++) {
    const Q = Object.assign({}, start);
    for (const [v, [lo, hi]] of Object.entries(VARS)) Q[v] = Math.min(hi, Math.max(lo, start[v] + (rnd() - 0.5) * 2 * k * (hi - lo)));
    const s = score(Q);
    if (s) best = { P: Q, s };
  }
  console.log('подходящий старт рядом:', JSON.stringify(best.s));
}
let cur = best;
for (let it = 0; it < N; it++) {
  if (it % M === 0 && it > 0) {
    cur = { P: start, s: null };
    for (let t = 0; t < 20000 && !cur.s; t++) {
      const Q = Object.assign({}, start);
      for (const [k, [lo, hi]] of Object.entries(VARS)) Q[k] = lo + rnd() * (hi - lo);
      if (freeFits(Q)) { const s = score(Q); if (s) cur = { P: Q, s }; }
    }
    console.log('новый старт:', JSON.stringify(cur.s));
  }
  const temp = 1 - (it % M) / M, P = Object.assign({}, cur.P);
  for (const [k, [lo, hi]] of Object.entries(VARS)) if (rnd() < 0.5) P[k] = Math.min(hi, Math.max(lo, P[k] + (rnd() - 0.5) * (hi - lo) * 0.25 * (0.2 + temp) * STEPK));
  const s = score(P);
  if (s && (!cur.s || s.J < cur.s.J)) cur = { P, s };
  if (cur.s && (!best.s || cur.s.J < best.s.J)) best = cur;
  if (it % 500 === 0) console.log(it, JSON.stringify(best.s), Object.fromEntries(Object.keys(VARS).map(k => [k, +best.P[k].toFixed(2)])));
}
console.log('лучшее:', JSON.stringify(best.s), Object.fromEntries(Object.keys(VARS).map(k => [k, +best.P[k].toFixed(2)])));
fs.writeFileSync(process.argv[4] || 'build/opt_best.json', JSON.stringify(best.P));
