"""Модель игры по правилам Unity для тестов: ходьба по флагам тайлов, огонь,
цепочки шагов, сумка, контакты с Лисой и полицией. Ищет прохождение
(план) и даёт verify.py ожидаемое состояние после каждого действия.

Всё берётся из tools/logic.py — тех же таблиц, из которых story.py делает
данные для src/logic.asm. Поэтому прогон плана в эмуляторе проверяет и
Z80-код движка, и то, что игра по этим правилам проходима.

Как в Unity (ItemLogic.md):
  * влево-вправо можно, если у тайла нижнего ряда, куда заходит точка
    в полтайла впереди героя, есть H;
  * вверх — у тайла под героем и над ним есть U; вниз — у тайла под героем
    есть D; на середине лестницы портал (@) меняет слой, иначе ряд ± 1;
    при смене ряда снимаются отметки «использован» у 32, 33, 42;
  * тайлы улицы пересчитываются при входе на неё и после каждой цепочки
    (замены, зима, темнота — State.row), зона темноты берётся по столбцу
    героя в этот момент;
  * огонь: ряды 3, 2, 1, 0, сдвиги 0, -1, +1 — первая непустая цепочка,
    иначе сумка с «верным» NONE.
"""
from pathlib import Path
from collections import deque
import copy
import logic
import story
from logic import State, CLICK, TILE_FLAGS, FH, FD, FU, FP, zone

MAPS = Path('assets/maps/BU2_L0.bin').read_bytes() + Path('assets/maps/BU2_L1.bin').read_bytes()
START = (31, 18)            # новая игра: слой 1, ряд 15, X = 18,0
OFFSETS = (0, -1, 1)
STEP_BAG = (3, 4, 5)


def build_chain(st, tile, street, col):
    """OnClickNearObject: (тайл шагов, [(тип, предмет, реплика, звук)])."""
    tree = CLICK.get(tile)
    if tree is None or tile == 0:
        return tile, []
    chain_tile = tile
    steps = []

    def run(nodes):
        nonlocal chain_tile
        for node in nodes:
            if node[0] == 'if':
                run(node[2] if st.test(node[1], street, col) else node[3])
            elif node[0] == 'tile':
                chain_tile = node[1]
            else:
                t, item, msg, snd = logic.step_fields(node)
                if t == 7 and chain_tile in st.intro:
                    continue
                steps.append((t, item, msg, logic.SFX[snd]))
    run(tree)
    return chain_tile, steps


def fire(st, cells, street, col):
    """Цепочка, которую запустит огонь в столбце col."""
    for r in (3, 2, 1, 0):
        for d in OFFSETS:
            ct, steps = build_chain(st, cells[r * 64 + (col + d) % 64], street, col)
            if steps:
                return ct, steps
    return 255, [(3, 0, 0, 0)]


def bag_list(st):
    return [0] + [n for n in range(45) if st.I(n)]


def run_chain(st, ct, steps, pick=None):
    """Выполнить цепочку. pick(bag, item) — что выбрать в сумке (по умолчанию
    верный предмет, если он есть, иначе NONE). Возвращает (новое состояние,
    журнал): ('msg', n), ('bag', список, выбор), ('empty',)."""
    st = copy.deepcopy(st)
    log = []
    for t, item, msg, snd in steps:
        if t in STEP_BAG:
            bag = bag_list(st)
            if len(bag) < 2:
                log.append(('empty',))
                break
            choice = pick(bag, item) if pick else (item if item and item in bag else 0)
            log.append(('bag', bag, choice))
            if choice == 0 or choice != item:
                break               # отказ или неверный предмет (в плане не бывает)
            if t == 3:
                st.use(item)
            elif t == 5:
                st.clear(item)
            continue
        if t == 0:
            st.pick(item)
        elif t == 1:
            st.pick(item)
            st.use(item)
        elif t == 2:
            st.use(item)
        elif t == 6:
            st.clear(item)
        elif t == 7:
            st.intro.add(ct)
        elif t == 10 and item == 1:
            for _ in range(3):
                st.pick(4)
        if msg:
            log.append(('msg', msg))
    return st, log


def sig(st):
    return tuple(st.item[:45]), st.coins, frozenset(st.intro)


