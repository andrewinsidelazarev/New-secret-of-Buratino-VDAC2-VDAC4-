"""Зимний и новогодний облик улиц (Unity: MapModule.UpdateWinterSkinMap,
UpdateNewYearSkinMap, TileAnimatedReplacement). Данные — assets/skins:
skins.json (таблица по номерам тайлов), winter/ (48 картинок 32x40, это
спрайты 64x80 с удвоенными точками), newyear/ (43 картинки 64x64).

Общие таблицы для video.py (картинки в RAM_G) и story.py (таблицы Z80).
"""
import json
from pathlib import Path
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent / 'assets' / 'skins'
DATA = json.loads((ROOT / 'skins.json').read_text(encoding='utf8'))

NONE = 255          # нет спрайта
ADVENT = 254        # двери 5, 112, 133: венок или пряник (newYearAdventWreath)

# Зимний спрайт по номеру тайла (winterSkinType), NONE — нет.
WINTER = [NONE] * 256
# Новогодний спрайт по номеру тайла (newYearSkinType), NONE — нет.
NEWYEAR = [NONE] * 256
for t in DATA['tiles']:
    if t['winterSkinType'] is not None:
        WINTER[t['tile']] = t['winterSkinType']
    v = t['newYear']
    if v == 'advent_wreath':
        NEWYEAR[t['tile']] = ADVENT
    elif v is not None:
        NEWYEAR[t['tile']] = v

# replaceBaseTile: у деревьев основа зимой не рисуется (вода фонтанов 67 и
# 195 становится 255 в logic.asm darkness — её здесь нет).
NO_BASE = sorted(t['tile'] for t in DATA['tiles']
                 if t['replaceBaseTile'] is not None and t['replaceBaseTile'] != 255)
assert NO_BASE == [53, 54, 181, 182], NO_BASE

# Деревья: 23/25 и 24/26 выбираются по столбцу: ((x/3)&1)==0 ? 23 : 25.
TREE_TOP, TREE_TOP_1, TREE_BOTTOM, TREE_BOTTOM_1 = 23, 25, 24, 26

# Новогодние группы анимации: кадры (номера newYearTiles) и период, с.
GROUPS = [(g['frames'], g['period_s']) for g in DATA['newyear_anim_groups']]
assert len(GROUPS) == 10

NY_USED = sorted({v for v in NEWYEAR if v < ADVENT} | {19, 27}
                 | {f for fr, _ in GROUPS for f in fr})


def winter_sprite(i):
    """Картинка 32x40 RGBA (спрайт 64x80 с удвоенными точками)."""
    im = np.asarray(Image.open(ROOT / 'winter' / f'buwinterskin00_{i}.png').convert('RGBA'))
    assert im.shape == (40, 32, 4), im.shape
    return im


def newyear_sprite(i):
    """Картинка 64x64 RGBA."""
    im = np.asarray(Image.open(ROOT / 'newyear' / f'bunew_year_lights00_{i}.png').convert('RGBA'))
    assert im.shape == (64, 64, 4), im.shape
    return im


def full_cover():
    """Тайлы, у которых зимний спрайт целиком закрывает свою клетку 64x64:
    основу под ним можно не рисовать (картинка та же, а строке легче)."""
    out = []
    for t in range(256):
        w = WINTER[t]
        if w == NONE or w in (TREE_TOP, TREE_TOP_1, TREE_BOTTOM, TREE_BOTTOM_1):
            continue
        a = winter_sprite(w)[4:36, :, 3]     # клетка: 8 логических точек ниже верха
        if (a == 255).all():
            out.append(t)
    return out


# -----------------------------------------------------------------------------
# Снег WinterSnow (два ParticleSystem «Snow Particle System 1/2», Android R8).
# Размер частицы — U[0,075; 0,25] ед. = U[4,8; 16] логических точек; спрайт:
# кадр = frac(0,375 + U[0; 0,5]) * 2 (libunity 0xecc72c) — четверть
# снежинок кристаллы snowflake_0, остальные мягкие шарики snowflake_1. Цвет —
# между (0,986, 1, 1, 1) и (0,939, 1, 0,996, 0,824): в среднем альфа 0,912.
# Ячейки 14x14 точек картинки (с удвоением — 28x28 физических).
SNOW_CELL = 14
SNOW_ALPHA = (1.0 + 0.8235294) / 2
SNOW_SIZES = [4.8 + 1.4 * (k + 0.5) for k in range(8)]
# Ячейки: шарики 8 размеров (0..7), кристаллы 0..4 (8..12), кристаллы 5..7 в
# двух поворотах 0° и 30° (13..18; у шестилучевой снежинки период 60°).
SNOW_CELLS = ([(1, s, 0) for s in SNOW_SIZES] + [(0, s, 0) for s in SNOW_SIZES[:5]]
              + [(0, s, a) for s in SNOW_SIZES[5:] for a in (0, 30)])


