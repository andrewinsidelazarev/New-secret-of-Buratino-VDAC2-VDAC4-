"""FT812 assets, display-list fragments and CPU-side sprite descriptors."""
from pathlib import Path
import struct
from PIL import Image, ImageOps
import numpy as np
import story


def load(group, name):
    return Image.open(Path("assets", group, name + ".png")).convert("RGBA")


def cell(sheet, n, w):
    cols = sheet.width // w
    x, y = (n % cols) * w, (n // cols) * w
    return sheet.crop((x, y, x + w, y + w))


def words(*v):
    return struct.pack('<' + 'I' * len(v), *v)


def vertex(x, y):
    return 0x40000000 | ((x * 2 & 32767) << 15) | (y * 2 & 32767)


def size(w, h):
    return physical_size(2*w,2*h)


def scale(n):
    return words(0x15000000 | n, 0x19000000 | n)


def bitmap(addr, w, h, fmt=15):
    return words(0x01000000 | addr, 0x07000000 | fmt << 19 | w << 9 | h)


def common():
    # Общее начало каждого списка: чёрный фон, CLEAR, целые координаты,
    # основная палитра, BITMAP_LAYOUT_H(0), BEGIN(BITMAPS).
    # BITMAP_LAYOUT_H (0x28) — старшие биты длины строки и высоты картинки:
    # биты 3..2 — длина строки (по 1024 байта), 1..0 — высота (по 512 строк).
    # У игры все картинки меньше (bitmap выше), поэтому здесь 0. Убирать команду
    # нельзя: FT812 хранит эти биты в указателе картинки и новым списком не
    # сбрасывает. С оставшимся от кого-то 0x28000004 строка заставки для
    # чипа длиной 1280 байт вместо 256, и видна только каждая пятая строка.
    # Подробно — src/render.asm, «Что FT812 помнит между списками».
    return words(0x02000000, 0x26000007, 0x27000000, 0x2a000000, 0x28000000, 0x1f000001)


def title_art():
    # The Android title occupies 99.52% of the field. The source art
    # consists entirely of exact 2x2 repeats.
    raw=np.asarray(load('titles','buxtitle02'))[:,:,:3]
    assert np.array_equal(raw,raw[::2,::2].repeat(2,0).repeat(2,1))
    return raw[::2,::2]

def physical_size(w,h):
    return words(0x29000000|(w>>9)<<2|(h>>9),0x08000000|((w&511)<<9)|(h&511))

def title_spans(n):
    # Split only where one source pixel occupies 3 instead of 4 screen
    # pixels. The exact centred nearest sampling is attainable with A=E=64.
    target=np.floor(((np.arange(4*n)+.5-2*n)/.9952+2*n)/4).astype(int)
    edges=np.where(np.diff(target))[0]+1
    cuts=[0]+list(np.where(np.diff(edges)!=4)[0]+1)+[len(edges)-1]
    result=[]
    for i,j in zip(cuts,cuts[1:]):
        x=int(edges[i])
        width=int(edges[j])-x
        assert np.array_equal(target[x:x+width],np.arange(width)//4+i)
        result.append((x,width,int(i)*256))
    return result

def panel_art():
    # Sample the original 512x128 panel at the physical pixel centres once.
    # Clamp at the four outer edges, as the mobile renderer does.
    a=np.asarray(load('hud','buxhud02'))[:,:,:3].astype(np.uint16)
    for axis in (0,1):
        a=a.repeat(2,axis)
        idx=np.arange(len(a) if axis==0 else a.shape[1])
        other=np.clip(idx+2*(idx%2)-1,0,len(idx)-1)
        a=a*3+np.take(a,other,axis=axis)
    return ((a+8)//16).astype(np.uint8)

def rgb565(pic):
    r,g,b=np.moveaxis(pic[:,:,:3].astype(np.uint32),2,0)
    return (((r*31+127)//255)<<11 | ((g*63+127)//255)<<5 | ((b*31+127)//255)).astype('<u2')

def quantize_ny(pixels, k=255, rounds=24):
    """k-means (k-means++ по весу) в пространстве цвета, умноженного на
    альфу: так ошибка соответствует тому, что видно поверх фона. Вход —
    массив 4444 (N,4) со значениями 0..15, альфа > 0. Выход: палитра (k,4)
    и номер цвета палитры для каждой точки."""
    u, inv, cnt = np.unique(pixels, axis=0, return_inverse=True, return_counts=True)
    X = np.c_[u[:, :3] * u[:, 3:4] / 15.0, u[:, 3] * 4.0]
    rng = np.random.default_rng(1)
    k = min(k, len(u))
    C = [X[np.argmax(cnt)]]
    d = ((X - C[0]) ** 2).sum(1)
    for _ in range(1, k):
        C.append(X[rng.choice(len(X), p=d * cnt / (d * cnt).sum())])
        d = np.minimum(d, ((X - C[-1]) ** 2).sum(1))
    C = np.array(C)
    for _ in range(rounds):
        lab = ((X[:, None] - C[None]) ** 2).sum(-1).argmin(1)
        for j in range(k):
            m = lab == j
            if m.any():
                C[j] = (X[m] * cnt[m, None]).sum(0) / cnt[m].sum()
    lab = ((X[:, None] - C[None]) ** 2).sum(-1).argmin(1)
    a = np.clip(np.rint(C[:, 3] / 4), 1, 15)
    rgb = np.clip(np.rint(C[:, :3] * 15 / a[:, None]), 0, 15)
    return np.c_[rgb, a].astype(int), lab[inv.ravel()]


def build_skins(base, colors):
    """Зимние и новогодние спрайты для блока R (src/skin.asm). Возвращает
    байты для RAM_G с адреса base и фрагменты списка для страницы кода."""
    import skins
    ram = bytearray()
    frag = {}
    # Зима: 48 ячеек 32x40 (спрайт 64x80 с удвоенными точками), формат 15
    # (4444), общая палитра игры. Рисуются VERTEX2II с номером ячейки.
    for i in range(48):
        im = skins.winter_sprite(i).copy()
        im[im[:, :, 3] == 0] = 0
        r, g, b, a = (np.moveaxis(im, 2, 0).astype(np.uint16) + 8) // 17
        packed = a << 12 | r << 8 | g << 4 | b
        ids = {int(c): colors.setdefault((15, int(c)), len(colors)) for c in np.unique(packed)}
        ram.extend(bytes(ids[int(c)] for c in packed.ravel()))
    assert len(ram) == 48 * 1280
    frag['WinterSetDL'] = (bitmap(base, 32, 40, 15) + physical_size(128, 160) + scale(64))
    # Новый год: 43 спрайта 64x64, точка спрайта = логическая точка (масштаб
    # 2), обрезаны по видимой части после перевода альфы в 4 бита. Четыре
    # палитры 4444 на группы спрайтов (номер 0 — прозрачный).
    used = skins.NY_USED
    q = {v: (skins.newyear_sprite(v).astype(int) + 8) // 17 for v in used}
    feat = {v: (q[v][..., 0] * q[v][..., 3]).sum() - (q[v][..., 2] * q[v][..., 3]).sum() for v in used}
    order = sorted(used, key=lambda v: feat[v])
    groups = [order[i::4] for i in range(4)]
    group_of = {v: gi for gi, g in enumerate(groups) for v in g}
    ram.extend(bytes(-len(ram) % 4))
    pal_at = []
    lut = {}
    for gi, g in enumerate(groups):
        px = np.concatenate([q[v].reshape(-1, 4) for v in g])
        px = px[px[:, 3] > 0]
        pal, lab = quantize_ny(px)
        pal_at.append(base + len(ram))
        entries = [0] + [int(a) << 12 | int(r) << 8 | int(gg) << 4 | int(b) for r, gg, b, a in pal]
        ram.extend(struct.pack('<256H', *(entries + [0] * (256 - len(entries)))))
        keys = [tuple(c) for c in px]
        for key, l in zip(keys, lab):
            lut[(gi, key)] = l + 1
    desc = bytearray()
    offx = bytearray(47)
    offy = bytearray(47)
    for v in range(47):
        if v not in q:
            continue
        a = q[v]
        ys, xs = np.nonzero(a[:, :, 3] > 0)
        x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
        w, h = int(x1 - x0), int(y1 - y0)
        gi = group_of[v]
        addr = base + len(ram)
        for y in range(y0, y1):
            for x in range(x0, x1):
                c = a[y, x]
                ram.append(lut[(gi, tuple(c))] if c[3] > 0 else 0)
        offx[v], offy[v] = int(x0), int(y0)
        frag.setdefault('_desc', {})[v] = words(0x2a000000 | pal_at[gi], 0x01000000 | addr,
                                              0x07000000 | 15 << 19 | w << 9 | h,
                                              0x08000000 | (2 * w) << 9 | 2 * h)
    d = frag.pop('_desc')
    frag['NyDescDL'] = b''.join(d.get(v, d[used[0]]) for v in range(47))
    frag['NyOffX'] = bytes(offx)
    frag['NyOffY'] = bytes(offy)
    frag['NySetDL'] = words(0x29000000) + scale(128)
    # Снег (src/snow.asm): 19 ячеек 14x14 (skins.SNOW_CELLS), формат 15,
    # общая палитра игры: белый с красным 14/15 (средний startColor 0,962)
    # и альфой 1..15 — по 4x4 отсчёта на точку (src/skin.asm, winterPass).
    ram.extend(bytes(-len(ram) % 4))
    cells = base + len(ram)
    for sprite, sz, angle in skins.SNOW_CELLS:
        a = np.rint(skins.snow_cell(sprite, sz, angle) * skins.SNOW_ALPHA * 15).astype(int)
        for v in a.ravel():
            ram.append(colors.setdefault((15, int(v) << 12 | 0xeff), len(colors)) if v else 0)
    n = skins.SNOW_CELL
    frag['SnowSetDL'] = (bitmap(cells, n, n, 15) + physical_size(2 * n, 2 * n) + scale(128))
    return ram, frag


def build():
    ram = bytearray(2048)
    colors = {(15,0): 0}
    fragments = {}
    textures = {}

    # fence: ниже этого адреса новые картинки не делят нули с соседями
    # (область школы подкачивается целиком, src/upload.asm).
    fence = [2048]
    def alloc(im, shrink=True, force_scale=None, opaque=False, share=True):
        # Store repeated 2x2 pixels once. Never reduce fine lettering or thin outlines.
        im = np.asarray(im).copy()
        im[im[:, :, 3] == 0] = 0
        n = 128 if force_scale is None else force_scale
        if shrink and force_scale is None and im.shape[0] % 2 == 0 and im.shape[1] % 2 == 0:
            if np.array_equal(im[::2, ::2].repeat(2, 0).repeat(2, 1), im):
                im = im[::2, ::2]
                n = 64
        opaque=opaque and im[:,:,3].min()==255
        if opaque:
            packed=rgb565(im)
        else:
            r, g, b, a = (np.moveaxis(im, 2, 0).astype(np.uint16) + 8) // 17
            packed = a << 12 | r << 8 | g << 4 | b
        table, ind = np.unique(packed, return_inverse=True)
        fmt=14 if opaque else 15
        ids = np.array([colors.setdefault((fmt,int(c)), len(colors)) for c in table], dtype=np.uint8)
        content = ids[ind].tobytes()
        addr = textures.get(content) if share else None
        if addr is None:
            # RAM_G is byte-addressable. Share consecutive transparent margins.
            tail=len(ram)-len(ram.rstrip(b'\0'))
            head=len(content)-len(content.lstrip(b'\0'))
            shared=min(head,tail,len(ram)-fence[0]) if share else 0
            addr = len(ram)-shared
            textures[content] = addr
            ram.extend(content[shared:])
        return bitmap(addr, im.shape[1], im.shape[0],14 if opaque else 15) + scale(n)

    def fixed(pic, shrink=True, share=True):
        return alloc(pic, shrink=shrink, share=share) + size(*pic.size) + words(0x06000000)

    # Separate RGB565 palettes for the two fixed screens. No shared
    # transfer or page replacement is needed at scene transitions.
    def indexed(art,where):
        im=Image.fromarray(art).quantize(256,dither=Image.Dither.NONE)
        palette=np.array(im.getpalette(),dtype=np.uint8).reshape(1,-1,3)
        raw=rgb565(palette).tobytes()
        ram[where:where+len(raw)]=raw
        return np.asarray(im)

    title=indexed(title_art(),512)
    def title_dl(addr):
        dl=common()+words(0x2a000200)+bitmap(addr,256,192,14)+scale(64)+words(0x06000000)
        for y,h,ty in title_spans(192):
            dl+=words(0x1a000000|ty)
            for x,w,tx in title_spans(256):
                dl+=physical_size(w,h)+words(0x17000000|tx,0x40000000|(x<<15)|y)
        return dl+words(0x2a000000,0x17000000,0x1a000000)
    fragments['TitleDL']=title_dl(0)    # адрес — в конце, в блоке R
    # A single constant white texel forms the language strip and its rules.
    solid = alloc(Image.new('RGBA', (1, 1), 'white'), force_scale=0) + words(0x06000000)
    fragments['ChooseDL'] = (solid + size(512, 56) + words(0x04000000, vertex(0,164))
                             + size(512, 2) + words(0x0400ffff, vertex(0,164), vertex(0,218)))
    def rect(x,y,w,h,rgb):
        return size(w,h) + words(0x04000000|rgb,vertex(x,y))
    def checker(w,h):
        # R8 frames have 4 physical pixels per check. Store only a row
        # and a column of pairs and reuse each on opposite sides.
        cells=np.indices((h//2,w//2)).sum(axis=0)%2
        pixels=np.repeat((255*cells).astype('uint8')[:,:,None],4,axis=2)
        return alloc(Image.fromarray(pixels),force_scale=64)+size(w,h)
    def frame(x,y,w,h,color):
        return (words(0x04000000|color)+checker(w-12,4)
                +words(vertex(x+6,y+6),vertex(x+6,y+h-10))
                +checker(4,h-20)+words(vertex(x+6,y+10),vertex(x+w-10,y+10)))
    def outline(x,y,w,h,color):
        return (solid+rect(x+2,y+2,w-6,2,color)+rect(x+2,y+4,2,h-6,color)
            +rect(x+w-14,y+14,2,h-28,color)+rect(x+14,y+h-14,w-26,2,color)
            +frame(x,y,w,h,color))
    # Keep COLOR_RGB white for large solid fills on the Slot 1 paired path.
    cyan=alloc(Image.new('RGBA',(1,1),'cyan'),force_scale=0)+words(0x06000000)
    fragments['ReaderDL'] = (cyan + size(480,224)+words(vertex(16,16))
        +outline(0,0,512,256,0xff00ff)+words(0x04ffffff))
    fragments['SelectItemDL'] = (outline(0,0,512,256,story.WIN_RGB['w'])
        +outline(384,80,96,96,story.WIN_RGB['c'])+words(0x04ffffff))
    # Меню «Введение / Игра»: SetSelectionMenu(RectInt(10,4,16,6), "M.C..W")
    # — заливка M, буквы '.', узор рамки C на фоне '.', выбранная строка —
    # буквы W на полосе '.'. Рамка — тот же узор R8 (outline), что у окон.
    W=story.WIN_RGB
    fragments['IntroMenuDL'] = (solid + rect(160,64,256,96,W['.'])
        +rect(176,80,224,64,W['M'])+outline(160,64,256,96,W['C'])+solid)
    fragments['IntroFirstDL'] = rect(176,96,224,16,W['.'])
    fragments['IntroSecondDL'] = rect(176,112,224,16,W['.'])
    # Шкатулка: окно 46, SetMenuRect(RectInt(2,4,28,6)), цвета "M.Yb".
    fragments['MusicBoxDL'] = (solid + rect(32,64,448,96,W['b'])
        +rect(48,80,416,64,W['M'])+outline(32,64,448,96,W['Y'])
        +words(0x04000000))
    # Окно сообщения (src/window.asm). Картинка 1x1 точка на каждый цвет
    # Unity: заливки рисуются ими при белом COLOR_RGB, а COLOR_RGB того же
    # цвета красит шашечки рамки и буквы.
    texel_dl=b''
    for letter in story.WIN_COLORS:
        rgb=story.WIN_RGB[letter]
        d=alloc(Image.new('RGBA',(1,1),(rgb>>16,rgb>>8&255,rgb&255,255)),force_scale=0,opaque=True)
        texel_dl+=d[:4]+words(0x04000000|rgb)
        layout=d[4:]
    fragments['WinColorsDL']=texel_dl
    fragments['WinTexelDL']=words(0x06000000)+layout     # CELL(0), раскладка 1x1, A = E = 0
    # Рамка окна (window.asm frame) — готовыми кусками узора outline самого
    # большого окна, 32x16 клеток, в текселях по 4 физ. точки (масштаб 64):
    # 0 — фон рамки, 1 — узор. Углы 8x8 свои; верхняя и нижняя средние полосы
    # одинаковы, левая и правая тоже (story.frame_grid) — от них берётся
    # часть нужной длины. Цвета 0 и 1 даёт палитра пары (фон, узор) окна:
    # WinPalettes, по 4 байта (RGB565) на пару story.frame_pairs().
    grid=np.array(story.frame_grid(32,16),dtype=np.uint8)
    def raw(a):
        addr=len(ram)
        ram.extend(np.ascontiguousarray(a).tobytes())
        return addr
    hmid,vmid=grid[:8,8:-8],grid[8:-8,:8]
    assert (grid[-8:,8:-8]==hmid).all() and (grid[8:-8,-8:]==vmid).all()
    corners=[raw(c) for c in (grid[:8,:8],grid[:8,-8:],grid[-8:,:8],grid[-8:,-8:])]
    fragments['WinCornerDL']=words(0x07000000|14<<19|8<<9|8)+scale(64)+physical_size(32,32)
    fragments['WinCornersDL']=words(*(0x01000000|a for a in corners))
    fragments['WinMidHDL']=bitmap(raw(hmid),*hmid.shape[::-1],14)
    fragments['WinMidVDL']=bitmap(raw(vmid),*vmid.shape[::-1],14)
    ram.extend(bytes(-len(ram)%4))
    win_palettes=len(ram)
    for pair in story.frame_pairs():
        for letter in pair:
            rgb=story.WIN_RGB[letter]
            pic=np.array([[[rgb>>16,rgb>>8&255,rgb&255]]],dtype=np.uint8)
            ram.extend(rgb565(pic).tobytes())
    fragments['StartDL'] = common()
    panel=panel_art()
    indices=indexed(panel,1024)
    dl=words(0x2a000400,0x06000000)+scale(256)
    # The black spaces either side of the lower caption need no texture.
    covered=np.zeros_like(indices,dtype=bool)
    for x,y,w,h in [(0,0,512,196),(512,0,512,196),(0,196,68,60),
                    (384,196,256,60),(956,196,68,60)]:
        dl+=bitmap(len(ram),w,h,14)+physical_size(w,h)+words(vertex(x//2,256+y//2))
        ram.extend(indices[y:y+h,x:x+w].tobytes())
        covered[y:y+h,x:x+w]=True
    assert not panel[~covered].any()
    fragments['HudDL']=dl+words(0x2a000000)

    # Область F финала (finale.py): от конца панели до текстур героя. В
    # финале её содержимое не видно, и на это время туда заливаются атласы.
    finale_start = len(ram)
    # Parallax backgrounds: City, Forest (1024x128 -> two 512x128 halves)
    for k, n in [('City', 'city'), ('Forest', 'forest')]:
        im = load('backgrounds', f'bubgnd_{n}01')
        for j in range(2):
            part = im.crop((j * 512, 0, j * 512 + 512, 128))
            fragments[k + str(j) + 'DL'] = fixed(part)

    # Exact Unity School hallway (512x192 seamless strip at 0.5x scale)
    # Школа — отдельным куском: на её место при нарядах заливаются
    # подземелья (upload.asm), поэтому соседи не делят с ней нули.
    fragments['School0DL'] = fixed(load('backgrounds', 'bubgnd_school00'), shrink=False, share=False)
    fence[0] = len(ram)

    # Exact Unity Dungeon_Red & Dungeon_Magenta (1024x192 -> two 512x192
    # halves, 2x2 shrunk): кладутся в конец, в блок R (см. ниже).
    for k in ('DungRed', 'DungMag'):
        for j in range(2):
            fragments[k + str(j) + 'DL'] = b''

    # Twinkling sky star (bustars01_0: 16x16, 2x2 shrunk -> 8x8 = 64 B)
    fragments['StarDL'] = fixed(load('backgrounds', 'bustars01'))

    # Map & animated tiles (64x64)
    tiles = load('tiles', 'butiles00')
    tiles.paste((0, 0, 0, 0), (960, 960, 1024, 1024))
    anim = load('tiles', 'buanims00')
    # Reserve the exact solid colours for the HUD and scenery. The
    # animation sheet also contains antialiased gradients. Merge only
    # rare, neighbouring shades within those gradients.
    pixels=np.array(anim)
    pixels[pixels[:,:,3]==0]=0
    rgba=(pixels.astype(np.int16)+8)//17
    table,indices,count=np.unique(rgba.reshape(-1,4),axis=0,return_inverse=True,return_counts=True)
    for i in np.argsort(count):
        if np.count_nonzero(count)<=144:break
        eligible=(count>count[i]) & (table[:,3]==table[i,3])
        distance=((table-table[i])**2).sum(axis=1)
        if eligible.any() and distance[eligible].min()<=2 and count[i]<100:
            j=int(np.argmin(np.where(eligible,distance,10000)))
            indices[indices==i]=j
            count[j]+=count[i]
            count[i]=0
    anim=Image.fromarray((table[indices]*17).reshape(pixels.shape).astype(np.uint8))
    fragments['TileSizeDL'] = size(64, 64) + words(0x06000000)
    # Тайлы, которых нет ни на картах, ни в заменах (logic.RULES), ни в
    # значках окон (story.UNUSED_TILES), картинки не получают: описатель
    # смотрит на пустую точку.
    blank=alloc(Image.new('RGBA',(1,1)),force_scale=0)
    fragments['TileDL'] = b''.join(blank if i in story.UNUSED_TILES else
                                   alloc(cell(tiles, i, 64),opaque=True) for i in range(256))
    # R8 TileData.translationIndex, read by MapModule.UpdateRowTileMap.
    # Preserve the logic tile ID (events and collisions still address it).
    translate = story.TRANSLATE
    alternate = load('tiles','butrans00')
    index = bytearray([255]*256)
    for i, tid in enumerate(translate):
        index[tid] = i
    fragments['LangTileMap'] = bytes(index)
    fragments['LangTileDL'] = b''.join(blank if t in story.UNUSED_TILES else
                                       alloc(cell(alternate,n,64),opaque=True) for t,n in translate.items())
    fragments['AnimDL'] = b''.join(alloc(cell(anim, i, 64)) for i in range(32))
    # render.asm tileDesc: у соседних тайлов с той же раскладкой в список
    # идёт только BITMAP_SOURCE. Ключ раскладки — байт 4 xor байт 6
    # описателя (байты 0 и 2 BITMAP_LAYOUT): он должен однозначно задавать
    # слова 1..3 (LAYOUT, TRANSFORM_A, TRANSFORM_E) во всех трёх таблицах
    # тайлов, а 255 значит «раскладки ещё не было».
    rest = {}
    for name in ('TileDL', 'LangTileDL', 'AnimDL'):
        t = fragments[name]
        for k in range(0, len(t), 16):
            key = t[k + 4] ^ t[k + 6]
            assert rest.setdefault(key, t[k + 4:k + 16]) == t[k + 4:k + 16], (name, k // 16)
    assert 255 not in rest
    # Конец области F: дальше текстуры, которые нужны и в финале. Забор не
    # даёт им делить с областью F нули.
    fence[0] = finale_end = len(ram)

    # Hero & enemy sprites from buheros00 (80x80) and buhero_legs00 (32x32)
    hero = load('heroes', 'buheros00')
    legs = load('heroes', 'buhero_legs00')

    def quant_top(top, quant):
        if not quant:
            return top
        a = np.asarray(top).copy()
        al = a[:, :, 3]
        a[al < 128] = 0
        a[al >= 128, 3] = 255
        return Image.fromarray(a)

    import motion
    fragments['ActorsDL'] = size(80, 80) + words(0x06000000)
    fragments['HeroDL'],fragments['LegDL'] = motion.bake(hero,legs,cell,alloc,words,size,quant_top)
    fragments['LegSizeDL']=size(32,32)+words(0x06000000)
    fragments['BodySizeDL']=words(0x16000000,0x17000000,0x18000000,0x1a000000)+size(80,80)

    # Compact Small ActorDL (80x80, 11 frames):
    #   0,1: Police Left (14, 15)    2,3: Police Right (17, 16)
    #   4,5: Skull Left (18, 19 mirrored per Scull1 sc=-1)  6,7: Skull Right (18, 19)
    #   8: Spikes (20)   9: Spider (21)   10: Skeleton (27)
    small_actors = [
        cell(hero, 14, 80),
        cell(hero, 15, 80),
        cell(hero, 17, 80),
        cell(hero, 16, 80),
        ImageOps.mirror(cell(hero, 18, 80)),
        ImageOps.mirror(cell(hero, 19, 80)),
        cell(hero, 18, 80),
        cell(hero, 19, 80),
        cell(hero, 20, 80),
        cell(hero, 21, 80),
        cell(hero, 27, 80),
    ]
    fragments['ActorDL'] = b''.join(alloc(pic) for pic in small_actors)
    # Головы для значков окон (Карабас, дровосек, Буратино, дух): видимая в
    # рамке значка середина 64x64 картинки 80x80.
    fragments['HeadDL'] = b''.join(alloc(cell(hero, n, 80).crop((8, 8, 72, 72)))
                                   for n in story.HEADS)

    # Exact Unity 2-tile-tall composite sprites at native 1x pixel-art resolution (56x72 -> displayed 112x144 with scale(64))!
    # Anchor inside 56x72: (cx, cy) -> default cx=28 (Fox Right uses cx=36, Fox Left uses cx=20), cy=52 (world_y=0 -> drawY = 384 - 104*2 = 176!).
    def half_cell(sheet, n, w):
        im = cell(sheet, n, w)
        return im.resize((w // 2, w // 2), Image.NEAREST)

    def compose_tall(parts, cx=28, cy=52):
        # Each part: (img_half, ux, uy, flipx, rot_deg, pivot_offset_units=(0,0))
        # In Unity: child is placed at pivot_offset relative to Root (ux,uy), then Root rotates by rot_deg around (ux,uy)!
        pic = Image.new('RGBA', (56, 72))
        for item in parts:
            img, ux, uy, flipx, rot = item[:5]
            child_off = item[5] if len(item) > 5 else (0.0, 0.0)
            im = ImageOps.mirror(img) if flipx else img
            if child_off != (0.0, 0.0) or rot != 0:
                # Place im on a temp canvas centered at root, shift by child_off, rotate around root!
                tmp = Image.new('RGBA', (64, 64))
                ox = 32 + int(round(child_off[0] * 32)) - im.width // 2
                oy = 32 - int(round(child_off[1] * 32)) - im.height // 2
                tmp.alpha_composite(im, (ox, oy))
                if rot:
                    tmp = tmp.rotate(rot, resample=Image.NEAREST, center=(32, 32))
                im = tmp
            px = cx + int(round(ux * 32)) - im.width // 2
            py = cy - int(round(uy * 32)) - im.height // 2
            # Clip safe composite
            x0, y0 = max(0, px), max(0, py)
            x1, y1 = min(56, px + im.width), min(72, py + im.height)
            if x1 > x0 and y1 > y0:
                pic.alpha_composite(im.crop((x0 - px, y0 - py, x1 - px, y1 - py)), (x0, y0))
        return pic

    # Karabas-Barabas (4 phases Right, 4 phases Left): indices 0..3 (R), 4..7 (L)
    kar_body = half_cell(hero, 12, 80)
    kar_head = half_cell(hero, 11, 80)
    kar_leg = half_cell(legs, 5, 32)
    kar_r = []
    for ph in range(4):
        # kar_right clip keyframes at t = 0.0, 0.5, 1.0, 1.5 (period 2.0)
        lx = (0.0, -0.25, 0.0, 0.25)[ph]
        ly = (-0.30, -0.30, -0.20, -0.30)[ph]
        bx = (0.0, 0.25, 0.0, -0.25)[ph]
        by = (-0.20, -0.30, -0.30, -0.30)[ph]
        hy = (1.00, 1.025, 1.00, 0.99)[ph]
        kar_r.append(compose_tall([
            (kar_leg, 0.10 + bx, by, False, 0),
            (kar_leg, 0.10 + lx, ly, False, 0),
            (kar_body, 0.0, 0.0, False, 0),
            (kar_head, 0.0, hy, False, 0),
        ]))

    # Fox Alice (4 phases Right, 4 phases Left): indices 8..11 (R), 12..15 (L)
    # Note: Fox Right uses cx=36 (extra tail room on left); Fox Left mirrored has cx=20 (extra room on right).
    fox_body = half_cell(hero, 9, 80)
    fox_head = half_cell(hero, 8, 80)
    fox_tail = half_cell(hero, 23, 80)
    fox_leg = half_cell(legs, 6, 32)
    fox_r = []
    for ph in range(4):
        # fox_right clip keyframes at t = 0, 1, 2, 3 (period 4.0)
        lx = (0.0, -0.25, 0.0, 0.25)[ph]
        ly = (-0.30, -0.30, -0.20, -0.30)[ph]
        lr = (0.0, -40.0, 0.0, 20.0)[ph]
        bx = (0.0, 0.25, 0.0, -0.25)[ph]
        by = (-0.20, -0.30, -0.30, -0.30)[ph]
        br = (0.0, 20.0, 0.0, -40.0)[ph]
        tr = (14.0, 6.0, -2.3, 6.0)[ph]
        hy = (1.00, 1.025, 1.00, 0.99)[ph]
        fox_r.append(compose_tall([
            (fox_leg, -0.25 + bx, -0.03 + by, True, br),
            (fox_tail, -0.42, 0.15, True, tr, (0.0, -0.16)),
            (fox_body, 0.0, 0.0, True, 0),
            (fox_leg, -0.25 + lx, -0.03 + ly, True, lr),
            (fox_head, 0.0, hy, True, 0),
        ], cx=36, cy=52))

    # Lumberjack / Iron Woodman:
    #   Calm (blue goggles head 24, axe at rest 15 deg): 4 phases R (16..19), 4 phases L (20..23)
    #   Angry (red eyes head 25, axe windup/chop 35, 75, 115, 75 deg): 4 phases R (24..27), 4 phases L (28..31)
    lumb_body = half_cell(hero, 22, 80)
    lumb_head0 = half_cell(hero, 24, 80)
    lumb_head1 = half_cell(hero, 25, 80)
    lumb_axe = half_cell(hero, 26, 80)
    lumb_leg = half_cell(legs, 7, 32)
    lumb_calm_r, lumb_angry_r = [], []
    for ph in range(4):
        lx = (0.0, -0.25, 0.0, 0.25)[ph]
        ly = (-0.30, -0.30, -0.20, -0.30)[ph]
        bx = (0.0, 0.25, 0.0, -0.25)[ph]
        by = (-0.20, -0.30, -0.30, -0.30)[ph]
        hy = (1.00, 1.025, 1.00, 0.99)[ph]
        # Hand Root (0, +0.40) scale=(-1,1) child (0, -0.16): positive angle swings axe upward in front (CCW on screen)!
        lumb_calm_r.append(compose_tall([
            (lumb_leg, bx, by, True, 0),
            (lumb_leg, lx, ly, True, 0),
            (lumb_body, 0.0, 0.0, True, 0),
            (lumb_head0, 0.0, hy, True, 0),
            (lumb_axe, 0.0, 0.40, True, 15.0, (0.0, -0.16)),
        ]))
        ang = (45.0, 80.0, 115.0, 80.0)[ph]
        lumb_angry_r.append(compose_tall([
            (lumb_leg, bx, by, True, 0),
            (lumb_leg, lx, ly, True, 0),
            (lumb_body, 0.0, 0.0, True, 0),
            (lumb_head1, 0.0, hy, True, 0),
            (lumb_axe, 0.0, 0.40, True, ang, (0.0, -0.16)),
        ]))

    # Ghost (head 29 at +1.625, body 30 at +0.500): indices 32 (R), 33 (L)
    # Ghost spans y=[-140..+1] in logical px ([-70..0] in half px) -> cy=71 fits full height inside 72px!
    ghost_r = compose_tall([
        (half_cell(hero, 30, 80), 0.0, 0.500, False, 0),
        (half_cell(hero, 29, 80), 0.0, 1.625, False, 0),
    ], cx=28, cy=71)
    tall_frames = kar_r*2 + fox_r*2 + lumb_calm_r*2 + lumb_angry_r*2 + [ghost_r]*2
    fragments['TallFlipDL']=words(0x1501ffc0,0x170037e0)
    fragments['ResetCDL']=words(0x17000000)
    fragments['TallSizeDL'] = size(112, 144) + words(0x06000000)
    fragments['TallDL'] = b''.join(alloc(pic, shrink=False, force_scale=64) for pic in tall_frames)

    # HUD icons (exact Unity 32x32 logical = 16x16 shrunk 2x2):
    #   buxhud_icons00: [0]=coin (0..32), [1]=left arrow (32..64), [2]=fire (64..96),
    #                   [3..4]=glasses off (96..160), [5..6]=glasses on (160..224).
    hud_icons = load('icons', 'buxhud_icons00')

    def hud_icon(box, rot=0):
        a = np.asarray(hud_icons.crop(box)).copy()
        a[(a[:, :, 0] == 0) & (a[:, :, 1] == 0) & (a[:, :, 2] == 0)] = 0
        im = Image.fromarray(a)
        if rot:
            im = im.rotate(rot, resample=Image.NEAREST)
        return alloc(im) + size(*im.size) + words(0x06000000)

    fragments['HudCoinDL'] = hud_icon((0, 0, 32, 32))
    fragments['HudGlassOffDL'] = hud_icon((96, 0, 160, 32))
    fragments['HudGlassOnDL'] = hud_icon((160, 0, 224, 32))
    fragments['HudFireDL'] = hud_icon((64, 0, 96, 32))
    fragments['HudArrLDL'] = hud_icon((32, 0, 64, 32), 0)
    fragments['HudArrRDL'] = hud_icon((32, 0, 64, 32), 180)
    fragments['HudArrUDL'] = hud_icon((32, 0, 64, 32), -90)
    fragments['HudArrDDL'] = hud_icon((32, 0, 64, 32), 90)

    icons = load('icons', 'buicons00')
    fragments['NoneEnDL'] = alloc(cell(alternate,0,64))
    # Английские значки предметов (butrans00), как в Unity для окон и сумки.
    fragments['IconsEnDL'] = b''.join(alloc(cell(alternate,n,64)) for n in story.ICONS_EN)
    # Значки 2 (билет, только в первой игре) и 33 (скрытые отметки) не
    # показываются никогда.
    fragments['IconsDL'] = b''.join(blank if i in (2, 33) else alloc(cell(icons, i, 64)) for i in range(35))
    font = load('fonts', 'bufont00_white')
    # All letters, punctuation and arrows in R8 are lossless 2x2 repeats.
    # IDs 116..127 are decorations, not used by the text renderer.
    strip = Image.new('RGBA', (8, 8 * 116))
    for i in range(116):
        glyph = np.asarray(cell(font,i,16)).copy()
        glyph[glyph[:,:,3]==0]=0
        small = glyph[::2,::2]
        assert np.array_equal(small.repeat(2,0).repeat(2,1),glyph), i
        strip.paste(Image.fromarray(small),(0,i*8))
    addr = struct.unpack_from('<I',alloc(strip, False))[0]&0x3fffff
    fragments['FontDL'] = bitmap(addr, 8, 8) + size(16, 16) + scale(64)
    ink=np.asarray(strip).copy()
    ink[:,:,:3]=0
    addr=struct.unpack_from('<I',alloc(Image.fromarray(ink),False))[0]&0x3fffff
    fragments['InkDL']=bitmap(addr,8,8)+size(16,16)+scale(64)
    # The ZX Spectrum 48K ROM font (#3D00..#3FFF, 96 characters from the space),
    # for the label of the sound scheme in the top right corner.
    addr=struct.unpack_from('<I',alloc(load('fonts','zx48_rom_font'),False))[0]&0x3fffff
    fragments['RomFontDL']=bitmap(addr,8,8)+size(16,16)+scale(64)
    # --- Блок R: подкачиваемая часть RAM_G (src/skin.asm) ----------------
    # Обычно здесь два подземелья и картинка заставки. Когда на улицах зима
    # или Новый год (монета 1000 или ордер 28), сюда заливаются зимние и
    # новогодние спрайты (Build/skins.bin), а подземелья по очереди со
    # школой живут на месте школы (варианты ...SDL). Ничего после блока R
    # не размещается, и он не делит байты с соседями.
    ram.extend(bytes(-len(ram) % 4))
    skin_base = len(ram)
    for k, n in [('DungRed', 'dungeon_red00'), ('DungMag', 'dungeon_magenta00')]:
        im = load('backgrounds', f'bubgnd_{n}')
        for j in range(2):
            part = im.crop((j * 512, 0, j * 512 + 512, 192))
            fragments[k + str(j) + 'DL'] = fixed(part, share=False)
    dung_size = len(ram) - skin_base
    title_addr = len(ram)
    ram.extend(title.tobytes())
    fragments['TitleDL'] = title_dl(title_addr)
    skin_end = len(ram)
    school_base = struct.unpack_from('<I', fragments['School0DL'])[0] & 0x3fffff
    school_size = 512 * 192
    # Область школы не делит байты ни с кем: подземелье затрёт её целиком.
    for k, b in fragments.items():
        if k.endswith('SDL') or k == 'School0DL' or len(b) < 4:
            continue
        for w in range(0, len(b) - 3, 4):
            v = struct.unpack_from('<I', b, w)[0]
            if v >> 24 == 1:
                a = v & 0x3fffff
                assert not school_base <= a < school_base + school_size, (k, a)
    assert dung_size <= school_size, (dung_size, school_size)
    for k in ('DungRed0', 'DungRed1', 'DungMag0', 'DungMag1'):
        b = bytearray(fragments[k + 'DL'])
        a = struct.unpack_from('<I', b)[0] & 0x3fffff
        struct.pack_into('<I', b, 0, 0x01000000 | (school_base + a - skin_base))
        fragments[k + 'SDL'] = bytes(b)
    # backdrop (render.asm) рисует половины фона полосами: у обеих половин
    # одной картинки LAYOUT, A, E и размер должны совпадать.
    for a, b in [('City0', 'City1'), ('Forest0', 'Forest1'), ('DungRed0', 'DungRed1'),
                 ('DungMag0', 'DungMag1'), ('DungRed0S', 'DungRed1S'), ('DungMag0S', 'DungMag1S')]:
        fa, fb = fragments[a + 'DL'], fragments[b + 'DL']
        assert len(fa) == len(fb) == 28 and fa[4:] == fb[4:], (a, b)
    for k in ('City0', 'Forest0', 'DungRed0', 'DungMag0', 'School0'):
        f = fragments[k + 'DL']
        # SIZE_H: ширина 1024 (бит 3), высота меньше 512; A = 64 или 128.
        assert f[8] in (64, 128) and struct.unpack_from('<I', f, 16)[0] == 0x29000008, k
    import finale
    # Звёзды финала (finale.star_plan) рисуются цветом текстуры звезды StarDL:
    # 8x8 текселей, один светится — белый непрозрачный основной палитры.
    star_src = struct.unpack_from('<I', fragments['StarDL'], 0)[0] & 0x3fffff
    star_tex = set(ram[star_src:star_src + 64])
    assert len(star_tex) == 2 and 0 in star_tex, star_tex
    finale.emit(fragments, finale_start, finale_end, skin_base, max(star_tex))
    skin_ram, skin_frag = build_skins(skin_base, colors)
    assert skin_base + len(skin_ram) <= skin_end, (len(skin_ram), skin_end - skin_base)
    Path('Build/skins.bin').write_bytes(bytes(skin_ram) + bytes(-len(skin_ram) % 16384))
    print(f'skins {len(skin_ram)} / {skin_end - skin_base} B at {skin_base:#x}', flush=True)

    assert len(colors) <= 256, len(colors)
    for (fmt,c), i in colors.items():
        struct.pack_into('<H', ram, i * 2, c)
        # A second palette for the unlit dungeon allows the two-pixel
        # datapath to remain active. Preserve the alpha bits of every sprite.
        if fmt==14:
            red,green,blue=c>>11,(c>>5)&63,c&31
            dark=round(red*40/255)<<11|round(green*40/255)<<5|round(blue*56/255)
        else:
            red,green,blue=(c>>8)&15,(c>>4)&15,c&15
            dark=(c&0xf000)|round(red*40/255)<<8|round(green*40/255)<<4|round(blue*56/255)
        struct.pack_into('<H',ram,1536+i*2,dark)
    print(f'FT812 RAM_G = {len(ram)} / 1048576, {len(colors)} colors', flush=True)
    assert len(ram) <= 1048576, len(ram)
    pages = (len(ram) + 16383) // 16384
    ram.extend(bytes(pages * 16384 - len(ram)))
    Path('Build/video.bin').write_bytes(ram)
    # Fixed menu graphics are also accessible in the PAGE0 world bank.
    ui_names = {'TitleDL','ReaderDL','IntroMenuDL','IntroFirstDL','IntroSecondDL',
                'SelectItemDL','MusicBoxDL','NoneEnDL','ChooseDL','WinColorsDL',
                'WinTexelDL','WinCornerDL','WinCornersDL','WinMidHDL','WinMidVDL',
                'HeadDL','IconsEnDL'}
    with open('Build/video.inc','w') as video, open('Build/video_ui.inc','w') as ui:
        video.write(f'VideoPages equ {pages}\n')
        video.write(f'WinPalettes equ {win_palettes}   ; палитры рамок окон\n')
        video.write(f'SkinBase equ {skin_base}\nSkinSize equ {skin_end - skin_base}\n'
                    f'SkinBytes equ {len(skin_ram)}\nSchoolBase equ {school_base}\n'
                    f'SchoolSize equ {school_size}\nDungSize equ {dung_size}\n')
        for k,b in fragments.items():
            f=ui if k in ui_names else video
            f.write(f'{k}:\n')
            for n in range(0,len(b),16):
                f.write('    db '+','.join(map(str,b[n:n+16]))+'\n')
            f.write(f'{k}Len equ $-{k}\n')
    with open('Build/video_skin.inc','w') as f:
        for k,b in skin_frag.items():
            f.write(f'{k}:\n')
            for n in range(0,len(b),16):
                f.write('    db '+','.join(map(str,b[n:n+16]))+'\n')
            f.write(f'{k}Len equ $-{k}\n')
    return pages


if __name__ == '__main__':
    build()
