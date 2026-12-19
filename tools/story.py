from world import *
import struct, json, textwrap

def load_text(name):
    return json.loads(Path('assets/text', name+'.json').read_text(encoding='utf8'))

original = load_text('dialog_ru')
english = load_text('dialog_en')
ui = load_text('ui_en')
assert english.keys() == original.keys()
assert all(s and s.isascii() for s in (v.replace('©','') for v in english.values()))


# Each crossing is reciprocal. Exclude decorative floor signs facing a wall.
# The same column connects a pair of rows, or switches layers at a ladder.
def links():
    graph = {}
    for r in range(32):
        for x in range(64):
            if not (moves(r, x) & H):
                continue
            u = (r, x)
            graph.setdefault(u, {})
            for v in destinations(r, x):
                d = (1 if v[1] == (x + 1) % 64 else 2) if v[0] == r else (
                    (8 if moves(r, x) & U else 4) if r ^ v[0] == 16 else
                    4 if (r + 1) % 16 == v[0] % 16 else 8)
                if v[0] != r and r ^ v[0] != 16 and (moves(*v) & P) and moves(*v) & (D if d == 8 else U):
                    continue
                graph[u][d] = v
                graph.setdefault(v, {})[{1: 2, 2: 1, 4: 8, 8: 4}[d]] = u
    return graph


# (street, column, direction 1 right / 2 left / 4 down / 8 up): flag. The way is
# shut until the flag is set; with CLOSES added it is shut once the flag is set.
# nav is worked out once from the map as it is at the start, while the quest
# changes tiles as it goes (changes below), so a tile that opens or closes a
# way needs a gate here.
CLOSES = 128
gates = {
    (1, 35, 8): 10, (0, 52, 4): 42, (3, 7, 8): 36, (15, 23, 8): 10,
    (5, 56, 8): 51, (12, 20, 8): 37, (10, 22, 4): 47, (23, 58, 1): 56,
    (16, 38, 8): 50, (16, 46, 8): 50, (23, 42, 8): 52, (7, 42, 4): 52, (24, 55, 8): 52,
    (23, 13, 8): 36, (20, 20, 8): 36, (20, 27, 8): 36, (5, 59, 4): 36,
    # Two STOP barriers (tile 48) on street 7 at columns 18 and 24, from both
    # sides: flag 52 (Pierrot's disk) replaces them by a mushroom and grass.
    (7, 17, 1): 52, (7, 19, 2): 52, (7, 23, 1): 52, (7, 25, 2): 52,
    # Flag 54 (Alice opens Pierrot's cell) walls up the foot of the ladder on
    # street 16, column 52, and lights a fire there: no way up any more.
    (16, 52, 8): 54 + CLOSES,
}


def gate_open(key, has):
    """Is the way key = (street, column, direction) open? has(flag) says
    whether a flag is set. Without a gate it is open."""
    flag = gates.get(key)
    if flag is None:
        return True
    return bool(has(flag & 127)) != bool(flag & CLOSES)

events = []
for s in Path('assets/text/quest.txt').read_text(encoding="utf-8-sig").splitlines():
    if not s or s.startswith('#'):
        continue
    r, x, req, gain, msg, hint = s.split('|')
    events.append((int(r), int(x), [] if req == '-' else list(map(int, req.split(','))), int(gain), msg, hint))