def snow_cell(sprite, size, angle):
    """Альфа 0..1 ячейки 14x14: спрайт 32x32 размером size логических точек,
    повёрнутый на angle градусов, по 4x4 отсчёта на точку ячейки."""
    src = np.asarray(Image.open(ROOT / f'snowflake_{sprite}.png').convert('RGBA'))[:, :, 3] / 255.0
    n = SNOW_CELL
    k = 4
    t = (np.arange(n * k) + 0.5) / k - n / 2
    px, py = np.meshgrid(t, t)
    c, s = np.cos(np.radians(angle)), np.sin(np.radians(angle))
    qx = (c * px + s * py) / size * 32 + 16
    qy = (-s * px + c * py) / size * 32 + 16
    ix, iy = np.floor(qx).astype(int), np.floor(qy).astype(int)
    inside = (ix >= 0) & (ix < 32) & (iy >= 0) & (iy < 32)
    a = np.where(inside, src[iy.clip(0, 31), ix.clip(0, 31)], 0.0)
    return a.reshape(n, k, n, k).mean(axis=(1, 3))


# Шум частиц Unity (libunity 0xea4c74, 0xeac924): скорость = 0,2 * sqrt(2) *
# curl трёх 2D-полей Перлина (damping делит силу на частоту, производная её
# умножает). Порт: поле Перлина с периодом 8 узлов решётки, клетка таблицы —
# 64 физические точки (узел — 512 точек, у Unity 1/0,26 ед. = 492 точки).
# Таблица 64x64 клеток по 2 байта (d/da, d/db) в 1/16 физ. точки за кадр
# (59,075 Гц), со знаком.
_PERM = [151, 160, 137, 91, 90, 15, 131, 13, 201, 95, 96, 53, 194, 233, 7, 225, 140, 36, 103, 30, 69, 142,
         8, 99, 37, 240, 21, 10, 23, 190, 6, 148, 247, 120, 234, 75, 0, 26, 197, 62, 94, 252, 219, 203, 117,
         35, 11, 32, 57, 177, 33, 88, 237, 149, 56, 87, 174, 20, 125, 136, 171, 168, 68, 175, 74, 165, 71,
         134, 139, 48, 27, 166, 77, 146, 158, 231, 83, 111, 229, 122, 60, 211, 133, 230, 220, 105, 92, 41,
         55, 46, 245, 40, 244, 102, 143, 54, 65, 25, 63, 161, 1, 216, 80, 73, 209, 76, 132, 187, 208, 89, 18,
         169, 200, 196, 135, 130, 116, 188, 159, 86, 164, 100, 109, 198, 173, 186, 3, 64, 52, 217, 226, 250,
         124, 123, 5, 202, 38, 147, 118, 126, 255, 82, 85, 212, 207, 206, 59, 227, 47, 16, 58, 17, 182, 189,
         28, 42, 223, 183, 170, 213, 119, 248, 152, 2, 44, 154, 163, 70, 221, 153, 101, 155, 167, 43, 172, 9,
         129, 22, 39, 253, 19, 98, 108, 110, 79, 113, 224, 232, 178, 185, 112, 104, 218, 246, 97, 228, 251,
         34, 242, 193, 238, 210, 144, 12, 191, 179, 162, 241, 81, 51, 145, 235, 249, 14, 239, 107, 49, 192,
         214, 31, 181, 199, 106, 157, 184, 84, 204, 176, 115, 121, 50, 45, 127, 4, 150, 254, 138, 236, 205,
         93, 222, 114, 67, 29, 24, 72, 243, 141, 128, 195, 78, 66, 215, 61, 156, 180]
_GRAD = [(1, 0), (-1, 0), (0, 1), (0, -1), (0.70710677, 0.70710677), (-0.70710677, 0.70710677),
         (0.70710677, -0.70710677), (-0.70710677, -0.70710677)]
SNOW_FPS = 1000 * 500 / 8463   # 59,08 кадра в секунду (1 мс = 500/8463 кадра, game.asm)