def forgotten(st):
    st = copy.deepcopy(st)
    st.forget_on_row()
    return st


def _cond(test, v):
    # Как testCond в actors.asm: бит 0 — в сумке (I), бит 1 — использован (U).
    return {0: True, 1: v != 0, 2: v & 1 != 0, 3: v & 2 != 0,
            4: v == 0, 5: v & 1 == 0, 6: v & 2 == 0}[test]


# Противники, мимо которых пройти нельзя (не принятые в прохождении): Карабас
# (9 — конец игры), Лиса (9) и охрана театра (14 на улице 31).
WALL_KINDS = {9, 12, 14}


def guards(st):
    """Сценарные противники с областью патруля, которые сейчас есть (34831):
    {улица: [(левая граница, правая, начальный X), ...]} в тайлах. Улица
    одномерна: пройти сквозь патрульного нельзя, касание — при |dx| < 1."""
    out = {}
    for r in story.spawn_records():
        street, kind = r[0], r[1]
        lo, hi = r[7] | r[8] << 8, r[9] | r[10] << 8
        if kind not in WALL_KINDS or lo == story.NO_AREA or street == 12:
            continue
        if not all(_cond(t, st.item[n]) for n, t in ((r[11], r[12]), (r[13], r[14]))):
            continue
        x0 = (r[2] | r[3] << 8) / 64
        out.setdefault(street, []).append((lo / 64, hi / 64, x0))
    return out


def _fits(col, sides, areas):
    """Можно ли (хотя бы на время) стоять в столбце col, оставаясь с этих
    сторон от патрульных: слева (1) — центр не дальше hi − 1, справа (2) —
    не ближе lo + 1. Патрульный ходит по всей области, поэтому стоять там
    можно, пока он у дальнего края, — этого хватает, чтобы подняться по
    лестнице или поговорить."""
    x = col + 0.5
    return all(x <= hi - 1 if side == 1 else x >= lo + 1
               for side, (lo, hi, x0) in zip(sides, areas))


def _entries(col, areas):
    """Стороны после входа на улицу в столбец col (лестница, дверь, перенос).
    Противники при каждом входе создаются заново в начальных X, поэтому
    сторона определена: слева от X — 1, справа — 2. Ближе 1 тайла к X —
    касание сразу, войти нельзя. Выход: список из одного кортежа или пустой."""
    x = col + 0.5
    if any(abs(x - x0) < 1 for lo, hi, x0 in areas):
        return []
    return [tuple(1 if x < x0 else 2 for lo, hi, x0 in areas)]


def _anywhere(col, areas):
    """Стороны в начале поиска: герой уже на улице, патрульные где-то в своих
    областях. Годится любая сторона, с которой там можно стоять."""
    out = [()]
    for lo, hi, x0 in areas:
        x = col + 0.5
        opts = [s for s, ok in ((1, x <= hi - 1), (2, x >= lo + 1)) if ok]
        out = [o + (s,) for o in out for s in opts]
    return out