# Exact Unity 34830_TileReplacement rules.
# Tuples: (flag_spec, street, x, h, new_tile). Bit 7 of flag_spec means negated (apply when flags[flag]==0).
changes = [
    # Original story tile replacements
    (26, 1, 11, 3, 9), (36, 3, 7, 1, 154), (9, 21, 12, 1, 209),
    (42, 0, 52, 2, 163), (42, 0, 52, 3, 164),
    (50, 18, 6, 3, 137), (50, 16, 38, 2, 255), (50, 16, 46, 2, 255),
    (25, 7, 11, 3, 42), (51, 5, 56, 2, 127), (22, 19, 40, 1, 208),
    (20, 14, 19, 3, 85), (20, 14, 27, 3, 85),
    (39, 31, 12, 1, 97), (18, 31, 12, 1, 98), (40, 31, 21, 1, 101),
    (5, 24, 58, 3, 40), (47, 10, 22, 3, 110),
    (24, 29, 1, 3, 224), (54, 28, 15, 1, 107), (54, 28, 15, 2, 123),
    (57, 27, 30, 2, 253), (53, 27, 30, 2, 247), (58, 27, 30, 2, 205), (15, 27, 30, 2, 221),
    (12, 8, 12, 1, 93), (12, 8, 12, 2, 127),
    (41, 31, 21, 1, 102), (19, 31, 21, 1, 103), (7, 24, 38, 3, 40),
    (10, 1, 35, 2, 127), (10, 15, 23, 2, 123), (10, 15, 23, 1, 107),
    (37, 12, 20, 2, 127), (55, 23, 58, 3, 171),
    # Additional exact 34830_TileReplacement rules from Unity binary
    (15 | 128, 0, 45, 2, 127), (54, 0, 45, 2, 127),
    (52, 7, 18, 2, 212), (52, 7, 18, 3, 168), (52, 7, 24, 2, 212), (52, 7, 24, 3, 168),
    (15, 27, 30, 1, 78),
    (54, 16, 52, 1, 78), (54, 16, 52, 2, 34),
    (28, 13, 52, 1, 112), (28, 13, 52, 2, 112),
    (30, 13, 52, 1, 213), (30, 13, 52, 2, 229),
    (54 | 128, 18, 58, 1, 124), (54 | 128, 18, 58, 2, 123),
    (52, 20, 20, 1, 107), (52, 20, 20, 2, 123),
    (52, 20, 27, 1, 107), (52, 20, 27, 2, 123),
    (52, 23, 13, 1, 107), (52, 23, 13, 2, 123),
    (52, 24, 49, 1, 107), (52, 24, 49, 2, 123),
    (52, 24, 55, 1, 107), (52, 24, 55, 2, 123),
    (36 | 128, 3, 7, 2, 5), (36 | 128, 4, 56, 1, 5), (36 | 128, 4, 56, 2, 5),
    (36 | 128, 20, 0, 2, 5), (36 | 128, 20, 0, 3, 5),
    (28, 3, 7, 2, 5), (28, 4, 56, 1, 5), (28, 4, 56, 2, 5),
    (28, 20, 0, 2, 5), (28, 20, 0, 3, 5),
]

items = {
    5: (7, 'Лопата'), 7: (9, 'Конфета'), 9: (11, 'Букварь'), 10: (12, 'Абонемент'), 11: (0, 'Золотой ключ'),
    12: (13, 'Банка'), 14: (15, 'Масло'), 15: (16, 'Тысяча сольдо'), 16: (17, 'Молоток'), 17: (18, 'Ордер'),
    18: (19, 'Инструкция'), 19: (32, 'Завещание'), 20: (20, 'Бревно'), 21: (21, 'Святое бревно'),
    22: (22, 'Очки Пьеро'), 23: (23, 'Дискета'), 24: (24, 'Отмычки'), 25: (25, 'Ключ Пьеро'),
    26: (26, 'Повестка'), 27: (27, 'Для сверчка'), 28: (28, 'Ордер с печатью'), 29: (29, 'Кассета'),
    30: (30, 'Сувенир'), 31: (31, 'Эликсир'), 46: (6, 'Монеты'),
}

