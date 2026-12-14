# fit_head.py — твоя голова (скан из VR_HEADSET, папка HEAD/) с очками из скана → Glasses_Std.FCStd.
# Посадка: дужки лежат на верхе ушных раковин, носоупоры — на носу. По носу очки ездят вверх-назад и вниз-вперёд,
# поэтому высота — параметр: очки подняты до упора (выше оправа упирается в бровь) и опущены на FIT_DROP.
# Голова переносится в оси очков (очки — основа файла, все размеры окуляров в их осях).
# Пишет: группу Head в Glasses_Std.FCStd (Face, HeadFill — сетки с цветом, Eye_R/L — глазные яблоки),
# HEAD/fit.json — посадка, глаза, расстояния, где окуляры заходят в лицо; HEAD/fit.png — разрез и вид;
# optics/geometry.js — геометрия для страниц оптики optics/light_1.html, light_2.html.
# Запуск (после scan_eyepiece.py; Glasses_Std.FCStd не должен быть открыт в FreeCAD):
#   QT_QPA_PLATFORM=offscreen freecad fit_head.py
import json
import math
import os
import sys

import numpy as np

import FreeCAD as App
import Mesh
import Part
from FreeCAD import Vector as V

HERE = os.path.dirname(os.path.abspath(__file__))
FIT_DROP = 1.0        # очки ниже самого верхнего положения на носу (там оправа касается брови), мм
EAR_BULGE = 7.0       # ухо — где голова сбоку выступает над сглаженным черепом больше чем на столько, мм
PUPIL_BEHIND = 3.0    # входной зрачок за вершиной роговицы, мм
CENTRE_BEHIND = 13.5  # центр вращения глаза за вершиной роговицы (как в VR_HEADSET), мм
EYE_R = 12.0          # глазное яблоко для показа: шар, передний край — на вершине роговицы
PX = 0.5              # шаг карт глубины, мм
SHIMS = (0, 1, 2, 3, 4)                       # подкладки на носоупоры для страниц оптики, мм
HEIGHTS = np.arange(4, -9.01, -0.5)           # очки на носу выше (+) / ниже (−) взятой посадки, мм (без подкладки +FIT_DROP — бровь)

exec(open(os.path.join(HERE, "scan_eyepiece.py"), encoding="utf-8").read().split("\ndef main")[0])  # G, S, setup


def read_ply(path):
    b = open(path, "rb").read()
    h = b[:b.index(b"end_header\n") + 11]
    nv, nf = (int(h.split(b"element " + k)[1].split()[0]) for k in (b"vertex", b"face"))
    v = np.frombuffer(b, np.dtype([("p", "<f4", 3), ("c", "u1", 4)]), nv, len(h))
    f = np.frombuffer(b, np.dtype([("n", "u1"), ("i", "<i4", 3)]), nf, len(h) + 16 * nv)["i"]
    return v["p"].astype(float), v["c"], f


def write_ply(path, pos, rgba, tri):
    vt = np.zeros(len(pos), np.dtype([("p", "<f4", 3), ("c", "u1", 4)]))
    vt["p"], vt["c"] = pos, rgba
    ft = np.zeros(len(tri), np.dtype([("n", "u1"), ("i", "<i4", 3)]))
    ft["n"], ft["i"] = 3, tri
    head = ("ply\nformat binary_little_endian 1.0\nelement vertex %d\nproperty float x\nproperty float y\nproperty float z\n"
            "property uchar red\nproperty uchar green\nproperty uchar blue\nproperty uchar alpha\nelement face %d\n"
            "property list uchar int vertex_indices\nend_header\n" % (len(vt), len(ft)))
    with open(path, "wb") as f:
        f.write(head.encode() + vt.tobytes() + ft.tobytes())


def blur(a, s):
    k = np.exp(-0.5 * (np.arange(-3 * s, 3 * s + 1) / s) ** 2)
    k /= k.sum()
    for ax in (0, 1):
        a = np.apply_along_axis(lambda r: np.convolve(np.pad(r, 3 * s, mode="edge"), k, "valid"), ax, a)
    return a


