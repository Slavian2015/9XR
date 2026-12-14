# scan_eyepiece.py — окуляры основного прототипа (glasses.py) на оправе из скана → Glasses_Std.FCStd.
# Конструкция и её размеры (скаты, гнездо дисплея, рамка, полка, канавка, стёклышко, лучи) — из glasses.py, общие
# с прототипом; здесь только то, что зависит от этой оправы (по Glasses_Std.json от scan_glasses.py): контур ободка,
# плоскость окуляра, вырез под носоупор, срез у виска, задняя сторона линзы для лучей.
# Оправа изогнута (обвод к вискам), окуляр плоский: он стоит на плоскости, подобранной по задней стороне ободка,
# спереди продлён и срезан точно по оправе — прилегает без зазора, поэтому его толщина от оправы меняется.
# Запуск: QT_QPA_PLATFORM=offscreen FreeCAD scan_eyepiece.py   (после scan_glasses.py; объекты обновляются на месте)
import json
import os

import numpy as np
from matplotlib.path import Path

import FreeCAD as App
import Part
from FreeCAD import Vector as V

HERE = os.path.dirname(os.path.abspath(__file__))
X_NOSE, X_TEMPLE = 6.5, 60.0   # окуляр по ширине оправы (X): носовой край (дальше мост); срез у виска EYE_SIDE
                               # (дальше оправа круто уходит назад — окуляр упёрся бы в неё)
HINGE_X = 67.0                 # контур ободка до сюда, дальше узел шарнира
PAD_GAP = 1.0                  # зазор от выреза окуляра до носоупора
ROUND = 2.0                    # углы контура после обрезки — скругление


def load(name, stop):
    """Параметры и функции скрипта рядом — без запуска его main."""
    path = os.path.join(HERE, name)
    g = {"__file__": path, "__name__": name}
    exec(open(path, encoding="utf-8").read().split(stop)[0], g)
    return g


G = load("glasses.py", '\nif os.environ.get("QT_QPA_PLATFORM")')
S = load("scan_glasses.py", "\ndef main")


def rim_outline(fit):
    """Контур правого ободка спереди (X, Z): силуэт оправы между X_NOSE и HINGE_X, углы скруглены."""
    face = Part.Face(S["wire"](np.array(fit["outline"])))
    face = face.common(Part.makeBox(HINGE_X - X_NOSE, 2, 80, V(X_NOSE, -1, -40))).Faces[0]
    face = face.makeOffset2D(-ROUND).makeOffset2D(ROUND)
    return np.array([(p.x, p.z) for p in face.OuterWire.discretize(Distance=1.0)[:-1]])


def frame_axes(back, rim, lens):
    """Плоскость окуляра — МНК по задней стороне ободка (без проёма линзы) от X_NOSE до X_TEMPLE.
    Орты: вдоль ободка к виску, нормаль к глазу, вверх."""
    gx, gz = np.meshgrid(np.arange(X_NOSE, X_TEMPLE, 0.5), np.arange(-30, 30, 0.5))
    pts = np.c_[gx.ravel(), gz.ravel()]
    x, z = pts[Path(rim).contains_points(pts) & ~Path(lens).contains_points(pts)].T
    c = np.linalg.lstsq(np.c_[np.ones_like(x), x, z], [back(*q) for q in zip(x, z)], rcond=None)[0]
    eu, ey = V(1, c[1], 0).normalize(), V(-c[1], 1, -c[2]).normalize()
    on_back = [V(a, back(a, b), b) for a, b in zip(x, z)]
    return eu, ey, eu.cross(ey), V(X_NOSE, c[0] + c[1] * X_NOSE, 0), on_back


def nasal_u(loop, z):
    """Носовой край контура (u, z) на высоте z."""
    us = [u0 + (u1 - u0) * (z - z0) / (z1 - z0)
          for (u0, z0), (u1, z1) in zip(loop, np.roll(loop, -1, 0)) if min(z0, z1) <= z <= max(z0, z1) and z0 != z1]
    return min(us)


