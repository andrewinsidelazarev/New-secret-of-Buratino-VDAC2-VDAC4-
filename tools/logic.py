"""Логика квеста оригинала (Unity, Android 1.0.2 R8) как данные.

Всё переписано из декомпиляции LogicBuratino2Actions и LogicModule:
  34828 OnClickNearObject       — что делает огонь у тайла (CLICK);
  34829 PostProcessAppliedItem  — ответ на неверный предмет (WRONG);
  34830 TileReplacement         — тайлы по состоянию сюжета (RULES);
  TileDataStorage .cctor 34575  — проходимость тайлов (TILE_FLAGS).
Подробности и адреса — E:/zx/cache/tmp/buratino/unity/OnClickNearObject.md
и ItemLogic.md.

Отсюда tools/story.py делает таблицы для Z80 (src/logic.asm), а тесты и
поиск маршрута берут те же правила через модель State ниже.

Состояние предмета n (байт flags+n в порте): бит 0 — в сумке (I),
бит 1 — использован (U). H = «есть или был» = байт не 0. Монета (4) —
единственный предмет со счётчиком: I(4) — монет больше нуля, и она может
быть одновременно I и U.
"""

# --- Проходимость тайлов (биты как direction в порте) ------------------------
FH, FD, FU, FP = 1, 4, 8, 16       # влево-вправо, вниз, вверх, портал в другой слой
TILE_FLAGS = [0] * 256
for bits, tiles in (
        (FH, [9, 30, 36, 40, 73, 74, 86, 137, 158, 168, 201, 224, 236, 239, 240, 252]),
        (FH | FD, [10, 41, 138, 169, 225, 237, 241]),
        (FH | FU, [11, 19, 42, 84, 85, 139, 147, 164, 170, 226, 238, 242]),
        (FU | FD | FP, [27, 155, 163, 211]),
        (FH | FU | FD | FP, [110]),
        (FH | FU | FD, [111, 127, 255]),
        (FU | FD, [123])):
    for t in tiles:
        TILE_FLAGS[t] = bits

# --- Условия (общие для замен тайлов и кликов) -------------------------------
# Код условия, аргумент. В Z80 — testLogic в src/logic.asm.
C_H, C_I, C_U, C_NH, C_NI, C_NU, C_T, C_NT, C_STREET, C_ZONE3, C_SUMMER, C_Y = range(1, 13)
COND = {'H': C_H, 'I': C_I, 'U': C_U, '!H': C_NH, '!I': C_NI, '!U': C_NU,
        'T': C_T, '!T': C_NT, 'street': C_STREET, 'zone3': C_ZONE3,
        'summer': C_SUMMER, 'y': C_Y}


def cond(spec):
    """'U23' -> (C_U, 23); 'street7' -> (C_STREET, 7); 'zone3' -> (C_ZONE3, 0)."""
    for name in sorted(COND, key=len, reverse=True):
        if spec.startswith(name):
            rest = spec[len(name):]
            if name in ('zone3', 'summer'):
                return COND[name], 0
            return COND[name], int(rest)
    raise ValueError(spec)


# --- 34830 TileReplacement ----------------------------------------------------
# (тайл, условия через пробел, новый тайл). Для тайла действует первое
# правило, у которого выполнены все условия; иначе тайл остаётся.
RULES = [
    (18, 'street8 T62 !U15', 127), (18, 'street1 H32', 127), (18, 'street0 !I15', 127),
    (34, 'street0 U42', 163), (36, 'street0 U42', 164),
    (39, 'street16 T227', 255),
    (43, '!U29', 171), (43, 'T43 U10', 40),
    (45, 'H5', 40),
    (48, 'street7 U23 y3', 168), (48, 'street7 U23', 212), (48, 'street12 H37', 255),
    (62, 'U38', 93), (63, 'U38', 127),
    (76, 'H7', 40), (80, 'H15', 78), (87, 'H15', 85), (89, 'H25', 42),
    (96, 'H18', 98), (96, 'H39', 97),
    (99, 'H26', 9),
    (100, 'H19', 103), (100, 'H41', 102), (100, 'H40', 101),
    (106, 'U23', 107), (114, 'U25', 127), (122, 'U23', 123),
    (154, '!H36', 5), (154, 'H28', 5), (155, '!H36', 5), (155, 'H28', 5),
    (162, 'street16 U15', 78),
    (184, 'H30', 213), (184, 'H28', 112), (185, 'H30', 229), (185, 'H28', 112),
    (190, '!U15', 124), (191, 'U15', 107), (193, 'H9', 209),
    (204, 'H15', 221), (204, 'U24', 205), (204, 'U5', 247), (204, 'U31', 253),
    (206, '!U15', 123), (207, 'U15', 123),
    (211, 'street16 U15', 34),
    (227, 'T227', 137),
    (231, '!H44', 192), (231, 'H22', 208),
    (250, 'H24', 224),
    (254, '!H36', 5), (254, 'H28', 5),
]

