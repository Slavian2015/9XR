# render.py — картинка текущего состояния модели (4 вида) → state.png для state.md.
# Запуск: QT_QPA_PLATFORM=offscreen FreeCAD render.py   (предупреждения про GL context — норма)
# Очки из скана: RENDER_DOC=Glasses_Std QT_QPA_PLATFORM=offscreen FreeCAD render.py  → state_std.png
# Рисует то, что видимо в документе (как в FreeCAD), файл .FCStd не сохраняет.
import os
import re
import tempfile

import FreeCAD as App
import FreeCADGui as Gui
import Part
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
DOC = os.environ.get("RENDER_DOC", "9XR_LIGHT")
# разрез правого окуляра чуть позади плоскости лучей (прототип: X ≈ 32.5…34.5), чтобы их не закрыть;
# кадр разреза: центр по Y, по Z и высота кадра (вдоль Y), мм; файл картинки
SECTION_X, DETAIL, OUT = {"9XR_LIGHT": (32.0, (11, 0, 38), "state.png"),
                          "Glasses_Std": (35.0, (15, 0, 40), "state_std.png")}[DOC]
# камера смотрит вдоль −X, вверх кадра — +Y (к глазу), вправо — −Z: оправа снизу, верх окуляра слева
SECTION_CAM = App.Rotation(App.Vector(0, 1, 0), 90)
# подпись, камера (метод вида или ориентация), габариты по (гориз., верт.) или None — fitAll,
# доворот вокруг Z, разрез
VIEWS = [("Спереди", "viewFront", ("XLength", "ZLength"), 0, False),
         ("Сверху", "viewTop", ("XLength", "YLength"), 0, False),
         ("Разрез правого окуляра: оправа внизу, глаз сверху", SECTION_CAM, None, 0, True),
         ("Изометрия сзади", "viewIsometric", None, 180, False)]
W, H = 900, 600


def section_copies(doc, shown):
    """Временные непрозрачные ломтики видимых тел толщиной 0.5 мм у плоскости X = SECTION_X:
    за разрезом ничего не видно, остаётся чистый профиль. Линии (лучи) не режем — они видны целиком."""
    keep = Part.makeBox(0.5, 400, 400, App.Vector(SECTION_X - 0.5, -200, -200))
    copies = []
    for o in (o for o in shown if o.Shape.Solids and o.Shape.BoundBox.intersect(keep.BoundBox)):  # остальные не режем — долго
        s = o.Shape.common(keep)
        if s.Volume > 1e-6:
            c = doc.addObject("Part::Feature", "Section")
            c.Shape = s
            c.ViewObject.ShapeColor = o.ViewObject.ShapeColor
            copies.append(c)
    return copies


def main():
    doc = App.openDocument(os.path.join(HERE, DOC + ".FCStd"))
    shown = [o for o in doc.Objects if o.isDerivedFrom("Part::Feature") and o.Visibility]
    for o in doc.Objects:
        if o.isDerivedFrom("Mesh::Feature"):
            o.ViewObject.Visibility = False  # голова (сетки из fit_head.py) закрыла бы виды; файл не сохраняется
    box = App.BoundBox()
    for o in shown:
        box.add(o.Shape.BoundBox)

    view = Gui.activeDocument().activeView()
    view.setAnimationEnabled(False)  # иначе снимок ловит камеру на середине поворота
    view.setCameraType("Orthographic")
    sheet = Image.new("RGB", (2 * W, 2 * H), "white")
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 30)
    except OSError:
        font = ImageFont.load_default()
    with tempfile.TemporaryDirectory() as tmp:
        for i, (title, camera, extent, turn, cut) in enumerate(VIEWS):
            copies = section_copies(doc, shown) if cut else []
            for o in shown:
                o.ViewObject.Visibility = not cut or not o.Shape.Solids
            if isinstance(camera, str):
                getattr(view, camera)()
            else:
                view.setCameraOrientation(camera)
            if turn:
                view.setCameraOrientation(App.Rotation(App.Vector(0, 0, 1), turn).multiply(view.getCameraOrientation()))
            view.fitAll()
            cam = view.getCamera()
            if extent:  # fitAll берёт описанную сферу — на плоских видах модель мелкая
                w, h = (getattr(box, e) for e in extent)
                cam = re.sub(r"height [\d.e+-]+", f"height {max(h, w * H / W) * 1.1}", cam)
            if cut:  # крупный план: сдвигаем центр кадра, расстояние камеры не трогаем
                x = re.search(r"position ([-\d.e+]+)", cam).group(1)
                cam = re.sub(r"position [^\n]+", f"position {x} {DETAIL[0]} {DETAIL[1]}", cam)
                cam = re.sub(r"height [\d.e+-]+", f"height {DETAIL[2]}", cam)
            view.setCamera(cam)
            Gui.updateGui()
            path = os.path.join(tmp, f"{i}.png")
            view.saveImage(path, W, H, "White")
            for c in copies:
                doc.removeObject(c.Name)
            tile = Image.open(path).convert("RGB")
            draw = ImageDraw.Draw(tile)
            draw.rectangle(draw.textbbox((20, 15), title, font=font), fill="white")  # подпись поверх модели читаема
            draw.text((20, 15), title, fill=(40, 40, 40), font=font)
            sheet.paste(tile, ((i % 2) * W, (i // 2) * H))
    sheet.save(os.path.join(HERE, OUT))
    App.closeDocument(doc.Name)
    print(f"render.py: {OUT} обновлён")


if os.environ.get("QT_QPA_PLATFORM") == "offscreen":  # без окна FreeCAD сам не закроется, даже после ошибки
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        os._exit(1)
    os._exit(0)
main()