def ear_tops(P):
    """Верх ушной раковины с каждой стороны (оси головы): сбоку ухо выступает над сглаженной головой."""
    out = {}
    for s in (1, -1):
        Q = P[s * P[:, 0] > 30]
        iy, iz = (Q[:, 1] - 40).astype(int), (Q[:, 2] + 60).astype(int)  # сетка 1 мм: Y 40…140, Z −60…30
        ok = (iy >= 0) & (iy < 100) & (iz >= 0) & (iz < 90)
        M = np.full((90, 100), -1e9)
        np.maximum.at(M, (iz[ok], iy[ok]), s * Q[ok, 0])
        M[M < -1e8] = np.nan
        bulge = M - blur(np.where(np.isnan(M), np.nanmedian(M), M), 12)
        zz, yy = np.nonzero(bulge > EAR_BULGE)
        keep = (yy > 30) & (yy < 85)  # Y 70…125 — за висками, до затылка
        zz, yy = zz[keep], yy[keep]
        top = zz >= zz.max() - 1
        out[s] = np.array([s * np.nanmax(M), yy[top].mean() + 40, zz.max() - 60.0])
    return out


def rot(pitch, yaw):
    """Очки → голова: поворот вокруг X (наклон), потом вокруг Z (разворот)."""
    cp, sp, cy, sy = math.cos(pitch), math.sin(pitch), math.cos(yaw), math.sin(yaw)
    return np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1]]) @ np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])


def depth_map(P, fn, fill):
    """Карта по столбцам вдоль Y на сетке PX: X, Z от −100 до 100 мм. fn — np.minimum (перёд лица) или maximum."""
    n = int(200 / PX)
    ix, iz = np.floor((P[:, 0] + 100) / PX).astype(int), np.floor((P[:, 2] + 100) / PX).astype(int)
    ok = (ix >= 0) & (ix < n) & (iz >= 0) & (iz < n)
    M = np.full((n, n), fill)
    fn.at(M, (ix[ok], iz[ok]), P[ok, 1])
    return M


def lookup(M, Q):
    n = M.shape[0]
    ix, iz = np.floor((Q[:, 0] + 100) / PX).astype(int), np.floor((Q[:, 2] + 100) / PX).astype(int)
    ok = (ix >= 0) & (ix < n) & (iz >= 0) & (iz < n)
    out = np.full(len(Q), np.inf)
    out[ok] = M[ix[ok], iz[ok]]
    return out