# --- Звуки шагов -------------------------------------------------------------
# Номера эффектов порта (playSfx, tools/effects.py).
SFX = {None: 0, 'CP01': 1, 'MN00': 2, 'MN03': 3, 'HD00': 4, 'JW01': 5,
       'EX00': 6, 'JA00': 7, 'JA01': 8, 'MN01': 9}

# --- 34828 OnClickNearObject -------------------------------------------------
# Дерево на каждый тайл: ('if', 'условие', [то], [иначе]) и шаги:
#   ('get', n, msg, snd)    GetInventory: предмет в сумку, реплика msg (0 — без окна)
#                           '60w' — реплика 60 в своём окне (2,1,30,14), как у судьи
#   ('getuse', n, msg, snd) GetAndUseInventory: сразу «использован»
#   ('use', n)              UseInventory: из сумки в использованные
#   ('apply', n)            выбрать в сумке n; верный — n использован
#   ('keep', n)             то же, n остаётся в сумке
#   ('applyclear', n)       то же, n пропадает (не «использован»)
#   ('clear', n)            ClearInventory: убрать n из сумки
#   ('intro', msg, snd)     IntroduceTile: только если тайл ещё не осмотрен
#   ('show', msg, snd)      ShowMessage
#   ('custom', k)           1 — три монеты (случай 97), 2 — враги ряда заново
#                           и герой в середину тайла (случай 205)
#   ('tile', t)             тайл шагов (195 работает как 67)
def IF(c, then, other=()):
    return ('if', c, list(then), list(other))


CLICK = {
    14: [('show', 102, None)],
    15: [IF('!H32', [('keep', 10), ('getuse', 32, 0, None)])],
    28: [('show', 67, None)],
    34: [IF('street0', [('applyclear', 21), ('getuse', 42, 99, 'JA01')])],
    43: [IF('T43', [('apply', 10), ('show', 101, None)], [('intro', 111, 'CP01')])],
    45: [('get', 5, 64, 'JA00')],
    48: [IF('street7', [('show', 125, None)])],
    56: [IF('T56', [IF('H28', [IF('!H30', [('get', 30, 155, 'JA00')], [('apply', 0)])],
                       [('apply', 0)])],
            [('intro', 124, None)])],
    62: [IF('T62', [IF('U15', [IF('H12', [IF('!U38', [('apply', 4), ('getuse', 38, 98, 'JA01')])],
                                   [('get', 12, 77, 'JW01')])])],
            [('intro', 116, None)])],
    64: [IF('T64', [IF('!H37', [('apply', 4), ('getuse', 37, 0, None)])], [('intro', 109, None)])],
    67: [('tile', 67),
         IF('T67', [IF('I12', [('keep', 12), ('show', 78, 'CP01')],
                       [IF('I20', [('applyclear', 20), ('show', 82, 'EX00')],
                           [IF('I11', [('keep', 11), ('show', 83, 'CP01')])])])],
            [('intro', 117, None)])],
    74: [('intro', 85, None)],
    76: [('getuse', 7, 66, 'EX00')],
    77: [IF('zone3', [IF('!H44', [('show', 132, None), ('getuse', 44, 0, None)])],
            [IF('T77', [IF('I27', [('apply', 27), ('show', 128, None), ('show', 129, 'MN00'),
                                   ('show', 130, 'MN00'), ('get', 16, 131, 'JA00')],
                           [('show', 129, None), ('show', 130, 'MN00')])],
                [('intro', 113, None)])])],
    87: [IF('!H20', [IF('!H21', [('get', 20, 68, 'JA00')])])],
    88: [IF('T88', [IF('!H36', [('keep', 27), ('getuse', 36, 0, 'JW01')])],
            [('intro', 108, 'EX00')])],
    89: [('get', 25, 71, 'JA00')],
    92: [IF('summer', [IF('T92', [('applyclear', 20), ('get', 21, 81, 'JA00')],
                          [('intro', 119, None)])])],
    96: [IF('T96', [IF('!H39', [('keep', 16), ('getuse', 39, 91, 'JA00')])], [('intro', 120, None)])],
    97: [IF('!H18', [('keep', 11), ('get', 18, 92, 'JA01'), ('custom', 1)])],
    99: [('get', 26, 70, None)],
    100: [IF('T100', [IF('!H40', [('apply', 16), ('getuse', 40, 91, 'JA00')])], [('intro', 120, None)])],
    101: [IF('!H41', [('apply', 14), ('getuse', 41, 93, 'JW01')])],
    102: [IF('!H19', [('keep', 11), ('get', 19, 94, 'JA01'), ('show', 58, 'JA01')])],
    114: [('apply', 25)],
    122: [('show', 103, None)],
    167: [IF('T167', [IF('H23', [IF('!H10', [('apply', 9), ('get', 10, 86, 'JA01')])],
                         [('apply', 4), ('get', 23, 87, 'JA00')])],
             [('intro', 114, None)])],
    171: [('intro', 110, 'CP01')],
    172: [IF('I23', [('apply', 23), ('show', 95, 'JA01')],
             [IF('I29', [('keep', 29), ('show', 104, None)])])],
    184: [IF('T184', [IF('I26', [('apply', 26), ('show', 126, None), ('show', 59, 'MN00'),
                                 ('show', 127, 'MN00'), ('get', 17, 0, None), ('get', 27, 0, None)],
                         [IF('I19', [('apply', 19), ('use', 11), ('use', 17), ('show', 134, None),
                                     ('get', 28, '60w', 'JA01'), ('show', 135, 'MN00')],
                             [('apply', 0)])])],
             [('intro', 112, None)])],
    190: [IF('!H29', [('get', 29, 79, 'JW01')])],
    191: [('intro', 115, None)],
    192: [IF('!T192', [('intro', 75, 'CP01')])],
    193: [IF('!H9', [('get', 9, 74, 'JW01')])],
    195: [('tile', 67)],        # заменяется кодом тайла 67, см. CLICK_ALIAS
    200: [('intro', 84, None)],
    203: [('intro', 118, None)],
    204: [('apply', 31), ('show', 88, 'JA01')],
    205: [('get', 15, 69, 'JA01'), ('custom', 2)],
    212: [('intro', 122, 'EX00')],
    213: [IF('I29', [('apply', 29), ('show', 96, None)],
             [IF('I30', [('apply', 30), ('show', 156, 'JA01')])])],
    214: [IF('I23', [('keep', 23), ('show', 105, 'CP01')],
             [IF('I29', [('keep', 29), ('show', 104, 'CP01')])])],
    227: [('intro', 65, 'JA00')],
    231: [('getuse', 22, 73, 'JA00')],
    234: [('apply', 12), ('show', 97, 'JA00'), ('get', 14, 0, None)],
    247: [('apply', 24), ('show', 90, 'JA00')],
    249: [IF('!H31', [('get', 31, 0, None), ('show', 76, 'JA01')])],
    250: [IF('!H24', [('get', 24, 72, 'JW01')])],
    251: [('intro', 121, 'HD00')],
    253: [('apply', 5), ('use', 18), ('show', 89, 'JA00')],
}
CLICK[195] = CLICK[67]          # один обработчик на 67 и 195 (тайл шагов — 67)
CLICK[233] = CLICK[214]

