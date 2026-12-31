"""Independent nearest-neighbour DL rasterizer for the VDAC4 Slot 1 RGB565 tests."""
import numpy as np

# FT812 colour expansion tables in ft_rd_exec.sv. Slot 1 expands opacity 15
# to 255. bt8xxemu expands opacity 15 to 254, which costs one colour step.
EX4=np.array([0,17,33,50,67,84,101,118,135,152,169,186,203,220,237,254])
EX5=np.array([0,8,16,24,32,41,49,57,65,73,82,90,98,106,115,123,131,139,147,156,
              164,172,180,189,197,205,213,221,230,238,246,254])
EX6=np.arange(64)*4+np.arange(64)//22+(np.arange(64)==43)

def flatten(words,image=None):
    """Слова списка в том порядке, в каком их исполняет FT812, до DISPLAY.
    CALL, JUMP и RETURN переходят по образу RAM_DL image (слова с адреса 0;
    его начало заменяет сам список words). Слова переходов остаются в
    выходе: каждое стоит такт строки, как любое слово."""
    img=list(words) if image is None else list(words)+list(image[len(words):])
    out,calls,pc=[],[],0
    while True:
        assert pc<len(img) and len(out)<16384,(pc,len(out))
        word=img[pc]
        pc+=1
        out.append(word)
        op=word>>24
        if word==0:
            assert not calls,('DISPLAY внутри CALL: хвоста в RAM_DL нет',pc)
            return out
        if op==0x1d:                            # CALL: стек FT812 — 4 уровня
            assert len(calls)<4
            calls.append(pc)
            pc=word&0xffff
        elif op==0x1e:pc=word&0xffff            # JUMP
        elif op==0x24:pc=calls.pop()            # RETURN

def raster(data,ram,slot=True):
    """data — список или образ RAM_DL с адреса 0 (тогда CALL берёт хвост из него)."""
    target=np.zeros((768,1024,3),dtype=np.int32)
    raw=np.frombuffer(ram,dtype='u1')
    palettes={}
    tint=np.array([255,255,255],dtype=np.int32)
    a,e=256,256
    b,c,d,f=0,0,0,0
    wh=hh=cell=pal=0
    trx=tr_y=0                  # VERTEX_TRANSLATE_X/Y в целых точках
    saved=[]                    # SAVE_CONTEXT: цвет, палитра, A..F, ячейка, сдвиги
    def signed(word,bits):
        msb=1<<(bits-1)
        return (word&(msb*2-1)^msb)-msb
    for word in flatten(np.frombuffer(data,dtype='<u4').tolist()):
        op=word>>24
        if word==0:break
        if op==0x22:saved.append((tuple(tint),pal,a,b,c,d,e,f,cell,trx,tr_y))
        elif op==0x23:
            rgb,pal,a,b,c,d,e,f,cell,trx,tr_y=saved.pop()
            tint[:]=rgb
        elif op in (0x1d,0x1e,0x24):pass       # переходы уже пройдены (flatten)
        elif op==0x04:tint[:]=word>>16&255,word>>8&255,word&255
        elif op==0x2a:pal=word&0x3fffff
        elif op==0x01:addr=word&0x3fffff
        elif op==0x07:
            fmt=word>>19&31
            stride=word>>9&1023
            rows=word&511
        elif op==0x06:cell=word&127
        elif op==0x29:wh=(word>>2)&3; hh=word&3
        elif op==0x08:
            assert not word&0x1c0000
            w=wh*512+(word>>9&511)
            h=hh*512+(word&511)
        elif op==0x15:a=signed(word,17)
        elif op==0x16:b=signed(word,17)
        elif op==0x17:c=signed(word,24)
        elif op==0x18:d=signed(word,17)
        elif op==0x19:e=signed(word,17)
        elif op==0x1a:f=signed(word,24)
        elif op==0x2b:trx=signed(word,17)>>4
        elif op==0x2c:tr_y=signed(word,17)>>4
        elif word>>30 in (1,2):
            if (pal,fmt) not in palettes:
                p=np.frombuffer(ram,dtype='<u2',offset=pal,count=256)
                if fmt==14:
                    rgba=[EX5[p>>11],EX6[(p>>5)&63],EX5[p&31],np.full(256,255)]
                else:
                    assert fmt==15
                    rgba=[EX4[(p>>s)&15] for s in (8,4,0,12)]
                    if slot:rgba[3][p>>12==15]=255
                palettes[pal,fmt]=np.stack(rgba,axis=1).astype(np.int32)
            vcell=cell
            if word>>30==1:
                x,y=signed(word>>15,15),signed(word,15)
            else:
                # VERTEX2II: x, y по 9 бит; ручка всегда 0, ячейка своя
                # (состояние CELL она не меняет).
                x,y=word>>21&511,word>>12&511
                vcell=word&127
            x+=trx
            y+=tr_y
            left,right=max(0,x),min(1024,x+w)
            top,bottom=max(0,y),min(768,y+h)
            if right<=left or bottom<=top:continue
            u=np.arange(left-x,right-x)[None,:]
            v=np.arange(top-y,bottom-y)[:,None]
            sx=(a*u+b*v+c)>>8
            sy=(d*u+e*v+f)>>8
            inside=(sx>=0)&(sx<stride)&(sy>=0)&(sy<rows)
            ids=raw[addr+vcell*stride*rows+np.where(inside,sx+sy*stride,0)]
            pixels=palettes[pal,fmt][ids]
            alpha=pixels[:,:,3:]*inside[:,:,None]
            rgb=pixels[:,:,:3]*tint//255
            dst=target[top:bottom,left:right]
            dst[:]=rgb*alpha//255+dst*(255-alpha)//255
        elif op==0x28:assert word&15==0      # BITMAP_LAYOUT_H: шаг и высота меньше 1024 и 512
        else:assert op in (2,0x26,0x27,0x1f),hex(word)
    return target

