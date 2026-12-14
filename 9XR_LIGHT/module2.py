# module2.py — вариант 2 в CAD: твоя голова, очки из скана и на каждый глаз модуль: держатель, 2 дисплея, 2 стекла, линза Френеля.
# Держатель — продолжение очков: по контуру ободка, спереди прилегает к задней стороне оправы, со стороны глаза плавно огибает
# детали; по краю — тонкая стенка, середина открыта (сквозь стёкла и линзу видно), у носа — ровная кромка по образу ободка,
# отступающая ровно настолько, чтобы не касаться носа. Стёкла, линза, дисплеи — ровные прямоугольники (ничего не обрезано):
# стёкла и линза — от стенки до стенки, насколько позволяет контур на их высоте; дисплеи — каждый по месту.
# Углы и длины — из module2.json (то же, что на странице optics/light_2.html). Подбор (перебор):
#   - отступ модуля к глазу (C_Y) и длины стёкол (≤ заданных) — из подходящих наибольшая площадь стёкол, при равной — меньший отступ;
#   - если не влезает никак — подкладка на носоупоры (по 0.5 мм): очки отходят от носа, высота та же.
# Проверка деталей: внутри силуэта оправы, не в оправе/линзе/носоупоре (CLEAR), перед лицом (FACE_CLEAR); держателя — лицо и носоупоры.
# Подобранное → module2_fit.json и optics/module2_fit.js (стартовые значения страницы); модель → Module2.FCStd; картинка → module2.png.
# Запуск (после fit_head.py): QT_QPA_PLATFORM=offscreen freecad module2.py
import json
import math
import os
import re
import sys

import numpy as np
from matplotlib.path import Path

import FreeCAD as App
import Mesh
import Part
from FreeCAD import Vector as V

HERE = os.path.dirname(os.path.abspath(__file__))
exec(open(os.path.join(HERE, "fit_head.py"), encoding="utf-8").read().split("\nclass Tee")[0])  # read_ply, write_ply, depth_map, lookup, G, S, setup
OUT = os.path.join(HERE, "Module2.FCStd")
GLASS_PLATE, FRESNEL_T = 1.0, 2.0      # толщина стёкол и линзы Френеля, мм
WALL, SLOT, LEDGE = 1.5, 0.5, 1.0      # стенка держателя; стёкла и линза заходят в стенку на SLOT (снаружи остаётся ≥ 0.8 мм); полка линзы
MIN_T = 2.0                            # держатель нигде не тоньше (у виска оправа уходит назад — там он обрезается ровно), мм
CLEAR, FACE_CLEAR, POCKET = 0.3, 1.0, 0.2  # зазор до оправы и линзы очков; до лица; гнёзда больше деталей на столько
NICHE = 1.5                            # GLUE: высота бортика ниши дисплея (сам дисплей 1.9 мм)
GUIDE = 1.5                            # GLUE: полка под стекло у носа и у виска — ширина под стеклом и толщина (принтер тоньше не сделает)
NOSE_MORE = 1.2                        # GLUE: прямая кромка у носа — ещё ближе к носу на столько (по просьбе; проверка — check_module2.py)
SHELF = 1.0                            # GLUE: полочка под краем стекла дисплея — у носа и у виска
NOSE_MAX = 15.0                        # кромка у носа отступает от края ободка спереди не больше чем на столько, мм
EYE_R, PUPIL_BEHIND = 12.0, 3.0        # глазное яблоко для показа; зрачок за роговицей (как на странице)
COLORS = {"Holder": ((0.85, 0.55, 0.2), 20), "Display": ((0.2, 0.25, 0.35), 0), "Glass": ((0.55, 0.9, 0.75), 50),
          "Fresnel": ((0.65, 0.4, 0.85), 55), "Eye": ((0.95, 0.95, 0.95), 0), "Lens": ((0.75, 0.88, 1.0), 70), "Frame": ((0.07, 0.07, 0.08), 0)}

src = open(os.path.join(HERE, "optics", "geometry.js"), encoding="utf-8").read()
GEO = json.loads(src[src.index("const GEO = ") + 12:src.rindex(";")])
FR = {k: np.array(GEO["frame"][k]) for k in ("o", "eu", "ey", "ez")}
L2G = lambda Q: FR["o"] + Q[:, :1] * FR["eu"] + Q[:, 1:2] * FR["ey"] + Q[:, 2:3] * FR["ez"]  # окуляр (u, y, z) → очки
MAT = App.Matrix(*(v for r in range(3) for v in (FR["eu"][r], FR["ey"][r], FR["ez"][r], FR["o"][r])), 0, 0, 0, 1)
unit = lambda v: np.asarray(v, float) / np.linalg.norm(v)


def fit_pose(P):
    """Посадка очков на голове: таблица GEO.family между узлами линейно, как LIGHT.fitPose. R, t — очки → голова."""
    F = GEO["family"]

    def at(arr, v):
        x = min(max(v, min(arr[0], arr[-1])), max(arr[0], arr[-1]))
        up, i = arr[-1] > arr[0], 0
        while i < len(arr) - 2 and (arr[i + 1] < x if up else arr[i + 1] > x):
            i += 1
        return i, (x - arr[i]) / (arr[i + 1] - arr[i])

    (i, a), (j, b) = at(F["shims"], P.get("FIT_SHIM", 0)), at(F["heights"], P.get("FIT_H", 0))
    p = np.array(F["poses"])
    m = (1 - a) * ((1 - b) * p[i, j] + b * p[i, j + 1]) + a * ((1 - b) * p[i + 1, j] + b * p[i + 1, j + 1])
    return m[:9].reshape(3, 3), m[9:12]


def run_with(ok, us, u):
    """Непрерывный кусок разрешённых столбцов (по us), содержащий u: (от, до) или None."""
    i = int(np.argmin(np.abs(us - u)))
    if not ok[i]:
        return None
    lo, hi = i, i
    while lo > 0 and ok[lo - 1]:
        lo -= 1
    while hi < len(us) - 1 and ok[hi + 1]:
        hi += 1
    return us[lo], us[hi]


class Log:
    def __init__(self, *outs):
        self.outs = outs

    def write(self, text):
        for o in self.outs:
            o.write(text)
            o.flush()

    def flush(self):
        pass