class Tee:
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
    sys.stdout = sys.stderr = Tee(sys.__stdout__, open(os.path.join(HERE, "build", "fit_head.log"), "w"))  # snap-FreeCAD с окном в терминал не печатает
    fit = json.load(open(S["FIT"]))
    setup(fit)  # плоскость окуляра под эту оправу (G["FRAME"], RIM_W/H …)
    P, col, tri = read_ply(os.path.join(HERE, "HEAD", "head.ply"))
    PF, colf, trif = read_ply(os.path.join(HERE, "HEAD", "headfill.ply"))
    head = json.load(open(os.path.join(HERE, "HEAD", "head.json")))

    # перёд лица: вершины + середины треугольников, чтобы в сетке 0.5 мм не было дыр; дыры — минимумом соседей
    dense = np.vstack([P, P[tri].mean(1)])
    face = depth_map(dense[(np.abs(dense[:, 0]) < 95) & (dense[:, 1] < 60)], np.minimum, np.inf)
    hole = np.isinf(face)
    near = np.min([np.roll(np.roll(face, a, 0), b, 1) for a in (-1, 0, 1) for b in (-1, 0, 1)], 0)
    face[hole] = near[hole]

    # задняя сторона очков (скан, без дужек): самая задняя точка в каждом столбце
    g = S["load_stl"](S["SCAN"])
    R0, o0 = S["align"](g)
    g = (g - o0) @ R0.T
    back = depth_map(g, np.maximum, -np.inf)
    ix, iz = np.nonzero(np.isfinite(back))
    GB = np.c_[(ix + 0.5) * PX - 100, back[ix, iz], (iz + 0.5) * PX - 100]
    pad = np.array(fit["pad"])
    on_nose = lambda q: (np.abs(q[0]) < pad[:, 0].max() + 1) & (q[2] < pad[:, 1].max() + 1)
    pads = on_nose(GB.T)
    dilated = {0: face}

    def face_for_pads(shim):
        """Перёд лица, раздутый шаром радиуса shim: так носоупоры с подкладкой этой толщины касаются носа."""
        if shim not in dilated:
            r, out = int(math.ceil(shim / PX)), face.copy()
            for a in range(-r, r + 1):
                for b in range(-r, r + 1):
                    d = math.hypot(a, b) * PX
                    if d <= shim:
                        out = np.minimum(out, np.roll(np.roll(face, a, 0), b, 1) - math.sqrt(shim ** 2 - d ** 2))
            dilated[shim] = out
        return dilated[shim]

    ears = ear_tops(P)
    yaw = math.atan2(ears[1][1] - ears[-1][1], ears[1][0] - ears[-1][0])
    ear = (ears[1] + ears[-1]) / 2
    x0, x1, z0, z1, yh = fit["hinge"]
    hinge = np.array([(x0 + x1) / 2, yh, (z0 + z1) / 2])
    a = math.radians(G["PANTO"])  # дужка от шарнира назад и вниз на столько от нормали фронта (как в glasses.py)
    temple = np.array([0, math.cos(a), -math.sin(a)])

    def contact(pitch, tz, shim=0):
        """Очки сдвинуты назад до касания: на сколько (ty) и какой точкой очков (в их осях)."""
        Rm = rot(pitch, yaw)
        Q = GB @ Rm.T + [0, 0, tz]
        gap = lookup(face, Q) - Q[:, 1]
        if shim:
            gap[pads] = lookup(face_for_pads(shim), Q[pads]) - Q[pads, 1]
        i = int(np.argmin(gap))
        return gap[i], GB[i]

    def pose(tz, shim=0):
        """Наклон, при котором дужка от шарнира ложится на верх уха; очки прижаты к носу."""
        def miss(p):
            ty, _ = contact(p, tz, shim)
            Rm = rot(p, yaw)
            h, d = Rm @ hinge + [0, ty, tz], Rm @ temple
            return h[2] + (ear[1] - h[1]) / d[1] * d[2] - ear[2]
        lo, hi = math.radians(-25), math.radians(25)
        assert (miss(lo) > 0) != (miss(hi) > 0), "дужка не ложится на ухо ни при каком наклоне"
        for _ in range(30):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if (miss(mid) > 0) == (miss(lo) > 0) else (lo, mid)
        p = (lo + hi) / 2
        return p, *contact(p, tz, shim)

    # самая высокая посадка, где очков касается только нос: снизу вверх до первого касания не носом (бровь);
    # ещё выше перемычка снова ложится на переносицу — туда не смотрим
    tzs = np.arange(-10, 10.01, 0.25)
    nose = [on_nose(pose(tz)[2]) for tz in tzs]
    assert nose[0] and not all(nose), "не нашлось, где оправа перестаёт касаться только носом"
    tz_top = float(tzs[nose.index(False) - 1])
    tz = tz_top - FIT_DROP
    pitch, ty, touch = pose(tz)
    Rm, t = rot(pitch, yaw), np.array([0, ty, tz])
    to_glasses = lambda Q: (np.asarray(Q) - t) @ Rm  # голова → очки (Rm ортогональна)
    print(f"fit_head.py: уши (оси головы) {ears[-1].round(1)} / {ears[1].round(1)}; разворот {math.degrees(yaw):.1f}°, "
          f"наклон {math.degrees(pitch):.1f}°; очки до упора на высоте {tz_top:+.2f}, взято {tz:+.2f}; касание очков {touch.round(1)}")

    # глаза в осях очков; расстояние от вершины роговицы до задней стороны линзы вдоль взгляда
    fwd = Rm.T @ [0, -1, 0]
    lens_back = S["surface"](fit["lens_back"])

    def vertex(cg, fwd):
        s = 0.0
        for _ in range(30):  # шаг вперёд до линзы: y(s) = lens_back(x(s), z(s))
            p = cg + s * fwd
            s += (p[1] - lens_back(p[0], p[2])) / (-fwd[1])
        return s

    eyes = {}
    for c in head["cornea"]:
        cg = to_glasses(c)
        s = vertex(cg, fwd)
        name = "Eye_R" if cg[0] > 0 else "Eye_L"
        eyes[name] = {"cornea": cg.tolist(), "pupil": (cg - fwd * PUPIL_BEHIND).tolist(),
                      "centre": (cg - fwd * CENTRE_BEHIND).tolist(), "vertex": s}

    doc = App.openDocument(S["DOC"])
    # окуляры, стёклышки, дисплеи против лица: насколько заходят внутрь (по Y), мм
    inside, parts = {}, []
    for name in ("Eyepiece_R", "Eyepiece_L", "Glass_R", "Glass_L", "Display_R", "Display_L"):
        obj = doc.getObject(name)
        if obj is None:
            continue
        parts.append(np.array([tuple(v) for v in obj.Shape.tessellate(0.2)[0]]))
        Q = parts[-1] @ Rm.T + t
        deep = Q[:, 1] - lookup(face, Q)
        i = int(np.argmax(deep))
        inside[name] = {"mm": float(deep[i]), "at": Q[i].round(1).tolist()}
        where = "у брови" if Q[i][2] > 5 else ("у щеки" if Q[i][2] < -5 else "у глаза")
        print(f"  {name}: " + (f"заходит в лицо на {deep[i]:.1f} мм {where} (голова: Z {Q[i][2]:.0f})" if deep[i] > 0
                               else f"до лица {-deep[i]:.1f} мм"))

    # с окулярами очки сядут ниже: опускаем по носу, пока окуляры не перестанут заходить в лицо
    worn = None
    if parts:
        allp = np.vstack(parts)
        for tz2 in np.arange(tz, -10, -0.25):
            p2, ty2, _ = pose(tz2)
            R2, t2 = rot(p2, yaw), np.array([0, ty2, tz2])
            Q = allp @ R2.T + t2
            if (Q[:, 1] - lookup(face, Q)).max() <= 0:
                cr = next(c for c in head["cornea"] if c[0] > 0)
                worn = {"tz": float(tz2), "lower": float(tz - tz2), "vertex_R": vertex((np.asarray(cr) - t2) @ R2, R2.T @ [0, -1, 0])}
                print(f"  с этими окулярами очки сядут на {worn['lower']:.2f} мм ниже: правая линза в {worn['vertex_R']:.1f} мм от роговицы")
                break

    # голова в файл: группа Head, сетки с цветом (Mesh.insert берёт имя объекта из имени файла)
    grp = doc.getObject("Head") or doc.addObject("App::DocumentObjectGroup", "Head")
    for name, (pos, rgba, tris) in {"Face": (P, col, tri), "HeadFill": (PF, colf, trif)}.items():
        old = doc.getObject(name)
        shown = old.Visibility if old else name == "Face"
        if old:
            doc.removeObject(name)
        tmp = os.path.join(HERE, "build", name + ".ply")
        os.makedirs(os.path.dirname(tmp), exist_ok=True)
        write_ply(tmp, to_glasses(pos), rgba, tris)
        Mesh.insert(tmp, doc.Name)
        os.remove(tmp)
        obj = doc.getObject(name)
        grp.addObject(obj)
        if App.GuiUp:
            obj.ViewObject.Coloring = True
            obj.Visibility = shown
    for name, e in eyes.items():
        obj = doc.getObject(name) or doc.addObject("Part::Feature", name)
        c = np.array(e["cornea"]) - fwd * EYE_R
        obj.Shape = Part.makeSphere(EYE_R, V(*c))
        grp.addObject(obj)
        if App.GuiUp:
            obj.ViewObject.ShapeColor = (0.95, 0.95, 0.95)
    doc.recompute()
    doc.save()

    # геометрия для страниц оптики (правый окуляр, +X): всё в осях очков, плоскость окуляра — матрица FRAME
    m = G["FRAME"]
    frame = {"o": [m.A14, m.A24, m.A34], "eu": [m.A11, m.A21, m.A31], "ey": [m.A12, m.A22, m.A32], "ez": [m.A13, m.A23, m.A33]}
    o, eu, ey, ez = (np.array(frame[k]) for k in ("o", "eu", "ey", "ez"))
    u_mid = G["RIM_W"] / 2
    hp = dense[np.abs(dense[:, 0]) < 95]
    loc = to_glasses(hp) - o
    near = np.abs(loc @ eu - u_mid) < 0.75
    hp, yz = hp[near], np.c_[loc[near] @ ey, loc[near] @ ez]
    prof, prof_head = [], []
    for zb in np.arange(-70, 70.1, 1.0):  # профиль лица в плоскости лучей: самая передняя точка на каждой высоте
        sel = np.nonzero(np.abs(yz[:, 1] - zb) < 0.5)[0]
        if len(sel):
            i = sel[np.argmin(yz[sel, 0])]
            prof.append([round(float(yz[i, 0]), 2), round(float(zb), 2)])
            prof_head.append(np.round(hp[i], 2).tolist())  # та же точка в осях головы — страница двигает её с посадкой
    # посадки для страниц: подкладка на носоупоры × высота на носу → поворот и сдвиг очки → голова (R по строкам, t)
    family = []
    for shim in SHIMS:  # высота — от взятой посадки; подкладка на той же высоте отодвигает очки от носа
        row = []
        for h in HEIGHTS:
            p2, ty2, _ = pose(tz + h, shim)
            row.append(np.round(np.r_[rot(p2, yaw).ravel(), 0, ty2, tz + h], 5).tolist())
        family.append(row)
        print(f"  подкладка {shim} мм: очки дальше от лица на {ty - row[list(HEIGHTS).index(0)][10]:.1f} мм")
    proto = App.openDocument(os.path.join(HERE, "9XR_LIGHT.FCStd"))
    oled = proto.getObject("OLED_Display").Shape.copy()
    oled.Placement = App.Placement()  # в своих осях, как в glasses.py: X — по скату, Y — вдоль ободка
    screen = max(oled.Faces, key=lambda f: f.Area).BoundBox
    App.closeDocument(proto.Name)
    keys = ("RIM_DEPTH", "LID_GAP", "EYEPIECE_T", "GLASS_D", "GLASS_ANGLE", "GLASS_T", "DISPLAY_D", "DISPLAY_Z0",
            "DISPLAY_ANGLE", "RIM_W", "RIM_H", "EYE_SIDE")
    geo = {"frame": frame, "lens_back": fit["lens_back"], "lens_outline": fit["lens"],
           "cad": {k: G[k] for k in keys}, "screen": [screen.XLength, screen.YLength], "u_mid": u_mid,
           "family": {"shims": list(SHIMS), "heights": HEIGHTS.round(3).tolist(), "poses": family},
           "head": {"cornea": next(c for c in head["cornea"] if c[0] > 0), "face": prof_head}, "fit": {"drop": FIT_DROP, "tz_top": tz_top, "tz": tz, "pitch": math.degrees(pitch),
                                 "yaw": math.degrees(yaw), "ty": float(ty),
                                 # с окулярами очки ниже: глаз относительно очков выше на lower и дальше от линзы на back
                                 "worn": worn and {"lower": worn["lower"], "back": worn["vertex_R"] - eyes["Eye_R"]["vertex"]}}}
    os.makedirs(os.path.join(HERE, "optics"), exist_ok=True)
    with open(os.path.join(HERE, "optics", "geometry.js"), "w") as f:
        f.write("// Сгенерировано fit_head.py — не править руками. Оси очков (мм): X вправо (смотрим спереди), Y назад к лицу, Z вверх.\n"
                "const GEO = " + json.dumps(geo, ensure_ascii=False) + ";\n")
    with open(os.path.join(HERE, "HEAD", "fit.json"), "w") as f:
        json.dump({"pose_glasses_to_head": {"R": Rm.tolist(), "t": t.tolist()}, "ears_head": {str(k): v.tolist() for k, v in ears.items()},
                   "touch_glasses": touch.tolist(), "eyes": eyes, "inside_face": inside, "with_eyepieces": worn, **geo["fit"]}, f, ensure_ascii=False, indent=1)
    for name, e in sorted(eyes.items()):
        print(f"  {name}: от роговицы до задней стороны линзы {e['vertex']:.1f} мм; роговица в осях очков {np.round(e['cornea'], 1)}")
    if App.GuiUp:
        snapshots(doc, profile=prof, eye=eyes["Eye_R"], frame=(o, eu, ey, ez))
    print("fit_head.py: сохранено", doc.FileName)


