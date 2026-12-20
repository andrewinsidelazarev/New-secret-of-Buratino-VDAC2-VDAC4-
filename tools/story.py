from pathlib import Path
import math, struct, json, textwrap

def load_text(name):
    return json.loads(Path('assets/text', name+'.json').read_text(encoding='utf8'))

original = load_text('dialog_ru')
english = load_text('dialog_en')
ui = load_text('ui_en')
# Столбцы D (Colors) и E (Icons) таблицы Bu2WrdTbl.xlsx для TextID 46..156.
WINDOWS = load_text('windows')
assert english.keys() == original.keys()
assert all(s and s.isascii() for s in (v.replace('©','') for v in english.values()))


# Логика квеста — точные таблицы оригинала (tools/logic.py): проходимость
# тайлов, замены, действия огня, ответы на неверный предмет.
import logic

# Значок каждого предмета 0..44 (ItemDataStorage, поле icon) — номер картинки
# в IconsDL (buicons00). 0 — «ничего» (NONE), 32..44 — скрытые отметки.
ICONS = [1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 0, 13, 14, 15, 16, 17, 18, 19, 32,
         20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31] + [33] * 13
ICON_QUESTION = 34      # QUESTION_2: значок отказа в сумке

dialog = {
    'SelectItem': ['Что решил','использовать','Буратино?'],
    'IntroChoice': ['Введение'], 'PlayChoice': ['Игра'],
    'TheatreMusic': ['Играет музыка в театре', '"Молния"'],
    'Language': ['< РУССКИЙ >'], 'More': ['ОГОНЬ'], 'Next': ['ОГОНЬ >'],
    'TitleHint': ['ОГОНЬ - ИГРА    I - АВТОРЫ'],
    'TitleSave': ['ОГОНЬ-ИГРА  L-ЗАГРУЗКА  I-ИНФО'],
    'Saved': ['Игра сохранена!', 'Нажми L для загрузки.'],
    'Loaded': ['Сохранение загружено!'],
    'NoItems': ['Я пуст'],         # I2_NO_ITEMS (Bu2WrdTbl.xlsx)
    'NoSave': ['Нет сохранения.', 'Нажми S во время игры.'],
}


# The sprite atlas orders upper-case letters as in KOI-7.
def encode(s):
    abc = 'ЮАБЦДЕФГХИЙКЛМНОПЯРСТУЖВЬЫЗШЭЩЧ'
    # R8 shares shapes with Cyrillic and stores the other Latin letters
    # at slots 96-110. The block at ASCII-32 is a different typeface.
    roman = dict(zip('ABCDEFGHIJKLMNOPQRSTUVWXYZ',(
        65,87,83,96,69,97,98,78,99,100,75,101,77,102,79,82,
        103,104,105,84,106,108,107,72,109,110)))
    def glyph(c):
        if c in roman: return roman[c]
        if c == ' ': return 254
        if c == 'Ё': return 62
        if c == 'Ъ': return 63
        if c == '©': return 95
        if c == '<': return 112
        if c == '>': return 113
        if c in abc: return 64 + abc.index(c)
        assert 32 < ord(c) < 91, c
        return ord(c) - 32
    assert len(s) <= 30, s
    return bytes(glyph(c) for c in s.upper())


# --- Окно сообщения, как MenuTilemapView.SetMenu (35161..35164) в Unity ------
# Окно — прямоугольник клеток 8x8 на экране 32x24 (клетка = 32 физ. точки).
# По умолчанию RectInt(0,0,32,16); у некоторых шагов свой (SetMenuRect).
DEFAULT_RECT = (0, 0, 32, 16)
RECTS = {124: (6, 2, 26, 12), 155: (6, 2, 26, 12), 103: (6, 2, 26, 12),
         125: (5, 1, 27, 14), 134: (1, 1, 31, 15), 62: (5, 1, 27, 14),
         133: (5, 1, 27, 14), 61: (6, 2, 26, 12), 63: (6, 2, 26, 12),
         100: (6, 2, 26, 12), 106: (4, 1, 28, 14), 107: (4, 1, 28, 14),
         154: (8, 8, 16, 8), 49: (7, 4, 20, 5)}
# Сообщение 60 в цепочке судьи (тайл 184 и предмет 19) — в своём окне.
RECT60 = (2, 1, 30, 14)
# Буквы цветов (MenuData 35150): индекс = номер цвета в WinColors (video.py).
WIN_COLORS = '.BRMGCWYbrmgcwyOo'
WIN_RGB = {'.': 0x000000, 'B': 0x0000ff, 'R': 0xff0000, 'M': 0xff00ff,
           'G': 0x00ff00, 'C': 0x00ffff, 'W': 0xffffff, 'Y': 0xffeb04,
           'O': 0xff8000}