# --- 34829 PostProcessAppliedItem: неверный предмет --------------------------
# (предмет, тайл или None — любой, условие или None, реплика, звук, затем
# убрать предмет из сумки). Первая подходящая запись; нет — «?» и MN03.
WRONG = [
    (17, None, None, 59, None, 0), (18, None, None, 57, None, 0),
    (19, None, None, 58, None, 0), (28, None, None, 60, None, 0),
    (20, 34, None, 80, None, 20),
    (6, 184, None, 133, None, 0), (15, 184, None, 133, None, 0), (23, 184, None, 133, None, 0),
    (4, 184, 'I17', 61, 'EX00', 0), (4, 56, None, 100, 'CP01', 0),
    (11, 184, 'I17', 62, 'CP01', 0), (11, 167, None, 107, 'CP01', 0), (11, 101, None, 106, 'CP01', 0),
    (5, 204, None, 63, 'CP01', 0),
]
# Звук после верного предмета (тот же метод с rejected = false).
RIGHT_SFX = {10: 'CP01', 25: 'JA01'}    # 10 — только если остался в сумке

# Предметы с временем жизни «на ряд»: при смене ряда или слоя их отметка
# «использован» снимается (34874 ForgetItemsUsedOnRow).
ON_ROW = (32, 33, 42)

# --- Байт-код программ огня для src/logic.asm (buildChain) -------------------
STEP = {'get': 0, 'getuse': 1, 'use': 2, 'apply': 3, 'keep': 4, 'applyclear': 5,
        'clear': 6, 'intro': 7, 'show': 8, 'custom': 10}


def step_fields(node):
    """Шаг дерева -> (тип, предмет, реплика, звук)."""
    kind = node[0]
    if kind in ('get', 'getuse'):
        return STEP[kind], node[1], node[2], node[3]
    if kind in ('intro', 'show'):
        return STEP[kind], 0, node[1], node[2]
    return STEP[kind], node[1], 0, None


