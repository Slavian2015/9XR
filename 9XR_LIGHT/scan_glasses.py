# scan_glasses.py — лёгкая модель очков по 3D-скану Glasses_Std.stl (Revopoint) → Glasses_Std.FCStd.
# Скан ~1.2 млн треугольников заменяется телом в несколько сотен граней: силуэт фронта, выдавленный вглубь
# и подрезанный передней и задней поверхностью изгиба (подобраны по скану), минус проёмы линз, плюс
# носоупоры и шарниры; линзы — отдельными телами. Левая и правая стороны усреднены зеркально.
# Подгонка (контуры, коэффициенты поверхностей) — в Glasses_Std.json: по ней scan_eyepiece.py ставит окуляры.
# Запуск: QT_QPA_PLATFORM=offscreen FreeCAD scan_glasses.py   (≈ 10 с; файл перезаписывается целиком —
# окуляры потом заново: scan_eyepiece.py)
# Оси как в 9XR_LIGHT: X — вправо (смотрим спереди), Y — назад к ушам, Z — вверх; ноль — перед моста,
# Z = 0 — середина линз по высоте.
import json
import os

import numpy as np
from matplotlib.path import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import FreeCAD as App
import Mesh
import Part
from FreeCAD import Vector as V

HERE = os.path.dirname(os.path.abspath(__file__))
SCAN, DOC, FIT = (os.path.join(HERE, "Glasses_Std" + e) for e in (".stl", ".FCStd", ".json"))
GRID = 0.5              # шаг карт толщины, мм
LENS_TH = 2.8           # тоньше этого — линза, толще — оправа, мм
PAD_TH = 7.0            # толще этого у моста — носоупор, мм
SCAN_KEEP = 0.1         # доля треугольников скана в справочной сетке файла


def load_stl(path):
    with open(path, "rb") as f:
        f.read(80)
        n = int(np.frombuffer(f.read(4), np.uint32)[0])
        rec = np.frombuffer(f.read(n * 50), dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]))
    return rec["v"].reshape(-1, 3).astype(float)


def align(v):
    """Поворот и сдвиг скана в наши оси. Главные оси облака: ширина — X, высота — Z, толщина — Y. Назад — куда
    уходят шарниры; вверх — где шарниры (у очков они в верхней половине)."""
    c0 = v.mean(0)
    _, U = np.linalg.eigh(np.cov((v[::7] - c0).T))
    X, Z = U[:, 2], U[:, 1]
    R = np.stack([X, np.cross(Z, X), Z])
    p = (v - c0) @ R.T
    ends = np.abs(p[:, 0]) > np.abs(p[:, 0]).max() - 6
    if p[ends, 1].mean() < p[np.abs(p[:, 0]) < 10, 1].mean():   # шарниры сзади
        R = np.diag([-1.0, -1.0, 1.0]) @ R
        p = (v - c0) @ R.T
    if p[ends, 2].mean() < 0:                                    # шарниры сверху
        R = np.diag([-1.0, 1.0, -1.0]) @ R
        p = (v - c0) @ R.T
    shift = np.array([(p[:, 0].min() + p[:, 0].max()) / 2, 0.0, 0.0])
    lens = p[np.abs(np.abs(p[:, 0] - shift[0]) - 35) < 20]
    shift[2] = (lens[:, 2].min() + lens[:, 2].max()) / 2
    shift[1] = p[np.abs(p[:, 0] - shift[0]) < 3, 1].min()
    return R, c0 + R.T @ shift


def maps(p):
    """Карты спереди по ячейкам GRID: передняя (min Y) и задняя (max Y) поверхность."""
    c = p.reshape(-1, 3, 3).mean(1)
    lo = c[:, [0, 2]].min(0)
    ix, iz = (np.floor((c[:, [0, 2]] - lo) / GRID).astype(int)).T
    nx, nz = ix.max() + 1, iz.max() + 1
    k = iz * nx + ix
    order = np.argsort(k)
    ks, ys = k[order], c[order, 1]
    starts = np.r_[0, np.flatnonzero(np.diff(ks)) + 1]
    ymin, ymax = np.full(nz * nx, np.nan), np.full(nz * nx, np.nan)
    ymin[ks[starts]], ymax[ks[starts]] = np.minimum.reduceat(ys, starts), np.maximum.reduceat(ys, starts)
    X, Z = lo[0] + (np.arange(nx) + 0.5) * GRID, lo[1] + (np.arange(nz) + 0.5) * GRID
    return X, Z, ymin.reshape(nz, nx), ymax.reshape(nz, nx)


def box(a, r):
    """Среднее по квадрату (2r+1)², края — повтор."""
    p = np.pad(a, r, mode="edge")
    return sum(p[r + dy:r + dy + a.shape[0], r + dx:r + dx + a.shape[1]]
               for dy in range(-r, r + 1) for dx in range(-r, r + 1)) / (2 * r + 1) ** 2


