# glasses.py — параметрическая модель очков, восстановлена по фото из DATA/.
# Обновляет на месте группу "Glasses", окуляры-крышки Eyepiece_R/L и дисплеи Display_R/L
# (копии твоей модели OLED_Display) в 9XR_LIGHT.FCStd. Остальные объекты не трогает.
# В открытом FreeCAD (Вид → Панели → Консоль Python):
#   exec(open("/home/winsbar/PycharmProjects/9XR/9XR_LIGHT/glasses.py").read())
# Без окна (файл не должен быть открыт в FreeCAD):  QT_QPA_PLATFORM=offscreen FreeCAD glasses.py
# Оси: X — вправо (смотрим на очки спереди), Y — назад к ушам, Z — вверх.
# Ноль: центр моста на передней плоскости; Z=0 — горизонталь через центры линз.
import math
import os

import FreeCAD as App
import Part
from FreeCAD import Vector as V

# ---- размеры, мм (сняты по фото с линейкой ±2%, проверить штангенциркулем) ----
RIM_W, RIM_H = 57.7, 50.9      # внешний габарит одного ободка
RIM_FACE = 2.2                 # ширина ободка спереди (проём линзы ≈ 53.3 × 46.5)
RIM_DEPTH = 4.0                # толщина фронта спереди-назад
GAP = 12.7                     # зазор между ободками у носа на уровне Z=0
WRAP = 8.5                     # изгиб фронта назад, градусов на сторону
BRIDGE_Z = (10.4, 15.6)        # мост: верх арки / верх моста
END_Z = (7.3, 16.1)            # концевик (узел шарнира): низ / верх
END_OUT, END_DEPTH = 3.8, 6.5  # концевик: выступ за ободок / глубина назад
TEMPLE_LEN = 145.0             # длина дужки — стандарт, по фото не мерилась
TEMPLE_BEND_AT = 105.0         # начало загиба за ухо
TEMPLE_BEND = 35.0             # угол загиба, градусов
TEMPLE_W = (4.5, 3.0)          # толщина дужки: у шарнира / на конце
TEMPLE_H = (6.0, 4.0)          # высота дужки: у шарнира / на конце
PANTO = 8.0                    # дужки уходят назад и вниз, градусов
SPLAY = 3.0                    # дужки сходятся внутрь, градусов
LENS_T = 2.0                   # толщина линзы
EYEPIECE_T = 9.0               # окуляр-крышка изнутри: наибольшая толщина (было 8; весь профиль скатов +1 мм)
STEP_GAP = 1.0                 # «кнопка» окуляра входит в проём ободка: меньше проёма на столько по краю
STEP_DEPTH = 0.8               # глубина «кнопки» к линзе (в модели от ободка до линзы 1 мм — уточнить замером)
LID_GAP = 0.0                  # зазор между задней стороной оправы и крышкой (например, магниты); кнопка удлиняется
FRONT_FILL = 0.0               # окуляр продлён вперёд за плоскость оправы на столько: у изогнутой оправы (Glasses_Std)
                               # scan_eyepiece.py срезает его точно по её задней стороне; здесь оправа плоская
# Со стороны глаза окуляр срезан двумя скатами (гребень — где они встречаются, не выше EYEPIECE_T).
# Глубины — мм от оправы к глазу, высоты Z — от оси линз, углы — к плоскости оправы. Их и подбираем:
GLASS_D, GLASS_ANGLE = 3.0, 9.9                       # стёклышко: глубина у верхнего края окуляра, угол
                                                      # (было 2 мм / 11.5°: верх поднят на 1 мм, край у гребня на месте)
# дисплей: глубина и высота нижнего края, угол. 35° — три отражения и луч в зрачке; при толщине 8 мм
# нижний край был 0.25 (зелёный в центре зрачка), теперь +1 мм, верх дисплея ≈ EYEPIECE_T
DISPLAY_D, DISPLAY_Z0, DISPLAY_ANGLE = 1.25, -19.3, 35.0
DISPLAY_BED = 1.0              # под дисплеем окуляр толще на столько (по нормали) — из этого слоя гнездо
DISPLAY_LEDGE, NEST_GAP = 1.0, 0.2  # полочки под дисплеем снизу и по торцам; зазор дисплея в гнезде
GLASS_T = 1.0                  # стёклышко на скате: толщина пластины
EYE_SIDE = 51.9                # у виска окуляр обрезан вертикально на этом u — рядом стоймя стоит переходник шлейфа;
                               # рамка идёт вдоль среза, стёклышко лежит на ней на 1 мм
GROOVE = (3.0, 7.0, 12.0)      # канавка для проводов поверху: верх окуляра ниже контура ободка на столько (по нормали),
                               # от Z со стороны виска до Z со стороны носа; стёклышко — по-прежнему во весь контур
FRAME_W = 2.0                  # от окуляра остаётся рамка такой ширины по краю (на ней лежит стёклышко), внутри пусто,
SHELF_T = 1.0                  # кроме полки дисплея: толщина под плоскостью экрана (с утолщением — 2 мм), до стенок рамки
NOSE_CUT = (5.6, -5.0, 10.0)   # у носоупора носовой край окуляра сдвинут к виску на столько, по форме ободка
                               # между Z от и до; выше и ниже — прямо, пока не сойдётся с контуром