def program(tree):
    """Дерево CLICK -> байты программы (строки для db, адрес реплики —
    low/high метки msgU<номер>). Коды операций — в buildChain."""
    def code(nodes):
        out = []
        for node in nodes:
            if node[0] == 'if':
                c, a = cond(node[1])
                then, other = code(node[2]), code(node[3])
                if other:
                    then += ['2', str(len(other))]
                assert len(then) < 256 and len(other) < 256
                out += ['1', str(c), str(a), str(len(then))] + then + other
            elif node[0] == 'tile':
                out += ['4', str(node[1])]
            else:
                t, item, msg, snd = step_fields(node)
                m = [f'low msgU{msg}', f'high msgU{msg}'] if msg else ['0', '0']
                out += ['3', str(t), str(item), *m, str(SFX[snd])]
        return out
    return code(tree) + ['0']


def walk(nodes):
    """Все шаги дерева (обе ветки каждого условия)."""
    for node in nodes:
        if node[0] == 'if':
            yield from walk(node[2])
            yield from walk(node[3])
        elif node[0] != 'tile':
            yield node


def messages():
    """Номера реплик оригинала, которые нужны движку."""
    out = {143, 154}
    for tree in CLICK.values():
        for node in walk(tree):
            msg = step_fields(node)[2]
            if msg:
                out.add(msg)
    out.update(w[3] for w in WRONG)
    return out


# --- Темнота в подземелье (35129 UpdateRowTileMap) ---------------------------
# Если герой в зоне 3, а очки не использованы (!U22), логические тайлы улицы
# меняются: все, кроме 81, 162, 211 и 255, становятся 0 (стена); в нижнем
# ряду столбцы 36..58 — 226 (трава: можно идти и подняться). В (36, 3),
# если тайл там не 255 и нет H44, — сверчок 77 (подсказка №132). Рисуются
# такие клетки чёрной дырой 127.
DARK_KEEP = (81, 162, 211, 255)


def darken(cells, item_h44):
    """cells — 256 тайлов улицы после замен (ряд * 64 + столбец)."""
    out = list(cells)
    for i, t in enumerate(cells):
        if t == 255:
            continue
        y, x = divmod(i, 64)
        if t not in DARK_KEEP:
            out[i] = 226 if y == 3 and 36 <= x <= 58 else 0
        if i == 3 * 64 + 36 and not item_h44:
            out[i] = 77
    return out

# --- Модель для тестов и поиска маршрута --------------------------------------
def zone(row, x):
    """34832 GetGameZone: 0 город, 1 лес, 2 школа, 3 подземелье, 4 клуб, 5 театр."""
    if row < 16:
        return int(5 <= row <= 14)
    match row - 16:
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


class State:
    """Состояние сюжета, как LogicGameData: предметы, монеты, осмотренные тайлы."""

    def __init__(self):
        self.item = [0] * 64
        self.item[11] = 1           # Золотой ключ с начала игры
        self.coins = 0
        self.intro = set()

    def I(self, n):
        return bool(self.item[n] & 1)

    def U(self, n):
        return bool(self.item[n] & 2)

    def H(self, n):
        return self.item[n] != 0

    def test(self, spec, street=0, col=0, y=0, tile=0):
        c, a = cond(spec)
        return {C_H: lambda: self.H(a), C_I: lambda: self.I(a), C_U: lambda: self.U(a),
                C_NH: lambda: not self.H(a), C_NI: lambda: not self.I(a), C_NU: lambda: not self.U(a),
                C_T: lambda: a in self.intro, C_NT: lambda: a not in self.intro,
                C_STREET: lambda: street == a, C_ZONE3: lambda: zone(street, col) == 3,
                C_SUMMER: lambda: not (street < 16 and self.H(15)), C_Y: lambda: y == a}[c]()

    def replace(self, tile, street, y):
        for t, conds, new in RULES:
            if t == tile and all(self.test(s, street, 0, y) for s in conds.split()):
                return new
        return tile

    def row(self, maps, street, col):
        """Тайлы улицы, как их видит игра (замены, затем темнота). col —
        столбец героя: от него зависит зона."""
        cells = [self.replace(maps[street * 256 + i], street, i // 64) for i in range(256)]
        if street < 16 and self.H(15):
            # Зима (GetWinterSkinData): вода фонтанов замерзает.
            cells = [255 if t in (67, 195) else t for t in cells]
        if zone(street, col) == 3 and not self.U(22):
            cells = darken(cells, self.H(44))
        return cells

    def pick(self, n):
        if n == 4:
            if self.I(4):
                self.coins += 1
            else:
                self.coins = 1
                self.item[4] = 1        # снять «использована», положить в сумку
        else:
            self.item[n] = 1

    def use(self, n):
        if n == 4:
            self.coins -= 1
            v = self.item[4] | 2
            if self.coins == 0:
                v &= ~1
            self.item[4] = v
        else:
            self.item[n] = 2

    def clear(self, n):
        self.item[n] &= ~1

    def forget_on_row(self):
        for n in ON_ROW:
            self.item[n] &= ~2