def contours(X, Z, field, level, pad_value=None):
    if pad_value is not None:
        X = np.r_[X[0] - GRID * np.arange(6, 0, -1), X, X[-1] + GRID * np.arange(1, 7)]
        Z = np.r_[Z[0] - GRID * np.arange(6, 0, -1), Z, Z[-1] + GRID * np.arange(1, 7)]
        field = np.pad(field, 6, constant_values=pad_value)
    segs = plt.contour(X, Z, field, levels=[level]).allsegs[0]
    plt.close("all")
    return sorted(segs, key=len, reverse=True)


def resample(path, n):
    """n точек по длине незамкнутой ломаной."""
    d = np.r_[0, np.cumsum(np.hypot(*np.diff(path, axis=0).T))]
    t = np.linspace(0, d[-1], n)
    return np.c_[np.interp(t, d, path[:, 0]), np.interp(t, d, path[:, 1])]


def smooth(path, r, closed):
    if closed:
        return sum(np.roll(path, k, 0) for k in range(-r, r + 1)) / (2 * r + 1)
    p = np.pad(path, ((r, r), (0, 0)), mode="edge")
    return sum(p[r + k:r + k + len(path)] for k in range(-r, r + 1)) / (2 * r + 1)


def symmetric_loop(right, left, n=120):
    """Замкнутый контур справа (по углу вокруг центра), усреднённый с зеркальным левым."""
    left = left * [-1, 1]
    c = (right.mean(0) + left.mean(0)) / 2
    th = np.linspace(-np.pi, np.pi, n, endpoint=False)
    def radius(p):
        a = np.arctan2(p[:, 1] - c[1], p[:, 0] - c[0]); r = np.hypot(*(p - c).T)
        o = np.argsort(a)
        return np.interp(th, a[o], r[o], period=2 * np.pi)
    r = (radius(right) + radius(left)) / 2
    r = sum(np.roll(r, k) for k in range(-2, 3)) / 5
    return np.c_[c[0] + r * np.cos(th), c[1] + r * np.sin(th)]


def symmetric_outline(path, n=90):
    """Силуэт фронта: правая половина (от верха по оси X=0 вниз до выреза под нос) усреднена с зеркальной левой."""
    path = path[:-1] if np.allclose(path[0], path[-1]) else path
    cross = np.flatnonzero(np.sign(path[:, 0]) != np.sign(np.roll(path[:, 0], -1)))
    top, notch = sorted(cross, key=lambda i: -path[i, 1])[:2]
    def chain(i, j):
        return path[np.r_[i:j + 1]] if i <= j else np.r_[path[i:], path[:j + 1]]
    a, b = chain(top, notch), chain(notch, top)
    right, left = (a, b[::-1]) if a[:, 0].mean() > 0 else (b[::-1], a)
    half = (resample(right, n) + resample(left * [-1, 1], n)) / 2
    half = smooth(half, 2, closed=False)
    half[0, 0] = half[-1, 0] = 0.0
    return np.r_[half, (half[-2:0:-1] * [-1, 1])]


def terms(x, z):
    return np.stack([np.ones_like(x), x**2, x**4, x**6, z, z**2, x**2 * z], -1)


def surface_fit(XX, ZZ, Y, mask):
    """Коэффициенты Y = многочлен по чётным степеням X и по Z (очки симметричны)."""
    return np.linalg.lstsq(terms(XX[mask], ZZ[mask]), Y[mask], rcond=None)[0].tolist()


def surface(c):
    return lambda x, z: float(terms(np.array(x, float), np.array(z, float)) @ c)


def erode(mask, r):
    p = np.pad(mask, r, constant_values=False)
    out = np.ones_like(mask)
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            out &= p[r + dy:r + dy + mask.shape[0], r + dx:r + dx + mask.shape[1]]
    return out


def analyse(p):
    X, Z, ymin, ymax = maps(p)
    XX, ZZ = np.meshgrid(X, Z)
    th = ymax - ymin
    inside = (~np.isnan(th)).astype(float)
    outline = contours(X, Z, box(inside, 1), 0.5, pad_value=0.0)[0]
    thick = box(np.where(np.isnan(th), 10.0, th), 2)
    lens_r, lens_l = sorted(contours(X, Z, thick, LENS_TH)[:2], key=lambda s: -s[:, 0].mean())
    bare = box(np.where(np.isnan(th), 0.0, th), 2)  # снаружи очков — ноль (вырез под нос не носоупор)
    pads = [s for s in contours(X, Z, np.where(np.abs(XX) < 25, bare, 0.0), PAD_TH) if len(s) > 20][:2]
    pad_r, pad_l = sorted(pads, key=lambda s: -s[:, 0].mean())
    pts = np.c_[XX.ravel(), ZZ.ravel()]
    in_lens = (Path(lens_r).contains_points(pts) | Path(lens_l).contains_points(pts)).reshape(th.shape)
    in_out = Path(outline).contains_points(pts).reshape(th.shape)
    ok = ~np.isnan(th)
    ring = erode(in_out & ~in_lens, 2) & ok & (np.abs(XX) < 64) & (th < 6.5)
    lens = erode(in_lens, 3) & ok
    pad_mask = erode(in_out & ~in_lens, 1) & ok & (th > PAD_TH) & (np.abs(XX) < 25)
    hinge = ok & (np.abs(XX) > 64) & (th > 6)
    hr = [(np.abs(XX[hinge & (s * XX > 0)]), ZZ[hinge & (s * XX > 0)], ymax[hinge & (s * XX > 0)]) for s in (1, -1)]
    return {
        "outline": symmetric_outline(outline),
        "lens": symmetric_loop(lens_r, lens_l),
        "pad": symmetric_loop(pad_r, pad_l, 60),
        "pad_back": float(np.nanpercentile(ymax[pad_mask], 75)),
        "hinge": [float(np.mean([h[0].min() for h in hr])), float(np.mean([h[0].max() for h in hr])),
                  float(np.mean([h[1].min() for h in hr])), float(np.mean([h[1].max() for h in hr])),
                  float(np.mean([np.nanmax(h[2]) for h in hr]))],
        "front": surface_fit(XX, ZZ, ymin, ring), "back": surface_fit(XX, ZZ, ymax, ring),
        "lens_front": surface_fit(XX, ZZ, ymin, lens), "lens_back": surface_fit(XX, ZZ, ymax, lens),
    }


