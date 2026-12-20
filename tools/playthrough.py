"""The Unity route (tools/route.py) on the real Z80 update() with every enemy
active, from the title, using only Kempston masks. Where an enemy would touch
the hero, the step is replayed from a snapshot after a wait (or a step back
and a wait). The keys go to Build/route.bin for replay.py (full frames)."""
from pathlib import Path
from itertools import groupby
import json
from check import Machine, sym
import route

ACTOR_SLOTS = 10
# Contacts the route may take when no wait avoids them: police (court or the
# ban), Duremar (4/24), the dungeon threats and traps, the spirit. They move
# the hero or give 43, and the plan is made again from there. Never Karabas.
ACCEPTED = (14, 18, 20, 21, 22, 27, 29)


class Replan(Exception):
    pass


class Avoid(Exception):
    """The cell cannot be entered safely now: plan again without it."""


def hit_index(m):
    """Slot of the actor that touched the hero (hitActor holds its address)."""
    a = int.from_bytes(m.m[sym['hitActor']:sym['hitActor'] + 2], 'little')
    return (a - sym['actors']) // 12


def model_state(m):
    st = route.logic.State()
    st.item = list(m.m[sym['flags']:sym['flags'] + 64])
    st.coins = m.val('coins')
    st.intro = {t for t in range(256) if m.m[sym['introduced'] + (t >> 3)] >> (t & 7) & 1}
    return st