# Электроника: справа детали ставишь ты сам (ESP32 = XIAO v002 без модуля камеры, кнопка Touch_R, переходник шлейфа
# Connector_R) — glasses.py их не двигает; слева — зеркально, вместо ESP32 на её месте батарейка. Кейс — по ним. Размеры, мм:
BATTERY = (21.0, 17.8, 4.2)    # батарейка: длина × ширина × толщина (как плата ESP32 без камеры) — уточнить по покупке
CAPSULE_WALL, CAPSULE_GAP = 1.5, 0.5  # кейс электроники (открыт снаружи — там будет крышка): стенка; зазор до плат
CASE_TILT, CASE_PIVOT = 7.0, (62.0, -21.0)  # кейс с деталями наклонён вдоль дужки: перед выше, градусов; ось
                                            # наклона вдоль X через (Y, Z) — у заднего низа кейса
FLEX_ENTRY = (3.5, 5.0)        # вход хвостика шлейфа дисплея в кейс — окно во внутренней стенке кейса, сдвинутое от места,
                               # где её пересекает прямой шлейф модели: ближе к ESP32 (назад), выше; мм. Шлейф гибкий —
                               # выходит из гнезда дисплея со стороны глаза, в стенке окуляра и в перемычке дыр нет
USB_ROOM, WIRE_HOLE = 2.5, (5.0, 4.0)  # канал к USB-C назад: запас вокруг разъёма под штекер; отверстие для проводов
                                       # в крышке кейса спереди у окуляра: вдоль дужки × поперёк
CAPSULE_SWEEP, CAPSULE_ROUND, CAPSULE_BEVEL = 20.0, 2.5, 1.2  # задняя стенка скошена назад кверху, градусов;
                                                              # скругление рёбер вдоль дужки; скосы по краям боковин
# Лучи из центра экрана правого дисплея: дисплей → линза → стёклышко → линза → глаз (зеркальные отражения)
RAY_AIM, RAY_FAN = 0.0, 5.0    # зелёный — под RAY_AIM° к нормали экрана (+ к стёклышку), красный/синий ∓/±RAY_FAN°
EYE_DIST, PUPIL_R = 13.0, 2.0  # зрачок: от задней стороны линзы, напротив её центра; радиус

# Внешний контур ободка с фото, нормирован в 1×1: u — к виску, v — вверх
SHAPE = [(-.497, 0), (-.49, -.098), (-.451, -.186), (-.398, -.26), (-.344, -.326), (-.282, -.38),
         (-.219, -.426), (-.151, -.464), (-.077, -.485), (-.002, -.495), (.075, -.5), (.157, -.498),
         (.242, -.481), (.318, -.434), (.378, -.362), (.429, -.283), (.472, -.196), (.493, -.099),
         (.498, 0), (.5, .1), (.484, .2), (.442, .291), (.39, .373), (.326, .444), (.243, .481),
         (.155, .489), (.075, .495), (-.002, .5), (-.08, .499), (-.162, .499), (-.246, .479),
         (-.315, .423), (-.379, .359), (-.452, .295), (-.496, .204), (-.498, .099)]

def contour(offset=0.0):
    """Контур ободка в плоскости XZ (u=0 — носовой край), offset<0 — внутрь."""
    c = Part.BSplineCurve()
    c.interpolate([V((u + 0.5) * RIM_W, 0, v * RIM_H) for u, v in SHAPE], PeriodicFlag=True)
    if offset:  # свой отступ по нормали: makeOffset2D даёт невалидную призму
        pts = []
        for i in range(120):
            t = c.FirstParameter + (c.LastParameter - c.FirstParameter) * i / 120
            tan = c.tangent(t)[0]
            pts.append(c.value(t) + V(tan.z, 0, -tan.x).normalize() * offset)
        c = Part.BSplineCurve()
        c.interpolate(pts, PeriodicFlag=True)
    return Part.Wire(c.toShape())


def prism(wire, y0, depth):
    return Part.Face(wire).extrude(V(0, depth, 0)).translate(V(0, y0, 0))


def to_right(shape):
    """Локальная система ободка → правая половина очков (изгиб + сдвиг от центра)."""
    return shape.rotate(V(), V(0, 0, 1), WRAP).translate(V(GAP / 2, 0, 0))


def right_point(u, y, z):
    a = math.radians(WRAP)
    return V(GAP / 2 + u * math.cos(a) - y * math.sin(a), u * math.sin(a) + y * math.cos(a), z)


def mirrored(shape):
    return shape.mirror(V(), V(1, 0, 0))


def temple():
    """Правая дужка: протяжка эллипса (сужается к концу) по прямой + загиб за ухо."""
    start = right_point(RIM_W + END_OUT - TEMPLE_W[0] / 2, END_DEPTH - 1, sum(END_Z) / 2)
    s_ = math.radians(SPLAY)
    d, side, up = V(-math.sin(s_), math.cos(s_), 0), V(math.cos(s_), math.sin(s_), 0), V(0, 0, 1)
    r_bend = 25.0
    a0, a1 = math.radians(PANTO), math.radians(PANTO + TEMPLE_BEND)

    def tangent(a):  # направление вдоль дужки при наклоне a вниз
        return d * math.cos(a) - up * math.sin(a)

    def normal(a):  # «вверх» поперёк дужки
        return d * math.sin(a) + up * math.cos(a)

    p1 = start + tangent(a0) * TEMPLE_BEND_AT
    centre = p1 - normal(a0) * r_bend
    p2 = centre + normal(a1) * r_bend
    p3 = p2 + tangent(a1) * (TEMPLE_LEN - TEMPLE_BEND_AT - r_bend * (a1 - a0))
    arc = Part.Arc(p1, centre + normal((a0 + a1) / 2) * r_bend, p2).toShape()
    path = Part.Wire([Part.LineSegment(start, p1).toShape(), arc, Part.LineSegment(p2, p3).toShape()])

    def section(p, a, w, h):
        return Part.Wire(Part.Ellipse(p + normal(a) * (h / 2), p + side * (w / 2), p).toShape())

    ends = [section(start, a0, TEMPLE_W[0], TEMPLE_H[0]), section(p3, a1, TEMPLE_W[1], TEMPLE_H[1])]
    return path.makePipeShell(ends, True, True)