def main():
    os.makedirs(os.path.join(HERE, "build"), exist_ok=True)
    sys.stdout = sys.stderr = Log(sys.__stdout__, open(os.path.join(HERE, "build", "module2.log"), "w"))  # snap-FreeCAD в терминал не печатает
    P = json.load(open(os.path.join(HERE, "module2.json")))
    fit = json.load(open(S["FIT"]))
    front = setup(fit)  # контур ободка этой оправы (G: SHAPE, RIM_W/H, FRONT_FILL, EYE_SIDE) и резак по задней стороне оправы
    head = json.load(open(os.path.join(HERE, "HEAD", "head.json")))
    P3, col, tri = read_ply(os.path.join(HERE, "HEAD", "head.ply"))
    PF, colf, trif = read_ply(os.path.join(HERE, "HEAD", "headfill.ply"))

    def place(P):
        """Голова в осях очков по посадке (на носу, подкладка, сдвиг глаза): перевод точек, взгляд, точки лица, карта, роговица."""
        R, t = fit_pose(P)
        Fw = unit(R.T @ [0, -1, 0])
        Hx = unit(np.array([1.0, 0, 0]) - Fw * Fw[0])
        Uz = np.cross(Fw, Hx)
        shift = -Fw * P.get("EYE_BACK", 0) + Uz * P.get("EYE_UP", 0)
        to_glasses = lambda Q: (np.asarray(Q) - t) @ R + shift
        dense = to_glasses(np.vstack([P3, P3[tri].mean(1)]))
        return to_glasses, Fw, dense, depth_map(dense[np.abs(dense[:, 0]) < 95], np.minimum, np.inf), \
            to_glasses(next(c for c in head["cornea"] if c[0] > 0))

    # можно ли сюда деталь: внутри силуэта оправы, не в оправе, линзе и носоупоре, перед лицом (точки в осях окуляра)
    surf = lambda c: (lambda x, z: S["terms"](x, z) @ np.array(c))
    back, lens_back = surf(fit["back"]), surf(fit["lens_back"])
    outline, opening, pad = Path(np.array(fit["outline"])), Path(np.array(fit["lens"])), Path(np.array(fit["pad"]))

    def ok(Q, face_clear=FACE_CLEAR):
        Q = L2G(np.asarray(Q, float).reshape(-1, 3))
        x, y, z = Q.T
        xz = np.c_[x, z]
        inside_open = opening.contains_points(xz)
        good = outline.contains_points(xz) & np.where(inside_open, y >= lens_back(x, z) + CLEAR, y >= back(x, z) + CLEAR)
        good &= ~pad.contains_points(xz) | (y >= fit["pad_back"] + CLEAR)
        return good & (y <= lookup(face, Q) - face_clear)

    def ok_out(Q, face_clear=FACE_CLEAR):
        """Как ok, но можно и за силуэтом оправы (там — за продолжением её задней поверхности): режим BEYOND."""
        Q = L2G(np.asarray(Q, float).reshape(-1, 3))
        x, y, z = Q.T
        xz = np.c_[x, z]
        good = np.where(opening.contains_points(xz), y >= lens_back(x, z) + CLEAR, y >= back(x, z) + CLEAR)
        good &= ~pad.contains_points(xz) | (y >= fit["pad_back"] + CLEAR)
        return good & (y <= lookup(face, Q) - face_clear)

    def ok_holder(Q):
        """Держатель срезан задней стороной оправы — для него только лицо и носоупоры."""
        Q = L2G(np.asarray(Q, float).reshape(-1, 3))
        x, y, z = Q.T
        good = ~pad.contains_points(np.c_[x, z]) | (y >= fit["pad_back"] + CLEAR)
        return good & (y <= lookup(face, Q) - FACE_CLEAR - 1.0)  # +1 мм: проверяем по точкам через 1 мм, гладкая поверхность между ними ближе

    # дисплей: модель OLED_Display из прототипа; жёсткая часть — стекло экрана с корпусом (шлейф гнётся — не проверяем)
    gdoc = App.openDocument(S["DOC"])  # сначала очки: если 9XR_LIGHT.FCStd открыть первым, FreeCAD без окна зависает
    glasses = {n: gdoc.getObject(n).Shape.copy() for n in ("Frame", "Lens_R", "Lens_L")}
    proto = App.openDocument(os.path.join(HERE, "9XR_LIGHT.FCStd"))
    oled = proto.getObject("OLED_Display").Shape.copy()
    App.closeDocument(proto.Name)
    App.closeDocument(gdoc.Name)
    oled.Placement = App.Placement()
    screen = max(oled.Faces, key=lambda f: f.Area)
    sb, mb = screen.BoundBox, oled.BoundBox
    behind = 1 if screen.CenterOfMass.z < mb.Center.z else -1  # корпус дисплея — со стороны +Z модели или −Z
    rigid = np.array([[x, y, z] for x in (sb.XMin, sb.XMax) for y in (sb.YMin, sb.YMax) for z in (mb.ZMin, mb.ZMax)])
    grid = np.array([[x, y, z] for x in np.linspace(sb.XMin, sb.XMax, 5) for y in np.linspace(sb.YMin, sb.YMax, 7)
                     for z in (mb.ZMin, mb.ZMax)])

    def display_matrix(start, d, uc, length):
        """Модель → окуляр: экран серединой на середину полосы дисплея (начало start в разрезе (y, z), направление d),
        лицом к линзе очков, корпус за экраном, шлейф к виску; середина по ширине — uc."""
        X, Y = np.array([0, d[0], d[1]]), np.array([1.0, 0, 0])
        if np.cross(X, Y)[1] * behind < 0:  # корпус дисплея должен уйти к глазу (+y)
            X = -X
        Z = np.cross(X, Y)
        mid = np.array([uc, start[0] + d[0] * length / 2, start[1] + d[1] * length / 2])
        m = App.Matrix(X[0], Y[0], Z[0], 0, X[1], Y[1], Z[1], 0, X[2], Y[2], Z[2], 0, 0, 0, 0, 1)
        m.move(V(*mid) - m.multVec(screen.CenterOfMass))
        return m

    def display_clear(m):
        """Жёсткая часть дисплея (с зазором CLEAR) не пересекает оправу и линзу очков — по телам."""
        box = Part.makeBox(sb.XLength + 2 * CLEAR, sb.YLength + 2 * CLEAR, mb.ZLength + 2 * CLEAR,
                           V(sb.XMin - CLEAR, sb.YMin - CLEAR, mb.ZMin - CLEAR))
        box.transformShape(m)
        box.transformShape(MAT)
        return all(box.common(glasses[g]).Volume < 1e-3 for g in ("Frame", "Lens_R"))

    apply = lambda m, pts: np.array([tuple(m.multVec(V(*p))) for p in pts])
    rad = math.radians
    lid, u0 = GEO["cad"]["RIM_DEPTH"], GEO["u_mid"] + P.get("C_U", 0)
    us = np.arange(u0 - 40, u0 + 40.01, 1.0)

    def columns(yz):
        """Для каждого столбца us: можно ли все точки разреза yz на этой ширине."""
        Q = np.concatenate([np.c_[np.full(len(yz), u), yz] for u in us])
        return ok(Q).reshape(len(us), len(yz)).all(1)

    def band(p0, p1, normal, thick):
        line = p0 + np.linspace(0, 1, 12)[:, None] * (p1 - p0)
        return np.vstack([line, line + normal * thick])

    def toward_eye(g):
        n = np.array([-g[1], g[0]])
        return n if n[0] > 0 else -n

    def section(dY, L1, L2, gaps=None, shrink=(1.0, 1.0)):
        """Разрез модуля (y, z): вершина, концы стёкол, дисплеи (S — начало светящейся полосы: стекло дисплея начинается за
        концом стекла с зазором _GAP; D — конец), устье и линза в нём (короче устья с краёв на shrink)."""
        A = np.array([lid + P["C_Y"] + dY, P["C_Z"]])
        out = {"A": A}
        for k, s, L in (("1", 1, L1), ("2", -1, L2)):
            a, d = rad(P[f"G{k}_A"]), rad(P[f"D{k}_A"])
            out["g" + k] = np.array([math.sin(a), s * math.cos(a)])
            out["E" + k] = A + L * out["g" + k]
            out["d" + k] = np.array([math.sin(d), s * math.cos(d)])
            gap = (gaps or {}).get(k, P.get(f"D{k}_GAP", 0.3))
            out["S" + k] = out["E" + k] + (max(0.0, (sb.XLength - P[f"D{k}_L"]) / 2) + gap) * out["d" + k]
            out["S" + k] = out["S" + k] + [P.get(f"D{k}_Y", 0), 0]   # дисплей сдвинут к глазу (_Y, как на странице)
            out["D" + k] = out["S" + k] + P[f"D{k}_L"] * out["d" + k]
        m = unit(out["E1"] - out["E2"])
        n = toward_eye(m)
        off = P.get("LENS_OFF", 1.5)
        out.update(m=m, n=n, F1=out["E1"] + n * off - m * shrink[0], F2=out["E2"] + n * off + m * shrink[1])
        return out

    # контур ободка (u, z) — по нему держатель; края по высоте
    cpts = np.array([(p.x, p.z) for p in G["contour"]().discretize(Distance=0.5)])
    zg = np.arange(-45, 45.01, 0.25)

    def edge_at(z):
        cr = [u0_ + (u1_ - u0_) * (z - z0_) / (z1_ - z0_) for (u0_, z0_), (u1_, z1_) in zip(cpts, np.roll(cpts, -1, 0))
              if min(z0_, z1_) <= z <= max(z0_, z1_) and z0_ != z1_]
        return (min(cr), max(cr)) if cr else (np.nan, np.nan)

    EDGE = np.array([edge_at(z) for z in zg])
    zi = lambda z: np.clip(np.round((np.asarray(z) + 45) / 0.25).astype(int), 0, len(zg) - 1)

    def frame_free(Q):
        """Точка не в оправе, не в линзе очков, не в носоупоре (с зазором CLEAR)."""
        Q = L2G(np.asarray(Q, float).reshape(-1, 3))
        x, y, z = Q.T
        xz = np.c_[x, z]
        good = np.where(opening.contains_points(xz), y >= lens_back(x, z) + CLEAR,
                        np.where(outline.contains_points(xz), y >= back(x, z) + CLEAR, True))
        return good & (~pad.contains_points(xz) | (y >= fit["pad_back"] + CLEAR))

    # где кончается оправа по глубине в каждой точке контура (u, z) — для толщины держателя у виска
    ug, zg2, ys_ = np.arange(0, G["RIM_W"] + 0.01, 1.0), np.arange(-40, 40.01, 1.0), np.arange(lid - 4, lid + 16, 0.25)
    free = frame_free(np.array([[u, y, z] for u in ug for z in zg2 for y in ys_])).reshape(len(ug), len(zg2), len(ys_))
    FB = np.where(free.any(2), ys_[free.argmax(2)], np.inf)
    in_contour = (ug[:, None] >= EDGE[zi(zg2), 0][None, :]) & (ug[:, None] <= EDGE[zi(zg2), 1][None, :])

    def profile(yz):
        """Задняя (к глазу) поверхность держателя: выпуклая оболочка деталей с отступом WALL — ровные плоскости, без волн.
        Возвращает (z, y) по возрастанию z; за краями — как на краю."""
        ang = np.linspace(0, 2 * np.pi, 16, endpoint=False)
        pts = (yz[:, None, :] + WALL * np.stack([np.cos(ang), np.sin(ang)], 1)[None]).reshape(-1, 2)
        hull = []
        for p in sorted(zip(pts[:, 1], pts[:, 0])):          # (z, y), верхняя по y оболочка
            while len(hull) >= 2 and (hull[-1][0] - hull[-2][0]) * (p[1] - hull[-2][1]) - (hull[-1][1] - hull[-2][1]) * (p[0] - hull[-2][0]) >= 0:
                hull.pop()
            hull.append(p)
        return np.array(hull).T

    def side_limit(hz, hy):
        """У виска держатель — пока он не тоньше MIN_T от задней стороны оправы до своей задней поверхности."""
        thin = (np.interp(zg2, hz, hy)[None, :] - FB < MIN_T) & in_contour
        bad = np.nonzero(thin.any(1) & (ug > G["RIM_W"] / 2))[0]
        return float(ug[bad[0]] - 1.0) if len(bad) else float(ug[-1])

    def nose_shift(hz, hy):
        """Кромка у носа: на глубине y отступает от края ободка на α + β·(y − y_оправы) — ровный скос. Подбирается так,
        чтобы держатель не касался лица и носоупоров, а спереди (где стёкла) был как можно ближе к носу. None — касается не у носа."""
        zz = np.arange(-45, 45.01, 0.5)
        env = np.interp(zz, hz, hy)
        e = EDGE[zi(zz)]
        inside = ~np.isnan(e[:, 0])
        pts = np.concatenate([np.array([[u, y, z] for u in np.arange(a_, b_ + 0.01, 1.0) for y in np.linspace(lid + 1, ev, 5)])
                              for z, ev, (a_, b_) in zip(zz[inside], env[inside], e[inside])])
        bad = ~ok_holder(pts)
        if not bad.any():
            return 0.0, 0.0
        rel, dep = pts[bad, 0] - EDGE[zi(pts[bad, 2]), 0], pts[bad, 1] - lid
        best_ = min(((max(0.0, float((rel - beta * dep).max()) + 1.5), beta) for beta in (0.0, 0.25, 0.5, 0.75, 1.0)),
                    key=lambda ab: ab[0] + ab[1] * 4.0)          # стёкла — около 4 мм за оправой
        return None if best_[0] > NOSE_MAX else best_

    def nose_profile(hz, hy):
        """Кромка у носа по высоте: на каждой высоте — отступ от края ободка, чтобы держатель не касался лица и носоупоров (+1.5 мм);
        там, где им не мешает, — 0 (держатель до края ободка). Сглажено, без ступенек. Возвращает (z, отступ)."""
        zz = np.arange(-45, 45.01, 0.5)
        env = np.interp(zz, hz, hy)
        need = np.zeros(len(zz))
        for i, (z, ev) in enumerate(zip(zz, env)):
            a_, b_ = EDGE[zi(z)]
            if np.isnan(a_):
                continue
            pts = np.array([[u, y, z] for u in np.arange(a_, b_ + 0.01, 1.0) for y in np.linspace(lid + 1, ev, 5)])
            rel = pts[~ok_holder(pts), 0] - a_
            rel = rel[rel <= NOSE_MAX]   # дальше от носа — не носоупор и не нос
            need[i] = float(rel.max()) + 1.5 if len(rel) else 0.0
        return zz, need

    def span(yz, s, u_side):
        """Где внутри стенок держателя все точки разреза yz: кромка у носа на их глубине — по скосу s, у виска — u_side."""
        e = EDGE[zi(yz[:, 1])]
        if np.isnan(e).any():
            return None
        return (e[:, 0] + s[0] + s[1] * (yz[:, 0] - lid)).max() + WALL, min(e[:, 1].min(), u_side) - WALL

    # если не влезает никак — очки отодвигаются от носа подкладкой на носоупоры (по 0.5 мм)
    free = P.get("FREE")   # без оправы и держателя: детали как заданы (самая большая картинка) — посмотреть, где не влезает
    beyond = P.get("BEYOND")   # можно за край оправы: детали как заданы, держатель — по контуру ободка, раздутому под детали
    glue = P.get("GLUE")   # держатель-рамка: дисплеи и линза клеятся снаружи (со стороны глаза), стёкла «V» — спереди на уступы
    assert not glue or (beyond and P.get("EDGE")), "GLUE — только вместе с BEYOND и EDGE"
    edge, edge_nose = None, {}   # EDGE: стёкла и линза — формы из расчёта страницы (края по проёму линзы очков, линза из диска) — CAD как страница
    if P.get("EDGE"):
        edge = json.load(open(os.path.join(HERE, "build", "module2_edges.json")))
        same = all(abs(P.get(k, 0) - v) < 1e-6 if isinstance(v, (int, float)) else P.get(k) == v for k, v in edge["params"].items())
        assert same and set(edge["params"]) >= set(P), \
            "build/module2_edges.json — от другого module2.json: node optics/export_edges.js module2.json build/module2_edges.json"
    for shim in ([] if free or beyond else np.arange(P.get("FIT_SHIM", 0), 3.01, 0.5)):
        P["FIT_SHIM"] = round(float(shim), 2)
        to_glasses, Fw, dense, face, cornea = place(P)
        best, why = None, {}
        count = lambda k: why.__setitem__(k, why.get(k, 0) + 1)
        fixed = P.get("FIXED")  # «как есть»: отступ и длины стёкол не подбирать (после подбора углов по фокусу)
        for dY in ([0.0] if fixed else np.arange(0, 8.01, 0.5)):
            for L1 in ([P["G1_L"]] if fixed else np.arange(P["G1_L"], 7.9, -1.0)):
                for L2 in ([P["G2_L"]] if fixed else np.arange(P["G2_L"], 7.9, -1.0)):
                    sec = section(dY, L1, L2)
                    n = sec["n"]
                    bands = {"G" + k: band(sec["A"], sec["E" + k], toward_eye(sec["g" + k]), GLASS_PLATE) for k in "12"}
                    bands["F"] = band(sec["F1"] - n * FRESNEL_T / 2, sec["F2"] - n * FRESNEL_T / 2, n, FRESNEL_T)
                    mats0 = [display_matrix(sec["S" + k], sec["d" + k], u0, P[f"D{k}_L"]) for k in "12"]
                    boxes = [apply(m, rigid) for m in mats0]
                    hz, hy = profile(np.vstack([bx[:, 1:] for bx in boxes] + list(bands.values())))
                    s = nose_shift(hz, hy)
                    if s is None:
                        count("держатель упирается в лицо не у носа (бровь или щека)")
                        continue
                    u_side = side_limit(hz, hy)
                    spans = {}
                    for key, yz in bands.items():   # стёкла и линза: от стенки до стенки на своей высоте, по месту без касаний
                        sp = span(yz, s, u_side)
                        r = sp and run_with(columns(yz), us, (sp[0] + sp[1]) / 2)
                        if not r:
                            break
                        spans[key] = (max(sp[0], r[0] + SLOT), min(sp[1], r[1] - SLOT))
                        if spans[key][1] - spans[key][0] < 10:
                            break
                    else:
                        area = sum((spans["G" + k][1] - spans["G" + k][0]) * L for k, L in (("1", L1), ("2", L2)))
                        if best is not None and area <= best["area"] + 1e-6:
                            continue
                        placed = []
                        for k, bx in zip("12", boxes):   # дисплеи — каждый по месту, ближе к середине своего места
                            sp, need = span(bx[:, 1:], s, u_side), sb.YLength + 2 * POCKET
                            if sp is None or sp[1] - sp[0] < need:
                                count(f"дисплей {k} не помещается по ширине")
                                break
                            mid = u0 + P.get(f"D{k}_U", 0) if fixed else (sp[0] + sp[1]) / 2   # «как есть» — где задано, иначе посередине
                            cand = np.r_[mid, np.arange(sp[0] + need / 2, sp[1] - need / 2 + 0.01, 1.0)]
                            for uc in sorted(cand[(cand >= sp[0] + need / 2 - 1e-6) & (cand <= sp[1] - need / 2 + 1e-6)], key=lambda v: abs(v - mid)):
                                m = display_matrix(sec["S" + k], sec["d" + k], uc, P[f"D{k}_L"])
                                if ok(apply(m, grid)).all() and display_clear(m):
                                    placed.append((uc, m))
                                    break
                            else:
                                count(f"дисплей {k} задевает оправу или лицо")
                                break
                        if len(placed) == 2:
                            best = dict(area=area, dY=dY, L1=L1, L2=L2, sec=sec, spans=spans, placed=placed, hz=hz, hy=hy, s=s, u_side=u_side)
                        continue
                    count("стёкла или линза не помещаются")
        if best:
            break
    if free or beyond:
        to_glasses, Fw, dense, face, cornea = place(P)
        sec = section(0.0, P["G1_L"], P["G2_L"])
        sp_ = {f"G{k}": (u0 + P.get(f"G{k}_U", 0) - P[f"G{k}_W"] / 2 + SLOT, u0 + P.get(f"G{k}_U", 0) + P[f"G{k}_W"] / 2 - SLOT) for k in "12"}
        mid_ = sum(sp_[f"G{k}"][0] + sp_[f"G{k}"][1] for k in "12") / 4 + P.get("LENS_U", 0)
        sp_["F"] = (mid_ - P["LENS_W"] / 2 + SLOT, mid_ + P["LENS_W"] / 2 - SLOT)
        if edge:   # пролёты по u — от крайних точек форм (стёкла с косыми краями, линза из диска)
            for k, pl in zip("12", edge["plates"]):
                sp_["G" + k] = (min(pl["lo"]) + SLOT, max(pl["hi"]) - SLOT)
            sp_["F"] = (min(q[0] for q in edge["lens"]) + SLOT, max(q[0] for q in edge["lens"]) - SLOT)
        placed_ = [(u0 + P.get(f"D{k}_U", 0), None) for k in "12"]
        best = dict(area=0, dY=0.0, L1=P["G1_L"], L2=P["G2_L"], sec=sec, spans=sp_, placed=placed_, s=(0.0, 0.0), u_side=G["RIM_W"])
    assert best, "не влезает ни при каком отступе до 8 мм, укорачивании стёкол и подкладке до 3 мм; причины: " + \
        "; ".join(f"{k} — {v}" for k, v in sorted(why.items(), key=lambda kv: -kv[1]))
    b, s, u_side = best, best["s"], best["u_side"]
    sp = b["spans"]

    # тела в осях окуляра (u, y, z), потом — в оси очков
    def slab(p0, p1, normal, thick, ua, ub):
        pts = [V(ua, *p0), V(ub, *p0), V(ub, *p1), V(ua, *p1)]
        return Part.Face(Part.makePolygon(pts + pts[:1])).extrude(V(0, *(normal * thick)))

    def trapezoid(p0, p1, normal, thick, lo, hi):
        """Плоская деталь от p0 до p1 (разрез y, z) с косыми краями: по u от lo[0] до hi[0] у p0, от lo[1] до hi[1] у p1."""
        pts = [V(lo[0], *p0), V(hi[0], *p0), V(hi[1], *p1), V(lo[1], *p1)]
        return Part.Face(Part.makePolygon(pts + pts[:1])).extrude(V(0, *(normal * thick)))

    def lens_face(sec, off=0.0):
        """Контур линзы из расчёта (EDGE) в её средней плоскости (через F1–F2), отступ внутрь off."""
        n3, o = np.array([0, *sec["n"]]), np.array([0, *sec["F1"]])
        pts = [np.array(q) - n3 * np.dot(np.array(q) - o, n3) for q in edge["lens"]]
        f = Part.Face(Part.makePolygon([V(*q) for q in pts + pts[:1]]))
        return f.makeOffset2D(-off) if off else f

    def hull2d(pts):
        pts = sorted(map(tuple, np.round(pts, 6)))
        cr = lambda o, a_, b_: (a_[0] - o[0]) * (b_[1] - o[1]) - (a_[1] - o[1]) * (b_[0] - o[0])
        lo_, up_ = [], []
        for p_ in pts:
            while len(lo_) >= 2 and cr(lo_[-2], lo_[-1], p_) <= 0:
                lo_.pop()
            lo_.append(p_)
        for p_ in reversed(pts):
            while len(up_) >= 2 and cr(up_[-2], up_[-1], p_) <= 0:
                up_.pop()
            up_.append(p_)
        return lo_[:-1] + up_[:-1]

    def channel(yz, ua, ub, ahead=40):
        """Сквозной паз для вставки спереди: сечение детали (y, z) и оно же на 40 мм ближе к линзе очков — выпуклая оболочка;
        по ширине ua..ub. Деталь входит спереди и ложится на держатель за ней — карманов нет. ahead=0 — закрытый карман."""
        h = hull2d(np.vstack([yz, yz + [-ahead, 0]]))
        pts = [V(ua, y, z) for y, z in h]
        return Part.Face(Part.makePolygon(pts + pts[:1])).extrude(V(ub - ua, 0, 0))

    # детали без касаний друг с другом: дисплей отодвигается от конца стекла (зазор _GAP), линза укорачивается с краёв
    gaps, shrink = {k: P.get(f"D{k}_GAP", 0.3) for k in "12"}, ([-6.0, -6.0] if glue else [1.0, 1.0])   # GLUE: линза за концы стёкол — до дисплеев
    for _ in range(40):
        sec = section(b["dY"], b["L1"], b["L2"], gaps, shrink)
        m_, n = sec["m"], sec["n"]
        mats = [display_matrix(sec["S" + k], sec["d" + k], b["placed"][i][0], P[f"D{k}_L"]) for i, k in enumerate("12")]
        parts = {}
        for i, k in enumerate("12"):
            lo, hi = sp["G" + k]
            parts[f"Glass_{k}_R"] = (trapezoid(sec["A"], sec["E" + k], toward_eye(sec["g" + k]), GLASS_PLATE, edge["plates"][i]["lo"], edge["plates"][i]["hi"])
                                     if edge else slab(sec["A"], sec["E" + k], toward_eye(sec["g" + k]), GLASS_PLATE, lo - SLOT, hi + SLOT))
            d = oled.copy()
            d.transformShape(mats[i])
            parts[f"Display_{k}_R"] = d
        loF, hiF = sp["F"]
        parts["Fresnel_R"] = slab(sec["F1"] - n * FRESNEL_T / 2, sec["F2"] - n * FRESNEL_T / 2, n, FRESNEL_T, loF - SLOT, hiF + SLOT)
        if glue:   # диск Френеля (круг вокруг оптического центра) в полосе F1–F2; концы стёкол «V» сошлифованы по передней плоскости линзы
            n3 = np.array([0, *n])
            disc = Part.makeCylinder(P["LENS_DISC"] / 2, FRESNEL_T + 2, V(*(np.array(edge["lens_center"]) - n3 * (FRESNEL_T / 2 + 1))), V(*n3))
            u_lt = max(max(p_["hi"]) for p_ in edge["plates"]) + LEDGE   # у виска — до стенки за стёклами + полоса под клей
            parts["Fresnel_R"] = (disc.common(slab(sec["F1"] - n * FRESNEL_T / 2, sec["F2"] - n * FRESNEL_T / 2, n, FRESNEL_T, loF - 10, hiF + 10))
                                  .cut(Part.makeBox(60, 200, 120, V(u_lt, -100, -60))))
            aft = slab(sec["F1"] - n * (FRESNEL_T / 2 + 0.05) + m_ * 40, sec["F2"] - n * (FRESNEL_T / 2 + 0.05) - m_ * 40, n, 40, -30, 120)   # 0.05 — не касаться
            w_ = unit(sec["g1"] + sec["g2"])
            p_ = np.array([-w_[1], w_[0]]) * (1 if np.dot([-w_[1], w_[0]], sec["g2"]) > 0 else -1)   # в сторону стекла 2
            miter = {"1": slab(sec["A"] - w_ * 40, sec["A"] + w_ * 40, p_ + 0.0, 40, -30, 120),
                     "2": slab(sec["A"] - w_ * 40, sec["A"] + w_ * 40, -p_, 40, -30, 120)}
            for k in "12":
                parts[f"Glass_{k}_R"] = parts[f"Glass_{k}_R"].cut(aft).cut(miter[k])
        elif edge:   # из диска по контуру расчёта; укорачивается с концов устья так же (shrink), если касается стёкол или дисплеев
            parts["Fresnel_R"] = (lens_face(sec).translate(V(0, *(-n * FRESNEL_T / 2))).extrude(V(0, *(n * FRESNEL_T)))
                                  .common(slab(sec["F1"] - n * FRESNEL_T, sec["F2"] - n * FRESNEL_T, n, 2 * FRESNEL_T, loF - 10, hiF + 10)))
        moved = False
        for i, k in enumerate("12"):
            if parts[f"Display_{k}_R"].common(parts[f"Glass_{k}_R"]).Volume > 1e-3:
                gaps[k] += 0.25
                moved = True
            if parts[f"Display_{k}_R"].common(parts["Fresnel_R"]).Volume > 1e-3 or parts[f"Glass_{k}_R"].common(parts["Fresnel_R"]).Volume > 1e-3:
                shrink[i] += 0.25
                moved = True
        if not moved:
            break
    print(f"module2.py: подкладка на носоупоры {P['FIT_SHIM']:g} мм; отступ модуля к глазу {b['dY']:+.1f} мм; "
          f"стекло 1 {b['L1']:.1f} × {sp['G1'][1] - sp['G1'][0]:.1f} мм, стекло 2 {b['L2']:.1f} × {sp['G2'][1] - sp['G2'][0]:.1f} мм "
          f"(было по {P['G1_L']} / {P['G2_L']} в длину); линза шириной {sp['F'][1] - sp['F'][0]:.1f} мм; скос у носа: спереди {s[0]:.1f} мм, "
          f"{s[1]:.2f} мм на мм вглубь; у виска до u = {u_side:.1f}; зазоры дисплеев {gaps['1']:.2f} / {gaps['2']:.2f} мм, линза короче устья на "
          f"{shrink[0]:.2f} / {shrink[1]:.2f} мм")

    # разрез «где можно ставить детали» на ширине дисплеев (с запасом от лица под стенку держателя) — для подбора углов
    # для каждого дисплея — на его месте по ширине; для стёкол и линзы — по середине стёкол (только при подгонке к оправе)
    if not free:
        ygr, zgr = np.arange(-2, 30.01, 0.25), np.arange(-30, 30.01, 0.25)
        yz = np.array([[y, z] for y in ygr for z in zgr])
        e = EDGE[zi(yz[:, 1])]
        half = sb.YLength / 2 + POCKET
        masks = {}
        okm = ok_out if beyond else ok
        wide = np.linspace(min(v[0] for v in sp.values()) - SLOT, max(v[1] for v in sp.values()) + SLOT, 11)   # стёкла и линза по всей ширине
        for key, uc in (("mask1", b["placed"][0][0]), ("mask2", b["placed"][1][0]), ("maskP", (sp["G1"][0] + sp["G1"][1]) / 2)):
            allowed = np.ones(len(yz), bool)
            for u in (np.linspace(uc - half, uc + half, 5) if key != "maskP" else (wide if beyond else (uc,))):
                allowed &= okm(np.c_[np.full(len(yz), u), yz], FACE_CLEAR + 1.0 + WALL)
            if key != "maskP" and not beyond:   # контур держателя вмещает дисплей вместе со стенками, скосом у носа и срезом у виска
                allowed &= (e[:, 0] + s[0] + s[1] * (yz[:, 0] - lid) + WALL <= uc - half) & (np.minimum(e[:, 1], u_side) - WALL >= uc + half)
            masks[key] = "".join("1" if a else "0" for a in allowed)
        if beyond:   # и для каждой детали — по её ширине (стёкла и линза разной ширины и сдвинуты от носа)
            for key, (lo_, hi_) in (("maskG1", sp["G1"]), ("maskG2", sp["G2"]), ("maskF", sp["F"])):
                allowed = np.ones(len(yz), bool)
                for u in np.linspace(lo_ - SLOT, hi_ + SLOT, 9):
                    allowed &= ok_out(np.c_[np.full(len(yz), u), yz], FACE_CLEAR + 1.0 + WALL)
                masks[key] = "".join("1" if a else "0" for a in allowed)
        with open(os.path.join(HERE, "build", "module2_allowed.json"), "w") as f:
            json.dump({"y0": -2, "z0": -30, "step": 0.25, "ny": len(ygr), "nz": len(zgr), **masks}, f)

    if not free:
        # держатель: по контуру ободка; со стороны глаза — ровные плоскости вдоль деталей; у носа — ровный скос; у виска — ровный срез
        sec_pts = [np.vstack([apply(mm, rigid)[:, 1:] for mm in mats])] + [
            band(sec["A"], sec["E" + k], toward_eye(sec["g" + k]), GLASS_PLATE) for k in "12"] + [
            band(sec["F1"] - n * FRESNEL_T / 2, sec["F2"] - n * FRESNEL_T / 2, n, FRESNEL_T)]
        hz, hy = profile(np.vstack(sec_pts))
        rim = lambda off=0.0: G["contour"](off)
        if beyond:   # контур — ободок и детали с запасом под стенку: выпуклая оболочка (гладко, без «коробки» под дисплеи)
            ring = WALL + POCKET + 0.5
            ang = np.linspace(0, 2 * np.pi, 16, endpoint=False)
            own = ([apply(mm, rigid)[:, [0, 2]] for mm in mats] if glue else   # GLUE: шлейф открыт — контур только под стекло дисплея
                   [np.array([tuple(v.Point) for v in parts[f"Display_{k}_R"].Vertexes])[:, [0, 2]] for k in "12"])   # дисплей целиком, со шлейфом
            for i, k in enumerate("12"):
                lo, hi = sp["G" + k]
                own.append(np.array([[pl["lo"][0], sec["A"][1]], [pl["hi"][0], sec["A"][1]], [pl["hi"][1], sec["E" + k][1]], [pl["lo"][1], sec["E" + k][1]]])
                           if edge and (pl := edge["plates"][i]) else np.array([[u, z] for u in (lo - SLOT, hi + SLOT) for z in (sec["A"][1], sec["E" + k][1])]))
            own.append(np.array([[q[0], q[2]] for q in edge["lens"]]) if edge else np.array([[u, z] for u in (loF - SLOT, hiF + SLOT) for z in (sec["F1"][1], sec["F2"][1])]))
            own = (np.vstack(own)[:, None, :] + ring * np.stack([np.cos(ang), np.sin(ang)], 1)[None]).reshape(-1, 2)
            hp = hull2d(np.vstack([cpts, own]))
            cpts = np.array(hp)
            EDGE[:] = np.array([edge_at(z) for z in zg])
            in_contour[:] = (ug[:, None] >= EDGE[zi(zg2), 0][None, :]) & (ug[:, None] <= EDGE[zi(zg2), 1][None, :])
            s = nose_shift(hz, hy) or (NOSE_MAX, 0.0)
            if glue:   # кромка у носа — одна прямая (вид спереди): ближайшая к носу, при которой держатель не касается носоупоров и лица
                nz_, nprof = nose_profile(hz, hy)
                need_z, req = nz_[nprof > 0.05], (EDGE[zi(nz_), 0] + nprof)[nprof > 0.05]
                zr = np.arange(cpts[:, 1].min(), cpts[:, 1].max(), 0.5)
                zr = zr[~np.isnan(EDGE[zi(zr), 0])]   # где у контура есть край (иначе сумма — NaN и выбор ломается)
                best_l = None
                for bl in np.arange(-1.5, 1.501, 0.01):   # u = al + bl·z не ближе к носу ни одной нужной точки; меньше всего срезать
                    al = float((req - bl * need_z).max()) if len(req) else -50.0
                    cost = float(np.maximum(0, al + bl * zr - EDGE[zi(zr), 0]).sum())
                    if best_l is None or cost < best_l[0]:
                        best_l = (cost, al, bl)
                _, al, bl = best_l
                al -= NOSE_MORE
                s = (0.0, 0.0)
                print(f"  кромка у носа — прямая u = {al:.1f} {bl:+.2f}·z (носоупоры и лицо — на z {need_z.min():.0f}…{need_z.max():.0f})")
            s_at = (lambda z: al + bl * z - float(EDGE[zi(z), 0])) if glue else (lambda z: s[0])
            u_side = max(side_limit(hz, hy), max(v[1] for v in sp.values()) + SLOT + WALL,   # держатель — не короче деталей
                         max(float(apply(mm, rigid)[:, 0].max()) for mm in mats) + POCKET + WALL if glue else
                         max(parts[f"Display_{k}_R"].BoundBox.XMax for k in "12") + POCKET + WALL)
            uf = np.arange(u0 - 40, u0 + 40.01, 0.25)
            for k in ("" if edge else "12"):   # стёкла — от стенки до стенки держателя, насколько пускают оправа и линза очков (место и углы те же)
                yz = band(sec["A"], sec["E" + k], toward_eye(sec["g" + k]), GLASS_PLATE)
                inner = span(yz, s, u_side)
                r = run_with(ok_out(np.concatenate([np.c_[np.full(len(yz), u), yz] for u in uf])).reshape(len(uf), len(yz)).all(1), uf, sum(sp["G" + k]) / 2)
                sp["G" + k] = (max(inner[0], r[0] + SLOT), min(inner[1], r[1] - SLOT))
                parts[f"Glass_{k}_R"] = slab(sec["A"], sec["E" + k], toward_eye(sec["g" + k]), GLASS_PLATE, sp["G" + k][0] - SLOT, sp["G" + k][1] + SLOT)
                print(f"  стекло {k}: {sp['G' + k][1] - sp['G' + k][0] + 2 * SLOT:.1f} мм (u {sp['G' + k][0] - SLOT:.1f}…{sp['G' + k][1] + SLOT:.1f}); "
                      f"внутри стенок {inner[0]:.1f}…{inner[1]:.1f}, без касания оправы и линзы {r[0]:.1f}…{r[1]:.1f}")
            if edge:   # у носа стёкла и линза — до стенки держателя (+SLOT в неё): дальше её скоса (носоупоры) они торчали бы
                nose_u = (lambda z: float(EDGE[zi(z), 0] + s_at(z) + WALL + POCKET)) if glue else (lambda z: float(EDGE[zi(z), 0] + s_at(z) + WALL - SLOT))
                fz = (float(sec["F2"][1]), float(sec["F1"][1]))
                fnose = [float(EDGE[zi(z), 0] + s_at(z) + 0.5) if glue else nose_u(z) for z in fz]   # GLUE: линза — до наружной кромки
                kf = (fnose[1] - fnose[0]) / (fz[1] - fz[0])   # линза — прямой рез через эти точки (вид спереди), продлённый за её концы
                knife = lambda du=0.0: Part.Face(Part.makePolygon([V(u + du, -40, z) for u, z in (lambda q: q + q[:1])(
                    [(-20, fz[0] - 30), (fnose[0] - 30 * kf, fz[0] - 30), (fnose[1] + 30 * kf, fz[1] + 30), (-20, fz[1] + 30)])])).extrude(V(0, 100, 0))
                parts["Fresnel_R"] = parts["Fresnel_R"].cut(knife())
                loF = float(parts["Fresnel_R"].BoundBox.XMin) + SLOT
                hiF = min(hiF, float(parts["Fresnel_R"].BoundBox.XMax) - SLOT)   # GLUE: у виска обрезана
                sp["F"] = (loF, hiF)
                # GLUE: дальний конец стекла у носа — не дальше края линзы на его высоте (+0.3): со стороны глаза его не видно
                lens_nose = lambda z: float(parts["Fresnel_R"].common(Part.makeBox(200, 200, 0.2, V(-50, -50, z - 0.1))).BoundBox.XMin) + 0.3
                tip = max(edge["plates"][0]["lo"][0], nose_u(sec["A"][1]))
                nose = [tip] + [max(edge["plates"][i]["lo"][1], nose_u(sec["E" + k][1]), lens_nose(sec["E" + k][1]) if glue else -1e9)
                                for i, k in enumerate("12")]
                if glue:   # концы стёкол — по прямой стенки (параллельно кромке), если проём линзы очков не требует дальше
                    nose = [tip] + [max(nose[i + 1], tip + bl * (sec["E" + k][1] - sec["A"][1])) for i, k in enumerate("12")]
                for i, k in enumerate("12"):
                    edge["plates"][i]["lo"] = [tip, nose[i + 1]]
                    parts[f"Glass_{k}_R"] = trapezoid(sec["A"], sec["E" + k], toward_eye(sec["g" + k]), GLASS_PLATE, edge["plates"][i]["lo"], edge["plates"][i]["hi"])
                    if glue:   # концы стёкол сошлифованы по плоскости линзы, у острия — стык «на ус» (как в подборе выше)
                        parts[f"Glass_{k}_R"] = parts[f"Glass_{k}_R"].cut(aft).cut(miter[k])
                    sp["G" + k] = (min(edge["plates"][i]["lo"]) + SLOT, sp["G" + k][1])
                edge_nose.update(EDGE_NOSE=[round(v, 2) for v in nose], EDGE_NOSE_F=[round(v, 2) for v in fnose])
                print(f"  у носа — до стенки держателя: стёкла от u {nose[0]:.1f} у острия, {nose[1]:.1f} / {nose[2]:.1f} у концов; линза от u {fnose[0]:.1f}…{fnose[1]:.1f}")
            poly_face = Part.Face(Part.makePolygon([V(u, 0, z) for u, z in hp + hp[:1]]))
            rim = lambda off=0.0: poly_face.makeOffset2D(off).OuterWire if off else poly_face.OuterWire
            print(f"  контур держателя: до {max(0.0, -cpts[:, 1].min() - 25):.1f} / {max(0.0, cpts[:, 1].max() - 25):.1f} мм ниже / выше z ±25; "
                  f"скос у носа {s[0]:.1f} мм + {s[1]:.2f} мм/мм; у виска до u = {u_side:.1f}")
        y0, ytop = lid - G["FRONT_FILL"] - 0.5, float(hy.max()) + 1
        keep = (hz > -45) & (hz < 45)
        prof = [(y0, 45), (y0, -45), (float(hy[keep][0]), -45)] + [(y, z) for z, y in zip(hz[keep], hy[keep])] + [(float(hy[keep][-1]), 45)]
        profile_solid = Part.Face(Part.makePolygon([V(-10, y, z) for y, z in prof + prof[:1]])).extrude(V(G["RIM_W"] + 20, 0, 0))
        zc0, zc1 = cpts[:, 1].min() + 0.5, cpts[:, 1].max() - 0.5

        def nose_cutter(grow=0.0):
            """Всё со стороны носа от кромки: край ободка, сдвинутый к виску на s(y) + grow — ровный скос по глубине."""
            zs = np.array([zc0, zc1]) if glue else np.linspace(zc0, zc1, 31)   # GLUE: кромка — прямая, хватит двух точек (одна грань)
            wires = []
            for y in (y0 - 2, ytop + 2):
                sh = (lambda z: s_at(z) + grow) if glue else (lambda z, sh_=s[0] + s[1] * (y - lid) + grow: sh_)
                pts = [V(-20, y, -45), V(EDGE[zi(zs[0]), 0] + sh(zs[0]), y, -45)] + [V(EDGE[zi(z), 0] + sh(z), y, z) for z in zs] + \
                      [V(EDGE[zi(zs[-1]), 0] + sh(zs[-1]), y, 45), V(-20, y, 45)]
                wires.append(Part.makePolygon(pts + pts[:1]))
            return Part.makeLoft(wires, True, True)

        side = lambda du=0.0: Part.makeBox(60, 100, 120, V(u_side + du, -40, -60))
        cut_nose = nose_cutter()
        if glue:
            # Рамка по контуру ободка, спереди открыта. Спинка к глазу — грани ровно по передним сторонам дисплеев и линзы (они клеятся
            # снаружи и закрывают держатель), в гранях окна; между окнами — перемычки, на их уступ ложатся дальние края стёкол «V».
            # Стёкла вставляются спереди: у носа — уступ в стенке, у виска — торцом к стенке; за ней к виску — пустой отсек.
            bord = {k: max(0.0, (sb.XLength - P[f"D{k}_L"]) / 2) for k in "12"}   # тёмная кромка стекла дисплея вдоль разреза — полоса под клей
            g1a, g1b = sec["S1"] - sec["d1"] * bord["1"], sec["D1"] + sec["d1"] * bord["1"]
            g2a, g2b = sec["S2"] - sec["d2"] * bord["2"], sec["D2"] + sec["d2"] * bord["2"]
            f1, f2 = sec["F1"] - n * FRESNEL_T / 2, sec["F2"] - n * FRESNEL_T / 2
            back = [g1b + sec["d1"] * 15, g1b, g1a, f1, f2, g2a, g2b, g2b + sec["d2"] * 15]   # линза — до дисплеев, реек нет
            ytop = max(p_[0] for p_ in back) + 1
            sect = lambda pts, yf: Part.Face(Part.makePolygon([V(-10, y, z) for y, z in [(yf, pts[0][1])] + [tuple(p_) for p_ in pts] + [(yf, pts[-1][1]), (yf, pts[0][1])]])).extrude(V(G["RIM_W"] + 40, 0, 0))
            holder = G["prism"](rim(), y0, ytop - y0 + 2).common(sect(back, y0 - 1)).cut(cut_nose).cut(side())
            assert holder.Volume > 100, "держатель-рамка пустой — сечение спинки: " + " ".join(f"({p_[0]:.1f},{p_[1]:.1f})" for p_ in back)
            far = y0 - 20
            inner = [p_ - np.array([WALL, 0]) for p_ in back]   # спинка толщиной WALL
            wall_u = max(max(p_["hi"]) for p_ in edge["plates"])   # стёкла у виска — торцом к стенке
            cavity = (G["prism"](rim(-WALL), far - 1, ytop - far + 5).cut(nose_cutter(WALL)).cut(side(-WALL)).common(sect(inner, far))
                      .cut(Part.makeBox(60, 200, 120, V(wall_u, -100, -60))))   # дальше к виску — сплошь (без пустого отсека)
            holder = holder.cut(cavity)
            wins = []
            for i, k in enumerate("12"):   # окна под светящуюся часть дисплеев
                ne = toward_eye(sec["d" + k])
                uc = b["placed"][i][0]
                near = sec["S" + k] - sec["d" + k] * (bord[k] + 2.5)   # у ближнего торца — до линзы: там лучи от концов стёкол
                wins.append(slab(near + ne * 0.5, sec["D" + k] + ne * 0.5, -ne, WALL + 1.5, uc - sb.YLength / 2 + SHELF, uc + sb.YLength / 2 - SHELF))
                holder = holder.cut(wins[-1])
            n3 = np.array([0, *n])   # окно линзы — круг диска и полоса устья минус полоса под клей LEDGE, у носа — по срезу
            win = Part.makeCylinder(P["LENS_DISC"] / 2 - LEDGE, WALL + 2, V(*(np.array(edge["lens_center"]) - n3 * (FRESNEL_T / 2 + WALL + 1.5))), V(*n3))
            win = (win.common(slab(f1 - m_ * LEDGE - n * (WALL + 1.5), f2 + m_ * LEDGE - n * (WALL + 1.5), n, WALL + 2, loF - 10, hiF + 10))
                   .cut(knife(LEDGE)).common(Part.makeBox(wall_u + 10, 200, 120, V(-10, -100, -60))))
            holder = holder.cut(win)
            chans = []   # стёкла входят спереди: место стекла, продлённое вперёд (до задней его стороны — уступ); режется после полок и ниш
            for i, k in enumerate("12"):
                pl, nk, g_ = edge["plates"][i], toward_eye(sec["g" + k]), sec["g" + k]
                corners = [(pl[e_][t_], float((pe + nk * off)[1])) for t_, pe in ((0, sec["A"]), (1, sec["E" + k])) for off in (0, GLASS_PLATE) for e_ in ("lo", "hi")]
                quad = hull2d(np.array([(u + du, z + dz) for u, z in corners for du in (-POCKET, POCKET) for dz in (-POCKET, POCKET)]))   # обе стороны стекла
                swept = Part.Face(Part.makePolygon([V(u, far, z) for u, z in quad + quad[:1]])).extrude(V(0, ytop - far + 5, 0))
                b0, b1 = sec["A"] + nk * (GLASS_PLATE + POCKET) - g_ * 40, sec["E" + k] + nk * (GLASS_PLATE + POCKET) + g_ * 5
                front_of = Part.Face(Part.makePolygon([V(-20, *p_) for p_ in (b0, b1, b1 - [60, 0], b0 - [60, 0], b0)])).extrude(V(G["RIM_W"] + 60, 0, 0))
                chans.append(swept.common(front_of).cut(nose_cutter(WALL)).cut(Part.makeBox(60, 200, 120, V(wall_u, -100, -60))))
            # ниши под дисплеи: вокруг стекла дисплея — сплошной пластик высотой NICHE до края держателя (не бровка); место стекла и
            # канавка шлейфа к виску вырезаны: дисплей прижимается и сам встаёт на место
            gr2 = lambda yz, d: np.vstack([yz + [dy, dz] for dy in (-d, d) for dz in (-d, d)])
            dcuts = []   # места дисплеев и канавки шлейфов — вырезаются в самом конце, после всех наращиваний
            for i, k in enumerate("12"):
                d_, ne, uc = sec["d" + k], toward_eye(sec["d" + k]), b["placed"][i][0]
                ga, gb = sec["S" + k] - d_ * bord[k], sec["D" + k] + d_ * bord[k]
                u_n, u_t = uc - sb.YLength / 2 - POCKET, uc + sb.YLength / 2 + POCKET
                blk = slab(ga, gb + d_ * 25, ne, NICHE, -20, G["RIM_W"] + 40)   # до края держателя, и у виска — вокруг шлейфа
                rb_yz = apply(mats[i], rigid)[:, 1:]   # сечение всей модели дисплея (стекло с корпусом)
                seat = channel(gr2(np.vstack([rb_yz, rb_yz + ne * 6]), POCKET + 0.1), u_n, u_t, ahead=0)   # место дисплея и путь сзади
                holder = holder.fuse(blk.common(G["prism"](rim(), y0, 60)).cut(cut_nose).cut(side()))
                # канавка шлейфа к виску — по сечению самого шлейфа (не всего дисплея) и открыта назад к глазу: дисплей ставится сзади
                fl = parts[f"Display_{k}_R"].common(Part.makeBox(80, 200, 200, V(u_t + 0.5, -100, -100)))   # сечение одного шлейфа (без стекла)
                fyz = np.array([[v.Point.y, v.Point.z] for v in fl.Vertexes])
                flexg = channel(gr2(np.vstack([fyz, fyz + ne * 6]), 0.3), u_t, fl.BoundBox.XMax + 0.5, ahead=0)   # за торцом стекла: полочка цела
                dcuts += [seat, flexg]
            # вокруг линзы — сплошь толщиной с линзу, на 4 мм за её концы, до краёв держателя (у виска — упор, где линза обрезана): без
            # впадин в углах у торцов линзы и дисплеев; паз линзы — ровно по её форме (вырезается в конце, как места дисплеев)
            lz = slab(f1 + m_ * 4, f2 - m_ * 4, n, FRESNEL_T, -20, G["RIM_W"] + 40)
            holder = holder.fuse(lz.common(G["prism"](rim(), y0, 60)).cut(cut_nose).cut(side()))
            dcuts += [parts["Fresnel_R"]] + wins
            # полки под стёкла у носа и у виска: под краем стекла GUIDE мм, толщиной GUIDE, вдоль края (косого) — стекло ложится на них
            env = G["prism"](rim(), y0, ytop - y0 + 2).common(sect(back, y0 - 1)).cut(cut_nose).cut(side())
            for i, k in enumerate("12"):
                pl, nk = edge["plates"][i], toward_eye(sec["g" + k])
                p0, p1 = sec["A"] + nk * (GLASS_PLATE + POCKET), sec["E" + k] + nk * (GLASS_PLATE + POCKET)
                for lo_, hi_ in (([v - 3 for v in pl["lo"]], [v + GUIDE for v in pl["lo"]]), ([v - GUIDE for v in pl["hi"]], [v + 3 for v in pl["hi"]])):
                    holder = holder.fuse(trapezoid(p0, p1, nk, GUIDE, lo_, hi_).cut(aft).common(env))
            # внутри «V» у стенки виска, где лучи не идут, — сплошь: между задними сторонами стёкол и плоскостью линзы
            def cross_pt(p0_, d0_, p1_, d1_):
                t_ = np.linalg.solve(np.array([d0_, -d1_]).T, p1_ - p0_)
                return p0_ + d0_ * t_[0]
            nk1, nk2 = toward_eye(sec["g1"]), toward_eye(sec["g2"])
            bp1, bp2 = sec["A"] + nk1 * (GLASS_PLATE + POCKET), sec["A"] + nk2 * (GLASS_PLATE + POCKET)
            fp_ = f1 - n * 0.05
            vtri = [cross_pt(bp1, sec["g1"], bp2, sec["g2"]), cross_pt(bp1, sec["g1"], fp_, m_), cross_pt(bp2, sec["g2"], fp_, m_)]
            vin = Part.Face(Part.makePolygon([V(-20, *p_) for p_ in vtri + vtri[:1]])).extrude(V(G["RIM_W"] + 60, 0, 0))
            ru = edge["rays_u"]
            vfill = vin.common(Part.makeBox(60, 200, 120, V(ru[1] + 0.5, -100, -60)))   # только у виска (у носа видно сквозь окно линзы — убрано)
            holder = holder.fuse(vfill.common(env))
            for c_ in chans + dcuts:
                holder = holder.cut(c_)
            holder = holder.removeSplitter()
            shell, slots, pockets = None, [], []
            parts["Holder_R"] = holder
        else:
            if beyond:   # дисплеи закрыты и у носа: скос не режет стенку вокруг них (проверка лица и носоупоров — ниже, по телу)
                gr = lambda yz, d: np.vstack([yz + [dy, dz] for dy in (-d, d) for dz in (-d, d)])
                for i, k in enumerate("12"):
                    cover = channel(gr(apply(mats[i], rigid)[:, 1:], POCKET + WALL), parts[f"Display_{k}_R"].BoundBox.XMin - POCKET - WALL, u_side, ahead=0)
                    cut_nose = cut_nose.cut(cover)

            holder = G["prism"](rim(), y0, ytop - y0).common(profile_solid).cut(cut_nose).cut(side())
            shell = holder.copy()   # BEYOND: из него — накладка за силуэтом оправы (ниже)
            # ход света: по контуру со стенкой WALL; в разрезе — между дисплеями, стёклами и линзой и дальше к линзе очков
            far = y0 - 20
            poly = [(far, sec["D1"][1]), tuple(sec["D1"]), tuple(sec["S1"]), tuple(sec["E1"]), tuple(sec["F1"] - n * FRESNEL_T / 2),
                    tuple(sec["F2"] - n * FRESNEL_T / 2), tuple(sec["E2"]), tuple(sec["S2"]), tuple(sec["D2"]), (far, sec["D2"][1])]
            cavity = (G["prism"](rim(-WALL), far - 1, ytop - far + 5).cut(nose_cutter(WALL)).cut(side(-WALL))
                      .common(Part.Face(Part.makePolygon([V(-10, y, z) for y, z in poly + poly[:1]])).extrude(V(G["RIM_W"] + 20, 0, 0))))
            if beyond:   # ход света — до концов стёкол (стёкла от стенки до стенки); дальше к виску держатель сплошной, шлейфы в нём
                # стёкла заходят в стенку у виска на SLOT; с формами из расчёта — упираются торцом (паз срезал бы край картинки)
                wall_u = max(max(p_["hi"]) for p_ in edge["plates"]) if edge else max(sp["G1"][1], sp["G2"][1])
                if edge and wall_u < edge["rays_u"][1] + 0.2:
                    print(f"  ВНИМАНИЕ: стенка у виска (u {wall_u:.1f}) у самого хода лучей (до u {edge['rays_u'][1]:.1f})")
                cavity = cavity.cut(Part.makeBox(60, 200, 120, V(wall_u, -100, -60)))
            holder = holder.cut(cavity)
            # пазы для вставки спереди: линза (потом окно к глазу — она лежит на полке), стёкла, дисплеи со шлейфом
            grow = lambda yz, d: np.vstack([yz + [dy, dz] for dy in (-d, d) for dz in (-d, d)])
            fres_yz = np.array([sec["F1"] - n * FRESNEL_T / 2, sec["F2"] - n * FRESNEL_T / 2, sec["F1"] + n * FRESNEL_T / 2, sec["F2"] + n * FRESNEL_T / 2])
            holder = holder.cut(channel(grow(fres_yz, POCKET), loF - SLOT - POCKET, hiF + SLOT + POCKET))
            window = slab(sec["F1"] - m_ * LEDGE, sec["F2"] + m_ * LEDGE, n, 30, loF + LEDGE, hiF - LEDGE)   # окно к глазу; линза лежит на полке LEDGE
            if edge:
                window = lens_face(sec, LEDGE).extrude(V(0, *(n * 30))).common(slab(sec["F1"] - m_ * LEDGE, sec["F2"] + m_ * LEDGE, n, 30, loF - 10, hiF + 10))
                window = window.cut(knife(LEDGE))   # у носа линза срезана по стенке — окно короче её на полку
            holder = holder.cut(window)
            slots, pockets = [], []
            for i, k in enumerate("12"):
                lo, hi = sp["G" + k]
                nk = toward_eye(sec["g" + k])
                plate_yz = np.array([sec["A"], sec["E" + k], sec["A"] + nk * GLASS_PLATE, sec["E" + k] + nk * GLASS_PLATE])
                holder = holder.cut(channel(grow(plate_yz, POCKET), lo - SLOT - POCKET, hi + SLOT + POCKET))
                bb = parts[f"Display_{k}_R"].BoundBox   # дисплей целиком со шлейфом: по сечению жёсткой части, по ширине — вся модель
                rb = apply(mats[i], rigid)
                if beyond:   # шлейф закрыт держателем (карман, без окна наружу); спереди открыт только паз жёсткой части
                    slots.append(channel(grow(rb[:, 1:], POCKET), bb.XMin - POCKET, float(rb[:, 0].max()) + POCKET))
                    pockets.append(channel(grow(rb[:, 1:], POCKET), bb.XMin - POCKET, bb.XMax + POCKET, ahead=0))
                    holder = holder.cut(slots[-1]).cut(pockets[-1])
                else:
                    holder = holder.cut(channel(grow(rb[:, 1:], POCKET), bb.XMin - POCKET, bb.XMax + POCKET))
            parts["Holder_R"] = holder
            for sh in [shell] + slots + pockets:
                sh.transformShape(MAT)
    for name in list(parts):
        parts[name].transformShape(MAT)
    if "Holder_R" in parts:
        holder = parts["Holder_R"].cut(front)   # спереди — точно по задней стороне оправы
        if beyond and not glue:
            # за силуэтом оправы держатель доходит до её передней поверхности — дисплеи и шлейфы закрыты и спереди (накладка);
            # у виска — до шарнира, от него с зазором
            sil = Part.Face(S["wire"](np.array(fit["outline"]))).makeOffset2D(CLEAR).extrude(V(0, 80, 0)).translate(V(0, -20, 0))
            lip = shell.common(front).cut(sil).cut(S["sheet"](S["surface"](fit["front"]), -1)).cut(Part.makeCompound(pockets))
            blk = Part.makeCompound([sl.common(lip) for sl in slots])
            blocked = blk.Volume
            x0, x1, z0, z1, y1 = fit["hinge"]
            holder = holder.fuse(lip).cut(Part.makeBox(x1 - x0 + 2 * CLEAR, y1 + CLEAR + 20, z1 - z0 + 2 * CLEAR, V(x0 - CLEAR, -20, z0 - CLEAR)))
            print(f"  накладка за силуэтом оправы {lip.Volume:.0f} мм³" + (f"; закрывает пазы дисплеев спереди на {blocked:.1f} мм³ (x {blk.BoundBox.XMin:.0f}…{blk.BoundBox.XMax:.0f}, "
                                                                 f"y {blk.BoundBox.YMin:.0f}…{blk.BoundBox.YMax:.0f}, z {blk.BoundBox.ZMin:.0f}…{blk.BoundBox.ZMax:.0f})" if blocked > 0.05 else ""))
        holder = holder.removeSplitter()
        if len(holder.Solids) > 1:
            print("  от держателя отпали куски: " + ", ".join(f"{x.Volume:.2f}" for x in sorted(holder.Solids, key=lambda x: -x.Volume)[1:]) + " мм³")
        parts["Holder_R"] = max(holder.Solids, key=lambda x: x.Volume) if len(holder.Solids) > 1 else holder
    for name in list(parts):
        parts[name[:-1] + "L"] = parts[name].mirror(V(), V(1, 0, 0))
    bad = [nm for nm, sh in parts.items() if not sh.isValid()]
    assert not bad, f"битая геометрия, файл не сохранён: {bad}"
    b["placed"] = [(b["placed"][i][0], mats[i]) for i in range(2)]   # для проверок ниже — уже с зазорами
    clash = [f"{p1} и {p2}" for p1, p2 in (("Glass_1_R", "Glass_2_R"), ("Display_1_R", "Glass_1_R"), ("Display_2_R", "Glass_2_R"), ("Display_1_R", "Fresnel_R"),
             ("Display_2_R", "Fresnel_R"), ("Glass_1_R", "Fresnel_R"), ("Glass_2_R", "Fresnel_R")) if parts[p1].common(parts[p2]).Volume > 1e-3]
    print("  детали друг друга: " + ("касаются " + ", ".join(clash) if clash else "не касаются"))
    if "Holder_R" in parts:
        inside_h = [f"{nm} {parts[nm].common(parts['Holder_R']).Volume:.1f} мм³" for nm in parts if nm.endswith("_R") and nm != "Holder_R"
                    and parts[nm].common(parts["Holder_R"]).Volume > 0.05]
        print("  детали в держатель: " + (", ".join(inside_h) if inside_h else "не заходят"))

    # подобранное — в ключах страницы (линза — в устье)
    mid = {k: (sp["G" + k][0] + sp["G" + k][1]) / 2 for k in "12"}
    fitted = dict(P, C_Y=round(P["C_Y"] + b["dY"], 2), G1_L=round(b["L1"], 2), G2_L=round(b["L2"], 2), LENS_MOUTH=1,
                  LENS_OFF=P.get("LENS_OFF", 1.5), LENS_W=round(hiF - loF, 1), LENS_U=round((loF + hiF) / 2 - (mid["1"] + mid["2"]) / 2, 2))
    for k in "12":
        fitted.update({f"G{k}_W": round(sp["G" + k][1] - sp["G" + k][0], 1), f"G{k}_U": round(mid[k] - u0, 2),
                       f"D{k}_U": round(b["placed"][int(k) - 1][0] - u0, 2), f"D{k}_W": round(sb.YLength, 2), f"D{k}_GAP": round(gaps[k], 2)})
    for k in ("LENS_GAP", "LENS_Z", "LENS_TILT", "LENS_H"):
        fitted.pop(k, None)
    fitted.update(edge_nose)   # срез у носа — страница строит стёкла и линзу так же
    if glue:   # линза за концы устья: снизу, сверху; у виска обрезана
        fitted["LENS_EXT"] = [round(-shrink[1], 2), round(-shrink[0], 2)]
        fitted["EDGE_TEMPLE_F"] = round(u_lt, 2)
    if edge:   # линза из диска: LENS_U на странице — оптический центр (не середина куска)
        fitted["LENS_U"] = round(edge["lens_center"][0] - (mid["1"] + mid["2"]) / 2, 2)
    with open(os.path.join(HERE, "module2_fit.json"), "w") as f:
        json.dump(fitted, f, ensure_ascii=False)
        f.write("\n")
    with open(os.path.join(HERE, "optics", "module2_fit.js"), "w") as f:  # стартовые значения страницы light_2.html — как в модели
        f.write("// Сгенерировано module2.py — подобранный модуль варианта 2 (как в Module2.FCStd). Не править руками.\n"
                "const MODULE2 = " + json.dumps(fitted, ensure_ascii=False) + ";\n")

    # проверки готовых тел: в лицо, в оправу и линзы очков; от роговицы до ближайшей детали; вес держателя
    near = []
    for name in sorted(nm for nm in parts if nm.endswith("_R")):
        Qs = np.array([tuple(v) for v in parts[name].tessellate(0.2)[0]])
        deep = float((Qs[:, 1] - lookup(face, Qs)).max())
        hits = []
        for g, sh in glasses.items():
            c_ = parts[name].common(sh)
            if c_.Volume > 0.05:
                bc = c_.BoundBox
                hits.append(f"{g} {c_.Volume:.1f} мм³ (x {bc.XMin:.0f}…{bc.XMax:.0f}, y {bc.YMin:.0f}…{bc.YMax:.0f}, z {bc.ZMin:.0f}…{bc.ZMax:.0f})")
        if name.startswith("Display") and hits:  # что именно касается: жёсткая часть (стекло с корпусом) или гибкий шлейф
            rig = Part.makeBox(sb.XLength, sb.YLength, mb.ZLength, V(sb.XMin, sb.YMin, mb.ZMin))
            rig.transformShape(b["placed"][int(name[8]) - 1][1])
            rig.transformShape(MAT)
            hits = [h + (" — шлейф (гибкий)" if rig.common(glasses[h.split()[0]]).Volume < 1e-3 else " — жёсткая часть!") for h in hits]
        near.append(parts[name].distToShape(Part.Vertex(V(*cornea)))[0])
        ol = np.array(fit["outline"])
        outside = ~outline.contains_points(Qs[:, [0, 2]])   # за краем оправы спереди: насколько дальше всего
        far_out = float(np.sqrt(((Qs[outside][:, None, [0, 2]] - ol[None]) ** 2).sum(2)).min(1).max()) if outside.any() else 0.0
        if far_out > 0.05:
            hits.append(f"за край оправы на {far_out:.1f} мм")
        print(f"  {name}: " + (f"заходит в лицо на {deep:.1f} мм" if deep > 0 else f"до лица {-deep:.1f} мм")
              + (f"; пересекает {', '.join(hits)}" if hits else ""))
    if "Holder_R" in parts:
        hb = parts["Holder_R"].BoundBox
        print(f"  от роговицы до ближайшей детали {min(near):.1f} мм; держатель {parts['Holder_R'].Volume / 1000:.2f} см³ "
              f"(≈ {parts['Holder_R'].Volume / 1000 * 1.24:.1f} г из PLA), габарит {hb.XLength:.0f} × {hb.ZLength:.0f} × {hb.YLength:.0f} мм")
    else:
        print(f"  от роговицы до ближайшей детали {min(near):.1f} мм")

    doc = App.newDocument("Module2")
    groups = {g: doc.addObject("App::DocumentObjectGroup", g) for g in ("Head", "Glasses", "Module_R", "Module_L")}

    def add(name, shape, group):
        o = doc.addObject("Part::Feature", name)
        o.Shape = shape
        groups[group].addObject(o)
        if App.GuiUp:
            color, transparency = COLORS[name.split("_")[0]]
            o.ViewObject.ShapeColor, o.ViewObject.Transparency = color, transparency
        return o

    for nm, sh in glasses.items():
        add(nm, sh, "Glasses")
    for nm, sh in parts.items():
        o = add(nm, sh, "Module_" + nm[-1])
        if nm.startswith("Fresnel"):
            o.Label2 = f"Френель f {1000 / P['LENS_D']:.0f} мм{', из диска ⌀ %g' % P['LENS_DISC'] if P.get('LENS_DISC') else ''}, {hiF - loF + 2 * SLOT:.1f} × {np.linalg.norm(sec['F1'] - sec['F2']):.1f} × {FRESNEL_T:g}"
        elif nm.startswith("Glass"):
            k = nm[6]
            pl = edge and edge["plates"][int(k) - 1]
            o.Label2 = (f"у острия {pl['hi'][0] - pl['lo'][0]:.1f}, у конца {pl['hi'][1] - pl['lo'][1]:.1f} × {b['L' + k]:.1f} × {GLASS_PLATE:g}" if pl
                        else f"{sp['G' + k][1] - sp['G' + k][0] + 2 * SLOT:.1f} × {b['L' + k]:.1f} × {GLASS_PLATE:g}")
    for c in head["cornea"]:
        cg = to_glasses(c)
        add("Eye_R" if cg[0] > 0 else "Eye_L", Part.makeSphere(EYE_R, V(*(cg - Fw * EYE_R))), "Head")
    for name, (pos, rgba, tris) in {"Face": (P3, col, tri), "HeadFill": (PF, colf, trif)}.items():
        tmp = os.path.join(HERE, "build", name + ".ply")
        write_ply(tmp, to_glasses(pos), rgba, tris)
        Mesh.insert(tmp, doc.Name)  # имя объекта — из имени файла; цвет вершин сохраняется
        os.remove(tmp)
        obj = doc.getObject(name)
        groups["Head"].addObject(obj)
        if App.GuiUp:
            obj.ViewObject.Coloring = True
            obj.Visibility = name == "Face"
    doc.recompute()
    if App.GuiUp:
        snapshots(doc, (mid["1"] + mid["2"]) / 2, dense, cornea)
    doc.saveAs(OUT.replace("Module2", "Module2_max") if free else OUT)
    print("module2.py: сохранено", OUT.replace("Module2", "Module2_max") if free else OUT)