class Runner:
    def __init__(self, m):
        self.m = m
        self.keys = bytearray()
        # Game variables only: code and the world tables are read-only.
        lo = min(sym['held'], sym['tick'], sym['vars'])
        self.region = slice(lo, sym['rowBuf'] + 256)
        self.avoiding = True        # first try to plan around a blocked cell

    def save(self):
        # Снимок хранит и сами клавиши: после отката к раннему месту и
        # нового прохода старый снимок должен вернуть и свои клавиши.
        return bytes(self.m.m[self.region]), bytes(self.keys)

    def restore(self, snap):
        data, keys = snap
        self.m.m[self.region] = data
        self.keys = bytearray(keys)

    def step(self, k):
        self.m.step(k)
        self.keys.append(k)

    def cell(self):
        return self.m.val('street'), self.m.val('column')

    def safe(self):
        return self.m.val('mode') == 1

    def wait(self, n):
        """n frames without input; False if something touches the hero."""
        here = self.cell()
        for _ in range(n):
            self.step(0)
            if not self.safe() or self.cell() != here:
                return False
        return True

    def move(self, key, dst):
        """One cell of the plan; False on contact (snapshot to be restored)."""
        m = self.m
        start = self.cell()
        if key in (4, 8):
            if m.val('heroX') < 39:          # ReadyForVerticalMove
                for _ in range(20):
                    self.step(1)
                    if not self.safe() or self.cell() != start:
                        return False
                    if m.val('heroX') >= 39:
                        break
            for _ in range(90):
                self.step(key | 32)
                if not self.safe():
                    return False
                y = int.from_bytes(m.m[sym['heroY']:sym['heroY'] + 2], 'little', signed=True)
                if self.cell() == dst and y == 0 and m.val('direction') < 4:
                    return True
                if self.cell() not in (start, dst):
                    return False
            return False
        for _ in range(60):
            self.step(key | 32)
            if not self.safe() or self.cell() not in (start, dst):
                return False
            if self.cell() == dst:
                lo = m.val('heroX')
                if key == 1 and lo >= 116 or key == 2 and lo <= 140:
                    return True
                if m.val('direction') == 0:
                    return True             # a wall ahead: stop where it lets
        return False

    def careful(self, key, dst, back):
        """Move with retries: wait 0..W frames first; if waiting is not safe,
        step back one cell, wait there and come again."""
        origin = self.save()
        for w in range(0, 240, 3):
            self.restore(origin)
            if self.wait(w) and self.move(key, dst):
                return True
        if back:
            bkey, bcell = back
            for w in range(0, 240, 4):
                self.restore(origin)
                if self.move(bkey, bcell) and self.wait(w) and self.move(key, dst):
                    return True
        self.restore(origin)
        return False

    def accept(self, key, dst):
        """Take the first contact on the way if it is one of ACCEPTED."""
        m = self.m
        A = sym['actors']
        origin = self.save()
        for w in range(0, 240, 3):
            self.restore(origin)
            if not self.wait(w):
                continue
            kinds = bytes(m.m[A + 2:A + ACTOR_SLOTS * 12:12])
            if self.move(key, dst):
                return                      # passed after all
            for _ in range(3):
                if m.val('mode') != 1:
                    break
                kinds = bytes(m.m[A + 2:A + ACTOR_SLOTS * 12:12])
                self.step(0)
            if m.val('mode') == 2 and kinds[hit_index(m)] in ACCEPTED:
                print('contact', kinds[hit_index(m)], self.cell(), flush=True)
                while m.val('mode') == 2:
                    self.step(0)
                    self.step(16)
                assert m.val('mode') == 1
                raise Replan
        self.restore(origin)
        raise RuntimeError(('blocked', self.cell(), key, dst, len(self.keys)))

    def caught(self, dst):
        """Plan key 0: walk into the theatre guard and let the police take
        the hero away (to dst), then read the message to the end."""
        m = self.m
        A = sym['actors']
        for _ in range(1200):
            if m.val('mode') != 1:
                break
            guards = [int.from_bytes(m.m[A + i * 12:A + i * 12 + 2], 'little')
                      for i in range(ACTOR_SLOTS) if m.m[A + i * 12 + 2] == 14]
            pixel = int.from_bytes(m.m[sym['pixel']:sym['pixel'] + 2], 'little')
            near = min(guards, key=lambda x: abs(x - pixel)) if guards else pixel
            self.step(1 if near > pixel else 2 if near < pixel else 0)
        assert m.val('mode') == 2, ('not caught', self.cell())
        print('caught', self.cell(), flush=True)
        while m.val('mode') == 2:
            self.step(0)
            self.step(16)
        assert m.val('mode') == 1 and self.cell() == dst, (self.cell(), dst)

    def walk(self, steps):
        """Walk the plan's cells. When a cell cannot be entered safely, go
        back up to 6 cells along the way, wait there and walk again."""
        snaps = []
        i = 0
        while i < len(steps):
            key, dst = steps[i]
            if key == 0:
                snaps[i:] = [self.save()]
                self.caught(dst)
                i += 1
                continue
            snaps[i:] = [self.save()]
            if self.careful(key, dst, None):
                i += 1
                continue
            done = False
            for back in range(1, min(6, i) + 1):
                for w in range(0, 300, 6):
                    self.restore(snaps[i - back])
                    if not self.wait(w):
                        continue
                    # Снимки шагов заново: старые сняты при других клавишах,
                    # и откат к ним разошёлся бы с записью клавиш.
                    fresh = []
                    for k in range(i - back, i + 1):
                        fresh.append(self.save())
                        if not self.move(*steps[k]):
                            break
                    else:
                        snaps[i - back:] = fresh
                        done = True
                        break
                if done:
                    break
            if done:
                i += 1
                continue
            self.restore(snaps[i])
            if self.avoiding:
                raise Avoid(dst)
            self.accept(key, dst)           # passes, or raises Replan
            i += 1

    def pages(self, label):
        m = self.m
        start = bytes(m.m[sym['msgStart']:sym['msgStart'] + 2])
        n = 0
        while m.val('mode') in (2, 4) and bytes(m.m[sym['msgStart']:sym['msgStart'] + 2]) == start:
            self.step(0)
            self.step(16)
            n += 1
            assert n <= 20, label

    def chain(self, log, label):
        m = self.m
        for ev in log:
            if ev[0] == 'bag':
                assert m.val('mode') == 3, (label, ev)
                while m.val('item') != ev[2]:
                    self.step(0)
                    self.step(1)
                self.step(0)
                self.step(16)
            else:
                self.pages((label, ev))

    def meet(self, kind, label):
        """Walk into the actor (Alice or a policeman); if anything else
        touches the hero first, start again from the snapshot after a wait."""
        m = self.m
        A = sym['actors']
        origin = self.save()
        for w in range(0, 600, 5):
            self.restore(origin)
            if not self.wait(w):
                continue
            for _ in range(900):
                kinds = bytes(m.m[A + 2:A + ACTOR_SLOTS * 12:12])
                xs = [int.from_bytes(m.m[A + i * 12:A + i * 12 + 2], 'little')
                      for i in range(ACTOR_SLOTS) if kinds[i] == kind]
                if not xs:
                    break
                px = int.from_bytes(m.m[sym['pixel']:sym['pixel'] + 2], 'little')
                d = min(((x - px) % 4096 for x in xs), key=lambda d: min(d, 4096 - d))
                self.step(1 if d < 2048 else 2)
                if m.val('mode') != 1:
                    break
            if m.val('mode') == 2 and kinds[hit_index(m)] == kind:
                return True
        raise RuntimeError(('cannot meet', label, self.cell()))