def snow_noise():
    """8192 байта: клетка (a, b) по адресу a*128 + b*2 — (d/da, d/db)."""
    perm = _PERM + _PERM
    def grad(i, j):
        return np.array(_GRAD[perm[(perm[i % 8] + j % 8)] & 7])
    out = bytearray()
    unit = 0.2 * np.sqrt(2) * 128 / SNOW_FPS * 16   # 1/16 точки за кадр на единицу производной
    for a in range(64):
        for b in range(64):
            x, y = (a + 0.5) / 8, (b + 0.5) / 8
            i, j = int(x), int(y)
            fx, fy = x - i, y - j
            g00, g10, g01, g11 = grad(i, j), grad(i + 1, j), grad(i, j + 1), grad(i + 1, j + 1)
            d00 = g00 @ (fx, fy); d10 = g10 @ (fx - 1, fy)
            d01 = g01 @ (fx, fy - 1); d11 = g11 @ (fx - 1, fy - 1)
            u = fx ** 3 * (fx * (fx * 6 - 15) + 10); v = fy ** 3 * (fy * (fy * 6 - 15) + 10)
            du = 30 * fx * fx * (fx - 1) ** 2; dv = 30 * fy * fy * (fy - 1) ** 2
            k1, k2, k3 = d10 - d00, d01 - d00, d00 - d10 - d01 + d11
            gx = g00 + u * (g10 - g00) + v * (g01 - g00) + u * v * (g00 - g10 - g01 + g11)
            da = gx[0] + du * (k1 + v * k3)
            db = gx[1] + dv * (k2 + u * k3)
            for d in (da, db):
                q = int(round(d * unit))
                assert -63 <= q <= 63, q
                out.append(q & 255)
    return bytes(out)


# Высота снежинки Zb — в 1/16 физ. точки, со сдвигом 4096: Zb = (Y вершины
# + 28) * 16 + 4096. Рождение — центр на 96 точек выше поля (0,75 клетки),
# гибель — вершина ниже 516 (под панелью).
SNOW_SPAWN_Z = (-96 - 14 + 28) * 16 + 4096
SNOW_KILL_Z = 0x3200
SNOW_TOP_Z = 0x1000             # Zb ниже — вершина выше -28: снежинку не видно
SNOW_R = 1024                   # радиус диска эмиттера, физ. точки (8 клеток)
SNOW_KX, SNOW_KZ = 8, 37        # сдвиги полей шума по X и Z (в Unity — +100 и
                                # случайные смещения системы)
SNOW_LOOP = 700                 # длина петли записи, кадров (11,8 с)
SNOW_BUCKET = 256               # ширина корзины записи по X, физ. точки
BANK = 16384


def snow_disk(n=256):
    """n смещений X от центра эмиттера (1/16 физ. точки) — квантили проекции
    диска на ось X (плотность ~ sqrt(1 - u^2)), в перемешанном порядке."""
    def cdf(u):
        return 0.5 + (u * np.sqrt(1 - u * u) + np.arcsin(u)) / np.pi
    out = []
    for k in range(n):
        q = (k + 0.5) / n
        lo, hi = -1.0, 1.0
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if cdf(mid) < q else (lo, mid)
        out.append(int(round(lo * SNOW_R * 16)))
    order = np.random.default_rng(1234).permutation(n)
    return [out[i] for i in order]


def _s8(v):
    v &= 255
    return v - 256 if v >= 128 else v