def snapshots(doc, u_cut, dense, cornea):
    """module2.png: спереди, сбоку (голова полупрозрачная), правый модуль со стороны глаза, разрез по середине модуля."""
    import tempfile
    import FreeCADGui as Gui
    from PIL import Image, ImageDraw, ImageFont
    view = Gui.getDocument(doc.Name).mdiViewsOfType("Gui::View3DInventor")[0]
    view.setAnimationEnabled(False)
    view.setCameraType("Orthographic")
    W, H = 900, 700
    sheet = Image.new("RGB", (2 * W, 2 * H), "white")
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 26)
    except OSError:
        font = ImageFont.load_default()
    vis = {o.Name: o.Visibility for o in doc.Objects}
    module_r = [o for o in doc.Objects if o.Name.endswith("_R") and not o.Name.startswith(("Lens", "Eye"))]
    # подпись, вид, что показать (None — как в файле), кадр: центр (x, y, z) и высота, мм (None — всё), прозрачность головы
    shots = [("Спереди", "viewFront", None, ((0, 0, 0), 125), 0), ("Сбоку: голова полупрозрачная", "viewRight", None, ((0, 15, -5), 80), 65),
             ("Правый модуль со стороны глаза", "viewIsometric", module_r, None, 0)]
    face = doc.getObject("Face")
    with tempfile.TemporaryDirectory() as tmp:
        for i, (title, cam, only, frame, clear) in enumerate(shots):
            for o in doc.Objects:
                if hasattr(o, "Visibility") and not o.isDerivedFrom("App::DocumentObjectGroup"):
                    o.Visibility = (o in only) if only else vis[o.Name]
            face.ViewObject.Transparency = clear
            getattr(view, cam)()
            if only:  # изометрия со стороны глаза (сзади), как «Изометрия сзади» в render.py
                view.setCameraOrientation(App.Rotation(V(0, 0, 1), 180).multiply(view.getCameraOrientation()))
            view.fitAll()
            if frame:  # крупный план: центр кадра и высота (как в render.py)
                (cx, cy, cz), height = frame
                cam_s = view.getCamera()
                pos = [float(v) for v in re.search(r"position ([-\d.e+]+) ([-\d.e+]+) ([-\d.e+]+)", cam_s).groups()]
                pos = [pos[0], cy, cz] if cam == "viewRight" else [cx, pos[1], cz]
                cam_s = re.sub(r"position [^\n]+", "position " + " ".join(f"{v:.3f}" for v in pos), cam_s)
                view.setCamera(re.sub(r"height [\d.e+-]+", f"height {height}", cam_s))
            path = os.path.join(tmp, f"{i}.png")
            view.saveImage(path, W, H, "White")
            tile = Image.open(path).convert("RGB")
            ImageDraw.Draw(tile).text((20, 15), title, fill=(40, 40, 40), font=font)
            sheet.paste(tile, ((i % 2) * W, (i // 2) * H))
    for o in doc.Objects:
        if o.Name in vis:
            o.Visibility = vis[o.Name]
    face.ViewObject.Transparency = 0
    # разрез по середине модуля, как на странице: линза очков слева, лицо справа, верх — вверх
    cut = Part.makeBox(0.4, 400, 400, V(u_cut - 0.2, -200, -200))  # тонкий ломтик в осях окуляра
    cut.transformShape(MAT)
    tile = Image.new("RGB", (W, H), "white")
    dr = ImageDraw.Draw(tile)
    sc, yc, zc = 11.0, 12.0, 0.0
    px = lambda y, z: (W / 2 + (y - yc) * sc, H / 2 - (z - zc) * sc)
    for name, color in (("Lens_R", (150, 180, 220)), ("Frame", (40, 40, 45)), ("Holder_R", (220, 150, 70)), ("Glass_1_R", (120, 210, 170)),
                        ("Glass_2_R", (120, 210, 170)), ("Display_1_R", (50, 60, 80)), ("Display_2_R", (50, 60, 80)), ("Fresnel_R", (170, 110, 220))):
        if doc.getObject(name) is None:
            continue
        sl = doc.getObject(name).Shape.common(cut)
        for f in sl.Faces:
            if abs(f.normalAt(0, 0).dot(V(*FR["eu"]))) > 0.9:
                for w in f.Wires:
                    pts = [np.array(tuple(p)) - FR["o"] for p in w.discretize(Distance=0.3)]
                    dr.polygon([px(p @ FR["ey"], p @ FR["ez"]) for p in pts], fill=color if w.isSame(f.OuterWire) else (255, 255, 255))
    loc = dense - FR["o"]
    nearp = np.abs(loc @ FR["eu"] - u_cut) < 0.75
    yz = np.c_[loc[nearp] @ FR["ey"], loc[nearp] @ FR["ez"]]
    prof = [(yz[np.abs(yz[:, 1] - zb) < 0.5, 0].min(), zb) for zb in np.arange(-60, 60.1, 1.0) if (np.abs(yz[:, 1] - zb) < 0.5).any()]
    dr.line([px(y, z) for y, z in prof], fill=(200, 110, 90), width=3)
    c = cornea - FR["o"]
    x, y = px(c @ FR["ey"], c @ FR["ez"])
    dr.ellipse([x - 5, y - 5, x + 5, y + 5], fill=(40, 40, 200))
    dr.text((20, 15), "Разрез по середине модуля", fill=(40, 40, 40), font=font)
    sheet.paste(tile, (W, H))
    sheet.save(os.path.join(HERE, "module2_max.png" if doc.getObject("Holder_R") is None else "module2.png"))


if os.environ.get("QT_QPA_PLATFORM") == "offscreen":  # без окна FreeCAD сам не закроется, даже после ошибки
    try:
        main()
    except BaseException:
        import traceback
        traceback.print_exc()
        os._exit(1)
    os._exit(0)
main()
