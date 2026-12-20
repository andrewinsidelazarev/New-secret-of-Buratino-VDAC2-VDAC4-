"""Эффекты фазы B финала после зума: фейерверк со счёта 12800 (Unity PS 509
«Glitter1», UpdateNewYearFireworks 34732), снегопады «FinalSnow» (PS 507)
со счёта 64000 и «FinalSnow 2» (PS 504) со счёта 128000 (34733), блёстки
Супер Буратино (PS 508). Параметры частиц — assets/finale/particles.txt.

У Unity это сотни частиц. Порт рисует их меньше, а строку FPGA
(verify.Budget: все слова списка + (w+7)//8 на картинку, предел 1344)
стережёт «вентиль» по полосам 32 строки: частица попадает в список, только
если во всех её полосах ещё есть запас CAP. CAP = 1344 - слова эффектов,
если бы прошли все частицы (W_ALL), - самая дорогая строка полосы в сцене
без эффектов (FX_BASE; tools/finale_check.py проверяет, что сцена её не
превышает).

Всё — целыми числами, как src/finale_fx.asm; tools/finale_check.py
сравнивает списки отображения Z80 и модели слово в слово.

Места в списке (порядок отрисовки Unity): снег 1 (sortOrder 1) — за
подарком и героем, сразу после тайлов Bgnd; блёстки (20) — после героя;
снег 2 (25) и фейерверк (30) — после тайлов Fwd, перед счётом.
"""
import math
import random

import numpy as np
from PIL import Image

FPS = 1000 * 500 / 8463          # кадров в секунду (game.asm)
TPS = FPS / 2                    # тиков эффектов в секунду: Unity идёт на 30 кадрах
LIMIT = 1344
NB = 24                          # полос по 32 строки
FX_SEED = 0xACE1
W = 71                           # шаг тайла после зума (finale.W_MIN)
CX, CY = 512, 384                # точка (0, 0) мира на экране
GL_Y = 590                       # центр героя по Y при W = 71 (hero_y 605)

N_FW, N_GL, N_SN = 20, 8, (12, 12)
# Слова эффектов, если бы прошли все частицы: снег 1 — 4 + 3 * 3 + N,
# блёстки — 4 + 2 * (3 + 1) + N + 1, конец — 4 + снег 2 (9 + N) +
# фейерверк (1 + 9 + N).
W_ALL = (13 + N_SN[0]) + (13 + N_GL) + (23 + N_SN[1] + N_FW)
# Сцена без эффектов: самая дорогая строка каждой полосы после зума (замер
# по модели: обе версии, оба облика, поздравление и счёт) плюс 16.
FX_BASE = [b + 16 for b in (1036, 800, 800, 800, 782, 800, 782, 800, 836, 836, 908, 962,
                             980, 1052, 1124, 1124, 1016, 1028, 1028, 862, 862, 836, 836, 836)]
CAP = [max(0, min(255, LIMIT - W_ALL - b)) for b in FX_BASE]

# Эффекты считаются тиками через кадр: чётный кадр — тик A (фейерверк),
# нечётный — тик B (блёстки и снег); рисуются каждый кадр из буферов. Запас
# полосы делится между тиками (CAPA + CAPB = CAP), так что сумма в любом
# кадре в пределе. Доля B — по состоянию: снег 1 и 2 и блёстки у героя.
RES_SN = (20, 24)
GL_BANDS = range(15, 22)         # строки 480..703: герой и блёстки вокруг
RES_GL = 48


def split(level, sup):
    """(CAPA, CAPB) для ступени счёта level и облика sup."""
    cb = []
    for b in range(NB):
        if level == 0:
            r = 255              # фейерверка нет: всё блёсткам
        else:
            r = (RES_SN[0] if level >= 2 else 0) + (RES_SN[1] if level >= 3 else 0)
            r += RES_GL if sup and b in GL_BANDS else 0
        cb.append(min(CAP[b], r))
    return [c - d for c, d in zip(CAP, cb)], cb


SPLIT = [split(level, sup) for sup in (0, 1) for level in range(4)]