def slopes():
    """Скаты как y(z) в системе ободка (y — к глазу, z — вверх): стёклышко, дисплей."""
    tg, td = math.tan(math.radians(GLASS_ANGLE)), math.tan(math.radians(DISPLAY_ANGLE))
    lid = RIM_DEPTH + LID_GAP
    return (lambda z: lid + GLASS_D + tg * (RIM_H / 2 - z),
            lambda z: lid + DISPLAY_D + td * (z - DISPLAY_Z0))


def above(line):
    """Всё со стороны глаза от ската y = line(z) по всей высоте — вычитается из корпуса окуляра."""
    far = max(line(-40), line(40)) + 10
    pts = [V(-5, line(-40), -40), V(-5, line(40), 40), V(-5, far, 40), V(-5, far, -40)]
    return Part.Face(Part.makePolygon(pts + pts[:1])).extrude(V(RIM_W + 10, 0, 0))


def display_axes():
    """Вверх по скату дисплея и нормаль от ската к глазу, в плоскости (y, z)."""
    a = math.radians(DISPLAY_ANGLE)
    return V(0, math.sin(a), math.cos(a)), V(0, math.cos(a), -math.sin(a))


def bed_line(dn=DISPLAY_BED):
    """Скат дисплея, сдвинутый по нормали на dn (к глазу +): по умолчанию поверхность утолщения под дисплеем,
    -SHELF_T — низ полки дисплея."""
    display_line = slopes()[1]
    return lambda z: display_line(z) + dn / math.cos(math.radians(DISPLAY_ANGLE))


def display_matrix(oled):
    """Из системы модели OLED_Display в систему ободка: экран на нижний скат, к линзе; нижний край
    на DISPLAY_D от оправы, центр экрана над центром линзы по ширине, шлейф к виску.
    Экран — самая большая плоская грань модели. Возвращает матрицу и габариты экрана."""
    t, n = display_axes()
    screen = max(oled.Faces, key=lambda f: f.Area)
    rot = App.Matrix(t.x, 1, n.x, 0, t.y, 0, n.y, 0, t.z, 0, n.z, 0)    # X модели — по скату, Y — к виску, Z — к глазу
    centre = V(RIM_W / 2, RIM_DEPTH + LID_GAP + DISPLAY_D, DISPLAY_Z0) + t * (screen.BoundBox.XLength / 2)
    rot.move(centre - rot.multVec(screen.CenterOfMass))
    return rot, screen.BoundBox


def display_on_slope(oled):
    disp = oled.copy()
    disp.Placement = App.Placement(display_matrix(oled)[0])
    return to_right(disp)


def nest(oled):
    """Гнездо дисплея: карман в утолщении над плоскостью экрана (зазор NEST_GAP, выход шлейфа к виску)
    и окно под экраном к линзе. Дисплей лежит только на полочках DISPLAY_LEDGE снизу и по торцам;
    со стороны гребня полочки нет — туда уходит свет. Координаты — в системе модели дисплея.
    Возвращает карман и окно по отдельности: окно режет только полку, стенки рамки под дисплеем целы."""
    rot, sb = display_matrix(oled)
    c, e = NEST_GAP, DISPLAY_LEDGE
    pocket = Part.makeBox(sb.XLength + 2 * c, sb.YLength + 2 * c, 5, V(sb.XMin - c, sb.YMin - c, 0))
    pocket = pocket.fuse(Part.makeBox(9, 40, 5, V(-4.5, sb.YMax, 0)))  # выход шлейфа
    window = Part.makeBox(sb.XLength - e + c, sb.YLength - 2 * e, 30, V(sb.XMin + e, sb.YMin + e, -30))
    pocket.transformShape(rot)
    window.transformShape(rot)
    return pocket, window


def hollow(window=None):
    """Середина окуляра: всё дальше FRAME_W от края (контур ободка и вырез у носа), насквозь — кроме полки
    дисплея SHELF_T под плоскостью экрана вместе с утолщением над ней, от стенки до стенки; в полке окно.
    Над окном к гребню полка не остаётся (была перегородка ≈0.6 мм до стёклышка): окно продлено туда на 2 мм."""
    inside = prism(contour(-FRAME_W), RIM_DEPTH - STEP_DEPTH - FRONT_FILL - 1,
                   EYEPIECE_T + LID_GAP + STEP_DEPTH + FRONT_FILL + 2)
    shelf = above(bed_line(-SHELF_T))
    if window is not None:
        shelf = shelf.cut(window.fuse(window.translated(display_axes()[0] * 2)))
    inside = inside.cut(side_cut(-FRAME_W))  # рамка вдоль среза у виска
    return inside.cut(nose_cut(FRAME_W)).cut(groove(FRAME_W)).cut(shelf)


