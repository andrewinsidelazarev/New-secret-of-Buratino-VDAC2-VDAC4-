"""Финал BU2: ёлка у театра «Молния» и ловля подарков (HudEndBu2Tilemap в
Unity). Подробности оригинала — docs/FINALE.md.

Сцена — четыре тайлмапа театра, вращающаяся ёлка из 25 частей, Буратино,
подарок и счёт. Всё рисуется с масштабом сцены: шаг тайла W физических
точек (128 в фазе поздравления, потом за 2 с до 71). Поэтому тайлы, части
ёлки и повёрнутые ноги героя лежат в RAM_G атласами одинаковых ячеек:
на тайл одна вершина.

На время финала атласы заливаются в RAM_G (src/upload.asm) поверх того,
что в финале не нужно:
  область F — фоны города, леса и школы, тайлы улиц и их анимации
    (video.py: от конца панели до текстур героя): палитры PTR и PLT, атлас
    ёлки TR, тайлы с полной детализацией T64, огоньки и хорошие подарки LT,
    повёрнутые ноги FL;
  начало блока R — тайлы с удвоенными точками T32.
Тело героя и плохие подарки (череп, паук, скелет) — текстуры самого порта,
они остаются на месте. После финала область F и блок R возвращаются из
копии RAM_G (страницы VideoBase).

Палитры (PALETTED4444): PTR — прозрачный цвет, точные цвета тайлов, ёлок и
ног и оттенки огоньков ёлки (k-means, как у нарядов); PLT — оттенки
огоньков тайлов и подарков.
"""
from pathlib import Path
import json
import struct
import finale_fx
import numpy as np
from PIL import Image

DIR = Path('assets/finale')

# Анимация тайлов замка (CastleTileAnimatedReplacement 34727): группа кадров
# и период в секундах. tN — butiles00, aN — buanims00, rN — butrans00.
CASTLE = [(['t4', 'a1'], 0.51), (['r33', 'r34', 'r33', 'r35'], 0.7),
          (['t91', 'a4', 't91', 'a5'], 0.7), (['t56', 'a18'], 1.82),
          (['t184', 'a19'], 1.97), (['t185', 'a27'], 2.25), (['t62', 'a21'], 1.93),
          (['t63', 'a29'], 2.45), (['t43', 'a26'], 2.91), (['t167', 'a16', 'a24'], 2.05),
          (['t77', 'a28'], 1.61), (['t190', 'a17'], 2.12), (['t206', 'a25'], 2.55),
          (['t183', 'a22'], 1.355)]
# Огоньки (NewYearLightsAnimatedReplacement 34728): номера bunew_year_lights00.
LIGHTS = [([4, 12, 20], 0.525), ([5, 13, 21], 0.515), ([29, 37, 45], 1.36),
          ([30, 38, 46], 1.33), ([25, 33, 41], 1.27), ([42, 34, 26], 1.27),
          ([24, 32, 40, 32], 1.16), ([3, 11], 0.36), ([6, 14, 22], 1.45),
          ([28, 31], 4.11)]
# Английская вывеска (DoTrans 34724): тайлы обоих тайлмапов замка.
TRANS = {'t91': 'r33', 't94': 'r22', 't95': 'r23', 't33': 'r11', 't161': 'r12'}
# Огоньки на части ёлки (NYTreePart): смещения Top, Mid, Bot в единицах
# (64 текселя) от центра части и спрайты по фазам (T * 3, по 1/3 с).
TREE_LIGHT_OFS = [(0.036, 0.73), (0.01, -0.093), (0.074, -0.66)]
TREE_LIGHT_PHASES = [(25, 34, 26), (33, 26, 42), (41, 42, 34)]
GIFT_LIGHTS = [0, 1, 8, 9, 10, 16, 17, 18, 19, 27, 22, 36]   # подарки 3..14
LEG_ANGLES = list(range(-30, 31, 5))      # готовые повороты ног, градусы
CELL_H = 139                # высота ячейки ёлки: огонёк Top выше части на 11
PINE_CY = 75                # строка центра части в ячейке
FPS = 1000 * 500 / 8463     # кадров в секунду (59,08)


def short(name):
    return (name.replace('butiles00_', 't').replace('bunew_year_lights00_', 'L')
            .replace('buanims00_', 'a').replace('butrans00_', 'r'))


def tilemaps():
    """Четыре тайлмапа: [(имя, порядок, [(x, y, короткое имя)])]."""
    data = json.loads((DIR / 'tilemaps.json').read_text())
    return [(m['name'], m['order'], [(x, y, short(n)) for x, y, n in m['cells']])
            for m in data['maps']]


_sheets = {}


def tile_rgba(name):
    """Тайл 64x64 RGBA: tN, aN, rN — из листов тайлов, LN — огонёк."""
    kind, n = name[0], int(name[1:])
    if kind == 'L':
        im = Image.open(f'assets/skins/newyear/bunew_year_lights00_{n}.png')
        return np.asarray(im.convert('RGBA')).copy()
    sheet = {'t': 'butiles00', 'a': 'buanims00', 'r': 'butrans00'}[kind]
    if sheet not in _sheets:
        _sheets[sheet] = Image.open(f'assets/tiles/{sheet}.png').convert('RGBA')
    im = _sheets[sheet]
    cols = im.width // 64
    x, y = n % cols * 64, n // cols * 64
    return np.asarray(im.crop((x, y, x + 64, y + 64))).copy()


def doubled(a):
    return np.array_equal(a[::2, ::2].repeat(2, 0).repeat(2, 1), a)


def q4444(a):
    """RGBA 8 бит -> 4 бита на канал; прозрачные точки -> (0,0,0,0)."""
    q = (a.astype(int) + 8) // 17
    q[q[..., 3] == 0] = 0
    return q


def castle_names():
    """Имена тайлов замка: T32 (удвоенные точки) и T64 (полная детализация).
    Группа анимации целиком в одном атласе: если в ней есть хоть один тайл
    без удвоения — вся в T64."""
    names = set()
    for name, order, cells in tilemaps():
        if 'Lights' not in name:
            names |= {n for x, y, n in cells}
    names |= {TRANS[n] for n in names if n in TRANS}
    groups = [g for g, p in CASTLE if set(g) & names]
    for g in groups:
        names |= set(g)
    big = {n for n in names if not doubled(tile_rgba(n))}
    for g in groups:
        if set(g) & big:
            big |= set(g)
    return sorted(names - big, key=_key), sorted(big, key=_key)


def light_names():
    """Огоньки тайлмапов вместе с кадрами их анимаций."""
    names = set()
    for name, order, cells in tilemaps():
        if 'Lights' in name:
            names |= {int(n[1:]) for x, y, n in cells}
    for g, p in LIGHTS:
        if set(g) & names:
            names |= set(g)
    return sorted(names | set(GIFT_LIGHTS))


def _key(n):
    return n[0], int(n[1:])


def pine_rgba(i):
    return np.asarray(Image.open(DIR / f'bunew_year_pine00_{i}.png').convert('RGBA')).copy()


def over(dst, src, x0, y0):
    """src поверх dst (оба RGBA float 0..1, без умножения на альфу)."""
    h, w = src.shape[:2]
    d = dst[y0:y0 + h, x0:x0 + w]
    sa = src[..., 3:4]
    da = d[..., 3:4]
    oa = sa + da * (1 - sa)
    rgb = np.where(oa > 0, (src[..., :3] * sa + d[..., :3] * da * (1 - sa)) / np.maximum(oa, 1e-9), 0)
    dst[y0:y0 + h, x0:x0 + w] = np.concatenate([rgb, oa], -1)


def tree_cells():
    """19 ячеек 64 x CELL_H: части ёлки 0..15 и огоньки фаз 0..2 (Top, Mid
    и Bot сразу, поверх друг друга в порядке иерархии). Центр части — точка
    (32, PINE_CY)."""
    cells = []
    for i in range(16):
        c = np.zeros((CELL_H, 64, 4), np.uint8)
        c[PINE_CY - 64:PINE_CY + 64] = pine_rgba(i)
        cells.append(c)
    for phase in TREE_LIGHT_PHASES:
        acc = np.zeros((CELL_H + 64, 64 + 64, 4))
        for (ox, oy), n in zip(TREE_LIGHT_OFS, phase):
            spr = tile_rgba(f'L{n}').astype(float) / 255
            x0 = 32 + int(round(ox * 64)) - 32
            y0 = PINE_CY - int(round(oy * 64)) - 32
            over(acc, spr, x0 + 32, y0 + 32)
        assert not acc[:32].any() and not acc[32 + CELL_H:].any()
        assert not acc[:, :32].any() and not acc[:, 96:].any()
        cells.append(np.rint(acc[32:32 + CELL_H, 32:96] * 255).astype(np.uint8))
    return cells


