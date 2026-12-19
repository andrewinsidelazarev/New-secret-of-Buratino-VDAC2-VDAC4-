"""Pack the FM arrangements (VGM, 2 x YM2203) into the game's TSFM streams.

The arrangements are made by tools/midi_to_vgm.py and kept in assets/audio/music/tsfm;
the game plays them when it finds a ZX-MultiSound, one tick per display refresh.

Stream (Build/fmN.bin, split into 16 KB pages by assemble.py):
  0x00..0xBF  a register number; the next byte is its value, for the selected chip
  0xC0, 0xC1  select the first / the second chip
  0xD0..0xFD  end of the tick, then (token - 0xD0) more ticks without writes
  0xFE        the stream goes on at the start of the next page
  0xFF        end of the track: play it again from its first tick
A tick never crosses a page, so the player reads it without looking for the
page end. A tick with writes starts with a chip select.
"""
from pathlib import Path
import struct

FPS = 64e6 / 1344 / 806
PAGE = 16384
SELECT, END, NEXT_PAGE, LOOP = 0xC0, 0xD0, 0xFE, 0xFF
MAX_IDLE = NEXT_PAGE - 1 - END
KEY = 0x28

# The game's track numbers 0..7 (music.py keeps the same order for the AY streams).
TRACKS = ['01', '07', '05', '08', '03', '06', '10', '02']


def source(key):
    return next(Path('assets/audio/music/tsfm').glob(f'xDeviruchi-{key}_*.vgm'))


def vgm_ticks(data):
    """-> per display refresh the list of (chip, register, value)."""
    assert data[:4] == b'Vgm '
    i = 0x34 + struct.unpack_from('<I', data, 0x34)[0]
    ticks = [[]]
    samples = 0
    while True:
        c = data[i]
        if c in (0x55, 0xA5):
            ticks[-1].append((int(c == 0xA5), data[i + 1], data[i + 2]))
            i += 3
        elif c == 0x61:
            samples += struct.unpack_from('<H', data, i + 1)[0]
            i += 3
            while len(ticks) <= round(samples * FPS / 44100):
                ticks.append([])
        elif c == 0x66:
            break
        else:
            raise ValueError(f'VGM command {c:#x} at {i:#x}')
    assert not ticks[-1]
    ticks.pop()
    assert len(ticks) == round(struct.unpack_from('<I', data, 0x18)[0] * FPS / 44100)
    return ticks


def needed(ticks):
    """Drop the writes that change nothing. A key on/off always acts; the two
    halves of a pitch stay together, because the chip takes the high half only
    with the low one. The chips are independent, so a tick lists the first
    chip's writes, then the second's: one chip select each."""
    seen = {}
    out = []
    for tick in ticks:
        cur = []
        k = 0
        while k < len(tick):
            chip, reg, val = tick[k]
            if 0xA4 <= reg <= 0xA6:
                low = tick[k + 1]
                assert low[:2] == (chip, reg - 4), (tick, k)
                if seen.get((chip, reg)) != (val, low[2]):
                    seen[chip, reg] = (val, low[2])
                    cur += [tick[k], low]
                k += 2
                continue
            assert not 0xA0 <= reg <= 0xA2 and reg < SELECT, (tick, k)
            if reg == KEY or seen.get((chip, reg)) != val:
                seen[chip, reg] = val
                cur.append(tick[k])
            k += 1
        out.append([w for w in cur if w[0] == 0] + [w for w in cur if w[0] == 1])
    return out


def pack(ticks):
    """-> the stream; its length is a whole number of pages but for the last."""
    out = bytearray()
    idle = 0

    def end_tick():
        nonlocal idle
        # the end token of the last tick with writes carries the idle ticks after it
        while idle > MAX_IDLE:
            out[-1] = END + MAX_IDLE
            place(bytes([END]))             # a tick of its own, without writes
            idle -= MAX_IDLE + 1
        out[-1] = END + idle
        idle = 0

    def place(chunk):
        room = PAGE - len(out) % PAGE
        if len(chunk) + 1 > room:           # keep one byte for the page token
            out.append(NEXT_PAGE)
            out.extend(bytes(room - 1))
        out.extend(chunk)

    # The first tick always has writes (the arrangement mutes both chips there).
    assert ticks[0]
    for tick in ticks:
        if not tick:
            idle += 1
            continue
        if out:
            end_tick()
        chunk = bytearray()
        for chip in (0, 1):
            part = [(reg, val) for c, reg, val in tick if c == chip]
            if part:
                chunk.append(SELECT + chip)
                for reg, val in part:
                    chunk += bytes((reg, val))
        chunk.append(END)
        place(bytes(chunk))
    end_tick()
    place(bytes([LOOP]))
    return bytes(out)


def unpack(stream):
    """The player's view of the stream: per tick the list of (chip, register, value)."""
    ticks = []
    cur = []
    chip = None
    i = 0
    while True:
        t = stream[i]
        i += 1
        if t < SELECT:
            cur.append((chip, t, stream[i]))
            i += 1
        elif t < END:
            chip = t - SELECT
        elif t == NEXT_PAGE:
            assert not cur
            i = (i + PAGE - 1) // PAGE * PAGE
        elif t == LOOP:
            assert not cur
            return ticks
        else:
            ticks.append(cur)
            ticks.extend([] for _ in range(t - END))
            cur = []
            chip = None


def same_sound(raw, kept):
    """After every tick both chips hold the same registers and got the same key on/offs."""
    a = {}
    b = {}
    for x, y in zip(raw, kept):
        a.update(((c, r), v) for c, r, v in x)
        b.update(((c, r), v) for c, r, v in y)
        keys = lambda t: sorted((w for w in t if w[1] == KEY), key=lambda w: w[0])
        if a != b or keys(x) != keys(y):
            return False
    return len(raw) == len(kept)


def effect_channel_free(ticks):
    """Without General Sound the game plays its effects on SSG channel C of
    the first chip (tone, noise, mixer). An arrangement must leave it alone
    after muting it in the first tick."""
    return not any(chip == 0 and reg in (4, 5, 6, 7, 10) and (t or reg in (4, 5, 6) or reg == 10 and val)
                   for t, tick in enumerate(ticks) for chip, reg, val in tick)


def track(key):
    raw = vgm_ticks(source(key).read_bytes())
    ticks = needed(raw)
    assert same_sound(raw, ticks)
    assert effect_channel_free(ticks), key
    stream = pack(ticks)
    assert unpack(stream) == ticks
    return stream, ticks


def build():
    out = Path('Build')
    out.mkdir(exist_ok=True)
    for n, key in enumerate(TRACKS):
        src = source(key)
        target = out / f'fm{n}.bin'
        if not target.exists() or target.stat().st_mtime < max(src.stat().st_mtime, Path(__file__).stat().st_mtime):
            stream, ticks = track(key)
            target.write_bytes(stream)
            writes = [len(t) for t in ticks]
            print(f'{target} {len(stream):6d} B ({(len(stream) + PAGE - 1) // PAGE} pages), {len(ticks)} ticks, '
                  f'{sum(writes)} writes, at most {max(writes)} in a tick <- {src.name}', flush=True)


if __name__ == '__main__':
    build()
