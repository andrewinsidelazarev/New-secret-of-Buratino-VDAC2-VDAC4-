"""Новогодний финал (src/finale.asm) против модели tools/finale.py (Model).

Настоящий SPG в эмуляторе Z80 (check.Machine), полные проходы главного
цикла: OnGameFinished открывает №154 и заливает картинки финала, фаза A за
окном, огонь — игра с подарками (клавиши — «игрок», который ловит хорошие
подарки и уходит от плохих, плюс случайные нажатия), второй финал (рекорд,
ускорение и подарок живут, пока работает игра), выход I/Esc.
Каждый кадр: кусок списка отображения сцены — слово в слово как Model.words,
состояние (X, счёт, подарок...) — как у модели, бюджет VDAC4 (verify.Budget)
и время прохода (не больше кадра экрана).
"""
import json
import random
import struct
from pathlib import Path

import finale
import story
from check import Machine, sym, ramdl
from verify import Budget

CLOCKS = 14_000_000 * 1344 * 806 // 64_000_000     # тактов Z80 на кадр экрана
FIN = sym['FinCodePage']
START = 20                                          # StartDL: 5 слов


def peek(m, name, n=1):
    """Переменная страницы финала (она в окне #C000 или в своём банке)."""
    a = sym[name]
    if getattr(m, 'page3', None) == FIN:
        return bytes(m.m[a:a + n])
    return bytes(m.banks[FIN][a - 0xc000:a - 0xc000 + n])


def poke(m, name, data):
    a = sym[name]
    if getattr(m, 'page3', None) == FIN:
        m.m[a:a + len(data)] = data
    else:
        m.banks[FIN][a - 0xc000:a - 0xc000 + len(data)] = data


def signed(b):
    v = int.from_bytes(b, 'little')
    return v - (1 << 8 * len(b)) if v >> (8 * len(b) - 1) else v


def bcd(b):
    return int(b[::-1].hex())


