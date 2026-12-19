"""FT812 assets, display-list fragments and CPU-side sprite descriptors."""
from pathlib import Path
import struct
from PIL import Image, ImageOps
import numpy as np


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
    return words(0x02000000, 0x26000007, 0x27000000, 0x2a000000, 0x1f000001)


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

def build():
    ram = bytearray(2048)
    colors = {(15,0): 0}
    fragments = {}
    textures = {}

    def alloc(im, shrink=True, force_scale=None, opaque=False):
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
        addr = textures.get(content)
        if addr is None:
            # RAM_G is byte-addressable. Share consecutive transparent margins.
            tail=len(ram)-len(ram.rstrip(b'\0'))
            head=len(content)-len(content.lstrip(b'\0'))
            shared=min(head,tail,len(ram)-2048)
            addr = len(ram)-shared
            textures[content] = addr
            ram.extend(content[shared:])
        return bitmap(addr, im.shape[1], im.shape[0],14 if opaque else 15) + scale(n)

    def fixed(pic, shrink=True):
        return alloc(pic, shrink=shrink) + size(*pic.size) + words(0x06000000)

    # Separate RGB565 palettes for the two fixed screens. No shared
    # transfer or page replacement is needed at scene transitions.
    def indexed(art,where):
        im=Image.fromarray(art).quantize(256,dither=Image.Dither.NONE)
        palette=np.array(im.getpalette(),dtype=np.uint8).reshape(1,-1,3)
        raw=rgb565(palette).tobytes()
        ram[where:where+len(raw)]=raw
        return np.asarray(im)

    title=indexed(title_art(),512)
    dl=common()+words(0x2a000200)+bitmap(len(ram),256,192,14)+scale(64)+words(0x06000000)
    ram.extend(title.tobytes())
    for y,h,ty in title_spans(192):
        dl+=words(0x1a000000|ty)
        for x,w,tx in title_spans(256):
            dl+=physical_size(w,h)+words(0x17000000|tx,0x40000000|(x<<15)|y)
    fragments['TitleDL']=dl+words(0x2a000000,0x17000000,0x1a000000)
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
    fragments['SelectItemDL'] = (outline(0,0,512,256,0xbfbfbf)
        +outline(384,80,96,96,0x00ffff)+words(0x04ffffff))
    fragments['IntroMenuDL'] = (solid + rect(160,64,256,96,0)
        +rect(176,80,224,64,0xff00ff)+frame(160,64,256,96,0x00ffff)+solid)
    fragments['IntroFirstDL'] = rect(176,96,224,16,0)
    fragments['IntroSecondDL'] = rect(176,112,224,16,0)
    fragments['MusicBoxDL'] = (solid + rect(32,64,448,96,0x0000bf)
        +rect(48,80,416,64,0xff00ff)+frame(32,64,448,96,0xffff00)
        +words(0x04000000))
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

    # Parallax backgrounds: City, Forest (1024x128 -> two 512x128 halves)
    for k, n in [('City', 'city'), ('Forest', 'forest')]:
        im = load('backgrounds', f'bubgnd_{n}01')
        for j in range(2):
            part = im.crop((j * 512, 0, j * 512 + 512, 128))
            fragments[k + str(j) + 'DL'] = fixed(part)

    # Exact Unity School hallway (512x192 seamless strip at 0.5x scale)
    fragments['School0DL'] = fixed(load('backgrounds', 'bubgnd_school00'), shrink=False)

    # Exact Unity Dungeon_Red & Dungeon_Magenta (1024x192 -> two 512x192 halves, 2x2 shrunk)
    for k, n in [('DungRed', 'dungeon_red00'), ('DungMag', 'dungeon_magenta00')]:
        im = load('backgrounds', f'bubgnd_{n}')
        for j in range(2):
            part = im.crop((j * 512, 0, j * 512 + 512, 192))
            fragments[k + str(j) + 'DL'] = fixed(part)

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
    fragments['TileDL'] = b''.join(alloc(cell(tiles, i, 64),opaque=True) for i in range(256))
    # R8 TileData.translationIndex, read by MapModule.UpdateRowTileMap.
    # Preserve the logic tile ID (events and collisions still address it).
    translate = {15:8,33:11,35:5,48:13,58:14,71:19,75:32,80:28,81:29,88:24,
                 91:33,94:22,95:23,108:25,109:26,113:27,117:16,118:17,119:18,
                 125:30,143:9,161:12,199:21,200:20,232:31}
    alternate = load('tiles','butrans00')
    index = bytearray([255]*256)
    for i, tid in enumerate(translate):
        index[tid] = i
    fragments['LangTileMap'] = bytes(index)
    fragments['LangTileDL'] = b''.join(alloc(cell(alternate,n,64),opaque=True) for n in translate.values())
    fragments['AnimDL'] = b''.join(alloc(cell(anim, i, 64)) for i in range(32))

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
    fragments['IconsDL'] = b''.join(alloc(cell(icons, i, 64)) for i in range(35))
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
    assert len(ram) <= 1048576
    pages = (len(ram) + 16383) // 16384
    ram.extend(bytes(pages * 16384 - len(ram)))
    Path('Build/video.bin').write_bytes(ram)
    # Fixed menu graphics are also accessible in the PAGE0 world bank.
    ui_names = {'TitleDL','ReaderDL','IntroMenuDL','IntroFirstDL','IntroSecondDL',
                'SelectItemDL','MusicBoxDL','NoneEnDL','ChooseDL'}
    with open('Build/video.inc','w') as video, open('Build/video_ui.inc','w') as ui:
        video.write(f'VideoPages equ {pages}\n')
        for k,b in fragments.items():
            f=ui if k in ui_names else video
            f.write(f'{k}:\n')
            for n in range(0,len(b),16):
                f.write('    db '+','.join(map(str,b[n:n+16]))+'\n')
            f.write(f'{k}Len equ $-{k}\n')
    return pages


if __name__ == '__main__':
    build()