class World:
    """Ходьба при неизменном состоянии сюжета (между цепочками)."""

    def __init__(self, st, avoid=()):
        self.st = st
        self.avoid = set(avoid)     # клетки (улица, столбец), куда не ходить
        self.walls = guards(st)
        self.fg = forgotten(st)
        self.cache = {}

    def cells(self, street, col, fg):
        dark = zone(street, col) == 3
        key = (street, dark, fg)
        if key not in self.cache:
            self.cache[key] = (self.fg if fg else self.st).row(MAPS, street, col)
        return self.cache[key]

    def near_guard(self, cells, street, col):
        """Можно ли по улице дойти от col до области патрульного."""
        areas = self.walls.get(street, ())
        for d in (1, -1):
            c = col
            for _ in range(64):
                if any(lo - 1 < c + 0.5 < hi + 1 for lo, hi, x0 in areas):
                    return True
                c = (c + d) % 64
                if not TILE_FLAGS[cells[192 + c]] & FH:
                    break
        return False

    def moves(self, node):
        """node = (улица, столбец, столбец входа, fg). Выдаёт (клавиша, node).
        Клавиша 0 — дать себя поймать охране театра (улица 31): с повесткой
        полиция отводит к суду, 14/50, с ордером — №139 и на 1/37. Иногда
        это единственный выход: после выкупа охрана запирает героя у щита."""
        street, col, entry, fg = node
        cells = self.cells(street, entry, fg)
        if street == 31 and self.st.item[17] & 1 and self.near_guard(cells, street, col):
            yield 0, ((14, 50, 50, True) if self.st.item[26] & 1 else (1, 37, 37, True))
        for key, d in ((1, 1), (2, -1)):
            c = (col + d) % 64
            if TILE_FLAGS[cells[192 + c]] & FH:
                yield key, (street, c, entry, fg)
        foot, head = TILE_FLAGS[cells[192 + col]], TILE_FLAGS[cells[128 + col]]
        if foot & FU and head & FU:
            s = street ^ 16 if head & FP else (street & 16) | ((street - 1) & 15)
            yield 8, (s, col, col, True)
        if foot & FD:
            s = street ^ 16 if foot & FP else (street & 16) | ((street + 1) & 15)
            yield 4, (s, col, col, True)

    def bfs(self, start):
        """Поиск в ширину. Состояние — узел и стороны героя относительно
        патрульных улицы (guards); погоню с повесткой (улицы 7–11, 15) не
        учитываем: её контакт в Unity отводит героя к суду, 14/50, — обычный
        ход сюжета. Выход: (дерево Tree, порядок узлов)."""
        parent = {}
        tree = Tree(parent)
        order = [start]
        q = deque()
        for sides in _anywhere(start[1], self.walls.get(start[0], ())) or [()]:
            parent[(start, sides)] = None
            q.append((start, sides))
            tree.setdefault(start, (start, sides))
        while q:
            u, sides = q.popleft()
            for key, v in self.moves(u):
                if v[:2] in self.avoid:
                    continue
                areas = self.walls.get(v[0], ())
                if key in (1, 2) and v[0] == u[0]:
                    nexts = [sides] if _fits(v[1], sides, areas) else []
                else:
                    nexts = _entries(v[1], areas)
                for s2 in nexts:
                    x = (v, s2)
                    if x in parent:
                        continue
                    parent[x] = ((u, sides), key)
                    q.append(x)
                    if v not in tree:
                        order.append(v)
                        tree[v] = x     # состояние, которым узел найден
        return tree, order


class Tree(dict):
    """Результат World.bfs: узел → состояние (узел, сторона), которым он
    найден; parent — предок каждого состояния и клавиша шага к нему."""

    def __init__(self, parent):
        super().__init__()
        self.parent = parent


def path_to(seen, node):
    """[(клавиша, клетка (улица, столбец) после шага)] от начала BFS до node."""
    steps = []
    x = seen[node]
    while seen.parent[x]:
        prev, key = seen.parent[x]
        steps.append((key, x[0][:2]))
        x = prev
    return steps[::-1]


def gains(ever, a, b):
    """Новое в состоянии b: предмет, которого ещё ни разу не было, впервые
    использован, осмотрен новый тайл, прибавилось монет. ever — (множество
    бывших H, множество бывших U); None — сравнивать только с a."""
    had, used = ever if ever else ({n for n in range(45) if a.H(n)}, {n for n in range(45) if a.U(n)})
    return (any(b.H(n) and n not in had or b.U(n) and n not in used for n in range(45))
            or b.intro - a.intro or b.coins > a.coins)


# Контакты с персонажами, нужные для прохождения: (условие, улица, X тайла,
# реакция). Лиса — 34831/react .fox, полиция с Ордером с печатью — .cop.
def actor_events(st):
    if st.I(15) and 191 in st.intro and not st.U(15):
        s2 = copy.deepcopy(st)
        s2.item[15] = 2
        yield 'fox', 28, 12, s2, [('msg', 142)]
    if st.I(28) and not st.I(17):
        s2 = copy.deepcopy(st)
        s2.item[28] = 2
        yield 'cop', 31, 16, s2, [('msg', 143), ('msg', 154)]


def _hu(st):
    return {n for n in range(45) if st.H(n)}, {n for n in range(45) if st.U(n)}


