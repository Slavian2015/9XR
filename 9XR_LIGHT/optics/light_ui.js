// light_ui.js — общая страница для light_1.html и light_2.html: разрез сбоку (как на лице), карта поля зрения, цифры, ползунки.
// Страница задаёт: sides (цепочки деталей от центра, см. LIGHT.chain), groups (ползунки), defaults.
(function () {
  'use strict';
  const L = window.LIGHT, $ = id => document.getElementById(id);
  const RANGE = 50, STEP = 0.5;                                   // карта поля: ±50°, клетка 0,5° (1° не видит щелей по шву половин)
  const COLORS = ['#1f9d55', '#d9480f'], GLASS = '#5fc9a0', DISP = '#2b3445', LENS = '#9b59b6';
  const far = V => V <= 0.1 ? '∞' : 100 / V >= 100 ? `${fmt(1 / V)} м` : `${fmt(100 / V, 0)} см`, dist = V => ` (${far(V)})`;  // где картинка
  const fmt = (v, k = 1) => isFinite(v) ? v.toFixed(k).replace('.', ',').replace('-', '−') : '—';

  function start(cfg) {
    for (const g of cfg.groups) for (const [k] of g.params) cfg.defaults[k] ??= 0;
    const KEY = 'light:' + location.pathname.split('/').pop();      // всё, что накручено, браузер помнит между открытиями
    const fresh = JSON.stringify(cfg.defaults), same = localStorage.getItem(KEY + ':start') === fresh;   // новый подбор — страница начинает с него
    localStorage.setItem(KEY + ':start', fresh);
    const state = Object.assign({}, cfg.defaults, same ? JSON.parse(localStorage.getItem(KEY) || '{}') : {}), box = $('controls');
    for (const g of cfg.groups) {
      const fs = document.createElement('fieldset');
      fs.innerHTML = `<legend>${g.name}</legend>` + g.params.map(([k, label, lo, hi, step]) => {
        const lim = `min="${lo}" max="${hi}" step="${step}" data-k="${k}"`;
        return `<div class="row"><span>${label}</span><input type="range" ${lim}><button data-d="-1" ${lim}>−</button>` +
               `<input type="number" ${lim}><button data-d="1" ${lim}>+</button></div>`;
      }).join('');
      box.appendChild(fs);
    }
    const set = (k, v) => { state[k] = v; sync(); schedule(); };
    const save = () => localStorage.setItem(KEY, JSON.stringify(state));
    box.addEventListener('input', e => { if (e.target.dataset.k && e.target.value !== '') set(e.target.dataset.k, +e.target.value); });
    // − / +: шаг за нажатие, при удержании — повтор
    let timer = 0;
    const stop = () => { clearTimeout(timer); clearInterval(timer); timer = 0; };
    box.addEventListener('pointerdown', e => {
      const b = e.target.closest('button[data-d]');
      if (!b) return;
      const k = b.dataset.k, step = +b.getAttribute('step'), dec = (b.getAttribute('step').split('.')[1] || '').length;
      const lo = +b.getAttribute('min'), hi = +b.getAttribute('max');
      const bump = () => set(k, +Math.min(hi, Math.max(lo, state[k] + step * b.dataset.d)).toFixed(dec));
      bump();
      stop();
      timer = setTimeout(() => { timer = setInterval(bump, 70); }, 400);
    });
    ['pointerup', 'pointerleave', 'pointercancel'].forEach(t => box.addEventListener(t, stop));
    $('reset').onclick = () => { Object.assign(state, cfg.defaults); sync(); schedule(); };
    $('copy').onclick = () => navigator.clipboard.writeText(JSON.stringify(state));
    function sync() { save(); box.querySelectorAll('input').forEach(i => { if (document.activeElement !== i) i.value = state[i.dataset.k]; }); }
    let raf = 0;
    function schedule() { if (!raf) raf = requestAnimationFrame(() => { raf = 0; draw(cfg, state); }); }
    window.addEventListener('resize', schedule);
    // колесо мыши не меняет число в поле (иначе, прокручивая панель, случайно сдвигаешь деталь)
    box.addEventListener('wheel', e => { if (e.target.type === 'number' && e.target === document.activeElement) e.target.blur(); }, { passive: true });
    $('field').addEventListener('mousemove', hover);
    $('field').addEventListener('mouseleave', () => { $('tip').style.display = 'none'; });
    sync();
    draw(cfg, state);
  }

  // углы детали (полосы): прямоугольник или с косыми краями lo/hi (EDGE — по проёму линзы очков)
  const corners = st => (st.lo ? [[st.lo[0], 0], [st.hi[0], 0], [st.hi[1], 1], [st.lo[1], 1]] : [[0, 0], [st.la, 0], [st.la, 1], [0, 1]])
    .map(([a, t]) => L.add(st.c, L.add(L.mul(st.ea, a), L.mul(st.eb, st.lb * t))));
  // общая линза: углы (у краёв устья — по проёму, если EDGE)
  const lensCorners = C => {   // с косыми краями (EDGE) — продолжены и за концы устья, если линза выше (ext)
    const ex = C.ext || [0, 0], t = [-ex[0] / (2 * C.h), 1 + ex[1] / (2 * C.h)], b = [-C.h - ex[0], C.h + ex[1]];
    const at = (e, k) => e[0] + (e[1] - e[0]) * t[k] - C.w;
    return (C.lo ? [[at(C.lo, 0), b[0]], [at(C.hi, 0), b[0]], [at(C.hi, 1), b[1]], [at(C.lo, 1), b[1]]] : [[-C.w, b[0]], [C.w, b[0]], [C.w, b[1]], [-C.w, b[1]]])
      .map(([a, v]) => L.add(C.c, L.add(L.mul(C.H, a), L.mul(C.U, v))));
  };

  // контур общей линзы: углы, а если вырезана из диска (r) — пересечение с кругом (обход по углу от оптического центра)
  function lensOutline(C) {
    const q = lensCorners(C);
    if (!C.r) return q;
    const o = L.add(C.c, L.mul(C.U, C.v || 0)), pl = q.map(p => [L.dot(L.sub(p, o), C.H), L.dot(L.sub(p, o), C.U)]), out = [];
    for (let k = 0; k < 120; k++) {
      const th = 2 * Math.PI * k / 120, d = [Math.cos(th), Math.sin(th)];
      let t = C.r;                                                        // до края: круг или сторона четырёхугольника
      pl.forEach((a, i) => { const b = pl[(i + 1) % pl.length], e = [b[0] - a[0], b[1] - a[1]], den = d[0] * e[1] - d[1] * e[0];
        if (Math.abs(den) < 1e-12) return;
        const s = (a[0] * e[1] - a[1] * e[0]) / den, w = (a[0] * d[1] - a[1] * d[0]) / den;
        if (s > 0 && w >= 0 && w <= 1) t = Math.min(t, s); });
      out.push(L.add(o, L.add(L.mul(C.H, t * d[0]), L.mul(C.U, t * d[1]))));
    }
    return out;
  }

  function fit(c) {
    const d = window.devicePixelRatio || 1, w = c.clientWidth, h = c.clientHeight;
    c.width = Math.round(w * d); c.height = Math.round(h * d);
    const g = c.getContext('2d');
    g.setTransform(d, 0, 0, d, 0, 0);
    g.clearRect(0, 0, w, h);
    return { g, w, h };
  }

  // разрез по середине дисплея, вид сбоку как на лице: линза слева, глаз и лицо справа, верх — вверх
  function drawSection(S, P, regions) {
    const { g, w, h } = fit($('section'));
    const loc = q => { const l = L.local(GEO, q); return [l[1], l[2]]; };
    const lens = L.lensSection(GEO, GEO.u_mid);
    const segs = [...S.glasses, ...S.displays].map(st => [loc(st.c), loc(L.add(st.c, L.mul(st.eb, st.lb)))]);
    const E = S.eye, cor = E.cornea;
    const pts = [...lens, ...segs.flat(), loc(cor)];
    const y0 = Math.min(...pts.map(p => p[0])) - 6, y1 = Math.max(...pts.map(p => p[0])) + 14;
    const z0 = Math.min(...pts.map(p => p[1])) - 10, z1 = Math.max(...pts.map(p => p[1])) + 10;
    const k = Math.min(w / (y1 - y0), h / (z1 - z0)), ox = (w - (y1 - y0) * k) / 2, oy = (h - (z1 - z0) * k) / 2;
    const X = y => ox + (y - y0) * k, Y = z => h - oy - (z - z0) * k;
    const line = (p, color, width, dash) => {
      g.beginPath(); g.setLineDash(dash || []); g.strokeStyle = color; g.lineWidth = width;
      p.forEach(([y, z], i) => i ? g.lineTo(X(y), Y(z)) : g.moveTo(X(y), Y(z)));
      g.stroke(); g.setLineDash([]);
    };
    const c = GEO.cad, far = 200;
    line([[S.lid, far], [S.lid, -far]], '#bbb', 1, [4, 4]);                              // задняя сторона оправы
    line([[S.lid + c.EYEPIECE_T, far], [S.lid + c.EYEPIECE_T, -far]], '#ddd', 1, [2, 4]);  // толщина окуляра сейчас
    line(S.face.map(loc), '#c8735a', 2);
    line(lens, '#7fa7d9', 4);
    const gaze = L.hitLens(S.lens, E.P, E.F);
    if (gaze) line([loc(E.P), loc(gaze.q)], '#3344cc', 1, [6, 4]);                    // взгляд прямо — до линзы
    S.rays.section.forEach(r => line(r.pts.map(loc), r.color, r.width));
    segs.forEach((sg, i) => line(sg, i < S.glasses.length ? GLASS : DISP, i < S.glasses.length ? 4 : 5));
    if (S.common) line([loc(L.add(S.common.c, L.mul(S.common.U, S.common.h))), loc(L.add(S.common.c, L.mul(S.common.U, -S.common.h)))], LENS, 4);
    const [cy, cz] = loc(cor);
    g.fillStyle = '#3344cc'; g.beginPath(); g.arc(X(cy), Y(cz), 4, 0, 7); g.fill();
    line([loc(L.add(E.P, L.mul(E.U, E.r))), loc(L.add(E.P, L.mul(E.U, -E.r)))], '#8b2b8b', 3);
  }

  // вид спереди, как надеты очки (висок слева — как карта поля): проём линзы очков, дисплеи, стёкла, общая линза с размерами —
  // длина слева направо, высота сверху вниз; точка — зрачок
  function drawFront(S) {
    if (!$('front')) return;
    const { g, w, h } = fit($('front'));
    const uz = q => { const l = L.local(GEO, q); return [l[0], l[2]]; };
    const hole = GEO.lens_outline.map(([x, z]) => uz([x, S.lens.f(x, z), z]));
    const quad = st => corners(st).map(uz);
    const C = S.common, lensQ = C && lensOutline(C).map(uz);
    const all = [...hole, ...[...S.glasses, ...S.displays].flatMap(quad), ...(lensQ || [])];
    const u0 = Math.min(...all.map(p => p[0])) - 6, u1 = Math.max(...all.map(p => p[0])) + 6;
    const z0 = Math.min(...all.map(p => p[1])) - 6, z1 = Math.max(...all.map(p => p[1])) + 6;
    const k = Math.min(w / (u1 - u0), h / (z1 - z0)), ox = (w - (u1 - u0) * k) / 2, oy = (h - (z1 - z0) * k) / 2;
    const X = u => ox + (u1 - u) * k, Y = z => h - oy - (z - z0) * k;
    const poly = (p, fill, stroke, width) => {
      g.beginPath(); p.forEach(([u, z], i) => i ? g.lineTo(X(u), Y(z)) : g.moveTo(X(u), Y(z))); g.closePath();
      if (fill) { g.fillStyle = fill; g.fill(); }
      if (stroke) { g.strokeStyle = stroke; g.lineWidth = width || 1; g.stroke(); }
    };
    poly(hole, null, '#7fa7d9', 3);
    S.displays.forEach(st => poly(quad(st), 'rgba(43,52,69,0.55)', DISP, 1));
    S.glasses.forEach(st => poly(quad(st), 'rgba(95,201,160,0.30)', GLASS, 1.5));
    const [pu, pz] = uz(S.eye.P);
    g.fillStyle = '#3344cc'; g.beginPath(); g.arc(X(pu), Y(pz), 4, 0, 7); g.fill();
    if (!lensQ) return;
    poly(lensQ, 'rgba(155,89,182,0.18)', LENS, 2.5);
    const us = lensQ.map(p => p[0]), zs = lensQ.map(p => p[1]);
    const la = Math.max(...us), lb = Math.min(...us), top = Math.max(...zs), bot = Math.min(...zs);
    g.font = 'bold 13px system-ui, sans-serif'; g.lineWidth = 3; g.strokeStyle = '#fff'; g.fillStyle = LENS; g.textAlign = 'center';
    const text = (t, x, y) => { g.strokeText(t, x, y); g.fillText(t, x, y); };
    g.beginPath(); g.moveTo(X(la), Y(bot) + 10); g.lineTo(X(lb), Y(bot) + 10); g.moveTo(X(lb) + 10, Y(top)); g.lineTo(X(lb) + 10, Y(bot));
    g.strokeStyle = LENS; g.lineWidth = 1.5; g.stroke(); g.strokeStyle = '#fff'; g.lineWidth = 3;
    text(`длина ${fmt(la - lb, 0)} мм`, (X(la) + X(lb)) / 2, Y(bot) + 26);
    g.save(); g.translate(X(lb) + 24, (Y(top) + Y(bot)) / 2); g.rotate(-Math.PI / 2); text(`высота ${fmt(top - bot)} мм`, 0, 0); g.restore();
    g.textAlign = 'start';
  }

  // По 3 луча на дисплей: из верха, середины и низа экрана (в разрезе) или с краёв и середины по ширине (сверху) — в середину
  // зрачка. Берутся направления карты поля, которые попадают в эти точки экрана ближе всего.
  function rays(S, map) {
    const out = { section: [], top: [] };
    S.displays.forEach((D, i) => {
      const k = map.cells.filter(c => c.disp === i);
      const pick = (a, b) => k.reduce((best, c) => { const d = Math.hypot(c.a - a, c.b - b); return !best || d < best.d ? { c, d } : best; }, null);
      for (const t of [0.1, 0.5, 0.9]) for (const [view, a, b] of [['section', 0.5 * D.la, t * D.lb], ['top', t * D.la, 0.5 * D.lb]]) {
        const p = k.length && pick(a, b);
        if (!p) continue;
        const r = L.trace(S, S.eye.P, L.dir(S, p.c.ax, p.c.az));
        if (r.ok) out[view].push({ pts: r.pts, color: COLORS[i], width: t === 0.5 ? 2.2 : 1.4 });
      }
    });
    return out;
  }

  // вид сверху на уровне зрачка, со стороны затылка: линза сверху, глаз снизу, висок слева — как карта поля.
  // Видно, что линза в оправе развёрнута к виску (обвод), поэтому картинка уходит вбок.
  function drawTop(S, regions) {
    const { g, w, h } = fit($('top'));
    const zp = S.eye.P[2], xy = q => [q[0], q[1]];
    const lens = [];
    for (let x = -10; x <= 80; x += 0.5) { const y = S.lens.f(x, zp); if (S.lens.inside(x, zp)) lens.push([x, y]); }
    const quads = [...S.glasses, ...S.displays].map(st => corners(st).map(xy));
    const pts = [...lens, ...quads.flat(), xy(S.eye.cornea)];
    const x0 = Math.min(...pts.map(p => p[0])) - 4, x1 = Math.max(...pts.map(p => p[0])) + 4;
    const y0 = Math.min(...pts.map(p => p[1])) - 4, y1 = Math.max(...pts.map(p => p[1])) + 8;
    const k = Math.min(w / (x1 - x0), h / (y1 - y0)), ox = (w - (x1 - x0) * k) / 2, oy = (h - (y1 - y0) * k) / 2;
    const X = x => ox + (x1 - x) * k, Y = y => oy + (y - y0) * k;
    const line = (p, color, width, dash) => {
      g.beginPath(); g.setLineDash(dash || []); g.strokeStyle = color; g.lineWidth = width;
      p.forEach(([x, y], i) => i ? g.lineTo(X(x), Y(y)) : g.moveTo(X(x), Y(y)));
      g.stroke(); g.setLineDash([]);
    };
    quads.forEach((q, i) => {
      g.beginPath(); q.forEach(([x, y], n) => n ? g.lineTo(X(x), Y(y)) : g.moveTo(X(x), Y(y))); g.closePath();
      g.fillStyle = i < S.glasses.length ? 'rgba(95,201,160,0.25)' : 'rgba(43,52,69,0.35)'; g.fill();
    });
    line(lens, '#7fa7d9', 4);
    if (S.common) { const q = lensOutline(S.common).map(xy), ex = q.reduce((m, p) => [p[0] < m[0][0] ? p : m[0], p[0] > m[1][0] ? p : m[1]], [q[0], q[0]]); line(ex, LENS, 4); }
    S.rays.top.forEach(r => line(r.pts.map(xy), r.color, r.width));
    const gaze = L.hitLens(S.lens, S.eye.P, S.eye.F);
    if (gaze) line([xy(S.eye.P), xy(gaze.q)], '#3344cc', 1, [6, 4]);
    const [cx, cy] = xy(S.eye.cornea);
    g.fillStyle = '#3344cc'; g.beginPath(); g.arc(X(cx), Y(cy), 4, 0, 7); g.fill();
  }

  // поле зрения как видит носящий (это левый глаз: висок слева), клетка — направление взгляда; крест — прямо вперёд
  function drawField(map, regions, pic) {
    const { g, w, h } = fit($('field'));
    const k = Math.min(w, h) / (2 * RANGE + 2), cx = w / 2, cy = h / 2;
    const X = ax => cx - ax * k, Y = az => cy - az * k;
    for (const c of map.cells) if (c.disp >= 0) {
      g.fillStyle = COLORS[c.disp];
      g.fillRect(X(c.ax) - k * STEP / 2, Y(c.az) - k * STEP / 2, k * STEP + 0.5, k * STEP + 0.5);
    }
    g.strokeStyle = '#e5e5e5'; g.lineWidth = 1;
    for (let a = -RANGE; a <= RANGE; a += 10) {
      g.beginPath(); g.moveTo(X(a), Y(RANGE)); g.lineTo(X(a), Y(-RANGE)); g.stroke();
      g.beginPath(); g.moveTo(X(-RANGE), Y(a)); g.lineTo(X(RANGE), Y(a)); g.stroke();
    }
    g.strokeStyle = '#555';
    g.beginPath(); g.moveTo(X(0), Y(5)); g.lineTo(X(0), Y(-5)); g.moveTo(X(5), Y(0)); g.lineTo(X(-5), Y(0)); g.stroke();
    if (pic) {   // сплошная картинка — самый большой прямоугольник
      g.strokeStyle = '#111'; g.lineWidth = 2; g.setLineDash([6, 3]);
      g.strokeRect(X(pic.ax1), Y(pic.az1), (pic.ax1 - pic.ax0) * k, (pic.az1 - pic.az0) * k);
      g.setLineDash([]);
    }
    g.font = 'bold 13px system-ui, sans-serif'; g.textAlign = 'center'; g.lineWidth = 3; g.strokeStyle = '#fff'; g.fillStyle = '#111';
    for (const r of regions) if (r.n) {
      const t = `${fmt(r.f.Vt)} / ${fmt(r.f.Vs)} дптр`;
      g.strokeText(t, X(r.ax), Y(r.az) + 4); g.fillText(t, X(r.ax), Y(r.az) + 4);
    }
    g.textAlign = 'start';
  }

  function regionsOf(S, map) {
    return S.displays.map((_, d) => {
      const k = map.cells.filter(c => c.disp === d);
      if (!k.length) return { n: 0 };
      const ax = k.reduce((s, c) => s + c.ax, 0) / k.length, az = k.reduce((s, c) => s + c.az, 0) / k.length;
      return { n: k.length, ax, az, f: L.focus(S, ax, az), R: k.reduce((s, c) => s + c.R, 0) / k.length,
               x: [Math.min(...k.map(c => c.ax)), Math.max(...k.map(c => c.ax))], z: [Math.min(...k.map(c => c.az)), Math.max(...k.map(c => c.az))] };
    });
  }

  // резко, если оба фокуса от 0 до ~4 дптр и почти совпадают
  function focusClass(f) {
    if (!isFinite(f.Vt) || !isFinite(f.Vs) || Math.min(f.Vt, f.Vs) < -0.25 || f.astig > 1) return 'bad';
    return f.V > 4 ? 'warn' : 'ok';
  }

  function distStrip(p, st) {
    const r = L.sub(p, st.c), b = Math.max(0, Math.min(st.lb, L.dot(r, st.eb))), t = b / st.lb;
    const a = st.lo ? Math.max(st.lo[0] + (st.lo[1] - st.lo[0]) * t, Math.min(st.hi[0] + (st.hi[1] - st.hi[0]) * t, L.dot(r, st.ea))) : Math.max(0, Math.min(st.la, L.dot(r, st.ea)));
    return Math.hypot(...L.sub(p, L.add(st.c, L.add(L.mul(st.ea, a), L.mul(st.eb, b)))));
  }

  let current = null;
  function hover(e) {
    const c = $('field'), tip = $('tip'), b = c.getBoundingClientRect();
    const k = Math.min(b.width, b.height) / (2 * RANGE + 2);
    const ax = Math.round(-(e.clientX - b.left - b.width / 2) / k), az = Math.round(-(e.clientY - b.top - b.height / 2) / k);
    const r = current && L.trace(current, current.eye.P, L.dir(current, ax, az));
    let t = `${fmt(ax, 0)}°, ${fmt(az, 0)}°`;
    if (r && r.ok) {
      const f = L.focus(current, ax, az);
      t += ` · <b class="${focusClass(f)}">${fmt(f.Vt)} / ${fmt(f.Vs)} дптр</b>${dist(f.V)}`;
    }
    tip.innerHTML = t;
    tip.style.display = 'block';
    tip.style.left = `${e.clientX + 14}px`;
    tip.style.top = `${e.clientY + 14}px`;
  }

  function draw(cfg, P) {
    const S = L.chain(GEO, P, cfg.sides);
    const map = L.fovMap(S, RANGE, STEP), regions = regionsOf(S, map);
    S.rays = rays(S, map);
    S.pic = L.pictureRect(map);
    drawSection(S, P, regions);
    drawTop(S, regions);
    drawField(map, regions, S.pic);
    drawFront(S);
    current = S;
    // цифры — простым списком: название и значение; картинка — по крайним хорошим лучам, в см на стене в 1 м и на стекле очков
    const E = S.eye, vx = L.hitLens(S.lens, E.cornea, E.F), vp = L.hitLens(S.lens, E.P, E.F), pic = S.pic;
    const gap = Math.min(...[...S.glasses, ...S.displays].map(st => distStrip(E.cornea, st)));
    const tg = d => Math.tan(L.rad(d / 2)), pw = pic && pic.w - STEP, ph = pic && pic.h - STEP;
    const rows = [['на стене в 1 м', pic ? `${fmt(200 * tg(pw), 0)} × ${fmt(200 * tg(ph), 0)} см` : '—'],
                  ['на стекле очков', pic && vp ? `${fmt(0.2 * vp.s * tg(pw))} × ${fmt(0.2 * vp.s * tg(ph))} см` : '—'],
                  ...regions.map((r, d) => [`резко${regions.length > 1 ? ', ' + ['верх', 'низ'][d] : ''}`, r.n ? far(r.f.V) : 'не виден', r.n ? focusClass(r.f) : 'bad']),
                  ['глаз → линза очков', `${vx ? fmt(vx.s) : '—'} мм`],
                  ['глаз → ближайшая деталь', `${fmt(gap)} мм`, gap < 3 ? 'bad' : ''],
                  ...(S.common && S.common.r ? [['линза: диск', `⌀ ${fmt(2 * S.common.r, 0)} мм, f ${fmt(1 / S.common.ph, 0)} мм`]] : []),
                  ...(S.common ? [['линза: длина (слева направо)', `${fmt((us => Math.max(...us) - Math.min(...us))(lensOutline(S.common).map(q => L.dot(q, S.common.H))), 0)} мм`], ['линза: высота (сверху вниз)', `${fmt(2 * S.common.h + (S.common.ext || [0, 0])[0] + (S.common.ext || [0, 0])[1])} мм`]] : [])];
    $('numbers').innerHTML = '<table>' + rows.map(([k, v, c]) => `<tr><td>${k}</td><td class="${c || ''}"><b>${v}</b></td></tr>`).join('') + '</table>';
  }

  window.LIGHT_UI = { start };
})();