def set_score(m, md, v):
    """Счёт v в Z80 и в модели: BCD, двоичные остатки и частные для частей
    ёлки (fR1, fQ1, fR2, fQ2), рекорд."""
    poke(m, 'fScore', bytes.fromhex('%08d' % v)[::-1])
    poke(m, 'fR1', (v % 4000).to_bytes(2, 'little'))
    poke(m, 'fQ1', bytes([v // 4000]))
    poke(m, 'fR2', ((v + 2000) % 4000).to_bytes(2, 'little'))
    poke(m, 'fQ2', bytes([(v + 2000) // 4000]))
    md.score = v
    if v > md.score_max:
        md.score_max = v
        poke(m, 'fMax', bytes.fromhex('%08d' % v)[::-1])


def year_test(m):
    """clockYear (input.asm): год поздравления по часам, как у Unity —
    DateTime.Now.Year + (месяц >= 8); BCD и двоичный вид; часы без даты
    оставляют прежний год."""
    a = sym['yearDigits']
    def year():
        return int(''.join(str(d) for d in m.m[a:a + 4]))
    cases = [({8: 0x12, 9: 0x26, 11: 0x02}, 2027),    # 20.12.2026, BCD
             ({8: 0x07, 9: 0x26, 11: 0x02}, 2026),    # июль — ещё этот год
             ({8: 0x08, 9: 0x26, 11: 0x02}, 2027),    # август — уже следующий
             ({8: 12, 9: 30, 11: 0x06}, 2031),        # двоичный вид
             ({8: 0x01, 9: 0x00, 11: 0x02}, 2031),    # 2000 год: часы не поставлены
             ({8: 0x00, 9: 0x27, 11: 0x02}, 2031),    # месяц 0: часы не поставлены
             ({8: 0x09, 9: 0x99, 11: 0x02}, 2100),
             ({8: 0x01, 9: 0x41, 11: 0x02}, 2041)]
    for rtc, want in cases:
        m.rtc = dict(rtc)
        m.call('clockYear')
        assert year() == want, (rtc, year(), want)
    m.m[a:a + 4] = bytes([2, 0, 2, 7])
    print('clockYear: Unity year rule from the Gluk clock,', len(cases), 'cases', flush=True)


def model(english, super_skin, seed, year=finale.YEAR):
    j = json.loads(Path('Build/finale_model.json').read_text(encoding='utf8'))
    p = j['port']
    p['glyph'] = lambda ch: story.encode(ch)[0]
    finale.HERO = finale.hero_table()
    return finale.Model(dict(t32=j['t32'], t64=j['t64'], lt=j['lt']), p, english, super_skin, seed, year)


def same(m, md, where):
    got = dict(x=signed(peek(m, 'fX', 2)), left=peek(m, 'fLeft')[0], zf=peek(m, 'fZf')[0],
               phase_b=peek(m, 'fPhaseB')[0], score=bcd(peek(m, 'fScore', 4)),
               score_max=bcd(peek(m, 'fMax', 4)), accel=int.from_bytes(peek(m, 'fAccel', 4), 'little'),
               gift=peek(m, 'fGift')[0], gactive=peek(m, 'fGAct')[0], gxi=peek(m, 'fGxi')[0],
               gtype=peek(m, 'fGtype')[0], gy=signed(peek(m, 'fGy', 4)), gv=signed(peek(m, 'fGv', 4)),
               rng=int.from_bytes(peek(m, 'fRng', 2), 'little'),
               light=int.from_bytes(peek(m, 'fLight', 2), 'little'),
               tree=[int.from_bytes(peek(m, 'fTree', 12)[3 * i:3 * i + 3], 'little') for i in range(4)],
               type1=peek(m, 'fType1')[0], type2=peek(m, 'fType2')[0],
               greet=int.from_bytes(peek(m, 'fGreetT', 2), 'little'))
    want = dict(x=md.x, left=int(md.left), zf=md.zf, phase_b=int(md.phase_b), score=md.score,
                score_max=md.score_max, accel=md.accel, gift=int(md.gift), gactive=int(md.gactive),
                gxi=md.gxi, gtype=md.gtype, gy=md.gy, gv=md.gv, rng=md.rng, light=md.light,
                tree=md.tree, type1=md.type1, type2=md.type2, greet=md.greet)
    diff = {k: (got[k], want[k]) for k in want if got[k] != want[k]}
    assert not diff, (where, diff)


def scene(m, md, dl, where):
    """Кусок списка после StartDL — как Model.words; за ним палитра игры и
    окно №154 (фаза A) или DISPLAY (фаза B)."""
    want = md.words()
    n = len(want)
    got = list(struct.unpack_from('<%dI' % n, dl, START))
    if got != want:
        i = next(k for k in range(n) if got[k] != want[k])
        raise AssertionError((where, 'word', i, 'of', n, hex(got[i]), hex(want[i]),
                              [hex(w) for w in got[max(0, i - 3):i + 4]],
                              [hex(w) for w in want[max(0, i - 3):i + 4]]))
    nxt = struct.unpack_from('<I', dl, START + 4 * n)[0]
    assert nxt == (0 if md.phase_b else 0x2a000000), (where, hex(nxt))
    tail_check(m, md, where)
    return n


def tail_check(m, md, where):
    """Хвост тайлов языка вывески в RAM_DL (finale.tile_tails, dlTail): слова
    кусков, а в словах CELL анимаций кусков этого кадра — его ячейки
    (Model.tail_cells). Ячейки кусков другого W остаются от прошлых кадров.
    В кадрах зума ещё и кусок зума этого W (finale.zoom_tail)."""
    cells = dict(md.tail_cells())
    W = finale.w_of(md.zf)

    def check(segs, live):
        lo = 4 * segs[0]['idx']
        want = bytearray(b''.join(struct.pack('<%dI' % len(s['words']), *s['words']) for s in segs))
        got = m.ram[0x300000 + lo:0x300000 + lo + len(want)]
        for s in segs:
            for off, si, gj in s['subs']:
                a = 4 * (s['idx'] + off)
                want[a - lo] = cells[a] if live(s) else got[a - lo]
        if got != want:
            k = next(k for k in range(len(want)) if got[k] != want[k])
            raise AssertionError((where, 'tail byte', lo + k, got[k], want[k]))
    check(md.tail_segs(), lambda s: s['W'] == W)
    if W not in (128, finale.W_MIN):
        check(md.zoom_segs(W), lambda s: True)


class Player:
    """Клавиши фазы B: ловить хорошие подарки, уходить от плохих; примерно
    каждый пятый подарок — наоборот (сброс счёта); иногда нажатия наугад
    (обе клавиши сразу — вправо)."""
    def __init__(self, seed):
        self.r = random.Random(seed)
        self.prev = 0
        self.was = False            # подарок падал в прошлом кадре
        self.sloppy = False

    def keys(self, md):
        k = 0
        live = md.gift and md.gactive
        if live and not self.was:
            self.sloppy = self.r.random() < 0.2
        self.was = live
        if self.r.random() < 0.03:
            k = self.r.choice((1, 2, 3))
        elif live:
            gx = round(finale.GIFT_X[md.gxi] * 4096)
            want_left = (gx < md.x) if (md.gtype >= 3) != self.sloppy else (gx >= md.x)
            if want_left != md.left:
                k = 2 if want_left else 1
        if k & self.prev:           # нажатие — только новое: через кадр
            k = 0
        self.prev = k
        return k


def finale_run(m, md, b, english, super_skin, seed, frames_a, frames_b, label, keep=None):
    """keep — [(кадр фазы B, счёт)]: с этого кадра счёт не ниже заданного
    (после сброса — снова он), чтобы проверить эффекты высоких ступеней."""
    stats = dict(catches=0, resets=0, peak_t=0, peak_words=0, max_score=0, types=set())
    m.set('language', int(english))
    m.m[sym['flags'] + 30] = 2 if super_skin else 0
    m.m[sym['flags'] + 28] = 2
    m.m[sym['flags'] + 60] = 0
    m.set('mode', 1)
    m.set('direction', 0)
    dl = m.frame()                  # OnGameFinished: №154, заливка, finStart
    assert m.val('mode') == 4 and m.val('finMode') == 2 and m.m[sym['flags'] + 60] == 1
    data = Path('Build/finale.bin').read_bytes()
    f_len, f_base = sym['FinFLen'], sym['FinFBase']
    assert m.ram[f_base:f_base + f_len] == data[:f_len], 'region F'
    assert m.ram[sym['SkinBase']:sym['SkinBase'] + len(data) - f_len] == data[f_len:], 'block R'
    # Хвост RAM_DL со звёздами театра (finale.star_plan) — с начала заливки.
    tail = struct.pack('<%dI' % len(md.port['star_tail']), *md.port['star_tail'])
    ofs = md.port['star_ofs']
    assert ofs == sym['FinStarOfs'] and ofs >= 3072, ofs
    assert m.ram[0x300000 + ofs:0x300000 + ofs + len(tail)] == tail, 'star tail'
    poke(m, 'fRng', seed.to_bytes(2, 'little'))
    md.rng = seed
    stats['peak_words'] = scene(m, md, dl, f'{label} open')
    b.measure(dl, f'{label} open', ramdl(m))
    player = Player(seed)
    for f in range(frames_a + frames_b):
        phase_b = f >= frames_a
        keys = player.keys(md) if phase_b and md.phase_b else 0
        if f == frames_a:
            keys = 16               # огонь закрывает №154
        if keep and md.phase_b:
            want = max([v for k, v in keep if f - frames_a >= k] or [0])
            if md.score < want:
                set_score(m, md, want)
        dl = m.frame(keys)
        if m.elapsed > stats['peak_t']:
            stats['peak_t'], stats['peak_at'] = m.elapsed, (f, md.zf, md.phase_b)
        if md.phase_b and md.zf >= finale.ZOOM_FRAMES:
            # После зума: W = FinWMin, тайлы — хвостами RAM_DL (tileTail).
            stats['fast_t'] = max(stats.get('fast_t', 0), m.elapsed)
        before = md.score
        md.step(press_left=bool(keys & 2) and not keys & 1, press_right=bool(keys & 1))
        if keys == 16 and not md.phase_b:
            md.begin_b()
            assert m.val('mode') == 6, (label, f, m.val('mode'))
        where = f'{label} {"B" if md.phase_b else "A"} {f}'
        same(m, md, where)
        if md.score > before:
            stats['catches'] += 1
        elif md.score < before:
            stats['resets'] += 1
        stats['max_score'] = max(stats['max_score'], md.score)
        stats['types'].add((md.type1, md.type2))
        stats['peak_words'] = max(stats['peak_words'], scene(m, md, dl, where))
        b.measure(dl, where, ramdl(m))
    return stats


def finale_test(m):
    year_test(m)
    b = Budget()
    # Первый финал — по часам сентября 2028: поздравление с 2029 годом.
    m.rtc = {8: 0x09, 9: 0x28, 11: 0x02}
    md = model(False, False, 0x1234, 2029)
    s1 = finale_run(m, md, b, False, False, 0x1234, 240, 9000, 'ru')
    print('finale ru:', s1, 'budget', b.worst, 'dl', b.maxdl, flush=True)
    # Выход I/Esc (в этом проходе ещё шаг финала): RAM_G — как при запуске,
    # заставка.
    m.frame(64)
    md.step()
    m.frame(0)
    assert m.val('mode') == 0 and m.val('finMode') == 0
    assert m.ram[:sym['VideoPages'] * 16384] == Path('Build/video.bin').read_bytes(), 'RAM_G after exit'
    # Второй финал: английский, Супер Буратино; рекорд и подарок прежние.
    md.english, md.super = True, True
    md.secs = finale.sections(md.d, True)
    md.start()
    s2 = finale_run(m, md, b, True, True, 0xbeef, 120, 4000, 'en')
    print('finale en:', s2, 'budget', b.worst, 'dl', b.maxdl, flush=True)
    assert s1['catches'] >= 20 and s1['resets'] >= 3 and s1['max_score'] >= 8001, s1
    assert len(s1['types'] | s2['types']) >= 4, (s1['types'], s2['types'])
    m.frame(64)
    md.step()
    m.frame(0)
    assert m.val('mode') == 0
    assert m.ram[:sym['VideoPages'] * 16384] == Path('Build/video.bin').read_bytes(), 'RAM_G after exit 2'
    # Эффекты высоких ступеней: счёт держится от 12800 (фейерверк), от 64000
    # (и снег 1), от 128000 (и снег 2) — в обычном облике и у Супер Буратино.
    keep = [(0, 13000), (1500, 64500), (3000, 128500)]
    peaks = [s1['peak_t'], s2['peak_t']]
    for english, sup, seed, label in ((False, False, 0x5a5a, 'ru fx'), (True, True, 0x2468, 'en fx')):
        md.english, md.super = english, sup
        md.secs = finale.sections(md.d, english)
        md.start()
        st = finale_run(m, md, b, english, sup, seed, 120, 5000, label, keep)
        print(f'finale {label}:', st, 'budget', b.worst, 'dl', b.maxdl, flush=True)
        assert st['max_score'] >= 128500, st
        peaks.append(st['peak_t'])
        m.frame(64)
        md.step()
        m.frame(0)
        assert m.val('mode') == 0
    assert max(peaks) <= CLOCKS, (peaks, CLOCKS)
    print('Finale: Z80 display lists and state match the model; budget', b.worst,
          'of 1344, max DL', b.maxdl, flush=True)


if __name__ == '__main__':
    finale_test(Machine())