def setup(fit):
    """Параметры glasses.py под эту оправу; to_right — из системы окуляра в оси оправы."""
    back, lens_back = S["surface"](fit["back"]), S["surface"](fit["lens_back"])
    rim, lens = rim_outline(fit), np.array(fit["lens"])
    eu, ey, ez, o, on_back = frame_axes(back, rim, lens)
    o -= ey * G["RIM_DEPTH"]  # плоскость окуляра — y = RIM_DEPTH, как у прототипа
    local = lambda p: ((p - o).dot(eu), (p - o).dot(ey), (p - o).dot(ez))
    loop = np.array([local(V(x, back(x, z), z))[::2] for x, z in rim])  # контур — на задней стороне оправы
    u0, z_mid = loop[:, 0].min(), (loop[:, 1].min() + loop[:, 1].max()) / 2
    o += eu * u0 + ez * z_mid
    loop -= (u0, z_mid)
    if (loop[:, 0] * np.roll(loop[:, 1], -1) - np.roll(loop[:, 0], -1) * loop[:, 1]).sum() < 0:
        loop = loop[::-1]  # против часовой, как SHAPE прототипа (отступ внутрь — отрицательный)
    w, h = loop[:, 0].max(), loop[:, 1].max() * 2
    m = App.Matrix(eu.x, ey.x, ez.x, o.x, eu.y, ey.y, ez.y, o.y, eu.z, ey.z, ez.z, o.z, 0, 0, 0, 1)

    def to_right(shape):
        s = shape.copy()
        s.transformShape(m)
        return s

    pads = [local(V(x, fit["pad_back"], z)) for x, z in fit["pad"]]  # носоупор до своего заднего края
    z1, z2 = min(p[2] for p in pads) - PAD_GAP, max(p[2] for p in pads) + PAD_GAP
    shift = max(p[0] - nasal_u(loop, p[2]) for p in pads) + PAD_GAP
    side = local(V(X_TEMPLE, back(X_TEMPLE, 0), 0))[0]
    fill = G["RIM_DEPTH"] - min(local(p)[1] for p in on_back) + 0.5
    G.update(SHAPE=[(u / w - 0.5, z / h) for u, z in loop], RIM_W=w, RIM_H=h, to_right=to_right,
             EYE_SIDE=side, NOSE_CUT=(shift, z1, z2), FRONT_FILL=fill, FRAME=m)  # FRAME — для fit_head.py

    # задняя сторона линзы в плоскости лучей (u = RIM_W / 2): по высоте проёма линзы там
    xc = (o + eu * (w / 2) + ey * G["RIM_DEPTH"]).x
    zs = [z0 + (z1_ - z0) * (xc - x0) / (x1 - x0) for (x0, z0), (x1, z1_) in zip(lens, np.roll(lens, -1, 0))
          if min(x0, x1) <= xc <= max(x0, x1) and x0 != x1]
    zl = [local(V(xc, lens_back(xc, z), z))[2] for z in (min(zs), max(zs))]

    def lens_y(z):  # где плоскость лучей на высоте z пересекает линзу: деление пополам по y
        lo, hi = -20.0, 20.0
        for _ in range(50):
            y = (lo + hi) / 2
            p = o + eu * (w / 2) + ey * y + ez * z
            lo, hi = (y, hi) if p.y < lens_back(p.x, p.z) else (lo, y)
        return (lo + hi) / 2

    curve = [(lens_y(z), z) for z in np.linspace(zl[0] + 0.5, zl[1] - 0.5, 25)]
    G["lens_back"] = lambda: curve
    print(f"scan_eyepiece.py: плоскость окуляра — обвод {np.degrees(np.arctan2(eu.y, eu.x)):.1f}°, "
          f"наклон {np.degrees(np.arcsin(-ey.z)):.1f}°; ободок {w:.1f} × {h:.1f}; продлён вперёд до {fill:.1f} мм; "
          f"срез у виска u = {side:.1f}; вырез у носа {shift:.1f} мм на Z {z1:.1f}…{z2:.1f}")
    return S["sheet"](back, -1)  # всё перед задней стороной оправы


def main():
    with open(S["FIT"]) as f:
        front = setup(json.load(f))
    proto = App.openDocument(os.path.join(HERE, "9XR_LIGHT.FCStd"))
    oled = proto.getObject("OLED_Display").Shape.copy()  # модель дисплея — из прототипа
    App.closeDocument(proto.Name)
    oled.Placement = App.Placement()
    parts = G["eyepiece_parts"](oled)
    parts["Eyepiece_R"] = parts["Eyepiece_R"].cut(front).removeSplitter()  # спереди — точно по оправе
    for name in list(parts):
        parts[name[:-1] + "L"] = G["mirrored"](parts[name])
    bad = [n for n, s in parts.items() if not s.isValid() or len(s.Solids) != 1]
    assert not bad, f"битая геометрия, файл не сохранён: {bad}"
    doc = App.openDocument(S["DOC"])
    G["write"](doc, parts, oled)
    doc.recompute()
    doc.save()
    print("scan_eyepiece.py: сохранено в", doc.FileName)


if os.environ.get("QT_QPA_PLATFORM") == "offscreen":  # без окна FreeCAD сам не закроется, даже после ошибки
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        os._exit(1)
    os._exit(0)
main()
