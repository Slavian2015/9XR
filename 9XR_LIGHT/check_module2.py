# check_module2.py — самопроверка готового Module2.FCStd (вариант 2, держатель-рамка GLUE) по списку требований пользователя.
# Перед ней: node optics/export_check.js module2_fit.json build/module2_check.json (расчёт страницы: стёкла, линза, лучи картинки).
# Запуск из 9XR_LIGHT: freecad.cmd check_module2.py  → build/check_module2.log (✓ / ✗ по пунктам). Модель не меняет.
import json
import os

import numpy as np
import FreeCAD as App
import Part
from FreeCAD import Vector as V

HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, "optics", "geometry.js"), encoding="utf-8").read()
GEO = json.loads(src[src.index("const GEO = ") + 12:src.rindex(";")])
FR = {k: np.array(GEO["frame"][k]) for k in ("o", "eu", "ey", "ez")}
local = lambda p: np.array([(np.array(p) - FR["o"]) @ FR[k] for k in ("eu", "ey", "ez")])
P = json.load(open(os.path.join(HERE, "module2_fit.json")))
CH = json.load(open(os.path.join(HERE, "build", "module2_check.json")))
doc = App.openDocument(os.path.join(HERE, "Module2.FCStd"))
sh = {n: doc.getObject(n).Shape for n in ("Holder_R", "Glass_1_R", "Glass_2_R", "Fresnel_R", "Display_1_R", "Display_2_R", "Camera_R", "Frame", "Lens_R", "Temple_R")}
face = doc.getObject("Face").Mesh
parts = ("Glass_1_R", "Glass_2_R", "Fresnel_R", "Display_1_R", "Display_2_R", "Camera_R")
out, bad = [], []


def report(ok, text):
    out.append(("✓ " if ok else "✗ ") + text)
    if not ok:
        bad.append(text)


# 1. тела целые; держатель — одна деталь
report(all(s.isValid() for s in sh.values()) and len(sh["Holder_R"].Solids) == 1,
       f"тела целые, держатель — одна деталь ({len(sh['Holder_R'].Solids)} тел), {sh['Holder_R'].Volume / 1000:.2f} см³ ≈ {sh['Holder_R'].Volume / 1000 * 1.24:.1f} г")

# 2. детали друг друга и держатель не касаются
names = parts + ("Holder_R",)
touch = [f"{a} и {b} {sh[a].common(sh[b]).Volume:.2f} мм³" for i, a in enumerate(names) for b in names[i + 1:] if sh[a].common(sh[b]).Volume > 0.01]
report(not touch, "детали друг друга и держатель не касаются" + (": " + ", ".join(touch) if touch else ""))

# 3. оправа и линза очков: держатель, стёкла, линза — нет; дисплеи — только гибкий шлейф (за жёсткой частью к виску)
glass_hits = []
for n in names:
    for g in ("Frame", "Lens_R", "Temple_R"):
        c = sh[n].common(sh[g])
        if c.Volume <= 0.05:
            continue
        if n.startswith("Display"):
            k = n[8]
            rigid_end = GEO["u_mid"] + P.get("C_U", 0) + P.get(f"D{k}_U", 0) + P[f"D{k}_W"] / 2
            umin = min(local(v.Point)[0] for v in c.Vertexes)
            if umin > rigid_end - 0.5:
                continue   # шлейф гибкий
        glass_hits.append(f"{n} в {g} {c.Volume:.1f} мм³")
report(not glass_hits, "в оправу, линзу и дужку очков ничего не заходит (у дисплеев — только гибкие шлейфы)" + (": " + ", ".join(glass_hits) if glass_hits else ""))

# 4. до лица — не ближе 1 мм (лучом вдоль Y от точек деталей до сетки лица)
gaps = {}
for n in names:
    pts = np.array([tuple(v) for v in sh[n].tessellate(0.5)[0]])[::3]
    g = []
    for p in pts:
        hit = face.nearestFacetOnRay((p[0], p[1] - 80, p[2]), (0, 1, 0))
        if hit:
            g.append(min(q[1] for q in hit.values()) - p[1])
    gaps[n] = min(g) if g else 99
report(min(gaps.values()) >= 1.0, "до лица не ближе 1 мм: " + ", ".join(f"{n[:-2]} {v:.1f}" for n, v in gaps.items()))