def snow_track(rng, birth, centre, noise, disk, rot):
    """Одна снежинка Unity от рождения (кадр birth) до гибели — по тем же
    правилам, что считал Z80 (прежний src/snow.asm): каждый кадр X += vx,
    Zb += vz; раз в 8 кадров скорость от шума — curl трёх полей Перлина
    (таблица snow_noise, прокрутка 14/1024 клетки за кадр), а крупные
    кристаллы поворачиваются. Выход: [(X, Zb, ячейка)] по кадрам."""
    def tab(a, b):
        i = (a & 63) * 128 + (b & 63) * 2
        return _s8(noise[i]), _s8(noise[i + 1])
    X = (centre + disk[rng.randrange(256)]) & 0xffff
    v = 16 + (rng.randrange(256) >> 4 & 15)       # 0,45..0,9 клетки в секунду
    r = rng.randrange(256)
    kind = (r & 7) | (8 if r < 64 else 0)         # четверть — кристаллы
    cell = kind if kind < 13 else 2 * kind - 13 + rot[0]
    dep = rng.randrange(64)                       # клетка глубины (Z мира)
    r = _s8(rng.randrange(256))
    w = (r >> 1) + (r >> 4)                       # вращение до 45° в секунду
    ang, ph = 0, rng.randrange(8)
    vx, vz, Zb = 0, v, SNOW_SPAWN_Z
    out, t = [], birth
    while True:
        X = (X + vx) & 0xffff
        Zb = (Zb + vz) & 0xffff
        if Zb >> 8 >= SNOW_KILL_Z >> 8:
            return out
        out.append((X, Zb, cell))
        if (t & 7) == ph:
            csD = ((14 * (t + 1)) >> 10) & 63
            sCz, sCx = (Zb >> 10) & 63, (X >> 10) & 63
            Aa, Ab = tab(sCx + SNOW_KX, csD + SNOW_KZ + sCz)
            Ba = tab(dep, csD + SNOW_KX + sCx)[0]
            Cb = tab(sCz + SNOW_KZ, csD + dep)[1]
            vx = (vx + _s8(Ba - Ab)) >> 1
            vz = _s8(v + Aa - Cb)
            if kind >= 13:
                ang = (ang + w * 16) & 0xffff
                cell = 2 * kind - 13 + rot[ang >> 8]
        t += 1


def snow_record(seed=7):
    """Запись установившегося снегопада на весь период 4096 точек — петля
    SNOW_LOOP кадров, кадр записи на каждые 2 кадра игры. Рождения — как у
    Unity: каждые 50000/8463 кадра по снежинке у эмиттера с центром на 8-й и
    24-й клетке периода. Снежинка, рождённая в кадре b петли, видна в кадре f
    в возрасте (f - b) mod SNOW_LOOP (и ещё через SNOW_LOOP, если живёт
    дольше петли), поэтому петля замыкается без скачка.
    Кадр записи — вершины VERTEX2II (ручка 0, ячейка — вид и поворот) по
    корзинам: 16 по X (по 256 точек мира) x 2 по Y (Y + 28 < 512 и >= 512).
    Выход: страницы (байты, по BANK на страницу), записи [(номер страницы,
    смещение, начала 33 корзин в словах)] и средний шаг вниз за кадр в 1/16
    точки, округлённый до целой точки (его в нечётном кадре добавляет
    VERTEX_TRANSLATE_Y)."""
    import random
    noise = snow_noise()
    disk = snow_disk()
    rot = [1 if 15 <= (a * 360 / 256) % 60 < 45 else 0 for a in range(256)]
    rng = random.Random(seed)
    tracks, acc = [], 0
    for t in range(SNOW_LOOP):
        acc += 8463
        if acc >= 50000:
            acc -= 50000
            for centre in (1024 * 16, 3072 * 16):
                tracks.append((t, snow_track(rng, t, centre, noise, disk, rot)))
    steps = [((s[i][1] - s[i - 1][1] + 32768) & 0xffff) - 32768
             for _, s in tracks for i in range(1, len(s))]
    # Целая точка: дробный сдвиг FT812 рисует со сдвигом выборки, а VDAC4 и
    # опорный растр (tools/slot_reference.py) — нет.
    odd_dy = 16 * int(round(np.mean(steps) / 16))
    pages, index = [bytearray()], []
    for f in range(0, SNOW_LOOP, 2):
        seg = [[] for _ in range(32)]
        for b, s in tracks:
            a = (f - b) % SNOW_LOOP
            while a < len(s):
                X, Zb, cell = s[a]
                if Zb >= SNOW_TOP_Z:
                    px, y = X >> 4, (Zb - SNOW_TOP_Z) >> 4
                    x = px % SNOW_BUCKET
                    word = bytes([cell, (y & 15) << 4, (y >> 4 & 31) | (x & 7) << 5, 0x80 | x >> 3])
                    seg[2 * (px // SNOW_BUCKET) + (y >> 9)].append((px, word))
                a += SNOW_LOOP
        starts, words = [0], b''
        for g in seg:
            words += b''.join(w for _, w in sorted(g))
            starts.append(len(words) // 4)
        assert starts[-1] < 256, starts[-1]
        if len(pages[-1]) + len(words) > BANK:
            pages[-1] += bytes(BANK - len(pages[-1]))
            pages.append(bytearray())
        index.append((len(pages) - 1, len(pages[-1]), starts))
        pages[-1] += words
    pages[-1] += bytes(-len(pages[-1]) % BANK)
    return bytes(b''.join(pages)), index, odd_dy