dialog = {
    'SelectItem': ['Что решил','использовать','Буратино?'],
    'IntroChoice': ['Введение'], 'PlayChoice': ['Игра'],
    'TheatreMusic': ['Играет музыка в театре', '"Молния"'],
    'Language': ['< РУССКИЙ >'], 'More': ['ОГОНЬ'], 'Next': ['ОГОНЬ >'],
    'Win': ['Театр Молния снова открыт!', 'Буратино раскрыл тайну.', 'Поздравляем!', 'Огонь для новой игры.'],
    'Intro': ['Суд закрыл театр Молния!', 'Отыщи повестку в городе.', 'На запад и вниз у фонтана.', 'Огонь для действия.'],
    'Help': ['Огонь у предмета, I - вещи.', 'Alt/Shift - бег, Esc - пропуск', 'S - сохранить, L - загрузить.', 'Вверх и вниз на развилках.'],
    'Blocked': ['Путь пока закрыт.', 'Осмотрись и поговори', 'с жителями.'],
    'Hurt': ['Опасность!', 'Попробуй проскочить бегом.'],
    'Bad': ['Карабас украл записку!', 'Тайна осталась неразгаданной.', 'Огонь для новой игры.'],
    'Police': ['Полицейский проводил тебя', 'в суд. Ищи судью наверху.'],
    'InvHint': ['Влево и вправо для выбора.', 'Огонь для выхода.'],
    'Up': ['ВВЕРХ'], 'Down': ['ВНИЗ'], 'Action': ['ОГОНЬ'], 'Both': ['ВВЕРХ  ВНИЗ'],
    'TitleHint': ['ОГОНЬ - ИГРА    I - АВТОРЫ'],
    'TitleSave': ['ОГОНЬ-ИГРА  L-ЗАГРУЗКА  I-ИНФО'],
    'Saved': ['Игра сохранена!', 'Нажми L для загрузки.'],
    'Loaded': ['Сохранение загружено!'],
    'NoSave': ['Нет сохранения.', 'Нажми S во время игры.'],
    'NewYear': ['С НОВЫМ ГОДОМ!', 'Театр Молния снова открыт!', 'Праздник для всех горожан!', 'Огонь для возврата в меню.'],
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


def build():
    graph = links()
    nav = bytearray(2048)
    for (r, x), adj in graph.items():
        nav[64 * r + x] = sum(adj) + sum(k * 4 for k, t in adj.items() if t[0] ^ r == 16)
    Path('Build/nav.bin').write_bytes(nav)
    lines = ['nav: incbin "../Build/nav.bin"']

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
        else:
            text('msg' + key, msg, ui['dialog'][key])
    assert set(map(int,ui['items'])) == items.keys()
    for k, (_, s) in items.items():
        text('name' + str(k), [s], [ui['items'][str(k)]])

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

    def speech(label, data):
        if data not in strings:
            strings[data] = store_pair(pages(data, original), pages(data, english))
        lines.append(f'{label} equ {strings[data]}')

    for i, (_, _, _, _, msg, hint) in enumerate(events):
        speech(f'good{i}', msg)
        speech(f'need{i}', hint)
    for k, data in [
        ('Closing', '143 154'), ('Loss', '136'), ('LossCash', '137 138'),
        ('Rescue', '142'), ('AliceNo', '141'), ('Ban', '139'), ('Court', '140'), ('Death', '146 149'),
        ('Death2', '146 151'), ('Spider', '144 150'), ('Skel', '145 149'), ('Axe', '148 152'),
        ('Axe2', '148 153'), ('Trap', '147 150'), ('Spirit', '123'), ('About', '65'),
    ]:
        speech('text' + k, data)

    tile_inspect = [
        (14, '102'), (28, '67'), (33, '65'), (161, '65'), (176, '65'), (48, '125'),
        (66, '117'), (67, '117'), (192, '75'), (202, '118'), (203, '118'),
        (212, '122'), (251, '121'), (113, '103'), (114, '103'), (122, '103'),
        (56, '124'), (191, '133'),
    ]
    for tid, data in tile_inspect:
        speech(f'tileMsg{tid}', data)

    item_spots = [
        (11, 13, 52, 17, '62'),
        (11, 2, 12, 0, '107'),
        (20, 0, 52, 0, '80'),
        (29, 18, 54, 0, '104'),
        (23, 23, 55, 0, '105'),
        (23, 23, 56, 0, '105'),
    ]
    for idx, (_, _, _, _, data) in enumerate(item_spots):
        speech(f'itemSpotMsg{idx}', data)

    item_tiles = [
        (11, 66, '83'), (11, 67, '83'),
        (12, 66, '78'), (12, 67, '78'),
        (20, 66, '82'), (20, 67, '82'),
    ]
    for idx, (_, _, data) in enumerate(item_tiles):
        speech(f'itemTileMsg{idx}', data)

    for n, pair in enumerate(banks):
        for lang, bank in zip(('ru','en'),pair):
            print('Dialog bank', lang, n, len(bank))
            assert 0 < len(bank) <= 16384
            Path(f'Build/dialog_{lang}{n}.bin').write_bytes(bank)

    lines.append('names:')
    for i in range(51):
        dw('name' + str(i) if i in items else '0')
    lines.append('icons:')
    db([items.get(i, (255, ''))[0] for i in range(51)])
    lines.append('events:')
    for i, (r, x, req, gain, _, _) in enumerate(events):
        db([r, x, gain, *(req + [0, 0])[:2]])
        dw(f'good{i}', f'need{i}')
    db([255])
    lines.append('barriers:')
    for key, item in gates.items():
        db([*key, item])
    db([255])
    lines.append('replacements:')
    for flag, r, x, h, t in changes:
        db([flag, r, x + h * 64, t])
    db([0])

    lines.append('zoneMusic:')
    db([1,1,1,1,5,1,2,2,2,2,2,2,2,2,1,1,1,1,4,7,7,7,4,2,2,3,3,3,3,3,3,7])
    lines.append('zoneBg:')
    db([zone(r,c) for r in range(32) for c in range(64)])

    # Runtime layout: row, X (16 bit), sprite kind, signed dx or orbit phase,
    # patrol radius or orbit centre, activation flag (0 for unconditional).
    lines.append('spawns:')
    def spawn(row,px,kind,dx,radius,flag=0):
        db([row,px&255,px>>8,kind,dx&255,radius&255,flag])
    for j in (0,1):
        raw=Path(f'assets/maps/BU2_L{j}_spawnPositions.bin').read_bytes()
        assert len(raw)==3+11*int.from_bytes(raw[1:3],'little')
        for row,x,y,kind,way in struct.iter_unpack('<BffBB',raw[3:]):
            px=round(x*64)&4095
            assert kind in (4,8) and way in (1,2)
            if kind==8:
                spawn(row+16*j,px,22,-3 if way==1 else 3,10)
            else:
                spawn(row+16*j,px,18,32 if way==1 else 0,round((1-y)*32))
    # Scripted encounters follow the map spawns. At the theatre there are
    # no officers before the warrant, then two guards replace the gate.
    for r in [7,8,9,10,11,15]:
        spawn(r,14*64,14,4,24,26)
    spawn(31,14*64,14,4,4,17)
    spawn(31,round(15.25*64),14,4,5,17)
    spawn(31,round(15.5*64),14,-2,8,28)
    spawn(31,round(17.5*64),14,-2,8,28)
    spawn(0,round(33.5*64),12,-4,4,18)
    spawn(12,40*64+32,12,4,24,18)
    spawn(28,round(11.5*64),9,3,24)
    spawn(25,28*64+32,21,0,6)
    spawn(27,22*64+32,27,0,6)
    spawn(18,26*64,29,2,8)
    db([255])

    lines.append('tileHints:')
    for tid, _ in tile_inspect:
        lines.append(f'    db {tid}')
        dw(f'tileMsg{tid}')
    db([255])
    lines.append('itemSpots:')
    for idx, (it, r, x, req, _) in enumerate(item_spots):
        db([it, r, x, req])
        dw(f'itemSpotMsg{idx}')
    db([255])
    lines.append('itemTiles:')
    for idx, (it, tid, _) in enumerate(item_tiles):
        db([it, tid])
        dw(f'itemTileMsg{idx}')
    db([255])

    for name,vertices,mask_addr,stride,rgb in star_data():
        lines.append('sky'+name+':')
        db([len(vertices),stride,mask_addr&255,mask_addr>>8,*rgb[::-1],4])
        db(list(struct.pack('<'+'I'*len(vertices),*vertices)))

    Path('Build/world.inc').write_text('\n'.join(lines) + '\n')


route = [26, 17, 36, 16, 39, 18, 40, 9, 10, 23, 37, 25, 51, 52, 22, 5, 20, 21, 42, 50, 24, 31, 57, 53, 58, 15, 54, 29, 55, 56, 12, 14, 41, 19, 28, 60]


def plan():
    g = links()
    pos = (31, 18)
    flags = {11}
    for goal in route:
        options = [(r, x) for r, x, req, gain, _, _ in events if gain == goal and flags.issuperset(req)]
        q = deque([pos])
        seen = {pos: []}
        while q:
            u = q.popleft()
            if u in options:
                break
            for key, v in g[u].items():
                if v in seen or not gate_open((*u, key), flags.__contains__):
                    continue
                seen[v] = seen[u] + [key]
                q.append(v)
        else:
            raise ValueError((goal, pos, options, len(seen)))
        yield goal, pos, seen[u], u
        pos = u
        flags.add(goal)
        if goal == 18:
            flags.add(46)


if __name__ == '__main__':
    for goal, pos, p, t in plan():
        print(goal, t, len(p))
    build()