def nose_cut(grow=0.0):
    """Вырез под носоупор ровной кромкой: носовой край ободка на высоте NOSE_CUT[1]..NOSE_CUT[2], сдвинутый
    к виску на NOSE_CUT[0]; выше и ниже кромка идёт прямо до встречи с контуром. Насквозь по толщине.
    grow — кромка дальше к виску на столько по нормали (внутренний край рамки)."""
    shift, z1, z2 = NOSE_CUT
    face = Part.Face(contour())
    edge = []
    for i in range(31):
        z = z1 + (z2 - z1) * i / 30
        cross = face.section(Part.LineSegment(V(-10, 0, z), V(RIM_W / 2, 0, z)).toShape())
        edge.append(V(min(p.Point.x for p in cross.Vertexes) + shift, 0, z))
    pts = [V(-20, 0, -40), V(edge[0].x, 0, -40)] + edge + [V(edge[-1].x, 0, 40), V(-20, 0, 40)]
    face = Part.Face(Part.makePolygon(pts + pts[:1]))
    if grow:
        face = face.makeOffset2D(grow)
    return face.extrude(V(0, 40, 0)).translate(V(0, -10, 0))


def side_cut(shift=0.0):
    """Всё со стороны виска от вертикали u = EYE_SIDE + shift (срез окуляра у виска под переходник шлейфа)."""
    return Part.makeBox(40, 60, 80, V(EYE_SIDE + shift, -20, -40))


def groove(grow=0.0):
    """Канавка для проводов поверху: полоса между контуром ободка и контуром, отступившим внутрь на GROOVE[0],
    выше Z = GROOVE[1] со стороны виска и GROOVE[2] со стороны носа; насквозь по толщине. grow — как в nose_cut."""
    depth, z_temple, z_nose = GROOVE
    band = prism(contour(1.0), -10, 40).cut(prism(contour(-depth - grow), -11, 42))
    zone = Part.makeBox(RIM_W / 2 + 20, 42, 60, V(RIM_W / 2, -11, z_temple - grow))
    return band.common(zone.fuse(Part.makeBox(RIM_W / 2 + 20, 42, 60, V(-20, -11, z_nose - grow))))


def glass_plate(eyepiece):
    """Стёклышко толщиной GLASS_T на скате под стёклышко — по форме этой грани окуляра, у виска на 1 мм короче среза."""
    glass_line = slopes()[0]
    b = math.radians(GLASS_ANGLE)
    normal = V(0, math.cos(b), math.sin(b))  # от ската к глазу
    faces = [f for f in eyepiece.Faces if f.Surface.TypeId == "Part::GeomPlane"
             and abs(f.normalAt(0, 0).dot(normal)) > 0.9999
             and abs(f.CenterOfMass.y - glass_line(f.CenterOfMass.z)) < 1e-3]
    plates = [f.extrude(normal * GLASS_T) for f in faces]
    glass = plates[0].fuse(plates[1:]).removeSplitter() if len(plates) > 1 else plates[0]
    return glass.cut(side_cut(-1))


def eyepiece_parts(oled=None):
    """Правые окуляр-крышка, стёклышко и дисплей — уже на месте (to_right).
    Окуляр: корпус по внешнему контуру ободка + «кнопка» в проём ободка к линзе, со стороны глаза скаты: сверху под
    стёклышко, снизу под дисплей (утолщение с гнездом); вырез у носоупора. Стёклышко снимается со сплошного корпуса,
    потом середина выбирается до рамки — остаётся полка дисплея."""
    body = prism(contour(), RIM_DEPTH + LID_GAP - FRONT_FILL, EYEPIECE_T + FRONT_FILL)
    button = prism(contour(-(RIM_FACE + STEP_GAP)), RIM_DEPTH - STEP_DEPTH, STEP_DEPTH + LID_GAP)
    eyepiece = body.fuse(button).cut(above(slopes()[0])).cut(above(bed_line())).cut(nose_cut()).cut(side_cut())
    window = None
    if oled is not None:
        pocket, window = nest(oled)
        eyepiece = eyepiece.cut(pocket.cut(side_cut(-FRAME_W - 0.5)))  # гнездо и канал шлейфа — стенка у виска целая
    solid = eyepiece if window is None else eyepiece.cut(window)  # у гребня окно выходит на скат стёклышка
    parts = {"Eyepiece_R": to_right(eyepiece.cut(groove()).cut(hollow(window)).removeSplitter()),  # стёклышко — до канавки
             "Glass_R": to_right(glass_plate(solid.removeSplitter()))}
    if oled is not None:
        parts["Display_R"] = display_on_slope(oled)
    return parts


