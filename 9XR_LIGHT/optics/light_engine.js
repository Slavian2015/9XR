// light_engine.js — трассировка 9XR LIGHT в 3D: зеркальные отражения от задней стороны линзы очков (поверхность из скана)
// и от плоских стёклышек; дисплеи — плоские прямоугольники. Общий для light_1.html (1 дисплей) и light_2.html (2 дисплея).
// Лучи идут обратно — из зрачка: зрачок → линза → стёклышко → линза → дисплей. Так сразу видно, какой точкой дисплея
// глаз видит каждое направление (поле зрения), а пучок из разных точек зрачка даёт фокус (где картинка, дптр).
// Оси очков (мм): X вправо (смотрим спереди), Y назад к лицу, Z вверх. Окуляр: u — вдоль ободка к виску, y — к глазу
// (задняя сторона оправы на y = RIM_DEPTH), z — вверх; точка окуляра в осях очков: o + u·eu + y·ey + z·ez.
(function (root) {
  'use strict';
  const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
  const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  const mul = (a, k) => [a[0] * k, a[1] * k, a[2] * k];
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const norm = a => mul(a, 1 / Math.hypot(a[0], a[1], a[2]));
  const rad = d => d * Math.PI / 180, deg = r => r * 180 / Math.PI;
  const PUPIL_BEHIND = 3;  // входной зрачок за вершиной роговицы, мм (как в fit_head.py)

  function inPoly(poly, x, z) {
    let inside = false;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      const [xi, zi] = poly[i], [xj, zj] = poly[j];
      if ((zi > z) !== (zj > z) && x < (xj - xi) * (z - zi) / (zj - zi) + xi) inside = !inside;
    }
    return inside;
  }

  // Задняя сторона линзы: Y = c · [1, x², x⁴, x⁶, z, z², x²z] (как в scan_glasses.py), только внутри контура линзы
  function polyLens(c, outline) {
    return {
      f: (x, z) => c[0] + c[1] * x * x + c[2] * x ** 4 + c[3] * x ** 6 + c[4] * z + c[5] * z * z + c[6] * x * x * z,
      fx: (x, z) => 2 * c[1] * x + 4 * c[2] * x ** 3 + 6 * c[3] * x ** 5 + 2 * c[6] * x * z,
      fz: (x, z) => c[4] + 2 * c[5] * z + c[6] * x * x,
      inside: (x, z) => inPoly(outline, x, z),
    };
  }

  function hitLens(L, p, d) {
    if (Math.abs(d[1]) < 1e-9) return null;
    let s = (L.f(p[0], p[2]) - p[1]) / d[1];
    for (let k = 0; k < 30; k++) {
      const x = p[0] + s * d[0], z = p[2] + s * d[2];
      const g = p[1] + s * d[1] - L.f(x, z), dg = d[1] - L.fx(x, z) * d[0] - L.fz(x, z) * d[2];
      if (Math.abs(dg) < 1e-12) return null;
      s -= g / dg;
      if (Math.abs(g) < 1e-9) break;
    }
    const q = add(p, mul(d, s));
    if (!(s > 1e-6) || Math.abs(q[1] - L.f(q[0], q[2])) > 1e-6 || !L.inside(q[0], q[2])) return null;
    return { s, q, n: norm([-L.fx(q[0], q[2]), 1, -L.fz(q[0], q[2])]) };
  }

  // Края по ширине: прямоугольник 0…la или (EDGE) косые края lo/hi — [у начала, у конца] по длине (t = 0…1), как вырезана деталь
  const inside = (P, a, t, la) => P.lo ? a >= P.lo[0] + (P.lo[1] - P.lo[0]) * t && a <= P.hi[0] + (P.hi[1] - P.hi[0]) * t : a >= 0 && a <= la;

  // Полоса на плоскости: угол c, оси ea (длина la) и eb (длина lb); front — нормаль лицевой стороны (для дисплея)
  function strip(c, ea, la, eb, lb, front) {
    const n = norm(cross(ea, eb));
    return { c, ea, eb, la, lb, n: front && dot(n, front) < 0 ? mul(n, -1) : n };
  }

  function hitStrip(P, p, d) {
    const dn = dot(d, P.n);
    if (Math.abs(dn) < 1e-12) return null;
    const s = dot(sub(P.c, p), P.n) / dn;
    if (!(s > 1e-6)) return null;
    const q = add(p, mul(d, s)), r = sub(q, P.c), a = dot(r, P.ea), b = dot(r, P.eb);
    if (b < 0 || b > P.lb || !inside(P, a, b / P.lb, P.la)) return null;
    return { s, q, n: P.n, a, b, back: dn > 0 };
  }

  // Общая линза у глаза — идеальная тонкая: сила по горизонтали ph и по вертикали pv (1/мм; цилиндр — разница), центр c
  // (оптический по H; по U — выше на v), оси a (нормаль вперёд), H, U (в плоскости линзы), прямоугольник ±w × ±h (линза, обрезанная
  // по бокам) или по проёму (EDGE); r — ещё и круг: вырезана из диска Френеля этого радиуса.
  // Луч, прошедший сквозь неё, отклоняется к оси на P·h (в любую сторону хода).
  function throughLens(C, p, d) {
    const dp = dot(d, C.a);
    if (Math.abs(dp) < 1e-9) return null;
    const s = dot(sub(C.c, p), C.a) / dp;
    if (!(s > 1e-6)) return null;
    const q = add(p, mul(d, s)), h = sub(q, C.c), hh = dot(h, C.H), hu = dot(h, C.U), ho = hu - (C.v || 0);   // ho — от оптического центра
    const ex = C.ext || [0, 0];   // линза выше устья: снизу ex[0], сверху ex[1] (до дисплеев; концы стёкол сошлифованы по её плоскости)
    if (hu < -C.h - ex[0] || hu > C.h + ex[1] || !inside(C, hh + C.w, (hu + C.h) / (2 * C.h), 2 * C.w)) return null;
    if (C.r && hh * hh + ho * ho > C.r * C.r) return null;              // круглый диск Френеля радиуса r вокруг оптического центра
    const tau = mul(sub(d, mul(C.a, dp)), 1 / Math.abs(dp));          // наклон к оси на 1 мм хода
    const bent = sub(tau, add(mul(C.H, C.ph * hh), mul(C.U, C.pv * ho)));
    return { s, q, d: norm(add(mul(C.a, Math.sign(dp)), bent)) };
  }

  // Френель для неполяризованного света: доля отражённого при угле падения th, показатель n
  function fresnel(th, n) {
    const c = Math.cos(th), st = Math.sin(th) / n;
    if (st >= 1) return 1;
    const ct = Math.sqrt(1 - st * st);
    const rs = ((c - n * ct) / (c + n * ct)) ** 2, rp = ((ct - n * c) / (ct + n * c)) ** 2;
    return (rs + rp) / 2;
  }

  const WHY = { lens: 'уходит сквозь линзу наружу', glass: 'упирается в стёклышко', display: 'упирается в дисплей',
                miss: 'уходит мимо', back: 'приходит в дисплей сзади' };
  const STAGE = ['', 'после 1-го отражения', 'после 2-го отражения', 'после 3-го отражения'];

  // Обратный ход одного луча: S.seq — что должно встретиться по порядку ('lens' | 'glass'), в конце — дисплей.
  // Линза и дисплеи непрозрачны всегда; стёклышки — только там, где ждём отражения (иначе свет идёт сквозь них).
  function trace(S, p, d) {
    const pts = [p], th = [], via = [];
    const t = S.common && throughLens(S.common, p, d);
    if (t) { pts.push(t.q); p = t.q; d = t.d; }
    for (let k = 0; k <= S.seq.length; k++) {
      const want = k < S.seq.length ? S.seq[k] : 'display';
      let best = null;
      const take = (h, kind, i) => { if (h && (!best || h.s < best.s)) best = Object.assign(h, { kind, i }); };
      take(hitLens(S.lens, p, d), 'lens', 0);
      S.displays.forEach((D, i) => take(hitStrip(D, p, d), 'display', i));
      if (want === 'glass') S.glasses.forEach((G, i) => take(hitStrip(G, p, d), 'glass', i));
      if (!best) return { ok: false, pts, why: `${WHY.miss} ${STAGE[k]}`.trim(), th, via };
      pts.push(best.q);
      if (best.kind !== want || (want === 'display' && best.back))
        return { ok: false, pts, why: `${best.back && want === 'display' ? WHY.back : WHY[best.kind]} ${STAGE[k]}`.trim(), th, via };
      if (want === 'display') return { ok: true, pts, disp: best.i, a: best.a, b: best.b, th, via };
      const dn = dot(d, best.n);
      th.push(Math.acos(Math.min(1, Math.abs(dn))));
      via.push(best.i);
      d = sub(d, mul(best.n, 2 * dn));
      p = best.q;
    }
  }

  // Прямой ход от дисплея: дисплей → линза → стекло → линза → к глазу (стёкла на последнем участке прозрачны). Не зависит
  // от глаза; pupil — проходит ли луч через зрачок. Последний участок — до непрозрачной детали или на free мм.
  function forward(S, p, d, free = 45) {
    const pts = [p];
    for (let k = 0; k <= S.seq.length; k++) {
      const want = S.seq[k];
      let best = null;
      const take = (h, kind) => { if (h && (!best || h.s < best.s)) best = Object.assign(h, { kind }); };
      take(hitLens(S.lens, p, d), 'lens');
      S.displays.forEach(D => take(hitStrip(D, p, d), 'display'));
      if (want === 'glass') S.glasses.forEach(G => take(hitStrip(G, p, d), 'glass'));
      if (!want) {
        const t = S.common && throughLens(S.common, p, d);
        if (t && (!best || t.s < best.s)) {
          pts.push(t.q); p = t.q; d = t.d; best = null;
          take(hitLens(S.lens, p, d), 'lens');
          S.displays.forEach(D => take(hitStrip(D, p, d), 'display'));
        }
        const E = S.eye, dn = dot(d, E.F), s = Math.abs(dn) > 1e-9 ? dot(sub(E.P, p), E.F) / dn : -1;
        const pupil = s > 0 && (!best || s < best.s) && Math.hypot(...sub(add(p, mul(d, s)), E.P)) <= E.r;
        pts.push(best ? best.q : add(p, mul(d, free)));
        return { ok: true, pts, pupil };
      }
      if (!best || best.kind !== want) { pts.push(best ? best.q : add(p, mul(d, free / 3))); return { ok: false, pts }; }
      pts.push(best.q);
      d = sub(d, mul(best.n, 2 * dot(d, best.n)));
      p = best.q;
    }
  }

  // Направление взгляда: углы ax (к виску +) и az (вверх +) от прямо вперёд, градусы
  function dir(S, ax, az) {
    const E = S.eye;
    return norm(add(E.F, add(mul(E.H, Math.tan(rad(ax))), mul(E.U, Math.tan(rad(az))))));
  }

  // Пучок, который глаз видит сфокусированным на V дптр (картинка в 1000/V мм перед зрачком), из точек зрачка pupil;
  // разброс точек на дисплее (СКО, мм) — чем меньше, тем резче. null — часть пучка не дошла до одного дисплея.
  function spread(S, d0, V, pupil) {
    const hits = [];
    for (const off of pupil) {
      const p = add(S.eye.P, off);
      const r = trace(S, p, norm(add(d0, mul(off, -V / 1000))));
      if (!r.ok || (hits.length && r.disp !== hits[0].disp)) return null;
      hits.push(r);
    }
    const ma = hits.reduce((s, h) => s + h.a, 0) / hits.length, mb = hits.reduce((s, h) => s + h.b, 0) / hits.length;
    return Math.sqrt(hits.reduce((s, h) => s + (h.a - ma) ** 2 + (h.b - mb) ** 2, 0) / hits.length);
  }

  function bestV(S, d0, pupil) {
    let bv = NaN, bs = Infinity;
    for (let V = -10; V <= 60; V += 0.5) { const s = spread(S, d0, V, pupil); if (s !== null && s < bs) { bs = s; bv = V; } }
    if (!isFinite(bs)) return { V: NaN, rms: NaN };
    let lo = bv - 0.5, hi = bv + 0.5;
    const f = V => { const s = spread(S, d0, V, pupil); return s === null ? Infinity : s; };
    for (let k = 0; k < 40; k++) {   // золотое сечение
      const m1 = hi - (hi - lo) * 0.618, m2 = lo + (hi - lo) * 0.618;
      if (f(m1) < f(m2)) hi = m2; else lo = m1;
    }
    const V = (lo + hi) / 2;
    return { V, rms: f(V) };
  }

  // Фокус в направлении (ax, az): меридиональный (вертикальный веер зрачка) и сагиттальный (горизонтальный), дптр
  function focus(S, ax, az) {
    const d0 = dir(S, ax, az), r = S.eye.r, E = S.eye, ks = [-1, -0.5, 0, 0.5, 1];
    const vert = ks.map(k => mul(E.U, k * r)), hor = ks.map(k => mul(E.H, k * r));
    const t = bestV(S, d0, vert), s = bestV(S, d0, hor);
    return { Vt: t.V, Vs: s.V, V: (t.V + s.V) / 2, astig: Math.abs(t.V - s.V) };
  }

  // Карта поля зрения: для каждого направления — какой дисплей виден (-1 — ничего), точка дисплея, яркость
  function fovMap(S, range, step) {
    const n = Math.round(2 * range / step) + 1, cells = [];
    for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
      const ax = -range + i * step, az = range - j * step;
      const r = trace(S, S.eye.P, dir(S, ax, az));
      cells.push({ ax, az, disp: r.ok ? r.disp : -1, a: r.a, b: r.b, glass: r.ok ? r.via[1] : -1, R: r.ok ? brightness(S, r.th) : 0 });
    }
    return { n, range, step, cells };
  }

  // Сплошная картинка: самый большой прямоугольник (по углам ax × az, клетки карты), где виден хоть какой-то дисплей.
  // Диагональ — как у плоского экрана в центре прямоугольника: 2·atan(√(tg²(ш/2) + tg²(в/2))).
  function pictureRect(map) {
    const n = map.n, step = map.step, h = new Array(n).fill(0);
    let best = null;
    for (let j = n - 1; j >= 0; j--) {          // ряды снизу вверх (az растёт), «гистограмма» высот столбцов
      for (let i = 0; i < n; i++) h[i] = map.cells[j * n + i].disp >= 0 ? h[i] + 1 : 0;
      const st = [];
      for (let i = 0; i <= n; i++) {
        const hi = i < n ? h[i] : 0;
        let start = i;
        while (st.length && st[st.length - 1][1] >= hi) {
          const [s0, hs] = st.pop();
          const area = hs * (i - s0);
          if (!best || area > best.area) best = { area, i0: s0, i1: i - 1, j0: j, j1: j + hs - 1 };
          start = s0;
        }
        st.push([start, hi]);
      }
    }
    if (!best || !best.area) return null;
    const cx = k => -map.range + k * step, cz = k => map.range - k * step;
    const w = (best.i1 - best.i0 + 1) * step, hgt = (best.j1 - best.j0 + 1) * step;
    const diag = deg(2 * Math.atan(Math.hypot(Math.tan(rad(w / 2)), Math.tan(rad(hgt / 2)))));
    return { ax0: cx(best.i0) - step / 2, ax1: cx(best.i1) + step / 2, az0: cz(best.j1) - step / 2, az1: cz(best.j0) + step / 2, w, h: hgt, diag };
  }

  // Система из геометрии fit_head.py (GEO) и параметров страницы P (мм, градусы; глубины — от оправы, как в glasses.py)
  function build(GEO, P) {
    const F = GEO.frame, o = F.o, eu = F.eu, ey = F.ey, ez = F.ez;
    const at = (u, y, z) => add(o, add(mul(eu, u), add(mul(ey, y), mul(ez, z))));
    const lid = GEO.cad.RIM_DEPTH + (P.LID_GAP || 0);
    const lens = polyLens(GEO.lens_back, GEO.lens_outline);
    const pose = fitPose(GEO, P), Fw = norm(pose.dir([0, -1, 0]));
    const H = norm(sub([1, 0, 0], mul(Fw, Fw[0]))), U = cross(Fw, H);
    const shift = add(mul(Fw, -(P.EYE_BACK || 0)), mul(U, P.EYE_UP || 0)), moved = h => add(pose.point(h), shift);  // глаз — вместе с головой
    const cornea = moved(GEO.head.cornea);
    const tl = rad(P.LENS_TILT || 0);   // наклон линзы вокруг горизонтали: + — верх дальше от глаза
    const common = (P.LENS_D || P.LENS_C) ? { c: add(cornea, add(mul(Fw, P.LENS_GAP ?? 10), add(mul(H, P.LENS_U || 0), mul(U, P.LENS_Z || 0)))),
                                              a: add(mul(Fw, Math.cos(tl)), mul(U, -Math.sin(tl))), H, U: add(mul(U, Math.cos(tl)), mul(Fw, Math.sin(tl))),
                                              ph: (P.LENS_D || 0) / 1000, pv: ((P.LENS_D || 0) + (P.LENS_C || 0)) / 1000,
                                              w: (P.LENS_W ?? 30) / 2, h: (P.LENS_H ?? 30) / 2 } : null;
    return { lens, at, lid, common, face: GEO.head.face.map(moved),
             eye: { cornea, P: add(cornea, mul(Fw, -PUPIL_BEHIND)), F: Fw, H, U, r: (P.PUPIL || 4) / 2 } };
  }

  // Посадка очков на голове: подкладка на носоупоры FIT_SHIM и высота на носу FIT_H (мм, + выше; 0 — посадка fit_head.py).
  // GEO.family — посадки, посчитанные по скану (очки касаются носа, дужки на ушах): поворот R и сдвиг t очки → голова;
  // между узлами таблицы — линейно. Возвращает перевод точек и направлений головы в оси очков.
  function fitPose(GEO, P) {
    const F = GEO.family;
    const at = (arr, v) => {  // индекс и доля между узлами (массив монотонный), за краями — край
      const up = arr[arr.length - 1] > arr[0], x = Math.max(Math.min(v, Math.max(arr[0], arr[arr.length - 1])), Math.min(arr[0], arr[arr.length - 1]));
      let i = 0;
      while (i < arr.length - 2 && (up ? arr[i + 1] < x : arr[i + 1] > x)) i++;
      return [i, (x - arr[i]) / (arr[i + 1] - arr[i])];
    };
    const [i, a] = at(F.shims, P.FIT_SHIM || 0), [j, b] = at(F.heights, P.FIT_H || 0);
    const m = F.poses[i][j].map((v, k) => (1 - a) * ((1 - b) * v + b * F.poses[i][j + 1][k]) + a * ((1 - b) * F.poses[i + 1][j][k] + b * F.poses[i + 1][j + 1][k]));
    const RT = v => [m[0] * v[0] + m[3] * v[1] + m[6] * v[2], m[1] * v[0] + m[4] * v[1] + m[7] * v[2], m[2] * v[0] + m[5] * v[1] + m[8] * v[2]];
    return { point: h => RT(sub(h, [m[9], m[10], m[11]])), dir: RT };
  }

  // Детали цепочкой от центра, как на эскизе: с каждой стороны (s = +1 — вверх, −1 — вниз) по порядку от центра
  // (глубина C_Y от задней стороны оправы, высота C_Z). У детали угол к оправе (+ — к глазу, − — к линзе по мере удаления
  // от центра), длина в разрезе и ширина вдоль ободка по середине окуляра; следующая начинается, где кончилась предыдущая.
  // Имя: G… — стекло, D… — дисплей экраном к линзе. Параметры: <имя>_A, _L, _W; _Z, _U — сдвиг только этой детали вдоль
  // линзы очков: вверх и вбок (к виску +); следующая деталь цепочки начинается от несдвинутого конца.
  function chain(GEO, P, sides) {
    const B = build(GEO, P), F = GEO.frame;
    const S = { lens: B.lens, common: B.common, seq: ['lens', 'glass', 'lens'], eye: B.eye, face: B.face, P, lid: B.lid, glasses: [], displays: [] };
    for (const [s, ids] of sides) {
      let y = B.lid + P.C_Y, z = P.C_Z;
      for (const [n, id] of ids.entries()) {
        const a = rad(P[id + '_A']), len = P[id + '_L'], w = P[id + '_W'], dz = P[id + '_Z'] || 0, du = P[id + '_U'] || 0, dy = P[id + '_Y'] || 0;   // _Y — к глазу
        const eb = add(mul(F.ey, Math.sin(a)), mul(F.ez, s * Math.cos(a)));
        const display = id[0] === 'D';
        if (display && n > 0) {  // стекло дисплея длиннее светящейся части: оно начинается за концом стекла с зазором _GAP
          const off = Math.max(0, (GEO.screen[0] - len) / 2) + (P[id + '_GAP'] ?? 0.3);
          y += off * Math.sin(a);
          z += s * off * Math.cos(a);
        }
        (display ? S.displays : S.glasses).push(strip(B.at(GEO.u_mid + (P.C_U || 0) + du - w / 2, y + dy, z + dz), F.eu, w, eb, len, display ? mul(F.ey, -1) : null));
        y += len * Math.sin(a);
        z += s * len * Math.cos(a);
      }
    }
    // общая линза в устье — между внешними концами стёкол, вдоль ободка (как весь модуль): ширина LENS_W, высота — устье,
    // сдвиг от устья к глазу LENS_OFF и вбок LENS_U
    if (P.LENS_MOUTH && (P.LENS_D || P.LENS_C) && S.glasses.length === 2) {
      const end = G => add(G.c, add(mul(G.ea, G.la / 2), mul(G.eb, G.lb)));
      const e1 = end(S.glasses[0]), e2 = end(S.glasses[1]), m = norm(sub(e1, e2));
      let a = norm(cross(F.eu, m));
      if (dot(a, F.ey) > 0) a = mul(a, -1);                                       // нормаль — вперёд, к линзе очков
      const U = norm(cross(a, F.eu));                                              // высота линзы — поперёк длины (оси под прямым углом)
      S.common = { c: add(mul(add(e1, e2), 0.5), add(mul(a, -(P.LENS_OFF ?? 1.5)), mul(F.eu, P.LENS_U || 0))), a, H: F.eu, U: dot(U, m) < 0 ? mul(U, -1) : U,
                   ph: (P.LENS_D || 0) / 1000, pv: ((P.LENS_D || 0) + (P.LENS_C || 0)) / 1000,
                   w: (P.LENS_W ?? 40) / 2, h: Math.abs(dot(sub(e1, e2), U)) / 2,
                   v: P.LENS_V || 0, r: (P.LENS_DISC || 0) / 2, ext: P.LENS_EXT || [0, 0] };   // LENS_EXT — линза за концы устья (пишет module2.py)   // LENS_V — оптический центр выше середины устья; LENS_DISC — диаметр диска, мм
    }
    if (P.EDGE) edges(GEO, S);
    return S;
  }

  // EDGE: стёкла и общая линза — от края до края проёма линзы очков, края повторяют проём (вид спереди, отступ EDGE_GAP);
  // стёкла ещё и не ближе 0.3 мм к линзе очков: у виска её задняя сторона подходит к глазу — там оба стекла обрезаны одной прямой.
  // Край — прямой между началом и концом детали (стекло и пластик режутся по прямой). lo/hi — в координате a (вдоль ea от c).
  function edges(GEO, S) {
    const L = S.lens, gap = S.P.EDGE_GAP ?? 0.5, u = q => local(GEO, q)[0], z = q => local(GEO, q)[2];
    const open = GEO.lens_outline.map(([x, zz]) => { const l = local(GEO, [x, L.f(x, zz), zz]); return [l[0], l[2]]; });
    const across = zz => {   // проём на высоте zz: [от, до] по u
      const us = [];
      open.forEach((p, i) => { const q = open[(i + 1) % open.length]; if ((p[1] - zz) * (q[1] - zz) <= 0 && p[1] !== q[1]) us.push(p[0] + (q[0] - p[0]) * (zz - p[1]) / (q[1] - p[1])); });
      return us.length ? [Math.min(...us) + gap, Math.max(...us) - gap] : null;
    };
    // свободно: в проёме и в 0.3 мм за линзой очков, или далеко за оправой (глубже её задней стороны с запасом 3.3 мм — обвод)
    const free = q => L.inside(q[0], q[2]) ? q[1] >= L.f(q[0], q[2]) + 0.3 : local(GEO, q)[1] >= S.lid + 3.3;
    // у острия «V» стёкла сходятся — край у обоих начинается в одной точке (без ступенек), дальше — прямо, не выходя за ограничения
    const T = [0, 0.25, 0.5, 0.75, 1], lims = [];
    for (const G of S.glasses) {
      const at = (a, t) => add(G.c, add(mul(G.ea, a), mul(G.eb, G.lb * t))), u0 = u(G.c);
      const span = T.map(t => across(z(at(0, t))));
      if (span.some(r => !r)) continue;
      const lim = (t, i, side) => {   // в u окуляра: от края проёма внутрь, пока стекло ближе 0.3 мм к линзе очков
        let v = span[i][side > 0 ? 1 : 0];
        while (Math.abs(v - (span[i][0] + span[i][1]) / 2) > 1 && !free(at(v - u0, t))) v -= side * 0.25;
        return v;
      };
      lims.push({ G, u0, lo: T.map((t, i) => lim(t, i, -1)), hi: T.map((t, i) => lim(t, i, 1)) });
    }
    // у носа край идёт по оправе; у виска — одна прямая поперёк (по просьбе: без треугольников) там, где стёкла ещё не подходят к линзе
    const tip = { lo: Math.max(...lims.map(l => l.lo[0])), hi: Math.min(...lims.flatMap(l => l.hi)) };
    const end = (k0, lim, side) => T.slice(1).reduce((k1, t, j) => side > 0 ? Math.min(k1, k0 + (lim[j + 1] - k0) / t) : Math.max(k1, k0 + (lim[j + 1] - k0) / t), side > 0 ? Infinity : -Infinity);
    const N = S.P.EDGE_NOSE;   // срез у носа по стенке держателя (пишет module2.py): u у острия, у конца стекла 1, у конца стекла 2
    lims.forEach((l, j) => {
      l.G.lo = (N ? [N[0], N[j + 1]] : [tip.lo, end(tip.lo, l.lo, -1)]).map(v => v - l.u0);
      l.G.hi = [tip.hi, tip.hi].map(v => v - l.u0);
    });
    const C = S.common;
    if (C && C.U) {
      const ends = [-1, 1].map(sg => across(z(add(C.c, mul(C.U, sg * C.h)))));
      const NF = S.P.EDGE_NOSE_F;   // у носа — по стенке держателя (u у нижнего и верхнего конца), если она дальше проёма
      const TF = S.P.EDGE_TEMPLE_F;   // у виска линза обрезана (там лучи не идут; дальше — упор держателя), пишет module2.py
      if (ends.every(Boolean)) { const uc = u(C.c) - C.w; C.lo = ends.map((r, i) => Math.max(r[0], NF ? NF[i] : -Infinity) - uc); C.hi = ends.map(r => Math.min(r[1], TF ?? Infinity) - uc); }
    }
  }

  // Доля света дисплея, дошедшая до глаза по лучу: отражения по Френелю для стекла n 1.5 (сквозь стёкла к глазу — не учтено)
  const brightness = (S, th) => th.reduce((k, t) => k * fresnel(t, 1.5), 1);

  // Точка в осях очков → (u, y, z) окуляра
  function local(GEO, q) {
    const F = GEO.frame, r = sub(q, F.o);
    return [dot(r, F.eu), dot(r, F.ey), dot(r, F.ez)];
  }

  // Сечение задней стороны линзы плоскостью u: точки (y, z) окуляра
  function lensSection(GEO, u) {
    const L = polyLens(GEO.lens_back, GEO.lens_outline), F = GEO.frame, out = [];
    for (let z = -40; z <= 40; z += 0.5) {
      let lo = -20, hi = 20;
      for (let k = 0; k < 50; k++) {
        const y = (lo + hi) / 2, p = add(F.o, add(mul(F.eu, u), add(mul(F.ey, y), mul(F.ez, z))));
        if (p[1] < L.f(p[0], p[2])) lo = y; else hi = y;
      }
      const y = (lo + hi) / 2, p = add(F.o, add(mul(F.eu, u), add(mul(F.ey, y), mul(F.ez, z))));
      if (L.inside(p[0], p[2])) out.push([y, z]);
    }
    return out;
  }

  root.LIGHT = { add, sub, mul, dot, cross, norm, rad, deg, inPoly, polyLens, hitLens, strip, hitStrip, fresnel, trace, dir,
                 forward, throughLens, spread, bestV, focus, fovMap, build, local, lensSection, chain, brightness, fitPose, pictureRect };
  if (typeof module !== 'undefined') module.exports = root.LIGHT;
})(typeof window !== 'undefined' ? window : globalThis);