# 5. сборка: стёкла выходят вперёд (к линзе очков); дисплеи и линза снимаются назад по своей нормали
ey = V(*FR["ey"])
moves = {"Glass_1_R": -ey, "Glass_2_R": -ey, "Fresnel_R": V(*np.negative(CH["lens"]["axis"])),
         "Display_1_R": V(*np.negative(CH["displays"][0]["n"])), "Display_2_R": V(*np.negative(CH["displays"][1]["n"])),
         "Camera_R": V(*np.negative(CH["lens"]["axis"]))}   # камера — по оси, как линза
stuck = []
for n, d in moves.items():
    for t in (0.5, 1, 2, 3, 5, 8, 12):
        v = sh[n].translated(d * t).common(sh["Holder_R"]).Volume
        if v > 0.05:
            stuck.append(f"{n} упирается через {t} мм ({v:.1f} мм³)")
            break
report(not stuck, "сборка: стёкла вставляются спереди, дисплеи, линза и камера ставятся сзади свободно" + (": " + "; ".join(stuck) if stuck else ""))

# 6. концы стёкол у носа — под линзой (со стороны глаза их не видно)
lens_loc = sh["Fresnel_R"].copy()
lens_loc.transformShape(App.Matrix(*(v for r in range(3) for v in (FR["eu"][r], FR["ey"][r], FR["ez"][r], FR["o"][r])), 0, 0, 0, 1).inverse())
hidden = []
for k, pl in zip("12", CH["plates"]):
    e = local(pl[3])   # дальний конец, край у носа
    sl = lens_loc.common(Part.makeBox(200, 200, 0.2, V(-50, -50, e[2] - 0.1)))
    edge_u = sl.BoundBox.XMin if sl.Volume > 0 else None
    hidden.append((k, e[0], edge_u))
report(all(eu is not None and u >= eu - 0.05 for _, u, eu in hidden),
       "концы стёкол у носа — под линзой: " + ", ".join(f"стекло {k} u {u:.1f} ≥ линза {eu if eu is None else round(eu, 1)}" for k, u, eu in hidden))

# 7. лучи картинки не задевают держатель (каждый отрезок пути, без 0.1 мм у концов)
blocked = []
for ray in CH["rays"]:
    for a, b in zip(ray[:-1], ray[1:]):
        a, b = np.array(a), np.array(b)
        d = b - a
        L_ = np.linalg.norm(d)
        if L_ < 0.3:
            continue
        seg = Part.LineSegment(V(*(a + d * 0.1 / L_)), V(*(b - d * 0.1 / L_))).toShape()
        if any(sh[n_].common(seg).Length > 0.02 for n_ in ("Holder_R", "Camera_R")):
            blocked.append(np.round(local((a + b) / 2), 1).tolist())
            break
report(not blocked, f"лучи картинки держатель и камеру не задевают ({len(CH['rays'])} лучей)" + (f": задето {len(blocked)}, например у (u, y, z) {blocked[:3]}" if blocked else ""))

# 8. страница = CAD: углы стёкол, центр и высота линзы
dev = []
for k, pl in zip("12", CH["plates"]):
    verts = np.array([tuple(v.Point) for v in sh[f"Glass_{k}_R"].Vertexes])
    dev.append(max(np.min(np.linalg.norm(verts - np.array(c), axis=1)) for c in pl))
U = np.array(CH["lens"]["U"])
lv = np.array([tuple(v.Point) for v in sh["Fresnel_R"].Vertexes])
h_cad = float((lv @ U).max() - (lv @ U).min())
report(max(dev) <= 0.6 and abs(h_cad - CH["lens"]["height"]) <= 0.3,
       f"страница = CAD: углы стёкол расходятся до {max(dev):.2f} мм (фаска сзади ≤ 0.6), высота линзы {h_cad:.1f} / {CH['lens']['height']:.1f} мм")

pic = CH["picture"]
out.append(f"картинка {pic['wall_cm'][0]:.0f} × {pic['wall_cm'][1]:.0f} см на стене в 1 м; резко верх {pic['focus'][0][0]:.1f}/{pic['focus'][0][1]:.1f}, "
           f"низ {pic['focus'][1][0]:.1f}/{pic['focus'][1][1]:.1f} дптр")
out.append("ИТОГ: " + ("всё в порядке" if not bad else f"замечаний {len(bad)}"))
open(os.path.join(HERE, "build", "check_module2.log"), "w", encoding="utf-8").write("\n".join(out) + "\n")
os._exit(0)