def build(oled=None):
    outer, hole = contour(), contour(-RIM_FACE)
    rim = prism(outer, 0, RIM_DEPTH).cut(prism(hole, -1, RIM_DEPTH + 2))  # без скругления: оно ломает булевы
    opening = prism(hole, -5, 20)  # вырезает всё, что залезло в проём линзы

    end = Part.makeBox(END_OUT + 3, END_DEPTH, END_Z[1] - END_Z[0], V(RIM_W - 3, 0, END_Z[0]))
    end = end.makeFillet(1.0, end.Edges).cut(opening)

    pad = Part.makeSphere(1).transformGeometry(App.Matrix(1.2, 0, 0, 0, 0, 4.2, 0, 0, 0, 0, 6, 0))
    pad = pad.rotate(V(), V(0, 0, 1), -25).translate(V(2.95, 7.2, 2.5))  # литой носоупор

    lens = prism(contour(-RIM_FACE + 0.6), (RIM_DEPTH - LENS_T) / 2, LENS_T)

    right = [to_right(s) for s in (rim, end, pad)]
    open_r = to_right(opening)
    arc = Part.Arc(V(-11, 0, 8.6), V(0, 0, BRIDGE_Z[0]), V(11, 0, 8.6)).toShape()
    top = [V(11, 0, 8.6), V(11, 0, BRIDGE_Z[1]), V(-11, 0, BRIDGE_Z[1]), V(-11, 0, 8.6)]
    bridge = Part.Face(Part.Wire([arc] + Part.makePolygon(top).Edges)).extrude(V(0, RIM_DEPTH, 0))
    bridge = bridge.cut(open_r).cut(mirrored(open_r))

    frame = bridge.multiFuse(right + [mirrored(s) for s in right]).removeSplitter()
    lens_r, temple_r = to_right(lens), temple()
    parts = {"Frame": frame, "Lens_R": lens_r, "Lens_L": mirrored(lens_r),
             "Temple_R": temple_r, "Temple_L": mirrored(temple_r)}
    for name, shape in eyepiece_parts(oled).items():
        parts[name], parts[name[:-1] + "L"] = shape, mirrored(shape)
    return parts


def electronics(doc):
    """Слева — зеркально твоей раскладке справа: кнопка и переходник — копии Touch_R/Connector_R, батарейка BATTERY
    на месте ESP32 (по её плате: вдоль, поперёк и толщина от низа платы)."""
    esp = doc.getObject("XIAO_ESP32S3_Sense_v002")
    local = esp.Shape.copy()
    local.Placement = App.Placement()
    pcb = max(local.Solids, key=lambda s: s.Volume).BoundBox
    battery = Part.makeBox(BATTERY[0], BATTERY[2], BATTERY[1],
                           V(pcb.Center.x - BATTERY[0] / 2, pcb.YMin, pcb.Center.z - BATTERY[1] / 2))
    battery.transformShape(esp.Placement.toMatrix())
    return {"Battery_L": mirrored(battery), "Touch_L": mirrored(doc.getObject("Touch_R").Shape),
            "Connector_L": mirrored(doc.getObject("Connector_R").Shape)}