def wire(points):
    c = Part.BSplineCurve()
    c.interpolate([V(x, 0, z) for x, z in points], PeriodicFlag=True)
    return Part.Wire(c.toShape())


def prism(points, y0=-20.0, depth=80.0):
    return Part.Face(wire(points)).extrude(V(0, depth, 0)).translate(V(0, y0, 0))


def sheet(f, sign):
    """Поверхность Y = f(x, z) на всю ширину очков, выдавленная вперёд (sign = -1) или назад (+1) — тело-резак."""
    grid = [[V(x, f(x, z), z) for z in np.linspace(-35, 35, 15)] for x in np.linspace(-85, 85, 35)]
    s = Part.BSplineSurface()
    s.interpolate(grid)
    return Part.Face(s).extrude(V(0, sign * 80, 0))


def build(a):
    front, back = sheet(surface(a["front"]), -1), sheet(surface(a["back"]), 1)
    holes = [prism(a["lens"]), prism(a["lens"] * [-1, 1])]
    frame = prism(a["outline"]).cut(front).cut(back)
    for side in (1, -1):
        pad = prism(a["pad"] * [side, 1]).cut(front)
        pad = pad.cut(Part.makeBox(60, 80, 80, V(-30, a["pad_back"], -40)))
        x0, x1, z0, z1, y1 = a["hinge"]
        hinge = Part.makeBox(x1 - x0, 60, z1 - z0, V(x0 if side > 0 else -x1, -20, z0)).cut(front)
        hinge = hinge.cut(Part.makeBox(200, 80, 80, V(-100, y1, -40)))
        frame = frame.fuse([pad, hinge])
    frame = frame.cut(holes).removeSplitter()
    lens_front, lens_back = sheet(surface(a["lens_front"]), -1), sheet(surface(a["lens_back"]), 1)
    lenses = [h.cut(lens_front).cut(lens_back) for h in holes]
    return frame, lenses


def main():
    v = load_stl(SCAN)
    R, origin = align(v)
    p = (v - origin) @ R.T
    a = analyse(p)
    frame, (lens_r, lens_l) = build(a)
    for name, s in (("Frame", frame), ("Lens_R", lens_r), ("Lens_L", lens_l)):
        assert s.isValid() and len(s.Solids) == 1, f"битая геометрия: {name}"
    with open(FIT, "w") as f:
        json.dump({k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in a.items()}, f)

    doc = App.newDocument("Glasses_Std")
    m = Mesh.Mesh(SCAN)
    m.decimate(0.05, 1 - SCAN_KEEP)
    mat = App.Matrix(*R[0], 0, *R[1], 0, *R[2], 0, 0, 0, 0, 1)
    mat.move(V(*(-R @ origin)))
    m.transform(mat)
    scan = doc.addObject("Mesh::Feature", "Scan")
    scan.Mesh = m
    scan.Label = "Скан Glasses_Std (облегчён, для сверки)"
    objs = {"Frame": frame, "Lens_R": lens_r, "Lens_L": lens_l}
    group = doc.addObject("App::DocumentObjectGroup", "Glasses")
    for name, shape in objs.items():
        o = doc.addObject("Part::Feature", name)
        o.Shape = shape
        group.addObject(o)
    if App.GuiUp:
        scan.ViewObject.Visibility = False
        scan.ViewObject.ShapeColor, scan.ViewObject.Transparency = (0.8, 0.8, 0.8), 50
        doc.getObject("Frame").ViewObject.ShapeColor = (0.07, 0.07, 0.08)
        for n in ("Lens_R", "Lens_L"):
            doc.getObject(n).ViewObject.ShapeColor, doc.getObject(n).ViewObject.Transparency = (0.75, 0.88, 1.0), 70
    doc.recompute()
    doc.saveAs(DOC)
    print("scan_glasses.py: сохранено в", DOC)


if os.environ.get("QT_QPA_PLATFORM") == "offscreen":  # без окна FreeCAD сам не закроется, даже после ошибки
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        os._exit(1)
    os._exit(0)
main()