def _candidates(st, node, avoid, seen, had, used, k=3):
    """Варианты следующего действия по порядку предпочтения (считаются по
    мере надобности): ближайшие цепочки, дающие то, чего ещё не было за
    игру, потом любое новое состояние, в конце встречи с героями. Действие,
    после которого появляется новая охрана (с инструкцией Карабас встаёт на
    улице 0), идёт после остальных того же уровня: охрана может отрезать то,
    что ещё нужно. Выход: (дерево путей, генератор вариантов)."""
    w = World(st, avoid)
    tree, order = w.bfs(node)

    def gen():
        walls = w.walls
        sigs = set()
        for ever in ((had, used), None):
            found, later = 0, []
            for n in order:
                street, col, entry, fg = n
                cur = w.fg if fg else w.st
                ct, steps = fire(cur, w.cells(street, entry, fg), street, col)
                s2, log = run_chain(cur, ct, steps)
                g = sig(s2)
                if g in seen or g in sigs or not gains(ever, cur, s2):
                    continue
                sigs.add(g)
                g2 = guards(s2)
                c = ('fire', n, ct, steps, log, s2)
                if any(a not in walls.get(q, ()) for q in g2 for a in g2[q]):
                    if len(later) < k:
                        later.append(c)
                    continue
                yield c
                found += 1
                if found >= k:
                    break
            yield from later
        for name, street, x, s2, log in actor_events(st):
            cands = [n for n in order if n[0] == street]
            if cands:
                yield ('actor', min(cands, key=lambda n: abs(n[1] - x)), name, street, x, log, s2)

    return tree, gen()


def plan(st=None, node=None, avoid=(), memo=None, limit=400):
    """Поиск с возвратом: на каждом шаге — ближайшее действие, которое даёт
    что-то новое (_candidates); если дальше тупик (например, охрана
    отрезала нужное место), пробуется следующий вариант. Возвращает список:
      ('walk', [(клавиша, (улица, столбец))], (улица, столбец))
      ('fire', тайл шагов, шаги, журнал, состояние после)
      ('actor', имя, улица, X, журнал, состояние после)
    st, node — откуда начать (по умолчанию новая игра); node = (улица,
    столбец, столбец входа на улицу, были ли смены ряда после цепочки);
    avoid — клетки, куда не ходить до первой цепочки (там стражи);
    memo — что уже было в игре на самом деле (ключи seen, had, used):
    новый план не повторяет пройденное."""
    import sys
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 4000))
    st = st or State()
    node = node or (*START, START[1], False)
    memo = memo or {}
    h, u = _hu(st)
    visited = set()

    def dfs(st, node, avoid, seen, had, used, depth):
        key = (sig(st), node[:2])
        if depth > limit or key in visited:
            return None
        visited.add(key)
        tree, cands = _candidates(st, node, avoid, seen, had, used)
        for c in cands:
            n = c[1]
            walk = ('walk', path_to(tree, n), n[:2])
            node2 = (n[0], n[1], n[1], False)   # тайлы пересчитаны в столбце героя
            if c[0] == 'fire':
                _, n, ct, steps, log, s2 = c
                act = ('fire', ct, steps, log, s2)
            else:
                _, n, name, street, x, log, s2 = c
                act = ('actor', name, street, x, log, s2)
                if name == 'cop':
                    return [walk, act]
            h2, u2 = _hu(s2)
            rest = dfs(s2, node2, (), seen | {sig(s2)}, had | h2, used | u2, depth + 1)
            if rest is not None:
                return [walk, act] + rest
        return None

    out = dfs(st, node, avoid, set(memo.get('seen', ())) | {sig(st)},
              set(memo.get('had', ())) | h, set(memo.get('used', ())) | u, 0)
    if out is None:
        raise ValueError(('stuck', node, sorted(h), sorted(st.intro)))
    return out


if __name__ == '__main__':
    actions = plan()
    walk = sum(len(a[1]) for a in actions if a[0] == 'walk')
    for a in actions:
        if a[0] == 'fire':
            st = a[4]
            print('fire', a[1], [s[:2] for s in a[2]], [e for e in a[3] if e[0] != 'msg'],
                  'H', [n for n in range(45) if st.H(n)])
        elif a[0] == 'actor':
            print('actor', a[1], a[2])
        else:
            print('walk', len(a[1]), '->', a[2])
    print(len(actions), 'actions,', walk, 'steps')