def actions(r):
    """The plan, made again after every accepted contact or blocked cell.
    A blocked cell is avoided until the next chain; if no plan goes around
    it, the next walk may take the contact instead."""
    st, node, avoid = None, None, set()
    memo = {'seen': set(), 'had': set(), 'used': set()}

    def remember():
        now = model_state(r.m)
        memo['seen'].add(route.sig(now))
        memo['had'].update(n for n in range(45) if now.H(n))
        memo['used'].update(n for n in range(45) if now.U(n))

    remember()
    while True:
        try:
            for action in route.plan(st, node, avoid, memo):
                if action[0] == 'fire':
                    avoid = set()
                yield action
                if action[0] != 'walk':
                    remember()      # the action is done: it really happened
            return
        except Avoid as e:
            avoid.add(e.args[0])
            print('avoid', e.args[0], 'from', r.cell(), flush=True)
            r.avoiding = True
        except Replan:
            avoid = set()
            r.avoiding = True
            remember()
        except ValueError:          # stuck: no way around the blocked cells
            print('no way around', sorted(avoid), flush=True)
            if not avoid:
                raise
            avoid = set()
            r.avoiding = False
        st = model_state(r.m)
        c = r.cell()
        node = (*c, c[1], False)


def search(m):
    r = Runner(m)
    for k in (0, 16, 0, 64):
        r.step(k)
    assert m.val('mode') == 1
    plan = actions(r)
    action = next(plan, None)
    while action:
        try:
            if do(r, action):
                break
            action = next(plan, None)
        except (Replan, Avoid) as e:
            action = plan.throw(e)
    assert m.val('mode') == 4 and m.m[sym['flags'] + 60] == 1
    return bytes(r.keys)


def do(r, action):
    """One action of the plan; True at the end of the game."""
    m = r.m
    if action[0] == 'walk':
        r.walk(action[1])
    elif action[0] == 'fire':
        _, ct, steps, log, st = action
        r.step(0)
        r.step(16)
        assert m.val('chainTile') == ct, (ct, m.val('chainTile'), r.cell())
        r.chain(log, ct)
        assert m.val('mode') == 1 and list(m.m[sym['flags']:sym['flags'] + 45]) == st.item[:45], (ct, r.cell())
    else:
        _, name, street, x, log, st = action
        r.meet(9 if name == 'fox' else 14, name)
        if name == 'cop':
            # 143, then OnGameFinished: 154 and the end of the game.
            r.pages('143')
            r.step(0)
            return True
        r.chain(log, name)
    print(action[0], r.cell(), 'updates', len(r.keys), flush=True)
    return False


def replay(keys):
    m = Machine()
    for k in keys:
        m.step(k)
    assert m.val('mode') == 4 and m.m[sym['flags'] + 60] == 1, (m.val('mode'), m.val('street'))
    print('Kempston replay OK', len(keys), 'updates')
    Path('Build/route.bin').write_bytes(keys)
    path = [(key, len(list(g))) for key, g in groupby(keys)]
    Path('Build/route.json').write_text(json.dumps(path))


if __name__ == '__main__':
    replay(search(Machine()))