# --- Картинки: PALETTED4444, палитра PFX (индекс i — белый с альфой i) ------
# Eff_Glitter — звезда на чёрном (альфа = яркость), у остальных своя альфа.
FX_PICS = [('S24', 24, 'assets/finale/Eff_Glitter.png', 'L'),
           ('S48', 48, 'assets/finale/Eff_Glitter.png', 'L'),
           ('S80', 80, 'assets/finale/Eff_Glitter.png', 'L'),
           ('G40', 40, 'assets/finale/Eff_Glitter_Buratino.png', 'A'),
           ('G56', 56, 'assets/finale/Eff_Glitter_Buratino.png', 'A'),
           ('D12', 12, 'assets/skins/snowflake_1.png', 'A'),
           ('D24', 24, 'assets/skins/snowflake_1.png', 'A'),
           ('F24', 24, 'assets/skins/snowflake_0.png', 'A'),
           ('D16', 16, 'assets/skins/snowflake_1.png', 'A'),
           ('D32', 32, 'assets/skins/snowflake_1.png', 'A'),
           ('F32', 32, 'assets/skins/snowflake_0.png', 'A')]
SIZE = {n: s for n, s, f, k in FX_PICS}
FW_CLASS = ('S24', 'S48', 'S80')
GL_CLASS = ('G40', 'G56')
SN_CLASS = (('D12', 'D24', 'F24'), ('D16', 'D32', 'F32'))   # шарик, большой шарик, кристалл
# Классы k в порядке списка: 0..2 — снег 1, 3..4 — блёстки, 5..7 — снег 2,
# 8..10 — фейерверк. Буферы вершин: 0..1 — блёстки, 2..4 — искры, 5..7 —
# снег 1, 8..10 — снег 2.
KS = list(SN_CLASS[0]) + list(GL_CLASS) + list(SN_CLASS[1]) + list(FW_CLASS)


def pic(name):
    """Индексы 0..15 (альфа) картинки name, построчно."""
    n, s, f, kind = next(p for p in FX_PICS if p[0] == name)
    a = np.asarray(Image.open(f).convert('RGBA')).astype(float)
    alpha = a[..., :3].max(axis=2) if kind == 'L' else a[..., 3]
    small = Image.fromarray(alpha.astype(np.uint8)).resize((s, s), Image.LANCZOS)
    q = (np.asarray(small).astype(int) + 8) // 17
    return bytes(q.clip(0, 15).reshape(-1).tolist())


PALETTE = [(15, 15, 15, i) for i in range(16)]