def capsule(parts, items):
    """Кейс для микросхем у правой дужки вокруг твоей раскладки (items — ESP32, кнопка, переходник как стоят); сливается
    с окуляром в одну деталь. Внутри — одна свободная полость (коробочка, стенка CAPSULE_WALL), открыта снаружи — там
    будет крышка; сзади канал к USB-C под штекер, сверху спереди отверстие для проводов (в канавку окуляра).
    Форма сбоку: дно по нижним краям деталей, к затылку только
    поднимается скосами 45°; верх ровный — над деталями (к дужке не привязан); задняя стенка скошена назад кверху
    (CAPSULE_SWEEP), спереди верх под узлом шарнира и скос; рёбра
    скруглены, края боковин со скосами. Спереди сплошная перемычка до среза окуляра (EYE_SIDE): врастает на 1 мм
    в его стенку. Хвостик шлейфа дисплея входит в кейс через окно во внутренней стенке (FLEX_ENTRY) — других
    отверстий к шлейфу нет (ни в окуляре, ни в перемычке). В полость окуляра кейс не заходит. Кейс с деталями наклонён вдоль дужки на CASE_TILT: форма строится «выпрямленной» (детали, оправа и
    шлейф повёрнуты обратно), затем поворачивается; перемычка и проход шлейфа — уже на месте."""
    c, w = CAPSULE_GAP, CAPSULE_WALL
    pivot, ox = V(0, *CASE_PIVOT), V(1, 0, 0)
    straight = lambda s: s.rotated(pivot, ox, CASE_TILT)  # обратно из наклона
    frame, display = parts["Frame"], straight(parts["Display_R"])
    items = [straight(s) for s in items]
    boxes = sorted((s.optimalBoundingBox() for s in items), key=lambda b: b.YMin)
    xa, xb = min(b.XMin for b in boxes) - c, max(b.XMax for b in boxes) + c
    hinge = frame.common(Part.makeBox(40, 30, 80, V(xa - w - 5, 12.5, -40))).optimalBoundingBox()  # шарнир за ободком
    rim = frame.common(Part.makeBox(40, 30, hinge.ZMin + 39.9, V(xa - w, -5, -40))).optimalBoundingBox().YMax
    flex = display.common(Part.makeBox(40, 80, 80, V(xa - w, -20, -40))).BoundBox  # прямой шлейф в модели за окуляром
    turn = App.Rotation(ox, CASE_TILT)
    flat = lambda y, z: pivot + turn.multVec(V(0, y, z) - pivot)  # точка оправы в выпрямленном виде
    yf = max(flat(rim, z).y for z in (hinge.ZMin, -RIM_H / 2)) + 0.5  # перед кейса — за ободком
    corners = [flat(y, hinge.ZMin) for y in (hinge.YMin, hinge.YMax)]
    zc, hinge_y = min(q.z for q in corners) - 1, max(q.y for q in corners)  # верх спереди — под шарниром
    rooms = [(xa, xb, yf + w, boxes[0].YMin - c, flex.ZMin - c, flex.ZMax + c)]  # от окуляра до первой детали
    rooms += [(b.XMin - c, xb, b.YMin - c, b.YMax + c, b.ZMin - c, b.ZMax + c) for b in boxes]
    zt = max(r[5] for r in rooms) + w  # верх ровный, над деталями
    pts = [V(0, yf, min(r[4] for r in rooms) - w)]  # дно: к затылку только поднимается, скосы 45°
    for e in sorted({r[3] + w for r in rooms}):
        if e > pts[-1].y:
            pts.append(V(0, e, pts[-1].z))
        rest = [r[4] - w for r in rooms if r[3] + w > e + 1e-6]
        if rest and min(rest) > pts[-1].z + 2:  # мелкие ступеньки не делаем — дно остаётся ниже
            pts.append(V(0, pts[-1].y + min(rest) - pts[-1].z, min(rest)))
    yb, zb = pts[-1].y, pts[-1].z
    yt, yh = yb + (zt - zb) * math.tan(math.radians(CAPSULE_SWEEP)), hinge_y + 1  # задняя стенка скошена
    pts.append(V(0, yt, zt))
    under_hinge = yh > yf + 2 and zt > zc  # шарнир нависает над передом — верх спереди под ним, ступенька 45°
    if under_hinge:
        pts.append(V(0, yh + zt - zc, zt))
    zh, yh = (zc, yh) if under_hinge else (zt, max(yh, yf + 2))
    pts += [V(0, yh, zh), V(0, yf, zh - (yh - yf))]  # спереди сверху — скос
    pts = [p for i, p in enumerate(pts)  # точки на одной прямой — лишние рёбра, скругление на них не строится
           if abs((p - pts[i - 1]).cross(pts[(i + 1) % len(pts)] - p).x) > 1e-6]
    body = Part.Face(Part.makePolygon(pts + pts[:1])).extrude(V(xb - xa + 2 * w, 0, 0)).translate(V(xa - w, 0, 0))
    body = body.makeFillet(CAPSULE_ROUND, [e for e in body.Edges if e.BoundBox.XLength > 1])
    body = body.makeChamfer(CAPSULE_BEVEL, [e for e in body.Edges if e.BoundBox.XLength < 1e-6])
    inner = Part.Face(Part.makePolygon(pts + pts[:1])).makeOffset2D(-w)  # одна полость по форме, открыта наружу
    body = body.cut(inner.extrude(V(xb - xa + 30, 0, 0)).translate(V(xa, 0, 0)))
    esp = items[0]  # канал к USB-C: разъём — то, что у ESP32 дальше всего назад; сквозь заднюю стенку
    port = App.BoundBox()
    for so in esp.Solids:
        if so.BoundBox.YMax > esp.BoundBox.YMax - 0.5:
            port.add(so.BoundBox)
    r = USB_ROOM
    body = body.cut(Part.makeBox(port.XLength + 2 * r, 60, port.ZLength + 2 * r, V(port.XMin - r, port.YMax - 1, port.ZMin - r)))
    hole = Part.makeBox(WIRE_HOLE[1], WIRE_HOLE[0], 30, V(xa, yf + w + 0.5, zh - w - 1))  # провода вверх, к канавке
    body = body.cut(hole).rotated(pivot, ox, -CASE_TILT)  # наклон: перед выше
    frame, display = parts["Frame"], parts["Display_R"]
    front = [V(xa, yf, z).sub(pivot) for z in (pts[0].z, zh)]  # перед кейса после наклона — высоты для перемычки
    a = math.radians(-CASE_TILT)
    z0, z1 = (pivot.z + q.y * math.sin(a) + q.z * math.cos(a) for q in front)
    flex = display.common(Part.makeBox(40, 80, 80, V(xa - w, -20, -40))).BoundBox  # шлейф на месте
    # перемычка до среза окуляра: от его стенки до внутренней стенки кейса, внутри — проход шлейфа
    sin, cos = math.sin(math.radians(WRAP)), math.cos(math.radians(WRAP))
    y1 = RIM_DEPTH + EYEPIECE_T
    u1 = (xa - w + 1 - GAP / 2 + y1 * sin) / cos  # заходит на 1 мм во внутреннюю стенку кейса
    bridge = to_right(Part.makeBox(u1 - EYE_SIDE + 1, y1 - RIM_DEPTH, z1 - z0, V(EYE_SIDE - 1, RIM_DEPTH, z0)))
    body = body.fuse(bridge)
    wall = display.common(Part.makeBox(w, 80, 80, V(xa - w, -20, -40))).BoundBox  # прямой шлейф у внутренней стенки
    dy, dz = FLEX_ENTRY  # окно для хвостика шлейфа: сквозь внутреннюю стенку кейса (и перемычку у неё), со сдвигом
    body = body.cut(Part.makeBox(w + 4.5, wall.YLength + 2 * c, wall.ZLength + 2 * c,
                                 V(xa - w - 4, wall.YMin - c + dy, wall.ZMin - c + dz)))
    cavity = to_right(prism(contour(-FRAME_W), RIM_DEPTH - 1, EYEPIECE_T + 1).cut(nose_cut(FRAME_W))
                      .cut(groove(FRAME_W)).cut(side_cut(-FRAME_W)))
    for cutter in (cavity, parts["Glass_R"], frame):  # под прямой шлейф модели не режем — в жизни он загнётся
        body = body.cut(cutter)
    return body.removeSplitter()


def seg_hit(p, d, a, b):
    """Где луч p + s·d (s > 0) пересекает отрезок ab на плоскости: s или None."""
    ex, ez = b[0] - a[0], b[1] - a[1]
    den = d[0] * ez - d[1] * ex
    if abs(den) < 1e-12:
        return None
    s = ((a[0] - p[0]) * ez - (a[1] - p[1]) * ex) / den
    t = ((a[0] - p[0]) * d[1] - (a[1] - p[1]) * d[0]) / den
    return s if s > 1e-6 and -1e-9 <= t <= 1 + 1e-9 else None  # 1e-6: старт с самого экрана — не попадание