def leg_cells():
    """Повёрнутые ноги: 4 картинки (задняя и передняя, обычные и суперскин)
    x 2 направления x LEG_ANGLES, ячейки 24x24 текселя, центр (12, 12).
    Ноги готовятся как в порту (video.py, quant_top): у суперскина альфа
    порогом, затем удвоенные точки убираются — 16x16. Влево — зеркально,
    с углом обратного знака (localScale.x = -1)."""
    sheet = Image.open('assets/heroes/buhero_legs00.png').convert('RGBA')
    cells = []
    for n in (2, 1, 10, 9):
        a = np.asarray(sheet.crop((n % (sheet.width // 32) * 32, n // (sheet.width // 32) * 32,
                                   n % (sheet.width // 32) * 32 + 32,
                                   n // (sheet.width // 32) * 32 + 32))).copy()
        if n >= 8:
            al = a[:, :, 3]
            a[al < 128] = 0
            a[al >= 128, 3] = 255
        a[a[:, :, 3] == 0] = 0
        assert doubled(a), n
        leg = Image.fromarray(a[::2, ::2])
        for left in (0, 1):
            src = leg.transpose(Image.FLIP_LEFT_RIGHT) if left else leg
            for ang in LEG_ANGLES:
                big = Image.new('RGBA', (24, 24))
                big.paste(src, (4, 4))
                big = big.rotate(-ang if left else ang, resample=Image.NEAREST, center=(12, 12))
                cells.append(np.asarray(big).copy())
    return cells


def palette_bytes(entries):
    """Палитра 4444: 256 слов, entries — список (r, g, b, a) 0..15."""
    words = [a << 12 | r << 8 | g << 4 | b for r, g, b, a in entries]
    return struct.pack('<256H', *(words + [0] * (256 - len(words))))


def build(star_ink):
    """Данные финала для RAM_G. Возвращает словарь: f — байты области F
    (с её начала), r — байты для зимней части блока R, layout — смещения
    атласов и палитр, names — порядок ячеек. star_ink — номер белого
    непрозрачного цвета основной палитры (текстура звезды StarDL)."""
    from video import quantize_ny
    t32, t64 = castle_names()
    lt = light_names()
    tr = tree_cells()
    fl = leg_cells()
    # PTR: 0 — прозрачный, дальше точные цвета тайлов, ёлок и ног, потом
    # оттенки огоньков ёлки.
    zx = set()
    for n in t32 + t64:
        zx |= {tuple(v) for v in q4444(tile_rgba(n)).reshape(-1, 4) if v[3]}
    for c in tr[:16] + fl:
        zx |= {tuple(v) for v in q4444(c).reshape(-1, 4) if v[3]}
    zx = sorted(zx)
    assert len(zx) <= 64, len(zx)
    ptr = [(0, 0, 0, 0)] + zx
    index = {c: i for i, c in enumerate(ptr)}
    lights = np.concatenate([q4444(c).reshape(-1, 4) for c in tr[16:]])
    lights = lights[lights[:, 3] > 0]
    pal, lab = quantize_ny(lights, k=256 - len(ptr))
    base = len(ptr)
    ptr += [tuple(int(v) for v in p) for p in pal]
    lut = {tuple(c): base + int(l) for c, l in zip(lights, lab)}

    def indexed(a, table):
        q = q4444(a).reshape(-1, 4)
        return bytes(table[tuple(v)] if v[3] else 0 for v in q)

    # PLT: огоньки тайлов.
    lpx = np.concatenate([q4444(tile_rgba(f'L{n}')).reshape(-1, 4) for n in lt])
    lpx = lpx[lpx[:, 3] > 0]
    lpal, llab = quantize_ny(lpx, k=255)
    plt = [(0, 0, 0, 0)] + [tuple(int(v) for v in p) for p in lpal]
    llut = {tuple(c): 1 + int(l) for c, l in zip(lpx, llab)}

    f = bytearray()
    layout = {}

    def put(name, data, align=4):
        f.extend(bytes(-len(f) % align))
        layout[name] = len(f)
        f.extend(data)

    put('PTR', palette_bytes(ptr))
    put('PLT', palette_bytes(plt))
    put('TR', b''.join(indexed(c, {**index, **lut}) for c in tr))
    put('T64', b''.join(indexed(tile_rgba(n), index) for n in t64))
    put('LT', b''.join(indexed(tile_rgba(f'L{n}'), llut) for n in lt))
    put('FL', b''.join(indexed(c, index) for c in fl))
    # Эффекты фазы B (tools/finale_fx.py): палитра «белый с альфой» и картинки.
    put('PFX', palette_bytes(finale_fx.PALETTE))
    for name, size, file, kind in finale_fx.FX_PICS:
        put(name, finale_fx.pic(name))
    # Полоса мерцания звёзд театра (star_plan): палитра — основная игры.
    put('STAR', star_strip(star_ink))
    r = b''.join(indexed(tile_rgba(n)[::2, ::2], index) for n in t32)
    return dict(f=bytes(f), r=r, layout=layout, t32=t32, t64=t64, lt=lt,
                ptr=ptr, plt=plt)




# =============================================================================
# Целочисленная модель финала. src/finale.asm считает то же самое теми же
# целыми числами, а tools/check.py сравнивает её список отображения с тем,
# что построил Z80, слово в слово.
# =============================================================================
import math

DT = 1 / FPS
MIN_SCALE = 0.555
COS = [round(256 * math.cos(2 * math.pi * i / 1024)) for i in range(1024)]
# Поворот слоёв ёлки за кадр: 50°/с * множитель слоя; угол 65536 = 360°,
# накопитель 24 бита (8 бит дроби).
_DEG = 50 * DT * 65536 / 360 * 256
TREE_LAYERS = [  # k, частей N, 2R, deltaLayer, шаг угла за кадр
    (3, 1, 0, 0, round(_DEG)),
    (2, 4, 1, 10, round(-1.4 * _DEG)),
    (1, 8, 2, 20, round(1.2 * _DEG)),
    (0, 12, 3, 30, round(-_DEG))]
LIGHT_STEP = round(65536 / FPS)       # дробь секунды для фазы огоньков ёлки
HERO_STEP = round(3.6 * DT * 4096)    # 3,6 L/с; X героя в 1/4096 L
HERO_X0 = -5 * 4096
HERO_WALL = round(5.5 * 4096)
HERO_Y = round(-3.1 * 4096)
HERO_T_OFS = round(4096 / 30)         # клип на шаг 30 Гц впереди (motion.py)
CATCH = round(0.75 * 4096)
GIFT_X = [-5.5, -3.5, 3.5, 5.5]
GIFT_Y0 = round(4.75 * (1 << 24))     # Y подарка — в 1/2^24 L
GIFT_FLOOR = -8 << 24
GIFT_HIDE = -6 << 24                  # ниже — подарок точно за экраном
ACCEL0 = round(DT * DT * (1 << 32))   # accelY = 1 за кадр^2, в 1/2^32 L
ACCEL_STEP = round(0.0015 * DT * DT * (1 << 32))
GREEN, YELLOW, CYAN, RED, WHITE = 0x00ff00, 0xffeb04, 0x00ffff, 0xff0000, 0xffffff
GREETING = {'ru': 'С Новым 2027 годом и Рождеством!', 'en': 'Merry Xmas & Happy New 2027 Year'}
YEAR = 2027     # год в собранных строках; Z80 вписывает год по часам (clockYear)
YEAR_AT = {k: g.index(str(YEAR)) for k, g in GREETING.items()}


def greeting(lang, year=YEAR):
    """Поздравление с годом year (Unity: DateTime.Now.Year + (месяц >= 8))."""
    g = GREETING[lang]
    i = YEAR_AT[lang]
    return g[:i] + '%04d' % year + g[i + 4:]


def sin_q8(i):
    return COS[(i - 256) & 1023]


def w_of(zf):
    """Шаг тайла на кадре zf фазы B (0 — ещё фаза A): animTimer = 2 - zf*dt."""
    timer = 2.0 - zf * DT
    s = MIN_SCALE + timer * (1 - MIN_SCALE) / 2 if timer >= 0 else MIN_SCALE
    return int(math.floor(128 * s + 0.5))


ZOOM_FRAMES = next(f for f in range(1, 200) if 2.0 - f * DT < 0)
# Поздравление в строке над полем держится не меньше 10 секунд фазы B, потом
# до первого очка (у Unity — только до первого очка, это 3-4 секунды).
GREET_FRAMES = round(10 * FPS)
W_MIN = w_of(ZOOM_FRAMES)


def w_record(W):
    """Всё, что зависит от шага тайла W (таблица finWRec)."""
    a32, a64, ag = 8192 // W, 16384 // W, 10240 // W
    return dict(a32=a32, a64=a64, ag=ag, tree_h=139 * 256 // a64,
                s80=80 * 256 // a64, s40=40 * 256 // a32,
                leg=24 * 256 // a32, gift=64 * 256 // ag,
                yc=[384 - int(math.floor(W * (-2 + 1.31 * k) + 0.5)) - 75 * W // 64
                    for k in range(4)],
                hero_y=384 - (W * HERO_Y >> 12),
                gx=[512 + int(math.floor(W * x + 0.5)) for x in GIFT_X])


def anim_step(period):
    return round(65536 / (period * FPS))


def hero_table():
    """256 записей на 4 L клипа bur_right: dx, dy, поворот задней ноги, то
    же передней, dy тела. dx, dy — в 1/128 L (dx с Legs Root 0,05), поворот —
    номер в LEG_ANGLES."""
    import motion
    out = []
    for i in range(256):
        t = i / 64
        rec = []
        for path in ('buhero_leg_behind', 'buhero_leg'):
            x0, y0, _ = motion.sample('bur_right', 'Legs Root/' + path, 'position', t)
            _, _, z, w = motion.sample('bur_right', 'Legs Root/' + path, 'rotation', t)
            ang = math.degrees(2 * math.atan2(z, w))
            j = min(range(len(LEG_ANGLES)), key=lambda j: abs(LEG_ANGLES[j] - ang))
            rec += [round((x0 + .05) * 128), round(y0 * 128), j]
        rec.append(round(motion.sample('bur_right', 'body', 'position', t)[1] * 128))
        out.append(rec)
    return out


def tile_frames(n, light, english):
    """Клетка тайлмапа n: (номер анимации в CASTLE + LIGHTS или -1, имена
    кадров). english — английская вывеска театра (TRANS)."""
    if light:
        num = int(n[1:])
        gi = next((j for j, (g, p) in enumerate(LIGHTS) if num in g), -1)
        return (len(CASTLE) + gi if gi >= 0 else -1,
                ['L%d' % f for f in (LIGHTS[gi][0] if gi >= 0 else [num])])
    if english:
        n = TRANS.get(n, n)
    gi = next((j for j, (g, p) in enumerate(CASTLE) if n in g), -1)
    return gi, (CASTLE[gi][0] if gi >= 0 else [n])


def sections(data, english):
    """Тайлмапы в порядке рисования (Bgnd, Bgnd_Lights, Fwd, Fwd_Lights):
    [(атлас, [(анимация или -1, [ячейки кадров], [(x, y)])])]. Клетки,
    которых никогда не видно, выброшены: сплошь чёрные (за ними только звёзды
    театра, и star_sight проверяет, что звёзды под ними не попадают) и клетки
    фона под непрозрачными клетками переднего плана."""
    where = {}
    for i, n in enumerate(data['t32']):
        where[n] = ('T32', i)
    for i, n in enumerate(data['t64']):
        where[n] = ('T64', i)
    maps = tilemaps()

    def frames_of(n, light):
        return tile_frames(n, light, english)

    def all_frames(n, light, test):
        return all(test(tile_rgba(f)) for f in frames_of(n, light)[1])

    fwd = {(x, y): n for name, o, cells in maps if name.endswith('Fwd') for x, y, n in cells}
    out = []
    for name, order, cells in maps:
        light = 'Lights' in name
        groups = {}
        for x, y, n in cells:
            if not light and all_frames(n, False, lambda a: (a[:, :, 3] == 255).all()
                                        and not a[:, :, :3].any()):
                continue
            if name.endswith('Bgnd') and (x, y) in fwd and all_frames(
                    fwd[(x, y)], False, lambda a: (a[:, :, 3] == 255).all()):
                continue
            gi, frames = frames_of(n, light)
            if light:
                atlas, cellsof = 'LT', [data['lt'].index(int(f[1:])) for f in frames]
            else:
                atlas = where[frames[0]][0]
                assert all(where[f][0] == atlas for f in frames)
                cellsof = [where[f][1] for f in frames]
            groups.setdefault((atlas, gi if gi >= 0 else n), (gi, cellsof, []))[2].append((x, y))
        for v in groups.values():
            v[2].sort(key=lambda c: (c[1], c[0]))   # рядами: finale.asm tiles
        for atlas in (('LT',) if light else ('T32', 'T64')):
            out.append((atlas, [v for k, v in groups.items() if k[0] == atlas]))
    return out


def tile_chunk(secs, idx, heads, W, p):
    """Слова тайлмапа секций idx при шаге W (как tiles в finale.asm) и
    подмены: (номер слова CELL анимации, heads[секция, группа] или сама пара
    (секция, группа), если heads нет). В слове CELL анимации — кадр 0."""
    rec = w_record(W)
    cols = [512 + W * x for x in range(-9, 9)]
    rows = [384 - W * (y + 5) for y in range(-11, 3)]
    out, subs = [], []
    for si in idx:
        atlas, groups = secs[si]
        a = rec['a32'] if atlas == 'T32' else rec['a64']
        n = 32 if atlas == 'T32' else 64
        out.extend(setup(p['PLT' if atlas == 'LT' else 'PTR'], p[atlas],
                         layout_word(n, n), W, a))
        for gj, (gi, frames, cells) in enumerate(groups):
            first = True
            for x, y in cells:
                X, Y = cols[x + 9], rows[y + 11]
                if -W < X < 1024 and -W < Y < 768:
                    if first:
                        if gi >= 0:
                            subs.append((len(out), heads[si, gj] if heads else (si, gj)))
                        out.append(0x06000000 | frames[0])
                        first = False
                    out.append(v2f(X, Y))
    return out, subs


# Хвосты RAM_DL с тайлами. При W = 128 (фаза A) и W = W_MIN (фаза B) тайлы
# театра каждый кадр дают одни и те же слова, меняются только ячейки в
# словах CELL анимаций. Поэтому слова лежат в RAM_DL с байта TT_BASE (за
# списком кадра, он не длиннее 3072 байт; verify.Budget), их один раз
# пишет dlTail (upload.asm) в оба буфера. Кадр зовёт кусок командой CALL,
# а ячейку кадра каждой анимации tileTail (finale.asm) ставит в очередь
# finSubQ; dlTail пишет её в хвост того буфера, который сейчас заполняется.
TT_BASE = 3072


def tile_tails(secs, p, idx, Ws=(128, W_MIN)):
    """Куски хвоста одного языка с слова idx RAM_DL: Bgnd (секции 0..2) и Fwd
    (3..5) при каждом W из Ws (W = 128, потом W_MIN). Кусок — слова
    tile_chunk и RETURN; idx — номер первого слова в RAM_DL; subs — [номер
    слова CELL в куске, секция, группа]. Хвосты языков лежат друг за другом:
    русский с TT_BASE, за ними место куска зума (zoom_tail)."""
    out = []
    for W in Ws:
        for part, rng in (('B', range(0, 3)), ('F', range(3, 6))):
            words, subs = tile_chunk(secs, rng, None, W, p)
            words = words + [0x24000000]                # RETURN
            out.append(dict(W=W, part=part, idx=idx, words=words,
                            subs=[[off, si, gj] for off, (si, gj) in subs]))
            idx += len(words)
    return out


# Кадры зума (W от 127 до W_MIN + 1, каждый кадр своё): тайлы при каждом таком
# W — тоже готовые куски (Bgnd и Fwd с RETURN), в страницах FinZoomPage*
# (Build/finzoom_*.bin). dlTail каждый кадр зума пишет кусок этого W в RAM_DL
# с байта zt_base (за хвостами обоих языков), кадр зовёт его командой CALL,
# ячейки анимаций — той же очередью подмен, что у хвостов.
ZOOM_W0 = W_MIN + 1


def zoom_tail(secs, p, W):
    """Кусок зума при W: [Bgnd, Fwd] в виде tile_tails с места zt_base."""
    return tile_tails(secs, p, p['zt_base'] // 4, (W,))


# Таблицы частей ёлки. При W = 128 и W = W_MIN всё, что finale.asm
# (treeItems) считает для части, зависит только от слоя и угла части
# (a >> 6, 1024 значения): слово вершины без ячейки и ключ порядка. Записи
# по 8 байт лежат в трёх страницах FinTreePage.. (Build/fintree.bin): таблица
# слоя на 8 КБ, две в странице; treeTab включает страницу в окно #8000.
def tree_record(W, li, ai):
    """Запись части слоя li с углом ai (a >> 6) при W, как Model.tree_items:
    байты 0..3 — слово вершины (VERTEX2II без ячейки; VERTEX2F, если левый
    верхний угол вне окна 256..767 x 0..511; 0 в байте 3 — части не видно,
    как в Model.words), 4 — порядок + 160, 5..6 — z ^ #8000 (старший,
    младший), 7 — 0."""
    k, n, r2, dl, st = TREE_LAYERS[li]
    rec = w_record(W)
    c, s = COS[ai], sin_q8(ai)
    wq = W * r2
    dx = wq * c >> 9
    dy = (wq * s >> 9) * 26 >> 8
    o = 0 if r2 == 0 else (abs(s) * 50 >> 8) * (-1 if s > 0 else 1)
    x = 512 + dx - (W >> 1)
    y = rec['yc'][k] - dy
    if 256 <= x < 768 and 0 <= y < 512:
        w = v2ii(x - 256, y, 0)
    elif x + W > 0 and x < 1024 and y + rec['tree_h'] > 0 and y < 768:
        w = v2f(x - 256, y)
    else:
        w = 0
    assert w >> 24 in (0, 0x40 | (x - 256) >> 9 & 0x3f, 0x80 | (x - 256) >> 3)
    so = o - 100 + dl + 160
    z = (r2 * s & 0xFFFF) ^ 0x8000
    assert 0 <= so < 256
    return [w & 255, w >> 8 & 255, w >> 16 & 255, w >> 24, so, z >> 8, z & 255, 0]


def tree_tables():
    """Таблицы слоёв 1..3 при W = 128, потом при W_MIN (по 8 КБ), их места
    [(страница от FinTreePage, старший байт адреса)] для каждого W и записи
    оси (слой 0: одна часть, 2R = 0 — от угла не зависит)."""
    tabs, places = [], []
    for W in (128, W_MIN):
        pl = []
        for li in (1, 2, 3):
            t = len(tabs)
            tabs.append(bytes(b for ai in range(1024) for b in tree_record(W, li, ai)))
            pl.append((t // 2, 0x80 + 0x20 * (t % 2)))
        places.append(pl)
    rec0 = [tree_record(W, 0, 0) for W in (128, W_MIN)]
    return b''.join(tabs), places, rec0


def v2f(x, y):
    return 0x40000000 | (x & 0x7FFF) << 15 | (y & 0x7FFF)


def v2ii(x, y, cell):
    assert 0 <= x < 512 and 0 <= y < 512 and 0 <= cell < 128, (x, y, cell)
    return 0x80000000 | x << 21 | y << 12 | cell


def setup(pal, src, layout, w, a):
    """Начало секции: палитра, адрес, раскладка, размер w x w, масштаб A = E."""
    return [0x2a000000 | pal, 0x01000000 | src, layout, 0x08000000 | w << 9 | w,
            0x15000000 | a, 0x19000000 | a]


def layout_word(stride, rows):
    return 0x07000000 | 15 << 19 | stride << 9 | rows


# =============================================================================
# Звёзды театра за сценой. В Unity их рисует камера фона MainCameraPlayer
# (глубина 0, только слой Backgrounds). У полиции (улица 31) зона 5, и горят
# звёзды StarsForTheater: 83 красные, как на улицах театра. MapModule гасить
# их в финале не умеет (get_IsActive всегда 1). Сцену EndGame2 камера HudFrame
# рисует поверх, поэтому звёзды видны там, где тайлы прозрачны.
#
# Z80 на звёзды почти не тратится. Их слова один раз ложатся в конец RAM_DL —
# хвост Build/stars.inc. Его пишет src/upload.asm (dlTail) в двух кадрах
# подряд после начала заливки финала, чтобы он был в обоих буферах списка
# FT812. Кадр финала добавляет всего два слова: BITMAP_SOURCE полосы мерцания
# и CALL хвоста. Каждая звезда в хвосте — битмап в 1 тексель, растянутый до
# квадрата 4x4 точки, со своей ячейкой (сдвигом) в полосе STAR в RAM_G. Байт
# полосы — цвет звезды или прозрачный. Источник полосы сдвигается на байт
# за кадр, и FT812 сам зажигает и гасит звёзды. Каждая видна с вероятностью
# 9/10, как в Unity (UpdateStars). Ряды звёзд — разные сдвиги одной
# случайной полосы; соседние сдвиги даны далёким друг от друга звёздам.
#
# Строку FT812 каждое слово хвоста стоит так же, как слово самого списка.
# Поэтому хвост рисует не все звёзды, а только те, что видны сквозь сцену
# (star_sight), и у него два входа: AB — фазы A (W = 128) и B (W = W_MIN),
# Z — кадры уменьшения (все звёзды, видные хоть при одном W).
# =============================================================================
STAR_PERIOD = 4096          # кадров до повтора мерцания (69 с)
STAR_CELLS = 128            # ячейки VERTEX2II 0..127 — сдвиги звёзд по полосе
STAR_NEAR = 160             # звёзды со сдвигами ближе 3 — не ближе (точек)
STAR_SEED = 154             # генератор полосы (как в story.star_data)


def theater_stars():
    """Звёзды театра, как skyTheater и StarDL в игре: [(x, y)] левых верхних
    углов светящихся квадратов на экране, сторона квадрата, цвет (r, g, b)."""
    import story
    a = np.asarray(Image.open('assets/backgrounds/bustars01.png').convert('RGBA'))
    ys, xs = np.nonzero(a[:, :, 3])
    x0, y0, n = int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1)
    # Звезда — сплошной белый квадрат n x n логических точек (2n x 2n физических).
    assert len(xs) == n * n and int(ys.max()) - y0 + 1 == n
    assert (a[y0:y0 + n, x0:x0 + n] == 255).all()
    for name, verts, _, _, rgb in story.star_data():
        if name == 'Theater':
            pts = [((((v >> 15) & 32767) ^ 16384) - 16384 + 2 * x0,
                    ((v & 32767) ^ 16384) - 16384 + 2 * y0) for v in verts]
            return pts, 2 * n, tuple(rgb)
    raise AssertionError('StarsForTheater')


def star_sight():
    """Номера звёзд, видных сквозь сцену финала: {W: множество} для всех W
    (фаза A, кадры уменьшения, фаза B), по обоим языкам вывески. Звезда видна,
    если хоть одна точка её квадрата с запасом в 1 точку лежит на экране и не
    закрыта точкой тайла, непрозрачной во всех кадрах анимации. Выброшенные
    из списка чёрные клетки (sections) не должны закрывать ни одной точки
    звезды, которую не закрывает нарисованная клетка."""
    pts, side, rgb = theater_stars()
    maps = tilemaps()
    ws = sorted({w_of(z) for z in range(ZOOM_FRAMES + 1)})
    seen = {W: set() for W in ws}
    for english in (False, True):
        drawn, black = {}, {}
        for name, order, cells in maps:
            light = 'Lights' in name
            for x, y, n in cells:
                frames = [tile_rgba(f) for f in tile_frames(n, light, english)[1]]
                full = np.minimum.reduce([f[:, :, 3] for f in frames]) == 255
                dark = not light and all((f[:, :, 3] == 255).all() and not f[:, :, :3].any()
                                         for f in frames)
                d = black if dark else drawn
                d[x, y] = d[x, y] | full if (x, y) in d else full

        def cover(d, sx, sy, W):
            x, y = (sx - 512) // W, -((sy - 384) // W) - 5
            a = d.get((x, y))
            if a is None:
                return False
            return bool(a[(sy - 384 + W * (y + 5)) * 64 // W, (sx - 512 - W * x) * 64 // W])
        for W in ws:
            for i, (px, py) in enumerate(pts):
                for sy in range(py - 1, py + side + 1):
                    for sx in range(px - 1, px + side + 1):
                        if not (0 <= sx < 1024 and 0 <= sy < 768) or cover(drawn, sx, sy, W):
                            continue
                        seen[W].add(i)
                        inner = px <= sx < px + side and py <= sy < py + side
                        assert not (inner and cover(black, sx, sy, W)), (i, W, sx, sy)
    return seen


def star_cells(pts, ids):
    """Разные ячейки 0..127 звёздам ids. Звёзды со сдвигами, которые
    отличаются меньше чем на 3 (мигают с разницей в 1–2 кадра), стоят не
    ближе STAR_NEAR точек друг от друга."""
    import random
    r = random.Random(STAR_SEED)
    order = sorted(ids)
    r.shuffle(order)
    cells = {}
    for i in order:
        ok = [c for c in range(STAR_CELLS) if c not in cells.values() and all(
            abs(c - cj) >= 3 or math.dist(pts[i], pts[j]) >= STAR_NEAR for j, cj in cells.items())]
        assert ok, i
        cells[i] = r.choice(ok)
    return cells


def star_strip(ink):
    """Полоса мерцания: STAR_PERIOD байт (ink — звезда горит, 0 — прозрачно)
    и повтор первых STAR_CELLS, чтобы сдвиг кадра + ячейка не выходил за край.
    Генератор — тот же 48-битный, что у масок звёзд в story.star_data."""
    factor = 0x5deece66d
    seed = STAR_SEED ^ factor
    out = bytearray()
    for t in range(STAR_PERIOD):
        seed = (seed * factor + 11) & ((1 << 48) - 1)
        out.append(ink if (seed >> 17) % 10 != 1 else 0)
    return bytes(out + out[:STAR_CELLS])


def star_plan():
    """Хвост RAM_DL со звёздами: слова, смещение в байтах, индексы слов
    входов Z и AB (для CALL), состав входов."""
    pts, side, rgb = theater_stars()
    seen = star_sight()
    ab = seen[128] | seen[W_MIN]
    zonly = set().union(*seen.values()) - ab
    cells = star_cells(pts, ab | zonly)
    ty = min(0, min(pts[i][1] for i in ab | zonly))
    assert max(pts[i][1] for i in ab | zonly) - ty < 512
    assert 256 % side == 0
    setup = [0x22000000,                                    # SAVE_CONTEXT
             layout_word(1, 1),                             # 1x1 тексель, PALETTED4444
             0x29000000,                                    # BITMAP_SIZE_H 0
             0x08000000 | side << 9 | side,                 # квадрат side, NEAREST, BORDER
             0x15000000 | 256 // side, 0x19000000 | 256 // side,
             0x04000000 | rgb[0] << 16 | rgb[1] << 8 | rgb[2]]
    if ty:
        setup.append(0x2c000000 | (16 * ty) & 0x1ffff)  # VERTEX_TRANSLATE_Y

    def block(ids):
        # VERTEX2II берёт X до 511: звёзды по X идут группами со своим
        # VERTEX_TRANSLATE_X.
        out, tx = [], None
        for i in sorted(ids, key=lambda i: pts[i]):
            x, y = pts[i]
            if tx is None or x - tx > 511:
                tx = x
                out.append(0x2b000000 | (16 * tx) & 0x1ffff)
            out.append(v2ii(x - tx, y - ty, cells[i]))
        return out
    z, b = block(zonly), block(ab)
    n = len(setup) + len(z) + 1 + len(setup) + len(b) + 2
    base = 2048 - n
    ab_entry = base + len(setup) + len(z) + 1
    words = (setup + z + [0x1e000000 | (ab_entry + len(setup))]     # JUMP к звёздам AB
             + setup + b + [0x23000000, 0x24000000])                 # RESTORE_CONTEXT, RETURN
    assert len(words) == n
    return dict(words=words, ofs=4 * base, z=base, ab=ab_entry, n_ab=len(ab), n_z=len(ab | zonly))


class Model:
    """Состояние финала. Счёт рекорда, ускорение и сам подарок живут, пока
    работает игра (как поля HudEndBu2Tilemap); остальное — на один финал."""

    def __init__(self, data, port, english=False, super_skin=False, seed=1, year=YEAR):
        self.d = data
        self.year = year            # год поздравления (часы ZX Evolution)
        self.port = port            # адреса и куски списка порта (emit)
        self.english = english
        self.super = super_skin
        self.secs = sections(data, english)
        self._zoom = {}             # (язык, W) -> куски зума (zoom_segs)
        self.score_max = 0
        self.accel = ACCEL0
        self.gift = False           # подарок создан (первый кадр фазы B)
        self.gactive = False
        self.gxi = self.gtype = 0
        self.gy = self.gv = 0
        self.rng = seed
        self.start()

    def start(self):
        """Поздравление №154 открыто: фаза A."""
        self.phase_b = False
        self.zf = 0
        self.tree = [0] * 4
        self.light = 0
        self.anim = [0] * (len(CASTLE) + len(LIGHTS))
        self.x = HERO_X0
        self.left = False
        self.score = 0
        self.type1 = self.type2 = 0
        self.star_f = 0             # кадр мерцания звёзд (сдвиг полосы STAR)
        self.greet = 0              # кадров, пока поздравление держится
        self.fx = finale_fx.FX()

    def begin_b(self):
        """Огонь закрыл №154: игра с подарками."""
        self.phase_b = True
        self.zf = 0
        self.greet = GREET_FRAMES

    def rand(self, n):
        x = self.rng
        x ^= x << 7 & 0xFFFF
        x ^= x >> 9
        x ^= x << 8 & 0xFFFF
        self.rng = x
        return (x >> 8) * n >> 8

    def step(self, press_left=False, press_right=False):
        """Один кадр UpdateFinalScene. press_* — клавиша нажата в этом кадре."""
        self.star_f = (self.star_f + 1) % STAR_PERIOD
        for i, (k, n, r2, dl, st) in enumerate(TREE_LAYERS):
            self.tree[i] = (self.tree[i] + st) & 0xFFFFFF
        self.light = (self.light + LIGHT_STEP) & 0xFFFF
        for i, (g, p) in enumerate(CASTLE + LIGHTS):
            self.anim[i] = (self.anim[i] + anim_step(p)) & 0xFFFF
        s = self.score
        self.type1 = s // 4000 % 16
        self.type2 = 0 if s < 2001 else (s - 2000) // 4000 % 16
        if self.phase_b:
            self.zf = min(self.zf + 1, ZOOM_FRAMES)
            if self.greet:
                self.greet -= 1
            if press_left or press_right:
                self.left = not press_right
        if not self.left:
            self.x += HERO_STEP
            if self.x > HERO_WALL:
                self.x = HERO_WALL
                self.left = True
        if self.left:
            self.x -= HERO_STEP
            if self.x < -HERO_WALL:
                self.x = -HERO_WALL
                self.left = False
        if self.phase_b:
            self.gifts()
            s = self.score
            level = 3 if s >= 128000 else 2 if s >= 64000 else 1 if s >= 12800 else 0
            self.fx.step(self.zf >= ZOOM_FRAMES, level, self.super,
                         512 + (W_MIN * self.x >> 12))

    def gifts(self):
        d = 0
        gx = round(GIFT_X[self.gxi] * 4096)
        if self.gift and self.gactive and abs(gx - self.x) <= CATCH \
                and abs((self.gy >> 12) - HERO_Y) <= CATCH:
            d = self.gtype * 150 if self.gtype >= 3 else -1
            self.gactive = False
        elif not (self.gift and self.gactive):
            self.gift = self.gactive = True
            self.gxi = self.rand(4)
            self.gy = GIFT_Y0
            self.gtype = self.rand(15)
            self.accel += ACCEL_STEP
            self.gv = 0
        if self.gactive:
            self.gv -= self.accel >> 8
            self.gy += self.gv
            if self.gy < GIFT_FLOOR:
                self.gactive = False
                if self.gtype > 2:
                    d = -1
                self.gtype = 0
        if d > 0:
            self.score += d
            self.score_max = max(self.score_max, self.score)
        elif d < 0:
            self.score = 0

    # --- Список отображения ----------------------------------------------
    def tree_items(self, W, rec):
        ph = (self.light >> 8) * 3 >> 8
        items = []
        idx = 0
        for li, (k, n, r2, dl, st) in enumerate(TREE_LAYERS):
            base = self.tree[li] >> 8
            wq = W * r2
            for i in range(n):
                a = (base + PART_OFS[n][i]) & 0xFFFF
                c, s = COS[a >> 6], sin_q8(a >> 6)
                dx = wq * c >> 9
                dy = (wq * s >> 9) * 26 >> 8
                o = 0 if r2 == 0 else (abs(s) * 50 >> 8) * (-1 if s > 0 else 1)
                so = o - 100 + dl
                x = 512 + dx - (W >> 1)
                y = rec['yc'][k] - dy
                cell = self.type1 if i % 2 == 0 else self.type2
                z = r2 * s
                items.append(((so, z, 0, idx), cell, x, y))
                items.append(((so + 1, z, 1, idx), 16 + ph, x, y))
                idx += 1
        items.sort()
        return items

    def frame_of(self, gi, n):
        return (((self.anim[gi] >> 8) * n >> 8) + 1) % n

    def tail_segs(self):
        """Куски хвоста тайлов языка вывески (tile_tails, emit)."""
        return self.port['ttail']['en' if self.english else 'ru']

    def zoom_segs(self, W):
        """Кусок зума при W (zoom_tail): [Bgnd, Fwd] с места zt_base."""
        key = (self.english, W)     # finale_check меняет язык модели
        if key not in self._zoom:
            self._zoom[key] = zoom_tail(sections(self.d, self.english), self.port, W)
        return self._zoom[key]

    def frame_segs(self):
        """Куски тайлов, которые зовёт этот кадр: хвост при W = 128 и W_MIN,
        иначе кусок зума."""
        W = w_of(self.zf)
        if W in (128, W_MIN):
            return [s for s in self.tail_segs() if s['W'] == W]
        return self.zoom_segs(W)

    def tail_cells(self):
        """Что этот кадр пишет в хвосты тайлов: [(байт RAM_DL, ячейка)] — по
        подмене на каждое слово CELL анимации в кусках этого кадра (tileTail в
        finale.asm, очередь finSubQ в upload.asm)."""
        res = []
        for s in self.frame_segs():
            for off, si, gj in s['subs']:
                gi, frames, cells = self.secs[si][1][gj]
                res.append((4 * (s['idx'] + off), frames[self.frame_of(gi, len(frames))]))
        return res

    def words(self):
        """Слова списка сцены (после StartDL; без окна №154)."""
        p = self.port
        W = w_of(self.zf)
        rec = w_record(W)
        # Звёзды театра (star_plan): источник полосы мерцания этого кадра и
        # CALL хвоста RAM_DL — вход AB при W = 128 и W_MIN, иначе Z.
        out = [0x01000000 | (p['STAR'] + self.star_f),
               0x1d000000 | (p['star_ab'] if W in (128, W_MIN) else p['star_z'])]
        th = rec['tree_h']
        out += [0x2a000000 | p['PTR'], 0x01000000 | p['TR'], layout_word(64, 139),
                0x08000000 | W << 9 | th, 0x15000000 | rec['a64'], 0x19000000 | rec['a64'],
                0x2b000000 | 256 * 16]
        for key, cell, x, y in self.tree_items(W, rec):
            if 256 <= x < 768 and 0 <= y < 512:
                out.append(v2ii(x - 256, y, cell))
            elif x + W > 0 and x < 1024 and y + th > 0 and y < 768:
                out += [0x06000000 | cell, v2f(x - 256, y)]
        out.append(0x2b000000)

        def tiles(idx):
            # Хвост RAM_DL (tile_tails) или кусок зума (zoom_tail): в списке
            # только CALL.
            part = 'B' if idx[0] == 0 else 'F'
            seg = next(s for s in self.frame_segs() if s['part'] == part)
            out.append(0x1d000000 | seg['idx'])

        def sprite(pal, src, lay, size, a, cell, x, y):
            if x < 1024 and x + size > 0 and y < 768 and y + size > 0:
                out.extend(setup(pal, src, lay, size, a) + [0x06000000 | cell, v2f(x, y)])

        tiles(range(0, 3))
        out += self.fx.words(0, p)
        if self.gift and self.gy >= GIFT_HIDE:
            gx = rec['gx'][self.gxi]
            gy = 384 - (W * (self.gy >> 12) >> 12)
            if self.gtype >= 3:
                size = rec['gift']
                sprite(p['PLT'], p['LT'], layout_word(64, 64), size, rec['ag'],
                       self.d['lt'].index(GIFT_LIGHTS[self.gtype - 3]),
                       gx - size // 2, gy - size // 2)
            else:
                src, lay, big = p['bad'][self.gtype]
                size, a = (rec['s80'], rec['a64']) if big else (rec['s40'], rec['a32'])
                sprite(0, src, lay, size, a, 0, gx - size // 2, gy - size // 2)
        t = ((-self.x if self.left else self.x) + HERO_T_OFS) & 16383
        hr = HERO[t >> 6]
        hx = 512 + (W * self.x >> 12)
        hy = rec['hero_y']
        lw = rec['leg']
        for j, (dx, dy, ang) in enumerate((hr[0:3], hr[3:6])):
            px = W * dx >> 7
            cx = hx - px if self.left else hx + px
            cy = hy - (W * dy >> 7)
            cell = ((j + 2 * self.super) * 2 + self.left) * len(LEG_ANGLES) + ang
            sprite(p['PTR'], p['FL'], layout_word(24, 24), lw, rec['a32'], cell,
                   cx - lw // 2, cy - lw // 2)
        src, lay, big = p['body'][self.super * 2 + self.left]
        size, a = (rec['s80'], rec['a64']) if big else (rec['s40'], rec['a32'])
        sprite(0, src, lay, size, a, 0, hx - size // 2, hy - (W * hr[6] >> 7) - size // 2)
        out += self.fx.words(1, p)
        tiles(range(3, 6))
        out += self.fx.words(2, p)
        if self.phase_b:
            out += self.text()
        return out

    def text(self):
        """Счёт и рекорд (или поздравление до первого пойманного подарка) в
        строке 0: у Unity это строка -1, над полем 256x192."""
        p = self.port
        out = [0x2a000000] + p['font']
        glyph = p['glyph']

        def row(s, col, colour):
            res = [0x04000000 | colour]
            right = False
            for i, ch in enumerate(s):
                c = col + i
                if c >= 16 and not right:
                    res.append(0x2b000000 | 512 * 16)
                    right = True
                if ch != ' ':
                    res.append(v2ii(32 * c - (512 if right else 0), 0, glyph(ch)))
            if right:
                res.append(0x2b000000)
            return res

        def paper(col, n):
            # Чёрная бумага: клетка 0 шрифта (сплошной квадрат) под каждым
            # знаком — строка лежит поверх верхней рамки.
            res = []
            right = False
            for c in range(col, col + n):
                if c >= 16 and not right:
                    res.append(0x2b000000 | 512 * 16)
                    right = True
                res.append(v2ii(32 * c - (512 if right else 0), 0, 0))
            if right:
                res.append(0x2b000000)
            return res
        if self.score_max >= 1 and not self.greet:
            s = self.score
            c = (YELLOW if s < self.score_max else CYAN) if s >= 1 else WHITE
            out += [0x04000000] + paper(3, 8) + paper(21, 8)
            out += row('%08d' % (s % 10 ** 8), 3, c)
            out += row('%08d' % (self.score_max % 10 ** 8), 21, RED)
        else:
            g = greeting('en' if self.english else 'ru', self.year)
            out += [0x04000000] + paper(0, len(g))
            out += row(g, 0, GREEN)
        return out + [0x04ffffff]


PART_OFS = {n: [round(i * 65536 / n) & 0xFFFF for i in range(n)] for n in (1, 4, 8, 12)}
HERO = None


# =============================================================================
# Выгрузка: Build/finale.bin (байты для RAM_G) и Build/finale.inc (таблицы
# страницы кода финала). Вызывает video.py, когда RAM_G уже размещена.
# =============================================================================
def port_info(fragments, f_start, skin_base, layout):
    """Адреса атласов и куски списка порта, которые нужны финалу."""
    import story

    def desc(frag, i):
        src, lay, a, e = struct.unpack_from('<4I', fragments[frag], 16 * i)
        assert src >> 24 == 1 and lay >> 24 == 7 and a in (0x15000040, 0x15000080), (frag, i)
        big = a == 0x15000080
        assert lay & 511 == (80 if big else 40) and (lay >> 9) & 1023 == lay & 511, (frag, i)
        return src & 0x3fffff, lay, big
    # Тела героя (motion.bake): по 12 описателей на скин, n = 1 — третий,
    # его зеркало (n = -2) — шестой. Актёры (video.py, small_actors): череп
    # вправо — 6, паук — 9, скелет — 10.
    body = [desc('HeroDL', 12 * s + i) for s in (0, 1) for i in (2, 5)]
    bad = [desc('ActorDL', i) for i in (6, 9, 10)]
    font = list(struct.unpack('<6I', fragments['FontDL']))

    def glyph(ch):
        return story.encode(ch)[0]
    p = {k: f_start + v for k, v in layout.items()}
    p.update(T32=skin_base, body=body, bad=bad, font=font, glyph=glyph)
    return p


def emit(fragments, f_start, f_end, skin_base, star_ink):
    global HERO
    HERO = hero_table()
    data = build(star_ink)
    assert f_start + len(data['f']) <= f_end, (len(data['f']), f_end - f_start)
    p = port_info(fragments, f_start, skin_base, data['layout'])
    stars = star_plan()
    p.update(star_z=stars['z'], star_ab=stars['ab'], star_ofs=stars['ofs'],
             star_tail=stars['words'])
    # Текстуры порта, которые рисует финал, не должны лежать в области F.
    for src, lay, big in p['body'] + p['bad'] + [(p['font'][0] & 0x3fffff, 0, 0)]:
        assert not f_start <= src < f_end, hex(src)
    Path('Build/finale.bin').write_bytes(data['f'] + data['r'])
    L = []

    def db(label, values):
        L.append(f'{label}:' if label else '')
        values = list(values)
        for i in range(0, len(values), 16):
            L.append('    db ' + ','.join(str(v & 255) for v in values[i:i + 16]))

    def dd(label, values):
        L.append(f'{label}:')
        for v in values:
            L.append(f'    dd #{v & 0xffffffff:08x}')

    def dw(label, values):
        L.append(f'{label}:' if label else '')
        values = list(values)
        for i in range(0, len(values), 8):
            L.append('    dw ' + ','.join(str(v & 0xffff) for v in values[i:i + 8]))
    L.append('; Создано tools/finale.py: данные финала для src/finale.asm.')
    for k, v in [('FinFBase', f_start), ('FinFSize', f_end - f_start),
                 ('FinFLen', len(data['f'])), ('FinRLen', len(data['r'])),
                 ('FinZoom', ZOOM_FRAMES), ('FinGreet', GREET_FRAMES), ('FinWMin', W_MIN), ('FinStep', HERO_STEP),
                 ('FinWall', HERO_WALL), ('FinX0', HERO_X0 & 0xffff),
                 ('FinHeroY', HERO_Y & 0xffff), ('FinCatch', CATCH), ('FinTOfs', HERO_T_OFS),
                 ('FinLightStep', LIGHT_STEP), ('FinAngles', len(LEG_ANGLES)),
                 ('FinStarBase', p['STAR']), ('FinStarZ', stars['z']), ('FinStarAB', stars['ab'])]:
        L.append(f'{k} equ {v}')
    assert STAR_PERIOD == 4096      # finale.asm: fStarF — 12 бит
    dd('finAccel0', [ACCEL0])
    dd('finAccelStep', [ACCEL_STEP])
    dd('finGiftY0', [GIFT_Y0])
    dw('finGiftXq', [round(x * 4096) for x in GIFT_X])
    lay = layout_word
    dd('finSetTR', [0x2a000000 | p['PTR'], 0x01000000 | p['TR'], lay(64, 139)])
    dd('finSetT32', [0x2a000000 | p['PTR'], 0x01000000 | p['T32'], lay(32, 32)])
    dd('finSetT64', [0x2a000000 | p['PTR'], 0x01000000 | p['T64'], lay(64, 64)])
    dd('finSetLT', [0x2a000000 | p['PLT'], 0x01000000 | p['LT'], lay(64, 64)])
    dd('finSetFL', [0x2a000000 | p['PTR'], 0x01000000 | p['FL'], lay(24, 24)])
    for name in ('body', 'bad'):
        L.append(f'finSet{name.capitalize()}:')
        for src, lw, big in p[name]:
            L.append(f'    dd #2a000000,#{0x01000000 | src:08x},#{lw:08x}')
            L.append(f'    db {int(big)},0,0,0')
    db('finWz', [w_of(z) for z in range(ZOOM_FRAMES + 1)])
    rec_bytes = []
    for W in range(W_MIN, 129):
        r = w_record(W)
        b = [r['a32'], r['a64'], r['ag'], r['s80'], r['s40'], r['leg'], r['gift'], 0]
        for v in [r['tree_h']] + r['yc'] + [r['hero_y']] + r['gx']:
            b += [v & 255, v >> 8 & 255]
        b += [0] * (32 - len(b))
        assert len(b) == 32 and max(r['a32'], r['a64'], r['ag'], r['s80'], r['leg'], r['gift']) < 256
        rec_bytes += b
    db('finWRec', rec_bytes)
    dw('cosTab', COS)
    L.append('finLayers:')
    for k, n, r2, dl, st in TREE_LAYERS:
        L.append(f'    db {n},{r2},{k},{dl & 255},{st & 255},{st >> 8 & 255},{st >> 16 & 255}')
        dw(None, PART_OFS[n])
    dw('finAnimStep', [anim_step(pr) for g, pr in CASTLE + LIGHTS])
    tails = {}                       # язык -> куски хвоста тайлов (tile_tails)
    tt_idx = TT_BASE // 4            # слово RAM_DL, с которого хвост языка
    sec_heads = {}                   # язык -> заголовки анимаций в finAnim*
    for lang, eng in (('Ru', False), ('En', True)):
        # finAnim*: заголовки анимированных групп тайлов — 128 + номер
        # анимации, n кадров, ячейки кадров (finale.asm animCell). Сами
        # клетки тайлов — в готовых кусках (tile_tails, zoom_tail).
        b = []
        secs = sections(data, eng)
        heads = {}                       # (секция, группа) -> смещение заголовка в finAnim
        for si, (atlas, groups) in enumerate(secs):
            for gj, (gi, frames, cells) in enumerate(groups):
                assert max(frames) < 128 and gi < 127
                if gi >= 0:
                    heads[si, gj] = len(b)
                    b += [128 + gi, len(frames)] + frames
        db('finAnim' + lang, b)
        # Фазы A и B: при W = 128 и W = W_MIN тайлы дают одни и те же слова
        # списка, кроме ячеек анимаций. Куски Bgnd (секции 0..2) и Fwd (3..5)
        # лежат хвостами в RAM_DL (tile_tails); finale.asm (tileTail) зовёт
        # их командой CALL и пишет в хвост ячейку кадра каждого слова CELL
        # анимации (список подмен).
        sec_heads[lang] = heads
        segs = tile_tails(secs, p, tt_idx)
        tt_idx = segs[-1]['idx'] + len(segs[-1]['words'])
        tails[lang.lower()] = segs
        for W in (128, W_MIN):
            # upload.asm: в очереди finSubQ места на 24 подмены за кадр
            assert sum(len(s['subs']) for s in segs if s['W'] == W) <= 24
        for s in segs:
            label = f'finTT{lang}{s["part"]}{s["W"]}'
            L.append(f'{label}Subs:')
            for off, si, gj in s['subs']:
                L.append(f'    dw {4 * (s["idx"] + off)},finAnim{lang}+{heads[si, gj]}')
            L.append('    dw #ffff')
        # Записи tileTail: номер первого слова куска в RAM_DL и подмены;
        # порядок — Bgnd и Fwd при W = 128, потом при W = W_MIN.
        L.append(f'finTT{lang}: dw ' + ','.join(
            f'{s["idx"]},finTT{lang}{s["part"]}{s["W"]}Subs' for s in segs))
    db('finHero', [v for rec in HERO for v in rec])
    db('finGiftCell', [data['lt'].index(n) for n in GIFT_LIGHTS])
    for lang in ('ru', 'en'):
        g = GREETING[lang]
        assert 16 < len(g) <= 32, g     # finale.asm: правая половина есть всегда
        db('finGreet' + lang.capitalize(), [len(g)] + [255 if c == ' ' else p['glyph'](c) for c in g])
        L.append(f'FinYear{lang.capitalize()} equ {YEAR_AT[lang]}    ; место года в строке')
    db('finDigit', [p['glyph'](str(i)) for i in range(10)])
    p['ttail'] = tails
    # Куски зума (zoom_tail). Каталог finZoom* — по W от ZOOM_W0 до 127 по 6
    # байт: страница, адрес в окне #C000, длина куска, номер слова Fwd от
    # начала куска. Сразу за куском — его подмены по 3 байта: смещение байта
    # ячейки в RAM_DL, номер анимированной группы; конец — #FFFF. Ячейки
    # кадра групп finale.asm кладёт в finZCell (по списку finZGr*), а dlTail
    # сам пишет их в RAM_DL за куском. Кусок с подменами — в одной странице.
    p['zt_base'] = 4 * tt_idx
    zoom_ws = sorted({w_of(z) for z in range(ZOOM_FRAMES + 1)} - {128, W_MIN})
    assert zoom_ws == list(range(ZOOM_W0, 128)), zoom_ws
    for lang, eng in (('Ru', False), ('En', True)):
        secs = sections(data, eng)
        heads = sec_heads[lang]
        anim = [(si, gj) for si, (atlas, groups) in enumerate(secs)
                for gj, (gi, frames, cells) in enumerate(groups) if gi >= 0]
        assert len(anim) <= 32                 # upload.asm: finZCell
        L.append(f'finZGr{lang}:')
        L.append('    dw ' + ','.join(f'finAnim{lang}+{heads[g]}' for g in anim) + ',0')
        blob, ents = bytearray(), []
        for W in zoom_ws:
            segs = zoom_tail(secs, p, W)
            words = segs[0]['words'] + segs[1]['words']
            assert p['zt_base'] + 4 * len(words) <= stars['ofs'], (W, len(words))
            subs = b''.join((4 * (sg['idx'] + off)).to_bytes(2, 'little') + bytes([anim.index((si, gj))])
                            for sg in segs for off, si, gj in sg['subs']) + b'\xff\xff'
            n = 4 * len(words) + len(subs)
            blob += bytes(len(blob) & 1)    # кусок с чётного адреса: DMA (dlSend) передаёт словами
            if len(blob) // 16384 != (len(blob) + n - 1) // 16384:
                blob += bytes(-len(blob) % 16384)
            ents.append((len(blob), 4 * len(words), len(segs[0]['words'])))
            blob += b''.join(w.to_bytes(4, 'little') for w in words) + subs
        Path(f'Build/finzoom_{lang.lower()}.bin').write_bytes(blob)
        L.append(f'finZoom{lang}:')
        for pos, n, fwd in ents:
            assert fwd < 256
            L.append(f'    db FinZoomPage{lang}+{pos // 16384}')
            L.append(f'    dw #{0xc000 + pos % 16384:04x},{n}')
            L.append(f'    db {fwd}')
    L.append(f'FinZoomW0 equ {ZOOM_W0}')
    L.append(f'FinZTOfs equ {p["zt_base"]}       ; кусок зума в RAM_DL, байт')
    # Таблицы частей ёлки (tree_tables): finTreeT — для W = 128 и W_MIN по 14
    # байт: запись оси, потом страница и старший байт адреса таблиц слоёв 1..3.
    tree_bin, places, rec0 = tree_tables()
    Path('Build/fintree.bin').write_bytes(tree_bin)
    L.append('finTreeT:')
    for wi in range(2):
        db(None, rec0[wi])
        L.append('    db ' + ','.join(f'FinTreePage+{pg},#{hi:02x}' for pg, hi in places[wi]))
    m = Model(data, p)
    db('finOrd0', [8 * k[3] + 4 * k[2] for k, c, x, y in m.tree_items(128, w_record(128))])
    L += ['    if ($ & 255) > 256 - 25', '    align 256', '    endif']   # finTypeSel — в одной странице
    db('finTypeSel', [i % 2 for k, n, r2, dl, st in TREE_LAYERS for i in range(n)])
    db('finO50', [v * 50 >> 8 for v in range(257)])
    db('finDy26', [v * 26 >> 8 for v in range(-192, 193)])
    pts = [t * 150 for t in range(3, 15)]
    bcd = [int('%04d' % v, 16) for v in pts]       # 450 -> #0450
    db('finPtsBcd', [b for v in bcd for b in (v & 255, v >> 8)])
    dw('finPtsBin', pts)
    Path('Build/finale.inc').write_text('\n'.join(L) + '\n', encoding='utf8')
    # Хвост RAM_DL со звёздами театра: лежит в постоянной памяти (main.asm),
    # его пишет dlTail (upload.asm).
    S = ['; Создано tools/finale.py (star_plan): хвост RAM_DL со звёздами театра',
         '; для финала. Входы: Z — кадры уменьшения сцены (%d звёзд), AB — фазы A'
         % stars['n_z'], '; и B (%d звёзд).' % stars['n_ab'],
         f'FinStarOfs equ {stars["ofs"]}       ; смещение в RAM_DL, байт',
         f'FinStarLen equ {4 * len(stars["words"])}',
         'finStarTail:']
    S += [f'    dd #{w:08x}' for w in stars['words']]
    Path('Build/stars.inc').write_text('\n'.join(S) + '\n', encoding='utf8')
    # Хвосты RAM_DL с тайлами фаз A и B: страница FinTailPage (main.asm),
    # их тоже пишет dlTail (только хвост языка игры).
    T = ['; Создано tools/finale.py (tile_tails): хвосты RAM_DL с тайлами финала',
         '; при W = 128 (фаза A) и W = FinWMin (фаза B), Bgnd и Fwd, для каждого языка.',
         '; FinTTOfs* — смещение хвоста языка в RAM_DL, FinTTLen* — длина, байт.']
    assert 4 * tt_idx <= stars['ofs'], 4 * tt_idx
    for lang in ('ru', 'en'):
        words = [w for s in tails[lang] for w in s['words']]
        L_ = lang.capitalize()
        T += [f'FinTTOfs{L_} equ {4 * tails[lang][0]["idx"]}', f'FinTTLen{L_} equ {4 * len(words)}',
              f'finTail{L_}:']
        T += [f'    dd #{w:08x}' for w in words]
    Path('Build/fintail.inc').write_text('\n'.join(T) + '\n', encoding='utf8')
    Path('Build/finale_fx.inc').write_text(finale_fx.emit_inc(p), encoding='utf8')
    # Для tools/finale_check.py: модель без повторной сборки атласов.
    Path('Build/finale_model.json').write_text(json.dumps(dict(
        port={k: v for k, v in p.items() if k != 'glyph'},
        t32=data['t32'], t64=data['t64'], lt=data['lt'])), encoding='utf8')
    print(f'finale: F {len(data["f"])} / {f_end - f_start} B at {f_start:#x}, '
          f'R {len(data["r"])} B at {skin_base:#x}; stars {stars["n_ab"]} / {stars["n_z"]}, '
          f'tail {4 * len(stars["words"])} B', flush=True)
    return data, p