def snapshots(doc, profile, eye, frame):
    """HEAD/fit.png: спереди и сбоку (голова видна) + разрез правого окуляра в плоскости лучей с профилем лица."""
    import tempfile
    import FreeCADGui as Gui
    from PIL import Image, ImageDraw, ImageFont
    view = Gui.getDocument(doc.Name).mdiViewsOfType("Gui::View3DInventor")[0]
    view.setAnimationEnabled(False)
    view.setCameraType("Orthographic")
    hidden = [o for o in doc.Objects if o.Name.startswith(("Ray", "Pupil", "Scan", "HeadFill")) and o.Visibility]
    face = doc.getObject("Face")
    was = face.Visibility
    for o in hidden:
        o.Visibility = False
    face.Visibility = True
    W, H = 900, 700
    sheet = Image.new("RGB", (3 * W, H), "white")
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 26)
    except OSError:
        font = ImageFont.load_default()
    with tempfile.TemporaryDirectory() as tmp:
        for i, (title, cam) in enumerate((("Спереди", "viewFront"), ("Сбоку (справа)", "viewRight"))):
            getattr(view, cam)()
            view.fitAll()
            path = os.path.join(tmp, f"{i}.png")
            view.saveImage(path, W, H, "White")
            tile = Image.open(path).convert("RGB")
            ImageDraw.Draw(tile).text((20, 15), title, fill=(40, 40, 40), font=font)
            sheet.paste(tile, (i * W, 0))
    for o in hidden:
        o.Visibility = True
    face.Visibility = was
    # разрез: ломтик окуляра, стёклышка, дисплея и линзы в плоскости лучей, профиль лица, роговица
    o, eu, ey, ez = frame
    tile = Image.new("RGB", (W, H), "white")
    dr = ImageDraw.Draw(tile)
    sc, cy, cz = 14.0, 15.0, 0.0  # пикс/мм; центр кадра (y, z) в плоскости окуляра
    to_px = lambda y, z: (W / 2 + (cz - z) * sc, H / 2 - (y - cy) * sc)  # как в state_std: оправа внизу, глаз сверху, верх слева
    u_mid = G["RIM_W"] / 2
    cut = Part.makeBox(0.4, 400, 400, V(u_mid - 0.2, -200, -200))
    cut.transformShape(G["FRAME"])
    for name, color in (("Lens_R", (150, 180, 220)), ("Eyepiece_R", (230, 150, 60)), ("Glass_R", (120, 210, 170)), ("Display_R", (50, 60, 80))):
        obj = doc.getObject(name)
        if obj is None:
            continue
        sl = obj.Shape.common(cut)
        for f in sl.Faces:
            if abs(f.normalAt(0, 0).dot(V(*eu))) > 0.9:  # грани в плоскости разреза
                pts = [np.array(tuple(p)) - o for p in f.OuterWire.discretize(Distance=0.3)]
                dr.polygon([to_px(p @ ey, p @ ez) for p in pts], fill=color)
    dr.line([to_px(y, z) for y, z in profile], fill=(200, 110, 90), width=3)
    c = np.array(eye["cornea"]) - o
    x, y = to_px(c @ ey, c @ ez)
    dr.ellipse([x - 5, y - 5, x + 5, y + 5], fill=(40, 40, 200))
    dr.text((20, 15), f"Разрез: роговица (синяя) в {eye['vertex']:.1f} мм от линзы", fill=(40, 40, 40), font=font)
    sheet.paste(tile, (2 * W, 0))
    sheet.save(os.path.join(HERE, "HEAD", "fit.png"))


if os.environ.get("QT_QPA_PLATFORM") == "offscreen":  # без окна FreeCAD сам не закроется, даже после ошибки
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        os._exit(1)
    os._exit(0)
main()