def lens_back():
    """Задняя сторона линзы в плоскости лучей: ломаная (y, z) снизу вверх; у этой модели линза плоская."""
    y, z = (RIM_DEPTH + LENS_T) / 2, RIM_H / 2 - RIM_FACE + 0.6
    return [(y, -z), (y, z)]


def eye_y():
    """Зрачок: в EYE_DIST от задней стороны линзы напротив её середины (z = 0)."""
    pts = lens_back()
    (y0, z0), (y1, z1) = next((a, b) for a, b in zip(pts, pts[1:]) if a[1] <= 0 <= b[1])
    return y0 + (y1 - y0) * z0 / (z0 - z1) + EYE_DIST


def trace(start, direction, screen_w):
    """Луч в плоскости (y — к глазу, z — вверх) через центр правого дисплея, зеркальные отражения:
    дисплей → линза → стёклышко → линза → глаз. Внутри окуляра пусто — свет идёт по воздуху и может упереться
    в полку дисплея (снизу, кроме окна под экраном) или в рамку. Возвращает точки ломаной и итог словами."""
    glass_line, display_line = slopes()
    bed, shelf = bed_line(), bed_line(-SHELF_T)  # поверхность над дисплеем (экран ниже, в гнезде); низ полки
    tg, td = glass_line(0) - glass_line(1), bed(1) - bed(0)
    lens = lens_back()
    y_lens = min(y for y, _ in lens)  # рамка и край окуляра — от линзы (спереди неё луч не бывает)
    y_max, z_top, z_bot = RIM_DEPTH + LID_GAP + EYEPIECE_T, RIM_H / 2, -RIM_H / 2
    z_ridge = (glass_line(0) - bed(0)) / (tg + td)
    z_g = z_d = z_ridge
    if glass_line(z_ridge) > y_max:  # скаты встречаются выше толщины окуляра — сверху плоская площадка
        z_g, z_d = (glass_line(0) - y_max) / tg, (y_max - bed(0)) / td
    t, n = display_axes()
    s_bot = (display_line(DISPLAY_Z0), DISPLAY_Z0)
    z_f = z_top - GROOVE[0] - FRAME_W  # рамка сверху (под канавкой)
    win = (s_bot[0] + DISPLAY_LEDGE * t.y - SHELF_T * n.y, s_bot[1] + DISPLAY_LEDGE * t.z - SHELF_T * n.z)  # окно в полке
    segs = [("lens", a, b) for a, b in zip(lens, lens[1:])] + [
            ("screen", s_bot, (s_bot[0] + screen_w * t.y, s_bot[1] + screen_w * t.z)),
            ("glass", (glass_line(z_top), z_top), (glass_line(z_g), z_g)),
            ("flat", (y_max, z_g), (y_max, z_d)),
            ("slope", (bed(z_d), z_d), (bed(z_bot), z_bot)),
            ("shelf", (shelf(z_bot), z_bot), win),  # от окна к гребню полки нет
            ("frame", (y_lens, z_f), (glass_line(z_f), z_f)),
            ("edge", (y_lens, z_bot), (bed(z_bot), z_bot))]
    why = {"slope": "ушёл через скат дисплея", "flat": "ушёл через гребень", "edge": "ушёл через край окуляра",
           "shelf": "упёрся в полку дисплея", "frame": "упёрся в рамку",
           "screen": "вернулся в дисплей", "lens": "не дошёл до стёклышка", "glass": "не дошёл до линзы"}

    def first_hit(p, d):
        hits = [(s, kind, a, b) for kind, a, b in segs if (s := seg_hit(p, d, a, b)) is not None]
        if not hits:
            return None
        s, kind, a, b = min(hits)
        return (p[0] + s * d[0], p[1] + s * d[1]), kind, a, b

    pts, p, d, angles = [start], start, direction, []
    for n_refl, want in enumerate(("lens", "glass", "lens"), 1):
        hit = first_hit(p, d)
        if hit is None or hit[1] != want:
            if hit:
                pts.append(hit[0])
            stage = "сразу" if n_refl == 1 else f"после {n_refl - 1}-го отражения"
            return pts, f"{why[hit[1]] if hit else 'ушёл'} {stage}"
        p, kind, a, b = hit
        ex, ez = b[0] - a[0], b[1] - a[1]
        length = math.hypot(ex, ez)
        nx, nz = ez / length, -ex / length
        k = d[0] * nx + d[1] * nz
        angles.append(math.degrees(math.acos(min(1.0, abs(k)))))
        d = (d[0] - 2 * k * nx, d[1] - 2 * k * nz)
        pts.append(p)
    y_eye = eye_y()
    hit = first_hit(p, d)
    if hit and hit[1] == "screen":
        return pts + [hit[0]], "после 3-го отражения упёрся в дисплей"
    if d[0] <= 0:
        return pts, "после 3-го отражения не идёт к глазу"
    z_eye = p[1] + (y_eye - p[0]) / d[0] * d[1]
    pts.append((y_eye, z_eye))
    where = "в зрачке" if abs(z_eye) <= PUPIL_R else "мимо зрачка"
    return pts, f"{where}: {z_eye:+.1f} мм от центра; падение {'/'.join(f'{x:.0f}°' for x in angles)}"