# --- Фейерверк (тик A) ---------------------------------------------------------
# Задержка между залпами 18, 8 или 2,1 с (счёт от 12800, 64000, 128000) плюс
# U(0; 4 с); startDelay 1 с; залп — 100 искр по сфере (у порта N_FW).
FW_DELAY = (round(18 * TPS), round(8 * TPS), round(2.1 * TPS))
FW_RND = round(4 * TPS)
FW_WAIT = round(TPS)
LIVES = [13 + li * 17 // 31 for li in range(32)]     # 0,45..1 с
FW_LIFE = max(LIVES) + 1
FW_DU = [(65536 + n - 1) // n for n in LIVES]       # шаг доли жизни u за тик
# Искры: N_FW направлений спирали по сфере (равномерно), класс скорости
# i % 4 (20..30 ед./с). Limit Velocity 1 с dampen 0,32 за кадр Unity
# (1/30 с): радиус r(t) = t + (v0 - 1)(1 - 0,68^(30t)) / (30 ln(1/0,68)) ед.,
# 128 точек в единице (scalingMode Shape: зум сцены искры не уменьшает).
# Путь — смещение (X, Y вверх) в точках на каждом тике, по тикам, внутри
# тика по искрам.
_K = 30 * math.log(1 / 0.68)
FW_TRAJ = []
for _a in range(FW_LIFE):
    _t = _a / TPS
    for _i in range(N_FW):
        _z = 1 - (2 * _i + 1) / N_FW
        _s = math.sqrt(1 - _z * _z)
        _ph = _i * math.pi * (3 - math.sqrt(5))
        _v = 20 + 10 * (_i % 4 + 0.5) / 4
        _rad = 128 * (_t + (_v - 1) * (1 - 0.68 ** (30 * _t)) / _K)
        FW_TRAJ.append((round(_rad * _s * math.cos(_ph)), round(_rad * _s * math.sin(_ph))))


def _alpha(u):
    keys = [(0, 1), (0.12, 0), (0.24, 1), (0.34, 0), (0.46, 1), (0.61, 0), (0.75, 1), (1.0, 0)]
    for (a, va), (b, vb) in zip(keys, keys[1:]):
        if a <= u <= b:
            return va + (vb - va) * (u - a) / (b - a)
    return 0


# Класс картинки по начальному размеру s0 (4 класса 0,2..0,6 ед.) и доле
# жизни (64 шага): размер = s0 * 2(1 - u) * 128 точек. 255 — искру не видно:
# мигание альфы (ниже половины) или меньше 12 точек.
FW_SZV = []
for _s0 in range(4):
    _size0 = 0.2 + 0.4 * (_s0 + 0.5) / 4
    for _k in range(64):
        _u = (_k + 0.5) / 64
        _q = _size0 * 2 * (1 - _u) * 128
        FW_SZV.append(255 if _alpha(_u) <= 0.5 or _q < 12 else 2 if _q >= 64 else 1 if _q >= 36 else 0)


def _grad(u):
    """ColorOverLifetime: белый -> (0,85; 0,45; 1) на 14 % -> (0,96; 0,88; 1)."""
    if u <= 0.14:
        t = u / 0.14
        return (1 - 0.15 * t, 1 - 0.55 * t, 1.0)
    t = (u - 0.14) / 0.86
    return (0.85 + 0.11 * t, 0.45 + 0.43 * t, 1.0)


# Цвет залпа — один на тик, по времени от появления искр (8 ступеней по 4
# тика; у Unity — по доле жизни каждой искры).
FW_GRAD = [min(255, round(255 * c)) for k in range(8) for c in _grad(k * 4 / (FW_LIFE - 1))]

# --- Блёстки (тик B) -----------------------------------------------------------
# 10 в секунду, живут 1 с; круг 63 точки вокруг героя, дрейф наружу;
# держатся героя (simulationSpace Local): в буфере смещение от героя, место
# на экране считается при рисовании, каждый кадр. Цвет у Unity — случайный
# между (0,407; 0,911; 0,991) и (0,953; 0,901; 0,319); у порта малая блёстка
# голубоватая, большая — желтоватая. Смещение — в 1/256 точки.
GL_STEP = round(65536 * 10 / TPS)
GL_LIFE = round(TPS)
# 64 направления (по 127 на единицу): случайные точки сферы в проекции.
# Путь блёстки d на тике t — смещение (dx, -dy) * (128 + 2t) / 256 точки:
# начало на 1/2 радиуса круга, дрейф наружу.
_r = random.Random(508)
GL_DIR = []
for _ in range(64):
    _z = _r.uniform(-1, 1)
    _ph = _r.uniform(0, 2 * math.pi)
    _s = math.sqrt(1 - _z * _z)
    GL_DIR.append((round(127 * _s * math.cos(_ph)), round(127 * _s * math.sin(_ph))))
GL_PATH = [[(dx * (128 + 2 * t) >> 8, -dy * (128 + 2 * t) >> 8) for t in range(GL_LIFE)]
           for dx, dy in GL_DIR]
GL_RGB = [tuple(round(255 * (a + (b - a) * t)) for a, b in
                zip((0.407, 0.911, 0.991), (0.953, 0.901, 0.319))) for t in (0.25, 0.75)]
GL_WORD = [0x04000000 | r << 16 | g << 8 | b for r, g, b in GL_RGB]

# --- Снегопады (тик B) ---------------------------------------------------------
# Скорость в 1/16 точки за тик: 0,45..1 ед./с и 0,65..2 ед./с (128 точек
# в единице: scalingMode Local); четверть снежинок — кристаллы.
SN_V = ((32, 40), (46, 94))      # (наименьшая, сколько значений)


def sn_kinds(n):
    """Класс каждой снежинки: 3/8 — малые шарики, 3/8 — большие, четверть —
    кристаллы (у Unity кадр спрайта случайный, кристаллов тоже четверть)."""
    a = (3 * n + 4) // 8
    c = n // 4
    return [0] * a + [1] * (n - a - c) + [2] * c


def mul8(a, b):
    return a * b >> 8


# Раскладка при включении снегопада: готовая (prewarm у Unity), X чётный.
SN_INIT = []
for _i in (0, 1):
    _r = random.Random(507 - 3 * _i)
    _l = []
    for _k in sn_kinds(N_SN[_i]):
        _q = SIZE[SN_CLASS[_i][_k]]
        _l.append(dict(x=4 * _r.randrange(256) - _q // 2, y=_r.randrange(768) - _q // 2, fr=0,
                       v=SN_V[_i][0] + mul8(_r.randrange(256), SN_V[_i][1])))
    SN_INIT.append(_l)


def v2f(x, y):
    return 0x40000000 | (x & 0x7FFF) << 15 | (y & 0x7FFF)


class FX:
    """Состояние эффектов (страница FxPage)."""

    def __init__(self):
        self.reset()

    def clear(self):
        self.buf = dict(gl=[[], []], fw=[[], [], []], sn=[[[], [], []], [[], [], []]])

    def reset(self):
        self.rng = FX_SEED
        self.state = 0
        self.par = 0
        self.level = self.super = 0
        self.hx = 0
        self.fw_delay = 0
        self.fw_t = 255
        self.fw_x = self.fw_y = 0
        self.fw_tr = 0
        self.fw_sc = [0, 0, 0]
        self.fw_word = 0x04ffffff
        self.fw = [dict(s0=0, du=0, u=0, live=0) for i in range(N_FW)]
        self.sn_on = [0, 0]
        self.sn = [[dict(k=k, x=0, y=0, fr=0, v=0) for k in sn_kinds(n)] for n in N_SN]
        self.gl = [dict(live=0, c=0, d=0, age=0) for j in range(N_GL)]
        self.gl_ph = 0
        self.gl_i = 0
        self.clear()

    def rnd(self):
        x = self.rng
        x ^= x << 7 & 0xFFFF
        x ^= x >> 9
        x ^= x << 8 & 0xFFFF
        self.rng = x
        return x >> 8

    def step(self, on, level, super_skin, hx):
        """on — фаза B после зума; level 0..3 — счёт ниже 12800, от 12800,
        от 64000, от 128000; hx — X героя на экране."""
        if not on:
            self.reset()
            return
        state = level | int(super_skin) << 2
        if state != self.state:          # смена ступени: буферы с нуля
            self.state = state
            self.clear()
        self.level, self.super, self.hx = level, int(super_skin), hx
        par, self.par = self.par, self.par ^ 1
        self.rem = list(SPLIT[state][par])
        if par == 0:
            self.buf['fw'] = [[], [], []]
            if level:
                self.fw_tick(level)
            else:
                self.fw_t = 255
        else:
            self.buf['gl'] = [[], []]
            self.buf['sn'] = [[[], [], []], [[], [], []]]
            if super_skin:
                self.gl_tick(hx)
            self.sn_tick(0, level >= 2)
            self.sn_tick(1, level >= 3)

    def gate(self, x, y, q):
        if x + q <= 0 or x >= 1024 or y + q <= 0 or y >= 768:
            return False
        c = (q + 7) >> 3
        bands = range(max(0, y) >> 5, (min(767, y + q - 1) >> 5) + 1)
        if any(self.rem[b] < c for b in bands):
            return False
        for b in bands:
            self.rem[b] -= c
        return True

    def fw_tick(self, level):
        if self.fw_delay == 0:
            self.fw_delay = FW_DELAY[level - 1] + mul8(self.rnd(), FW_RND)
            self.fw_x = CX + ((self.rnd() - 128) * W >> 5)
            self.fw_y = CY + W - (self.rnd() * W >> 6)
            self.fw_sc = [min(255, self.rnd() + 85) for c in range(3)]
            self.fw_tr = self.rnd() & 1
            for p in self.fw:
                r = self.rnd()
                p.update(s0=r >> 6, du=FW_DU[r & 31], u=0, live=1)
            self.fw_t = 0
            return
        self.fw_delay -= 1
        if self.fw_t == 255:
            return
        self.fw_t += 1
        if self.fw_t >= FW_WAIT + FW_LIFE:
            self.fw_t = 255
            return
        if self.fw_t < FW_WAIT:
            return
        a = self.fw_t - FW_WAIT
        k = a >> 2
        r, g, b = [mul8(self.fw_sc[c], FW_GRAD[3 * k + c]) for c in range(3)]
        self.fw_word = 0x04000000 | r << 16 | g << 8 | b
        for i, p in enumerate(self.fw):
            if not p['live']:
                continue
            c = FW_SZV[64 * p['s0'] + (p['u'] >> 10)]
            p['u'] += p['du']
            if p['u'] > 0xFFFF:
                p['live'] = 0
            if c == 255:
                continue
            ox, oy = FW_TRAJ[a * N_FW + i]
            if self.fw_tr:
                ox, oy = oy, ox
            q = SIZE[FW_CLASS[c]]
            x = self.fw_x - q // 2 + ox
            y = self.fw_y - q // 2 - oy
            if self.gate(x, y, q):
                self.buf['fw'][c].append(v2f(x, y))

    def gl_tick(self, hx):
        self.gl_ph += GL_STEP
        if self.gl_ph > 0xFFFF:
            self.gl_ph &= 0xFFFF
            r = self.rnd()
            self.gl[self.gl_i].update(live=1, c=r >> 7, d=r & 63, age=0)
            self.gl_i = (self.gl_i + 1) % N_GL
        for p in self.gl:
            if not p['live']:
                continue
            q = SIZE[GL_CLASS[p['c']]]
            ox, oy = GL_PATH[p['d']][p['age']]
            if self.gate(hx - q // 2 + ox, GL_Y - q // 2 + oy, q):
                self.buf['gl'][p['c']].append((ox, oy))
            p['age'] += 1
            if p['age'] >= GL_LIFE:
                p['live'] = 0

    def sn_tick(self, i, active):
        if not active:
            self.sn_on[i] = 0
            return
        if not self.sn_on[i]:
            self.sn_on[i] = 1
            for f, g in zip(self.sn[i], SN_INIT[i]):
                f.update(g)
        for f in self.sn[i]:
            q = SIZE[SN_CLASS[i][f['k']]]
            fr = f['fr'] + f['v']
            f['y'] += fr >> 4
            f['fr'] = fr & 15
            if f['y'] >= 768:            # ниже экрана: снова над ним
                f['x'] = 4 * self.rnd() - q // 2
                f['v'] = SN_V[i][0] + mul8(self.rnd(), SN_V[i][1])
                f['y'] = -q
                f['fr'] = 0
                continue
            if self.gate(f['x'], f['y'], q):
                self.buf['sn'][i][f['k']].append(v2f(f['x'], f['y']))

    # --- слова списка ----------------------------------------------------------
    def words(self, where, port):
        """where: 0 — после тайлов Bgnd (снег 1), 1 — после героя (блёстки),
        2 — после тайлов Fwd (снег 2, фейерверк)."""
        b = self.buf
        head = [0x2a000000 | port['PFX'], 0x15000100, 0x19000100, 0x06000000]

        def cls(name):
            s = SIZE[name]
            return [0x01000000 | port[name], 0x07000000 | 15 << 19 | s << 9 | s,
                    0x08000000 | s << 9 | s]
        out = []
        if where == 0 and self.level >= 2:
            out += head
            for c, name in enumerate(SN_CLASS[0]):
                out += cls(name) + b['sn'][0][c]
        if where == 1 and self.super:
            out += head
            for c, name in enumerate(GL_CLASS):
                q = SIZE[name]
                out += cls(name) + [GL_WORD[c]]
                out += [v2f(self.hx - q // 2 + ox, GL_Y - q // 2 + oy) for ox, oy in b['gl'][c]]
            out.append(0x04ffffff)
        if where == 2 and self.level >= 1:
            out += head
            if self.level >= 3:
                for c, name in enumerate(SN_CLASS[1]):
                    out += cls(name) + b['sn'][1][c]
            out.append(self.fw_word)
            for c, name in enumerate(FW_CLASS):
                out += cls(name) + b['fw'][c]
        return out


def emit_inc(port):
    """Build/finale_fx.inc: константы и таблицы для src/finale_fx.asm."""
    L = ['; Создано tools/finale_fx.py: таблицы эффектов финала для src/finale_fx.asm.']

    def db(label, values):
        L.append(f'{label}:')
        values = list(values)
        for i in range(0, len(values), 16):
            L.append('    db ' + ','.join(str(v & 255) for v in values[i:i + 16]))

    def dw(label, values):
        L.append(f'{label}:')
        values = list(values)
        for i in range(0, len(values), 8):
            L.append('    dw ' + ','.join(str(v & 0xffff) for v in values[i:i + 8]))

    def dd(label, values):
        L.append(f'{label}:')
        for v in values:
            L.append(f'    dd #{v & 0xffffffff:08x}')
    for k, v in [('FxSeed', FX_SEED), ('FxNFw', N_FW), ('FxNGl', N_GL), ('FxWait', FW_WAIT),
                 ('FxLife', FW_LIFE), ('FxRndD', FW_RND), ('FxGlStep', GL_STEP),
                 ('FxGlLife', GL_LIFE), ('FxGlY', GL_Y), ('FxW', W)]:
        L.append(f'{k} equ {v}')
    for i in (0, 1):
        kinds = sn_kinds(N_SN[i])
        L.append(f'FxNSn{i} equ {N_SN[i]}')
        for c in range(3):
            L.append(f'FxSn{i}N{c} equ {kinds.count(c)}')
        L.append(f'FxSn{i}V equ {SN_V[i][0]}')
        L.append(f'FxSn{i}Vn equ {SN_V[i][1]}')
    dw('fxDelay', FW_DELAY)
    # Доли запаса полос: состояние (ступень + 4 * облик), тик A, тик B.
    db('fxSplit', [v for st in SPLIT for half in st for v in half])
    db('fxGlPath', [v for path in GL_PATH for o in path for v in o])
    dw('fxTraj', [v for o in FW_TRAJ for v in o])
    dw('fxDu', FW_DU)
    db('fxGrad', FW_GRAD)
    dd('fxHead', [0x2a000000 | port['PFX'], 0x15000100, 0x19000100, 0x06000000])
    L.append('fxSetK:')
    for name in KS:
        s = SIZE[name]
        L.append('    dd ' + ','.join(f'#{v:08x}' for v in (0x01000000 | port[name],
                 0x07000000 | 15 << 19 | s << 9 | s, 0x08000000 | s << 9 | s)))
    dd('fxGlW', GL_WORD)
    # Готовая раскладка снегопадов: записи снежинок (src/finale_fx.asm, SN_REC).
    for i in (0, 1):
        rec = []
        for f in SN_INIT[i]:
            x, y = f['x'], f['y']
            rec += [f['fr'] << 4, (f['v'] & 15) << 4, f['v'] >> 4, y & 255, (y >> 8) & 0x7f,
                    (x >> 1) & 255, 0x40 | (x >> 9) & 0x3f]
        db(f'snInit{i}', rec)
    # С границы 256 байт (код берёт старший байт адреса и номер в младшем):
    # класс картинки искры по величине и доле жизни (256 байт), потом
    # величина q, q / 2 и (q + 7) / 8 каждого класса k, по 4 байта.
    L.append('    align 256')
    db('fxSzv', FW_SZV)
    db('fxQK', [v for n in KS for v in (SIZE[n], SIZE[n] // 2, (SIZE[n] + 7) >> 3, 0)])
    return '\n'.join(L) + '\n'