for _c in 'BRMGCWYO':
    _v = WIN_RGB[_c]
    WIN_RGB[_c.lower()] = sum(((_v >> s & 255) * 3 // 4) << s for s in (0, 8, 16))


def unity_lines(s, width):
    """SplitMonospaceFontTextToParagraphsAndToLines (33392): '|' — новый
    абзац (пустой абзац — пустая строка), перенос только по пробелам, слово
    длиннее строки не режется."""
    out = []
    for para in s.split('|'):
        para = para.strip()
        if not para:
            out.append('')
            continue
        line = ''
        for w in para.split(' '):
            w = w.strip()
            if not w:
                continue
            if not line:
                line = w
            elif len(line) + 1 + len(w) > width:
                out.append(line)
                line = w
            else:
                line += ' ' + w
        out.append(line)
    return out


def window_colors(n):
    """Шесть цветов окна: заливка, буквы, узор рамки, фон рамки, узор и фон
    рамки значка. Недостающие буквы берутся из "W.w.w." (35167)."""
    colors = WINDOWS[str(n)]['colors'] if str(n) in WINDOWS else ''
    full = colors + 'W.w.w.'[len(colors):]
    # Буква не из таблицы цветов (в 92 и 124 вместо латинской C стоит
    # кириллическая С) в Unity даёт пурпурный (ColorCode, по умолчанию
    # magenta) — так и рисуем.
    full = ''.join(c if c in WIN_RGB else 'M' for c in full)
    return full[:6], len(colors) >= 5


def frame_grid(wc, hc):
    """Узор рамки окна wc x hc клеток (как outline в video.py) в текселях по
    2 логические (4 физические) точки: 0 — фон рамки, 1 — узор. Шашечки
    горят там, где сумма координат текселя нечётная — одинаково для всех
    полос и окон, поэтому рамку можно собрать из кусков (window.asm)."""
    w, h = wc * 16, hc * 16                 # логические точки
    grid = [[0] * (w // 2) for _ in range(h // 2)]
    lines = [(2, 2, w - 6, 2), (2, 4, 2, h - 6), (w - 14, 14, 2, h - 28),
             (14, h - 14, w - 26, 2)]
    checks = [(6, 6, w - 12, 4), (6, h - 10, w - 12, 4), (6, 10, 4, h - 20),
              (w - 10, 10, 4, h - 20)]
    for x, y, pw, ph in lines + checks:
        for r in range(y // 2, (y + ph) // 2):
            for c in range(x // 2, (x + pw) // 2):
                if (x, y, pw, ph) in lines or (r + c) % 2:
                    grid[r][c] = 1
    return grid


def frame_pairs():
    """Пары (фон, узор) рамок всех окон и рамок значков — палитры
    WinPalettes (video.py) в порядке номеров."""
    pairs = set()
    for n in WINDOWS:
        colors, icon = window_colors(int(n))
        pairs.add((colors[3], colors[2]))
        if icon:
            pairs.add((colors[5], colors[4]))
    return sorted(pairs)


LEFT_ALIGN = (12, 57, 126)     # TextDataStorage.GetMenuTextAlign (34569)
WIN_HEADER = 11                # байт заголовка окна перед строками
WIN_NO_ICON = 255              # окно без значка


# R8 TileData.translationIndex (MapModule.UpdateRowTileMap): тайл -> номер
# английской картинки в butrans00. Так же меняются значки-тайлы окон.
TRANSLATE = {15:8,33:11,35:5,48:13,58:14,71:19,75:32,80:28,81:29,88:24,
             91:33,94:22,95:23,108:25,109:26,113:27,117:16,118:17,119:18,
             125:30,143:9,161:12,199:21,200:20,232:31}
# Значки-предметы с английским вариантом (butrans00): номер в buicons00 ->
# номер в butrans00. NONE (1 -> 0) — уже готовая табличка NoneEnDL.
ITEM_EN = {3: 1, 11: 6, 16: 7, 12: 10}
# Тайлы без картинки в RAM_G: их нет на картах BU2, в заменах и в значках.
UNUSED_TILES = (75, 143, 217)
ICONS_EN = tuple(ITEM_EN.values())      # порядок картинок в IconsEnDL
# Фигуры героев, которые уже есть в ActorDL (номер buheros00 -> номер там).
ACTOR_ICONS = {14: 0, 16: 3, 19: 7, 20: 8, 21: 9, 27: 10}
HEADS = (11, 24, 25, 28, 29)            # головы: своя картинка в HeadDL


def icon_ref(sprite):
    """Картинка значка -> (адрес описателя для ассемблера, вид: 0 — 64x64,
    1 — 80x80)."""
    sheet, n = sprite.rsplit('_', 1)
    n = int(n)
    if sheet == 'butiles00':
        return f'TileDL+{16 * n}', 0
    if sheet == 'buicons00':
        return f'IconsDL+{16 * n}', 0
    if sheet == 'butrans00':
        if n == 0:
            return 'NoneEnDL', 0
        if n in ICONS_EN:
            return f'IconsEnDL+{16 * ICONS_EN.index(n)}', 0
        tiles = list(TRANSLATE.values())
        return f'LangTileDL+{16 * tiles.index(n)}', 0
    assert sheet == 'buheros00', sprite
    if n in ACTOR_ICONS:
        return f'ActorDL+{16 * ACTOR_ICONS[n]}', 1
    return f'HeadDL+{16 * HEADS.index(n)}', 0


WIN_ICONS = []                          # записи winIcons: (рус., англ., вид)


def window_icon(n):
    """Номер значка окна n в winIcons (добавляет запись, если её нет)."""
    ru, en = WINDOWS[str(n)]['sprite']
    (a, kind), (b, kind_en) = icon_ref(ru), icon_ref(en)
    assert kind == kind_en
    entry = (a, b, kind)
    if entry not in WIN_ICONS:
        WIN_ICONS.append(entry)
    return WIN_ICONS.index(entry)


def window(n, text, rect=None, sound=0, colors_of=None):
    """Окно сообщения n: заголовок и строки.
    Заголовок (WIN_HEADER байт): x, y, w, h окна в клетках; номера цветов
    заливки и букв (WIN_COLORS); номера палитр (фон, узор) рамки и рамки
    значка (frame_pairs, 255 — значка нет); значок (WIN_NO_ICON — нет);
    верхняя строка текста (клетка); звук при открытии огнём со страницы
    перед ним (0 — тихо).
    Строка: сдвиг в полуклетках (2 * клетка), буквы, 255. Пустая строка —
    только сдвиг и 255: она занимает ряд. Текст области (x+2, y+1, w-4, h-2),
    со значком справа на 7 клеток уже; строки по центру (или слева),
    весь блок по центру по высоте (35164)."""
    rect = rect or RECTS.get(n, DEFAULT_RECT)
    letters, has_icon = window_colors(colors_of or n)
    x, y, w, h = rect
    tx, ty, tw, th = x + 2, y + 1, w - 4, h - 2
    if has_icon:
        tw -= 7
    rows = unity_lines(text, tw)
    assert len(rows) <= th, (n, rows)
    top = ty + max(0, (th - len(rows) + 1) // 2)
    icon = window_icon(colors_of or n) if has_icon else WIN_NO_ICON
    pairs = frame_pairs()
    icon_pal = pairs.index((letters[5], letters[4])) if has_icon else 255
    out = bytearray([x, y, w, h, WIN_COLORS.index(letters[0]), WIN_COLORS.index(letters[1]),
                     pairs.index((letters[3], letters[2])), icon_pal, icon, top, sound])
    assert len(out) == WIN_HEADER
    for row in rows:
        off = max(0, tw - len(row))
        off = 0 if n in LEFT_ALIGN else off // 2
        out += bytes([2 * (tx + off), *encode(row), 255])
    return out


# BU2 GetGameZone (34832). Zone boundaries are integer world coordinates.
def zone(row,x):
    if row < 16:
        return int(5 <= row <= 14)
    match row-16:
        case 0 | 1: return 3 if 34 <= x < 62 else 5
        case 2: return 3 if x < 49 else 4
        case 3 | 4: return 2 if x < 33 else 4
        case 5: return 2 if x < 28 else 0
        case 6: return 2 if x < 37 else 0
        case 7: return 2 if x < 41 else 1
        case 8: return 3 if x < 35 else 1
        case 14: return 5 if x < 24 else 3
        case 15: return 5 if x < 32 else 3
        case _: return 3


# --- Противники: точные правила Unity (34681, 34831, 34677–34680, 34699) ---
# Кадр игры: 64 МГц / (1344 * 806) = 59,08 Гц. Скорость юнита Unity s —
# это 4*s тайла в секунду; в порте скорость хранится в 1/256 логической
# точки за кадр (тайл = 64 точки).
FPS = 64e6 / (1344 * 806)


def speed256(s):
    return round(s * 4 * 64 / FPS * 256)


# Условие появления: (предмет, проверка). Проверки — как в Unity:
# 1 H (есть или использован), 2 I (в сумке), 3 U (использован), 4 не H,
# 5 не I, 6 не U, 7 цепочка Дуремара (34681), 0 — без условия.
T_H, T_I, T_U, T_NH, T_NI, T_NU, T_DUREMAR = range(1, 8)
NO_AREA = 0xFFFF
REL_X = 0x8000   # X задан в тайлах относительно героя (полиция погони)
CLOCK_X = 0x4000  # X из часов Карабаса (улица 12)


def spawn_records():
    # Запись spawns, 15 байт:
    #   +0 улица; +1 тип (спрайт порта); +2,+3 X в точках (или REL_X|сдвиг,
    #   CLOCK_X); +4 направление: 1 влево, 2 вправо; +5,+6 скорость
    #   (1/256 точки за кадр; у черепа +5 — угловая скорость со знаком в
    #   1/128 шага из 64 на круг, +6 — центр орбиты по высоте);
    #   +7,+8 левая граница области, +9,+10 правая (NO_AREA — без области;
    #   у черепа +7,+8 — X центра орбиты); +11,+12 первое условие
    #   (предмет, проверка); +13,+14 второе.
    out = []

    def rec(street, kind, x, way, speed, lo=NO_AREA, hi=NO_AREA, c1=(0, 0), c2=(0, 0)):
        out.append([street, kind, x & 255, x >> 8, way, speed & 255, speed >> 8,
                    lo & 255, lo >> 8, hi & 255, hi >> 8, *c1, *c2])

    def px(t):
        return round(t * 64) & 4095

    def ground(street, kind, x, way, s, lo=None, hi=None, c1=(0, 0), c2=(0, 0)):
        rec(street, kind, px(x), way, speed256(s),
            NO_AREA if lo is None else px(lo), NO_AREA if hi is None else px(hi), c1, c2)

    # Сценарные (34831), в порядке Unity. Тип 9 — Лиса, 12 — Карабас,
    # 14 — полиция, 29 — дух.
    ground(0, 12, 33.5, 1, 0.85, 32.5, 44, (18, T_I), (15, T_NI))
    ground(0, 12, 35, 2, 0.25, 40, 54.6, (15, T_I))
    rec(12, 12, CLOCK_X, 2, speed256(0.777), c1=(18, T_I))
    for r in (7, 8, 9, 10, 11, 15):
        odd = r & 1
        rec(r, 14, REL_X | (-5 & 255), 2, speed256(0.25 if odd else 0.125), c1=(26, T_I))
        rec(r, 14, REL_X | 6, 1, speed256(0.125 if odd else 0.25), c1=(26, T_I))
    ground(18, 29, 26, 2, 0.6, 22, 40)
    ground(28, 9, 11.5, 2, 0.75, 10, 14.5, (15, T_I))
    ground(28, 9, 21.5, 2, 0.75, 10, 23.5, (15, T_NH))
    ground(31, 14, 13, 1, 1.0, 9, 21, (17, T_I), (15, T_U))
    ground(31, 14, 11, 1, 1.0, 9, 21, (17, T_I), (15, T_U))
    ground(31, 14, 14, 2, 1.0, 13, 16, (17, T_I), (15, T_NU))
    ground(31, 14, 15.25, 2, 1.0, 15, 18, (17, T_I), (15, T_NU))
    ground(31, 14, 15.5, 1, 0.35, 15, 16, (28, T_I), (17, T_NI))
    ground(31, 14, 17.5, 1, 0.35, 17, 18, (28, T_I), (17, T_NI))
    # Из таблиц карты (34681): Дуремар (тип 22) и черепа (тип 18).
    for j in (0, 1):
        raw = Path(f'assets/maps/BU2_L{j}_spawnPositions.bin').read_bytes()
        assert len(raw) == 3 + 11 * int.from_bytes(raw[1:3], 'little')
        for row, x, y, kind, way in struct.iter_unpack('<BffBB', raw[3:]):
            assert kind in (4, 8) and way in (1, 2)
            if kind == 8:
                ground(row + 16 * j, 22, x, way, 0.75, x - 2.5, x + 2.5, (row, T_DUREMAR))
            else:
                # Круг радиуса 2 тайла вокруг (x, y - 1): угол -3,2 рад/с при
                # way 1 и +1,6 при way 2. Шаг круга — 1/64 оборота.
                w = (-3.2 if way == 1 else 1.6) / FPS * 64 / (2 * math.pi) * 128
                rec(row + 16 * j, 18, px(x), way, (round(w) & 255) | (round((1 - y) * 32) & 255) << 8,
                    px(x), 0, (15, T_H))
    return out


# Ловушки из анимированных тайлов (35144): тайл, вид, сдвиг y0 и формула
# высоты от времени t (в секундах с появления), y в тайлах вверх от земли.
def trap_y(kind, t):
    if kind == 21:      # паук: падает
        return -0.5 * t - 3.5 * t * t
    if kind == 27:      # скелет: прыжок
        return 4 * t - 2.5 * t * t
    if t < 0.15:        # шипы: выезжают, стоят, уходят
        return 0.5 + t / 0.3
    if t <= 1.0:
        return 1.0
    if t <= 1.15:
        return 1.0 - (t - 1.0) / 0.3
    return None


TRAPS = ((21, 243, 0.0), (27, 244, -0.5), (20, 239, -1.0))


def trap_tables():
    # Таблица на каждый (вид, ряд тайла), который встречается на картах.
    maps = [Path(f'assets/maps/BU2_L{j}.bin').read_bytes() for j in (0, 1)]
    out = []
    for kind, tile, _ in TRAPS:
        rows = sorted({i // 64 % 4 for m in maps for i, t in enumerate(m) if t == tile})
        for row in rows:
            out.append((kind, tile, row, f'trap{tile}r{row}'))
    return out


def trap_curve(kind, row):
    # Высота по кадрам в единицах порта (2 логические точки, вниз +):
    # off = -32 * y. Юнит исчезает при y < -3 (у шипов — после 1,15 с).
    # Ниже y = -1,625 спрайт целиком под нижней панелью (Y >= 512 физ.),
    # поэтому кривая обрывается на off > 64: на экране это то же самое.
    y0 = (3 - row) - 0.5 + dict((k, o) for k, _, o in TRAPS)[kind]
    data = []
    n = 0
    while True:
        dy = trap_y(kind, n / FPS)
        if dy is None or y0 + dy < -3:
            break
        off = round(-32 * (y0 + dy))
        if off > 64:
            break
        assert -128 <= off < 127
        data.append(off & 255)
        n += 1
    assert 0 < len(data) < 255
    return data + [127]


def star_data():
    # Scene MonoBehaviours 707,719,716 and Random.GetFloat / GetInt in R8.
    # Precompute 512 frames of visibility bits to avoid 48-bit multiplies on Z80.
    groups=json.loads(Path('assets/maps/stars.json').read_text())
    sky=bytearray()
    for name in ('Common','Theater','Club'):
        d=groups['StarsFor'+name]
        factor=0x5deece66d
        seed=d['seed']^factor
        def rand():
            nonlocal seed
            seed=(seed*factor+11)&((1<<48)-1)
            return seed>>17
        def rnd():
            return (rand()%67108863)/67108863
        x,y,w,h=d['rect']
        vertices=[]
        for i in range(d['count']):
            px=round((x+w*rnd()+4)*128)-16
            py=round((3-y-h*rnd())*128)-16
            vertices.append(0x40000000 | ((px&32767)<<15) | (py&32767))
        rgb=bytes(round(v*255) for v in d['color'][:3])
        mask_addr=0xc000+len(sky)
        stride=(d['count']+7)//8
        for frame in range(512):
            mask=sum((rand()%10!=1)<<i for i in range(d['count']))
            sky.extend(mask.to_bytes(stride,'little'))
        yield name,vertices,mask_addr,stride,rgb
    assert len(sky)<=16384
    Path('Build/sky.bin').write_bytes(sky)


def logic_tables(lines, db):
    """Таблицы движка квеста для src/logic.asm (формат — там же)."""
    lines.append('icons:')
    db(ICONS)
    lines.append(f'IconQuestion equ {ICON_QUESTION}')
    # Замены тайлов: правила одного тайла подряд, ruleIndex — первое.
    index = [255] * 256
    rules = []
    order = sorted(range(len(logic.RULES)), key=lambda i: (logic.RULES[i][0], i))
    for n, i in enumerate(order):
        tile, conds, new = logic.RULES[i]
        if index[tile] == 255:
            index[tile] = n
        cs = [logic.cond(c) for c in conds.split()]
        assert len(cs) <= 3
        cs += [(0, 0)] * (3 - len(cs))
        rules.append([tile, *[v for c in cs for v in c], new])
    assert len(order) < 255
    # tileFlags и ruleIndex выровнены на 256: адрес байта собирается без
    # сложения (H = high таблицы, L = тайл).
    lines.append('    align 256')
    lines.append('tileFlags:')
    db(logic.TILE_FLAGS)
    lines.append('ruleIndex:')
    db(index)
    lines.append('rules:')
    for r in rules:
        db(r)
    db([0] * 8)                 # тайл 0 правил не имеет: конец списка
    # Действия огня: таблица «тайл, адрес программы», программы байт-кодом.
    lines.append('clickTable:')
    for tile in sorted(logic.CLICK):
        lines.append(f'    db {tile}')
        lines.append(f'    dw click{tile}')
    db([0])
    for tile in sorted(logic.CLICK):
        lines.append(f'click{tile}:')
        lines.append('    db ' + ','.join(logic.program(logic.CLICK[tile])))
    # Неверный предмет: 8 байт на запись, 255 — конец.
    lines.append('wrongTable:')
    for item, tile, c, msg, snd, clear in logic.WRONG:
        code, arg = logic.cond(c) if c else (0, 0)
        lines.append('    db ' + ','.join(map(str, (item, 255 if tile is None else tile, code, arg))) +
                     f',low msgU{msg},high msgU{msg},{logic.SFX[snd]},{clear}')
    db([255])


def build():
    lines = []

    def db(data):
        for i in range(0, len(data), 64):
            lines.append('    db ' + ','.join(map(str, data[i:i + 64])))

    def dw(*data):
        lines.append('    dw ' + ','.join(data))

    # Both languages share the same virtual addresses, including item names.
    # Bit 14 selects the bank. One multi-page message stays in a single bank.
    banks = [[bytearray(), bytearray()] for _ in range(2)]
    index = 0

    def pack(rows):
        out = bytearray()
        for row in rows:
            if row is None:
                out.append(253)
            elif row:
                out.extend([32-len(row), *encode(row), 255])
        out.append(0)
        return out

    def store_pair(ru, en):
        nonlocal index
        size = max(len(ru),len(en))
        if len(banks[index][0]) + size > 16384:
            index += 1
        assert index < 2 and size <= 16384
        offset = len(banks[index][0])
        for bank, data in zip(banks[index], (ru,en)):
            bank.extend(data.ljust(size,b'\0'))
        return 0x8000 + 0x4000*index + offset

    def text(key, ru, en):
        lines.append(f'{key} equ {store_pair(pack(ru),pack(en))}')

    assert ui['dialog'].keys() == dialog.keys()
    for key, msg in dialog.items():
        # The introduction selector is two cells to the right of centre.
        if key=='SelectItem':
            def prompt(rows):
                data=bytearray()
                for s in rows:
                    data.extend([(25-len(s)) & ~1,*encode(s),255])
                return data+b'\x00'
            lines.append(f"msg{key} equ {store_pair(prompt(msg),prompt(ui['dialog'][key]))}")
        elif key in ('IntroChoice','PlayChoice'):
            def option(rows):
                data=pack(rows)
                data[0]+=4
                return data
            lines.append(f"msg{key} equ {store_pair(option(msg),option(ui['dialog'][key]))}")
        elif key == 'NoItems':
            # I2_NO_ITEMS (TextID 49): своё окно (7,4,20,5).
            lines.append(f"msg{key} equ {store_pair(window(49, '|'.join(msg)) + bytes(1), window(49, '|'.join(ui['dialog'][key])) + bytes(1))}")
        elif key in ('Saved', 'Loaded', 'NoSave'):
            # Сообщения порта (в Unity их нет): окно в цветах I2_NO_ITEMS.
            def own(rows):
                return window(49, '|'.join(rows), (4, 4, 24, 7)) + bytes(1)
            lines.append(f"msg{key} equ {store_pair(own(msg), own(ui['dialog'][key]))}")
        else:
            text('msg' + key, msg, ui['dialog'][key])

    # Exact 27 animated tiles & frame timings from Unity MapModule::TileAnimatedReplacement (scaled to 59.075 Hz).
    # One millisecond is exactly 500/8463 of a display frame.
    anim_defs = [
        (176, [(255, 5.1), (14, 2.5)]),
        (4,   [(255, 0.25), (1, 0.25)]),
        (132, [(255, 0.27), (2, 0.27)]),
        (48,  [(255, 0.5), (3, 0.5)]),
        (34,  [(255, 0.2), (0, 0.2)]),
        (91,  [(255, 0.175), (4, 0.175), (255, 0.175), (5, 0.175)]),
        (67,  [(255, 0.1), (9, 0.1), (8, 0.1)]),
        (195, [(255, 0.102), (11, 0.102), (10, 0.102)]),
        (203, [(255, 0.105), (13, 0.105), (12, 0.105)]),
        (204, [(255, 0.4), (6, 0.4)]),
        (253, [(255, 0.25), (7, 0.25)]),
        (56,  [(255, 3.7), (18, 1.8)]),
        (184, [(255, 3.8), (19, 1.9)]),
        (185, [(255, 2.25), (27, 2.25)]),
        (62,  [(255, 3.8), (21, 1.9)]),
        (63,  [(255, 4.9), (29, 2.45)]),
        (43,  [(255, 2.9), (26, 1.4)]),
        (167, [(255, 2.05), (16, 2.05), (24, 2.05)]),
        (77,  [(255, 1.6), (28, 1.6)]),
        (190, [(255, 4.0), (17, 2.0)]),
        (206, [(255, 2.6), (25, 2.6)]),
        (191, [(255, 2.5), (15, 2.5)]),
        (183, [(255, 0.855), (22, 0.855)]),
        (213, [(255, 0.125), (20, 0.125)]),
        (243, [(255, 4.1), (23, 1.0)]),
        (244, [(255, 4.7), (30, 1.0)]),
        (239, [(255, 3.5), (31, 1.0)]),
    ]
    lines.append(f'AnimCount equ {len(anim_defs)}')
    lines.append('animDefs:')
    for tile_id, seq in anim_defs:
        row_bytes = [tile_id, len(seq)]
        for aid, sec in seq:
            fr,frac = divmod(round(sec*1000)*500,8463)
            assert fr>=1
            row_bytes.extend([aid, fr & 255, fr >> 8, frac & 255, frac >> 8])
        db(row_bytes)
    db([255])

    strings = {}

    def intro(lang):
        # The Android reader uses a 28 x 14 field on a 32 x 24 grid.
        packed = bytearray()
        for index in range(52,57):
            if packed:
                packed.append(253)
            rows = [s for part in lang[str(index)].split('|')
                    for s in (textwrap.wrap(part.strip(),28) or [''])]
            assert 1 <= len(rows) <= 14
            for line in ['']*(7-len(rows)//2) + rows:
                packed.extend([(32-len(line)) & ~1, *encode(line), 255])
        packed.append(0)
        return packed
    prologues=intro(original),intro(english)
    text_start=store_pair(*prologues)
    lines.append(f'textPrologue equ {text_start}')
    lines.append(f'PrologueEnd equ {text_start+max(map(len,prologues))}')

    def pages(data, lang):
        segments = [lang[n] for n in data.split()] if data[0].isdigit() else [
            data if lang is original else ui['quest'][data]]
        rows = []
        for block in segments:
            wrapped = [line for part in block.split('|') for line in textwrap.wrap(part.strip(), 30)]
            assert wrapped
            for i, row in enumerate(wrapped):
                if rows and i % 4 == 0:
                    rows.append(None)
                rows.append(row)
        return pack(rows)

    def windows(data, lang):
        """Одно окно Unity на каждый номер: страницы через 253, в конце 0.
        Вторая и дальше страницы открываются огнём со звуком MN00 (2)."""
        out = bytearray()
        for i, token in enumerate(data.split()):
            if i:
                out.append(253)
            n = int(token.rstrip('w'))
            rect = RECT60 if token.endswith('w') else None
            out += window(n, lang[str(n)], rect, sound=2 if i else 0)
        out.append(0)
        return out

    def speech(label, data, old=False):
        build = pages if old else windows
        key = (data, old)
        if key not in strings:
            strings[key] = store_pair(build(data, original), build(data, english))
        lines.append(f'{label} equ {strings[key]}')

    for k, data in [
        ('Loss', '136'), ('LossCash', '137 138'),
        ('Rescue', '142'), ('AliceNo', '141'), ('Ban', '139'), ('Court', '140'),
        ('Axe0', '148 153'), ('Axe1', '148 152'), ('Spirit', '123'),
    ]:
        speech('text' + k, data)
    # Экран «Об игре» (mode 5) — текст письма 65 старым форматом страниц.
    speech('textAbout', '65', old=True)
    # Удар черепа (146), шипов (147), паука (144), скелета (145): реплика
    # угрозы и вторая — 149, 150 или 151 (34834 OnIntersectionWithEnemy).
    lines.append('hitTexts:')
    for threat in (146, 147, 144, 145):
        for second in (149, 150, 151):
            speech(f'textHit{threat}_{second}', f'{threat} {second}')
            dw(f'textHit{threat}_{second}')

    # Реплики квеста по номерам оригинала: msgU<номер>.
    for n in sorted(logic.messages(), key=str):
        speech(f'msgU{n}', str(n))

    for n, pair in enumerate(banks):
        for lang, bank in zip(('ru','en'),pair):
            print('Dialog bank', lang, n, len(bank))
            assert 0 < len(bank) <= 16384
            Path(f'Build/dialog_{lang}{n}.bin').write_bytes(bank)

    # Значки предметов с английской картинкой (сумка, render.asm selectPanel):
    # номер в IconsDL; картинка — IconsEnDL в том же порядке.
    lines.append('itemEn:')
    lines.append('    db ' + ','.join(map(str, ITEM_EN)))
    lines.append(f'ItemEnCount equ {len(ITEM_EN)}')

    # Значки окон (window.asm iconBox): по 5 байт — адрес описателя для
    # русского и английского языка, вид (0 — 64x64, 1 — фигура 80x80).
    assert len(WIN_ICONS) < 255
    lines.append('winIcons:')
    for a, b, kind in WIN_ICONS:
        lines.append(f'    dw {a},{b}')
        lines.append(f'    db {kind}')

    logic_tables(lines, db)
    lines.append('zoneBg:')
    db([zone(r,c) for r in range(32) for c in range(64)])

    lines.append('spawns:')
    for rec in spawn_records():
        db(rec)
    db([255])
    lines.append('trapTables:')
    for kind, tile, row, label in trap_tables():
        db([tile, row])
        dw(label)
    db([0])
    for kind, tile, row, label in trap_tables():
        lines.append(f'{label}:')
        db(trap_curve(kind, row))

    for name,vertices,mask_addr,stride,rgb in star_data():
        lines.append('sky'+name+':')
        db([len(vertices),stride,mask_addr&255,mask_addr>>8,*rgb[::-1],4])
        # render.asm stars берёт по 8 звёзд на байт маски: список дополнен
        # до stride*8 слов. Биты дополнения в масках — нули (их нет в сумме
        # выше), поэтому эти слова в список кадра не попадают.
        pad=[0x40000000]*(stride*8-len(vertices))
        db(list(struct.pack('<'+'I'*(stride*8),*vertices,*pad)))

    Path('Build/world.inc').write_text('\n'.join(lines) + '\n')
    skin_tables()


def skin_tables():
    """Build/skin.inc — таблицы зимнего и новогоднего облика для страницы
    SkinCodePage (src/skin.asm). Данные — tools/skins.py."""
    import skins
    out = ['; Таблицы зимнего и новогоднего облика (tools/story.py, skin_tables).',
           '    align 256']
    def db(data):
        data = list(data)
        for n in range(0, len(data), 16):
            out.append('    db ' + ','.join(map(str, data[n:n + 16])))
    # winterTab[тайл]: номер зимнего спрайта 0..47 (деревья: 23 — верх,
    # 24 — низ, к ним добавляется colParity), +128 — основу тайла зимой не
    # рисовать (деревья и тайлы, целиком закрытые спрайтом), 127 — нет.
    skip = set(skins.NO_BASE) | set(skins.full_cover())
    tab = []
    for t in range(256):
        w = skins.WINTER[t]
        if w == skins.NONE:
            tab.append(127)
            continue
        if w == skins.TREE_TOP_1: w = skins.TREE_TOP
        if w == skins.TREE_BOTTOM_1: w = skins.TREE_BOTTOM
        tab.append(w | (128 if t in skip else 0))
    out.append('winterTab:')
    db(tab)
    # nyTab[тайл]: новогодний спрайт, 254 — дверь (венок или пряник), 255 — нет.
    out.append('nyTab:')
    db(skins.NEWYEAR)
    # nyCur[спрайт]: текущий кадр группы анимации, 255 — спрайт не анимирован.
    out.append('nyCur:')
    out.append('    ds 256,255')
    # colParity[столбец]: 2, если ((x/3)&1) = 1 (дерево 25/26 вместо 23/24).
    out.append('colParity:')
    db([2 * ((x // 3) & 1) for x in range(64)])
    # nyDefs: группы анимации как animDefs (game.asm): ключ — значение,
    # которое ставит таблица, число кадров, кадры по 5 байт (картинка,
    # целые кадры, дробь /8463).
    placed = set(v for v in skins.NEWYEAR if v < skins.ADVENT)
    out.append(f'NyGroups equ {len(skins.GROUPS)}')
    out.append('nyDefs:')
    for frames, period in skins.GROUPS:
        keys = [f for f in frames if f in placed]
        assert len(set(keys)) == 1, (frames, keys)
        row = [keys[0], len(frames)]
        for f in frames:
            fr, frac = divmod(round(period * 1000) * 500, 8463)
            row += [f, fr & 255, fr >> 8, frac & 255, frac >> 8]
        db(row)
    db([255])
    out.append('nyState:')
    out.append(f'    ds {5 * len(skins.GROUPS)}')
    Path('Build/skin.inc').write_text('\n'.join(out) + '\n', encoding='utf8')
    snow_tables()


def snow_tables():
    """Снегопад: запись петли (skins.snow_record) — Build/snowrec.bin (её
    страницы раскладывает tools/assemble.py по свободным страницам и задаёт
    SnowRec0.. в Build/layout.inc) и Build/snow.inc для страницы SnowPage
    (src/snow.asm): номера страниц записи и оглавление кадров записи."""
    import skins
    data, index, odd_dy = skins.snow_record()
    Path('Build/snowrec.bin').write_bytes(data)
    pages = len(data) // skins.BANK
    out = ['; Таблицы снега (tools/story.py, snow_tables; запись — tools/skins.py).']
    out.append(f'SnowRecPages equ {pages}        ; страниц записи')
    out.append(f'SnowRecs equ {len(index)}          ; кадров записи (кадр — на 2 кадра игры)')
    out.append(f'SnowOddDY equ {odd_dy}          ; шаг вниз нечётного кадра, 1/16 точки')
    out.append('snowPg:                      ; номер страницы записи -> страница памяти')
    out.append('    db ' + ','.join(f'SnowRec{k}' for k in range(pages)))
    # snowIdx: на кадр записи 36 байт — номер страницы записи, адрес слов в
    # окне #8000, начала 33 корзин в словах (корзина 2*X + Y; 33-е — конец).
    out.append('snowIdx:')
    for page, off, starts in index:
        out.append(f'    db {page}')
        out.append(f'    dw #{0x8000 + off:04x}')
        out.append('    db ' + ','.join(map(str, starts)))
    out.append('snowIdxEnd:')
    Path('Build/snow.inc').write_text('\n'.join(out) + '\n', encoding='utf8')



if __name__ == '__main__':
    build()