def rays(screen_w):
    """Три луча из центра экрана правого дисплея и кружок зрачка — ломаные в 3D с итогом словами."""
    t, _ = display_axes()
    centre = (RIM_DEPTH + LID_GAP + DISPLAY_D + t.y * screen_w / 2, DISPLAY_Z0 + t.z * screen_w / 2)
    u = RIM_W / 2  # плоскость лучей — через центр дисплея
    out = {}
    for name, fan in (("Ray_Red", -RAY_FAN), ("Ray_Green", 0.0), ("Ray_Blue", RAY_FAN)):
        phi = math.radians(DISPLAY_ANGLE + RAY_AIM + fan)  # по нормали экрана к линзе — phi = DISPLAY_ANGLE
        pts, note = trace(centre, (-math.cos(phi), math.sin(phi)), screen_w)
        out[name] = (to_right(Part.makePolygon([V(u, y, z) for y, z in pts])), note)
    pupil = Part.Wire(Part.makeCircle(PUPIL_R, V(u, eye_y(), 0), V(1, 0, 0)))
    out["Pupil"] = (to_right(pupil), f"зрачок Ø{2 * PUPIL_R:g} мм в {EYE_DIST:g} мм от линзы")
    return out


def open_doc():
    """Документ, уже открытый в этом FreeCAD (правки идут в твою сессию), иначе файл рядом со скриптом."""
    for d in App.listDocuments().values():
        if os.path.basename(d.FileName) == "9XR_LIGHT.FCStd":
            return d
    return App.openDocument(os.path.join(os.path.dirname(os.path.abspath(__file__)), "9XR_LIGHT.FCStd"))


COLORS = {"Lens": ((0.75, 0.88, 1.0), 70), "Eyepiece": ((0.95, 0.6, 0.2), 40),
          "Display": ((0.2, 0.25, 0.35), 0), "Glass": ((0.55, 0.9, 0.75), 50), "Ray_Red": ((0.9, 0.1, 0.1), 0), "Ray_Green": ((0.1, 0.7, 0.2), 0),
          "Ray_Blue": ((0.15, 0.4, 1.0), 0), "Pupil": ((0.55, 0.1, 0.55), 0),
          "Battery": ((0.75, 0.75, 0.8), 0), "Touch": ((0.8, 0.1, 0.1), 0), "Connector": ((0.1, 0.5, 0.25), 0)}  # остальное — чёрная оправа
GROUPS = {"Frame": "Glasses", "Lens": "Glasses", "Temple": "Glasses", "Ray": "Optics", "Pupil": "Optics",
          "Battery": "Electronics", "Touch": "Electronics", "Connector": "Electronics"}


def style(obj):
    color, transparency = COLORS.get(obj.Name, COLORS.get(obj.Name.split("_")[0], ((0.07, 0.07, 0.08), 0)))
    if obj.Shape.Faces:
        obj.ViewObject.ShapeColor, obj.ViewObject.Transparency = color, transparency
    else:  # лучи и зрачок — линии
        obj.ViewObject.LineColor, obj.ViewObject.LineWidth = color, 3


def main():
    doc = open_doc()
    oled = doc.getObject("OLED_Display")  # твоя модель дисплея; копии Display_R/L ставятся на скаты
    if oled is not None:
        oled = oled.Shape.copy()
        oled.Placement = App.Placement()
    parts = build(oled)
    items = [doc.getObject(n) for n in ("XIAO_ESP32S3_Sense_v002", "Touch_R", "Connector_R")]  # ставишь ты
    if all(items):
        parts.update(electronics(doc))
        if oled is not None:  # кейс и окуляр — одна деталь
            parts["Eyepiece_R"] = parts["Eyepiece_R"].fuse(capsule(parts, [o.Shape for o in items])).removeSplitter()
            parts["Eyepiece_L"] = mirrored(parts["Eyepiece_R"])
    bad = [n for n, s in parts.items() if not s.isValid() or len(s.Solids) != 1]
    assert not bad, f"битая геометрия, файл не сохранён: {bad}"
    write(doc, parts, oled)
    doc.recompute()
    doc.save()
    print("glasses.py: сохранено в", doc.FileName)


def write(doc, parts, oled):
    """Тела и лучи — в документ на место: ссылки на объекты (вырезы в окулярах и т.п.) не рвутся; новые — в группы
    и с цветом; итог луча — во втором столбце дерева (Label2)."""
    notes = {}
    for name, (shape, note) in rays(max(oled.Faces, key=lambda f: f.Area).BoundBox.XLength if oled else 13.5).items():
        parts[name], notes[name] = shape, note
    for name, shape in parts.items():
        obj = doc.getObject(name)
        created = obj is None
        if created:
            obj = doc.addObject("Part::Feature", name)
            group = GROUPS.get(name.split("_")[0])  # окуляры и дисплеи — в корне дерева
            if group:
                (doc.getObject(group) or doc.addObject("App::DocumentObjectGroup", group)).addObject(obj)
        obj.Shape = shape
        if created and App.GuiUp:
            style(obj)
        if created and name.startswith("Glass") and doc.getObject("Eyepiece" + name[-2:]):
            obj.Visibility = doc.getObject("Eyepiece" + name[-2:]).Visibility  # как окуляр той же стороны
        if name in notes:
            obj.Label2 = notes[name]
            print(f"{name}: {notes[name]}")


if os.environ.get("QT_QPA_PLATFORM") == "offscreen":  # без окна FreeCAD сам не закроется, даже после ошибки
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        os._exit(1)
    os._exit(0)
main()
