; =============================================================================
; finale_fx.asm — эффекты финала после зума: фейерверк (счёт от 12800),
; снегопады 1 и 2 (от 64000 и 128000) и блёстки вокруг Супер Буратино.
; Unity: UpdateNewYearFireworks 34732 и ParticleSystem 504, 507, 508, 509
; (assets/finale/particles.txt).
;
; Лежит на странице FxPage в окне #C000, там же, где код финала: finale.asm
; вызывает её через inFx (upload.asm, страница 0), который включает FxPage,
; зовёт подпрограмму и возвращает страницу FinCodePage.
;
; tools/finale_fx.py (класс FX) считает то же самое теми же целыми числами,
; tools/finale_check.py сравнивает списки отображения слово в слово.
;
; Как устроено. Unity идёт на 30 кадрах в секунду, игра — на 59, поэтому
; эффекты живут «тиками» через кадр: в чётный кадр тик A двигает
; фейерверк, в нечётный тик B — блёстки и оба снегопада. Вершины частиц
; лежат в буферах и попадают в список отображения каждый кадр (fxDraw0..2).
; Частица рисуется картинкой PALETTED4444 (белый с альфой); у каждой
; величины свой «класс» k со словами BITMAP_SOURCE, LAYOUT и SIZE (fxSetK):
; 0..2 — снег 1 (малый шарик, большой шарик, кристалл), 3..4 — блёстки
; (малая голубоватая, большая желтоватая), 5..7 — снег 2, 8..10 — искры
; трёх величин. Буферы: 0..1 — блёстки, 2..4 — искры, 5..7 — снег 1,
; 8..10 — снег 2.
; Строку FPGA стережёт «вентиль» (gate): у каждой полосы экрана в 32
; строки есть запас тактов строки (fxRem). Частица попадает в буфер, только
; если запаса хватает во всех её полосах, и вычитает из них (q + 7) / 8.
; Запас делится между тиками (fxSplit: доля A + доля B = весь запас), так
; что буферы обоих тиков вместе в пределе. Когда меняется ступень счёта,
; все буферы очищаются: доли другого состояния вместе не складываются.
; =============================================================================

FW_REC equ 6                    ; искра: +0 жива, +1 класс величины * 64,
                                ; +2 шаг доли жизни (2), +4 доля жизни u (2)
GL_REC equ 4                    ; блёстка: +0 тиков жизни (0 — нет), +1 0 —
                                ; малая, 1 — большая, +2 путь (2): смещения
                                ; X, Y от героя по тикам (fxGlPath)
SN_REC equ 7                    ; снежинка: +0 дробь Y * 16, +1 дробь
                                ; скорости * 16, +2 целые точки скорости,
                                ; +3 Y, младший байт, +4 Y >> 8 (15 бит),
                                ; +5 X >> 1, +6 X >> 9 и код VERTEX2F (X чётный)

; -----------------------------------------------------------------------------
; fxStep — кадр эффектов (из finStep).
; Вход: A — биты 0..1 — ступень счёта (0 — меньше 12800, 1 — от 12800, 2 — от
;       64000, 3 — от 128000), бит 2 — облик «Супер Буратино», бит 3 —
;       эффекты идут (фаза B после зума; 0 — всё в начальное состояние);
;       DE — X героя на экране.
; Портит все регистры, кроме IY.
; -----------------------------------------------------------------------------
fxStep:
    bit 3,a
    jp z,fxReset
    ld (fxHx),de
    and 7                   ; состояние: ступень + 4 * облик
    ld hl,fxState
    cp (hl)
    jr z,.same
    ld (hl),a               ; сменилось: буферы с нуля
    push af
    call fxClear
    pop af
.same:
    ld c,a
    and 3
    ld (fxLevel),a
    ld a,c
    rrca
    rrca
    and 1
    ld (fxSuper),a
    ; Запас полос этого тика: fxSplit + 48 * состояние (+ 24 у тика B).
    ld l,c
    ld h,0
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    ld d,h
    ld e,l
    add hl,hl
    add hl,de
    ld a,(fxPar)
    xor 1
    ld (fxPar),a
    push af                 ; Z = 1 — тик B
    jr nz,.cap
    ld de,24
    add hl,de
.cap:
    ld de,fxSplit
    add hl,de
    ld de,fxRem
    ld bc,24
    ldir
    pop af
    jr z,.tickB
; Тик A: буферы искр пусты, фейерверк.
    ld hl,fxBufs+4
    ld de,fxPtr+4
    ld bc,6
    ldir
    ld a,(fxLevel)
    or a
    jp nz,fwTick
    ld a,255                ; счёт ниже 12800: залпа нет
    ld (fwT),a
    ret
; Тик B: буферы блёсток и снега пусты, блёстки, снег 1, снег 2.
.tickB:
    ld hl,fxBufs
    ld de,fxPtr
    ld bc,4
    ldir
    ld hl,fxBufs+10
    ld de,fxPtr+10
    ld bc,12
    ldir
    ld a,(fxSuper)
    or a
    call nz,glTick
    ld a,(fxLevel)
    cp 2                    ; C = 1 — снега 1 нет
    ld hl,snSys0
    call snTick
    ld a,(fxLevel)
    cp 3
    ld hl,snSys1
    jp snTick

; fxClear — все буферы пусты.
fxClear:
    ld hl,fxBufs
    ld de,fxPtr
    ld bc,22
    ldir
    ret

; fxReset — эффекты выключены: начальное состояние (как FX.reset).
fxReset:
    ld hl,FxSeed
    ld (fxRng),hl
    ld hl,0
    ld (fwDelay),hl
    ld (glPh),hl
    xor a
    ld (fxState),a
    ld (fxPar),a
    ld (fxLevel),a
    ld (fxSuper),a
    ld (glI),a
    ld (snSys0),a           ; снегопады выключены
    ld (snSys1),a
    dec a
    ld (fwT),a              ; 255 — залпа нет
    ld hl,#ffff             ; цвет искр: COLOR_RGB(255, 255, 255)
    ld (fwWord),hl
    ld (fwWord+2),hl
    ld a,#04
    ld (fwWord+3),a
    ld hl,fwPart            ; искры и блёстки погасить
    ld de,FW_REC
    ld b,FxNFw
.fw:
    ld (hl),0
    add hl,de
    djnz .fw
    ld hl,glPart
    ld de,GL_REC
    ld b,FxNGl
.gl:
    ld (hl),0
    add hl,de
    djnz .gl
    jr fxClear

; -----------------------------------------------------------------------------
; Фейерверк (тик A). Залп — каждые 18, 8 или 2,1 с (по ступени счёта) плюс
; до 4 с; искры появляются через секунду и живут 13..30 тиков. Пути искр
; готовы (fxTraj: тик a, искра i — смещение X, Y вверх от центра); у залпа
; случайны центр, цвет, перестановка X и Y путей, величина и жизнь искр.
; -----------------------------------------------------------------------------
fwTick:
    ld hl,(fwDelay)
    ld a,h
    or l
    jp z,fwBurst
    dec hl
    ld (fwDelay),hl
    ld a,(fwT)
    inc a
    ret z                   ; залпа нет
    cp FxWait+FxLife
    jr c,.t
    ld a,255                ; залп кончился
    ld (fwT),a
    ret
.t:
    ld (fwT),a
    sub FxWait
    ret c                   ; ещё секунда задержки
    ld (xA),a               ; тик искр a = 0..FxLife-1
    call fwColour
    ld hl,(fwX)             ; классы: центр - q / 2
    ld (xBX),hl
    ld hl,(fwY)
    ld (xBY),hl
    ld ix,fxQK+4*8
    ld hl,fwK
    ld bc,#0302             ; 3 класса, буферы с 2-го
    call kSet
    ld ix,(fwTP)            ; пути этого тика
    ld hl,fwPart
    ld b,FxNFw
.p:
    push bc
    ld a,(hl)
    or a
    jr z,.dead
    call fwSpark
    jr .nx
.dead:
    ld de,FW_REC
    add hl,de
.nx:
    ld de,4
    add ix,de
    pop bc
    djnz .p
    ld (fwTP),ix            ; пути следующего тика
    ret

; fwColour — цвет искр: ступень a / 4 градиента залпа (fwCol).
fwColour:
    ld a,(xA)
    and #fc                 ; 4k
    ld e,a
    rrca
    rrca
    ld d,a                  ; k
    ld a,e
    sub d                   ; 3k
    ld e,a
    ld d,0
    ld hl,fwCol
    add hl,de
    ld a,(hl)
    ld (fwWord+2),a         ; R
    inc hl
    ld a,(hl)
    ld (fwWord+1),a         ; G
    inc hl
    ld a,(hl)
    ld (fwWord),a           ; B
    ret

; fwSpark — живая искра HL (её путь — IX): величина по доле жизни, место,
; вентиль, вершина; доля жизни растёт, после 65535 искра гаснет.
; Выход: HL — следующая искра. Портит остальное, кроме IX и IY.
fwSpark:
    inc hl
    ld c,(hl)               ; класс величины * 64
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)               ; DE — шаг доли жизни
    inc hl
    ld a,(hl)
    add a,e
    ld (hl),a
    inc hl
    ld a,(hl)
    ld b,a                  ; прежняя доля жизни / 256
    adc a,d
    ld (hl),a
    inc hl                  ; следующая искра
    jr nc,.al
    push hl                 ; доля жизни перешла 65535: искры больше нет
    ld de,-FW_REC
    add hl,de
    ld (hl),0
    pop hl
.al:
    ld a,b                  ; s0 * 64 + u / 1024
    rrca
    rrca
    and #3f
    or c
    ld e,a
    ld d,high fxSzv
    ld a,(de)               ; класс 0..2 или 255 (не видно)
    inc a
    ret z
    push hl
    add a,a
    add a,a
    add a,a
    add a,low fwK-8
    ld l,a
    ld h,high fwK           ; HL — запись класса
    ld c,(hl)
    inc l
    ld b,(hl)               ; BC — X центра - q / 2
    inc l
fwOx: ld e,(ix+0)           ; смещение X (у залпа с перестановкой — Y)
fwOx1: ld d,(ix+1)
    ex de,hl
    add hl,bc
    ex de,hl                ; DE = X
    push de
    ld c,(hl)
    inc l
    ld b,(hl)               ; BC — Y центра - q / 2
    inc l
fwOy: ld e,(ix+2)           ; смещение вверх
fwOy1: ld d,(ix+3)
    ld a,c
    sub e
    ld e,a
    ld a,b
    sbc a,d
    ld d,a                  ; DE = Y
    ld b,(hl)               ; q
    inc l
    ld c,(hl)               ; стоимость
    inc l
    ld a,(hl)
    ld (xP),a               ; указатель буфера
    pop hl                  ; HL = X
    call gate
    jr c,.no
    ld a,(xP)
    call putV
.no:
    pop hl
    ret

; fwBurst — новый залп: задержка до следующего, центр, цвет, искры.
fwBurst:
    ld a,(fxLevel)
    dec a
    add a,a
    ld e,a
    ld d,0
    ld hl,fxDelay
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    call fxRnd
    push de
    ld e,FxRndD
    call mul8               ; до 4 с
    pop hl
    add a,l
    ld l,a
    jr nc,.d
    inc h
.d:
    ld (fwDelay),hl
    ; X = 512 + ((r - 128) * W >> 5): от -4 до 4 клеток сцены.
    call fxRnd
    ld e,FxW
    call mul16
    ld de,-128*FxW
    add hl,de
    ld b,5
.sx:
    sra h
    rr l
    djnz .sx
    ld de,512
    add hl,de
    ld (fwX),hl
    ; Y = 384 + W - (r * W >> 6): от -1 до 3 клеток вверх.
    call fxRnd
    ld e,FxW
    call mul16
    ld b,6
.sy:
    srl h
    rr l
    djnz .sy
    ex de,hl
    ld hl,384+FxW
    or a
    sbc hl,de
    ld (fwY),hl
    ; Цвет залпа: min(255, r + 85) для R, G, B.
    ld hl,fwSc
    ld b,3
.sc:
    call fxRnd
    add a,85
    jr nc,.sc1
    ld a,255
.sc1:
    ld (hl),a
    inc hl
    djnz .sc
    ld hl,fxGrad            ; 8 ступеней градиента, умноженные на цвет залпа
    ld de,fwCol
    ld b,8
.k:
    push bc
    ld bc,fwSc
    call .mix
    call .mix
    call .mix
    pop bc
    djnz .k
    ld hl,fxTraj
    ld (fwTP),hl
    ; Перестановка X и Y путей: смещения команд fwOx, fwOy — 0 и 2 или 2 и 0.
    call fxRnd
    and 1
    add a,a
    ld (fwOx+2),a
    inc a
    ld (fwOx1+2),a
    xor 3
    ld (fwOy+2),a
    inc a
    ld (fwOy1+2),a
    ; Искры: r — величина r >> 6, жизнь по r & 31.
    ld hl,fwPart
    ld b,FxNFw
.p:
    ld (hl),1               ; жива
    inc hl
    call fxRnd
    ld c,a
    and #c0
    ld (hl),a               ; класс величины * 64
    inc hl
    ld a,c
    and 31
    add a,a
    ld e,a
    ld d,0
    push hl
    ld hl,fxDu
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    pop hl
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    xor a
    ld (hl),a               ; u = 0
    inc hl
    ld (hl),a
    inc hl
    djnz .p
    xor a
    ld (fwT),a
    ret
; (DE) = (BC) * (HL) >> 8; BC, DE, HL — дальше.
.mix:
    push hl
    push de
    ld a,(bc)
    ld e,a
    ld a,(hl)
    call mul8
    pop de
    pop hl
    ld (de),a
    inc de
    inc hl
    inc bc
    ret

; -----------------------------------------------------------------------------
; Блёстки (тик B): 10 в секунду, живут 1 с, в круге 63 точки вокруг героя
; и дрейфуют наружу по готовым путям (fxGlPath, 64 направления). В буфер —
; смещение от героя в точках (X, Y по байту): место на экране fxDraw1
; считает каждый кадр от нынешнего X героя.
; -----------------------------------------------------------------------------
glTick:
    ld hl,(glPh)
    ld de,FxGlStep
    add hl,de
    ld (glPh),hl
    jr nc,.cls
    ld a,(glI)              ; новая блёстка в место glI
    add a,a
    add a,a
    ld e,a
    ld d,0
    ld hl,glPart
    add hl,de
    push hl
    call fxRnd              ; r: путь r & 63, величина r >> 7
    ld c,a
    and 63
    ld e,2*FxGlLife
    call mul16
    ld de,fxGlPath
    add hl,de
    ex de,hl
    pop hl
    ld (hl),FxGlLife
    inc hl
    ld a,c
    rlca
    and 1
    ld (hl),a
    inc hl
    ld (hl),e
    inc hl
    ld (hl),d
    ld a,(glI)
    inc a
    cp FxNGl
    jr c,.i
    xor a
.i:
    ld (glI),a
.cls:
    ld hl,(fxHx)            ; классы: герой - q / 2
    ld (xBX),hl
    ld hl,FxGlY
    ld (xBY),hl
    ld ix,fxQK+4*3
    ld hl,glK
    ld bc,#0200             ; 2 класса, буферы с 0-го
    call kSet
    ld hl,glPart
    ld b,FxNGl
.p:
    push bc
    ld a,(hl)
    or a
    call nz,glOne
    ld de,GL_REC
    add hl,de
    pop bc
    djnz .p
    ret

; glOne — живая блёстка HL: смещение с пути, вентиль, смещение в буфер.
; HL сохраняет.
glOne:
    push hl
    dec (hl)                ; тиков жизни - 1 (0 — после этого тика нет)
    inc hl
    ld a,(hl)               ; величина
    add a,a
    add a,a
    add a,a
    add a,low glK
    ld (xP),a               ; запись класса
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)               ; DE — путь
    ld a,(de)
    ld (xOx),a
    inc de
    ld a,(de)
    ld (xOy),a
    inc de
    ld (hl),d
    dec hl
    ld (hl),e               ; путь — на следующий тик
    ld a,(xP)
    ld l,a
    ld h,high glK
    ld a,(xOx)              ; X = герой - q / 2 + смещение
    ld e,a
    add a,a
    sbc a,a
    ld d,a
    ld a,(hl)
    inc l
    add a,e
    ld e,a
    ld a,(hl)
    inc l
    adc a,d
    ld d,a
    push de
    ld a,(xOy)              ; Y = FxGlY - q / 2 + смещение
    ld e,a
    add a,a
    sbc a,a
    ld d,a
    ld a,(hl)
    inc l
    add a,e
    ld e,a
    ld a,(hl)
    inc l
    adc a,d
    ld d,a
    ld b,(hl)               ; q
    inc l
    ld c,(hl)               ; стоимость
    inc l
    ld a,(hl)
    ld (xP),a               ; указатель буфера
    pop hl                  ; HL = X
    call gate
    jr c,.no
    ld a,(xP)               ; смещение — в буфер
    ld l,a
    ld h,high fxPtr
    ld e,(hl)
    inc l
    ld d,(hl)
    ld a,(xOx)
    ld (de),a
    inc de
    ld a,(xOy)
    ld (de),a
    inc de
    ld (hl),d
    dec l
    ld (hl),e
.no:
    pop hl
    ret

; kSet — записи классов (страница fxRem): X и Y частицы с углом в точке
; (xBX, xBY) - q / 2, q, стоимость, указатель буфера.
; Вход: B — классов, C — первый буфер, IX — fxQK первого класса, HL —
; первая запись (по 8 байт). Портит все, кроме IY.
kSet:
    ld e,(ix+1)             ; q / 2
    ld d,0
    push hl
    ld hl,(xBX)
    or a
    sbc hl,de
    ld (xT),hl
    ld hl,(xBY)
    or a
    sbc hl,de
    ex de,hl
    pop hl
    ld a,(xT)
    ld (hl),a
    inc l
    ld a,(xT+1)
    ld (hl),a
    inc l
    ld (hl),e
    inc l
    ld (hl),d
    inc l
    ld a,(ix+0)             ; q
    ld (hl),a
    inc l
    ld a,(ix+2)             ; (q + 7) / 8
    ld (hl),a
    inc l
    ld a,c
    add a,a
    add a,low fxPtr
    ld (hl),a
    inc l
    inc l
    inc c
    ld de,4
    add ix,de
    djnz kSet
    ret

; -----------------------------------------------------------------------------
; Снегопад (тик B): снежинки падают прямо вниз, ниже экрана — снова над
; ним; классы заданы местом (сначала малые шарики, потом большие, потом
; кристаллы). Включился — готовая раскладка (snInit0/1).
; Вход: HL — описатель снегопада, флаг C = 1 — снега нет.
; Портит все, кроме IY.
; -----------------------------------------------------------------------------
SN_ON equ 0                     ; 1 — снег идёт
SN_FL equ 1                     ; адрес снежинок (2)
SN_INI equ 3                    ; адрес раскладки (2)
SN_K equ 5                      ; первый класс k
SN_N equ 6                      ; снежинок трёх классов (3)
SN_V equ 9                      ; наименьшая скорость
SN_VN equ 10                    ; сколько значений скорости
SN_BUF equ 11                   ; первый буфер
SN_SZ equ 12                    ; байтов в снежинках

snTick:
    jr nc,.on
    ld (hl),0
    ret
.on:
    push hl
    pop ix
    ld a,(hl)
    or a
    jr nz,.run
    ld (hl),1               ; включился: готовая раскладка
    ld e,(ix+SN_FL)
    ld d,(ix+SN_FL+1)
    ld l,(ix+SN_INI)
    ld h,(ix+SN_INI+1)
    ld c,(ix+SN_SZ)
    ld b,0
    ldir
.run:
    ld a,(ix+SN_V)
    ld (xV),a
    ld a,(ix+SN_VN)
    ld (xVn),a
    ld a,(ix+SN_K)
    ld (xK),a
    ld a,(ix+SN_BUF)
    ld (xBuf),a
    ld a,(ix+SN_N+1)
    ld (xN1),a
    ld a,(ix+SN_N+2)
    ld (xN2),a
    ld a,(ix+SN_N)
    ld l,(ix+SN_FL)
    ld h,(ix+SN_FL+1)
    call snClass
    ld a,(xN1)
    call snClass
    ld a,(xN2)
    ; дальше snClass

; snClass — A снежинок класса xK с адреса HL, вершины — в буфер xBuf.
; Выход: HL — следующая снежинка; xK и xBuf — следующие.
snClass:
    or a
    jr z,.next
    ld ixl,a                ; счётчик снежинок
    push hl
    ld a,(xK)               ; величина класса — в команды цикла
    add a,a
    add a,a
    ld l,a
    ld h,high fxQK
    ld a,(hl)
    ld (xQ),a
    ld (snLoop.q2+1),a           ; q
    dec a
    ld (snLoop.q+1),a            ; q - 1
    inc l
    ld a,(hl)
    ld (xQh),a
    inc l
    ld a,(hl)
    ld (snLoop.c1+1),a           ; стоимость
    ld (snLoop.c2+1),a
    ld (snLoop.c3+1),a
    ld a,(xBuf)             ; DE — конец буфера
    add a,a
    add a,low fxPtr
    ld l,a
    ld h,high fxPtr
    ld e,(hl)
    inc l
    ld d,(hl)
    pop hl
    call snLoop
    push hl
    ld a,(xBuf)
    add a,a
    add a,low fxPtr
    ld l,a
    ld h,high fxPtr
    ld (hl),e
    inc l
    ld (hl),d
    pop hl
.next:
    ld a,(xK)
    inc a
    ld (xK),a
    ld a,(xBuf)
    inc a
    ld (xBuf),a
    ret

; snLoop — IXL снежинок с адреса HL: шаг вниз, ниже экрана — снова над ним,
; иначе вентиль (у снежинки не больше двух полос) и вершина в буфер DE.
snLoop:
    ld a,(hl)               ; дробь Y + дробь скорости
    inc hl
    add a,(hl)
    dec hl
    ld (hl),a
    inc hl
    inc hl
    ld a,(hl)               ; целые точки скорости + перенос
    inc hl
    adc a,(hl)              ; + Y
    ld (hl),a
    ld c,a
    inc hl
    ld a,(hl)
    adc a,0
    and #7f                 ; Y — 15 бит
    ld (hl),a
    cp 3
    jr nc,.hi               ; Y < 0 или Y >= 768
    ld b,a
    ld a,c                  ; первая полоса: Y / 32
    and #e0
    or b
    rlca
    rlca
    rlca
    push hl
    ld l,a
    ld h,high fxRem
    ld a,c
    and 31
.q: add a,0                ; (Y & 31) + q - 1
    cp 32
    jr nc,.two
.one:
    ld a,(hl)
.c1: sub 0
    jr c,.skip
    ld (hl),a
    pop hl                  ; вершина: Y, X (запись +5, +6)
    ld a,c
    ld (de),a
    inc de
    ld a,b
    ld (de),a
    inc de
    inc hl
    ldi
    ldi
    dec ixl
    jp nz,snLoop
    ret
.skip:
    pop hl
.skip1:
    inc hl
    inc hl
    inc hl
    dec ixl
    jp nz,snLoop
    ret
.two:
    ld a,l
    cp 23
    jr nc,.one              ; последняя полоса — одна
    ld a,(hl)
.c2: cp 0
    jr c,.skip
    inc l
    ld a,(hl)
.c3: sub 0
    jr c,.skip
    ld (hl),a
    dec l
    jr .one
.hi:
    cp #40
    jr c,.resp              ; Y >= 768: снова над экраном
    ld b,a                  ; Y < 0: видна, если Y + q > 0 (полоса 0)
    ld a,c
.q2: add a,0
    jr nc,.skip1
    jr z,.skip1
    push hl
    ld hl,fxRem
    jr .one
.resp:
    call snResp
    jr .skip1

; snResp — снежинка (HL — её Y >> 8) снова над экраном: X = 4r - q / 2,
; скорость V + (r * Vn >> 8), Y = -q, дробь 0. HL и DE сохраняет.
snResp:
    push hl
    push de
    call fxRnd
    ld l,a
    ld h,0
    add hl,hl
    add hl,hl
    ld a,(xQh)
    ld e,a
    ld d,0
    or a
    sbc hl,de
    ld (xT),hl              ; X
    call fxRnd
    ld c,a
    ld a,(xVn)
    ld e,a
    ld a,c
    call mul8
    ld c,a
    ld a,(xV)
    add a,c
    ld c,a                  ; скорость в 1/16 точки
    pop de
    pop hl
    push hl
    push de
    ld (hl),#7f             ; Y = -q
    dec hl
    ld a,(xQ)
    neg
    ld (hl),a
    dec hl
    ld a,c
    rrca
    rrca
    rrca
    rrca
    ld b,a
    and #0f
    ld (hl),a               ; целые точки скорости
    dec hl
    ld a,b
    and #f0
    ld (hl),a               ; дробь скорости * 16
    dec hl
    ld (hl),0               ; дробь Y
    pop de
    pop hl
    push hl
    inc hl
    ld bc,(xT)
    ld a,b
    rra
    ld a,c
    rra
    ld (hl),a               ; X >> 1
    inc hl
    ld a,b
    rra
    and #3f
    or #40
    ld (hl),a               ; X >> 9, VERTEX2F
    pop hl
    ret

; -----------------------------------------------------------------------------
; gate — вентиль строки FPGA. Вход: HL = X, DE = Y (верхний левый угол, со
; знаком), B = q (величина), C = (q + 7) / 8. Частица за экраном или без
; запаса хоть в одной своей полосе — флаг C = 1 (не рисовать); иначе её
; стоимость вычтена из запаса полос, флаг C = 0. HL, DE, C сохраняет.
; -----------------------------------------------------------------------------
gate:
    ld a,h
    cp 4
    jr c,.xok               ; X 0..1023
    inc a
    jr nz,.no               ; X < -256 или X >= 1024
    ld a,l
    add a,b
    jr nc,.no               ; X + q < 0
    jr z,.no                ; X + q = 0
.xok:
    push hl
    ld a,d
    cp 3
    jr c,.ypos
    inc a
    jr nz,.no1              ; Y < -256 или Y >= 768
    ld a,e
    add a,b
    jr nc,.no1              ; Y + q < 0
    jr z,.no1               ; Y + q = 0
    dec a                   ; Y + q - 1: последняя строка, полосы с 0-й
    rlca
    rlca
    rlca
    and 7
    ld b,a
    inc b
    ld hl,fxRem
    jr .sub
.ypos:
    ld a,e                  ; первая полоса: Y / 32
    and #e0
    or d
    rlca
    rlca
    rlca
    ld l,a
    ld h,high fxRem
    ld a,e
    and 31
    dec a
    add a,b                 ; (Y & 31) + q - 1
    rlca
    rlca
    rlca
    and 7                   ; ещё полос
    jr nz,.many
    ld a,(hl)               ; одна полоса
    sub c
    jr c,.no1
    ld (hl),a
    pop hl
    ret
.many:
    ld b,a
    add a,l
    cp 24
    jr c,.in
    ld a,23                 ; ниже экрана — до последней полосы
    sub l
    ld b,a
.in:
    inc b
; B полос с L: вычесть из каждой; не хватило — вернуть вычтенное.
.sub:
    ld a,b
    ld (xNb),a
.s:
    ld a,(hl)
    sub c
    jr c,.fail
    ld (hl),a
    inc l
    djnz .s
    pop hl
    or a
    ret
.fail:
    ld a,(xNb)
    sub b
    jr z,.no1
    ld b,a
.r:
    dec l
    ld a,(hl)
    add a,c
    ld (hl),a
    djnz .r
.no1:
    pop hl
.no:
    scf
    ret

; putV — вершина VERTEX2F(X = HL, Y = DE) в буфер; A — младший байт адреса
; его указателя в fxPtr. Портит A, BC, HL.
putV:
    push hl
    ld l,a
    ld h,high fxPtr
    ld c,(hl)
    inc l
    ld b,(hl)               ; BC — конец буфера
    ex (sp),hl              ; HL = X, [указатель + 1]
    ld a,e
    ld (bc),a               ; Y, младший
    inc bc
    ld a,l                  ; бит 7 — бит 0 X, 0..6 — Y >> 8
    rrca
    xor d
    and #80
    xor d
    ld (bc),a
    inc bc
    ld a,h
    rra
    ld a,l
    rra
    ld (bc),a               ; X >> 1
    inc bc
    ld a,h
    rra
    and #3f
    or #40
    ld (bc),a               ; X >> 9 и код VERTEX2F
    inc bc
    pop hl
    ld (hl),b
    dec l
    ld (hl),c
    ret

; fxRnd — A = случайный байт (xorshift 7, 9, 8; старший байт), как FX.rnd.
; Портит только A.
fxRnd:
    push hl
    ld hl,(fxRng)
    ld a,h
    rra
    ld a,l
    rra
    xor h
    ld h,a
    ld a,l
    rra
    ld a,h
    rra
    xor l
    ld l,a
    xor h
    ld h,a
    ld (fxRng),hl
    pop hl
    ret

; mul16 — HL = A * E; mul8 — A = A * E >> 8 (HL сохраняет). BC, DE
; сохраняют оба.
mul16:
    push bc
    push de
    ld d,0
    ld h,d
    ld l,d
    ld b,8
.m:
    add hl,hl
    rla
    jr nc,.s
    add hl,de
.s:
    djnz .m
    pop de
    pop bc
    ret
mul8:
    push hl
    call mul16
    ld a,h
    pop hl
    ret

; -----------------------------------------------------------------------------
; fxDraw0..2 — слова эффектов в список отображения (каждый кадр, из
; finDraw). Вход и выход: DE — конец списка. Портят все, кроме DE и IY.
; fxDraw0 — после тайлов Bgnd: снег 1. fxDraw1 — после героя: блёстки и
; белый цвет. fxDraw2 — после тайлов Fwd: снег 2, цвет залпа, искры.
; -----------------------------------------------------------------------------
fxDraw0:
    ld a,(fxLevel)
    cp 2                    ; снег 1 — с 64000
    ret c
    call fxHeadDL
    ld bc,#0500             ; буферы 5..7, классы 0..2
    jp emitK
fxDraw1:
    ld a,(fxSuper)
    or a
    ret z
    call fxHeadDL
    xor a
    call glEmit
    ld a,1
    call glEmit
    ld hl,fxWhite
    ld bc,4
    ldir
    ret
fxDraw2:
    ld a,(fxLevel)
    or a
    ret z
    call fxHeadDL
    ld a,(fxLevel)
    cp 3                    ; снег 2 — с 128000
    jr c,.fw
    ld bc,#0805             ; буферы 8..10, классы 5..7
    call emitK
.fw:
    ld hl,fwWord
    ld bc,4
    ldir
    ld bc,#0208             ; буферы 2..4, классы 8..10

; emitK — три класса: слова класса C и буфер B, потом C + 1 и B + 1...
emitK:
    ld a,3
.k:
    push af
    push bc
    ld a,c
    call setDL
    pop bc
    push bc
    call bufDL
    pop bc
    inc b
    inc c
    pop af
    dec a
    jr nz,.k
    ret

; glEmit — блёстки класса A: слова класса, цвет и вершины от X героя.
glEmit:
    ld (xC),a
    add a,3
    call setDL
    ld a,(xC)
    add a,a
    add a,a
    ld l,a
    ld h,0
    ld bc,fxGlW
    add hl,bc
    ld bc,4
    ldir
    ld a,(xC)               ; угол: герой - q / 2, FxGlY - q / 2
    add a,3
    add a,a
    add a,a
    inc a
    ld l,a
    ld h,high fxQK
    ld c,(hl)
    ld b,0
    ld hl,(fxHx)
    or a
    sbc hl,bc
    ld (xBX),hl
    ld hl,FxGlY
    or a
    sbc hl,bc
    ld (xBY),hl
    ld a,(xC)               ; HL — начало буфера, IXL — блёсток
    add a,a
    ld c,a
    ld b,0
    ld hl,fxBufs
    add hl,bc
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld a,c
    add a,low fxPtr
    ld c,a
    ld b,high fxPtr
    ld a,(bc)
    sub l
    ret z
    rrca
    and #7f
    ld ixl,a
.e:
    ld a,(hl)               ; X = угол + смещение X
    inc hl
    push hl
    ld c,a
    add a,a
    sbc a,a
    ld b,a
    ld hl,(xBX)
    add hl,bc
    ex (sp),hl
    ld a,(hl)               ; Y = угол + смещение Y
    inc hl
    push hl
    ld c,a
    add a,a
    sbc a,a
    ld b,a
    ld hl,(xBY)
    add hl,bc
    ld b,h
    ld c,l                  ; BC = Y
    pop hl
    ex (sp),hl              ; HL = X
    ld a,c
    ld (de),a
    inc de
    ld a,l
    rrca
    xor b
    and #80
    xor b
    ld (de),a
    inc de
    ld a,h
    rra
    ld a,l
    rra
    ld (de),a
    inc de
    ld a,h
    rra
    and #3f
    or #40
    ld (de),a
    inc de
    pop hl
    dec ixl
    jr nz,.e
    ret

; setDL — слова класса A (адрес, раскладка, размер) в список DE.
; Портит A, BC, HL.
setDL:
    ld l,a
    add a,a
    add a,l
    add a,a
    add a,a                 ; 12 * k
    ld l,a
    ld h,0
    ld bc,fxSetK
    add hl,bc
    ld bc,12
    ldir
    ret

; bufDL — буфер B в список DE. Портит A, BC, HL.
bufDL:
    ld a,b
    add a,a
    ld c,a
    add a,low fxPtr
    ld l,a
    ld h,high fxPtr
    ld a,(hl)
    inc l
    ld h,(hl)
    ld l,a                  ; HL — конец буфера
    push hl
    ld b,0
    ld hl,fxBufs
    add hl,bc
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a                  ; HL — начало
    pop bc
    ld a,c
    sub l
    ld c,a
    ld a,b
    sbc a,h
    ld b,a
    or c
    ret z
    ldir
    ret

; fxHeadDL — палитра PFX, масштаб 1:1, ячейка 0. Портит BC, HL.
fxHeadDL:
    ld hl,fxHead
    ld bc,16
    ldir
    ret
fxWhite: dd #04ffffff

; --- Таблицы (tools/finale_fx.py) --------------------------------------------
    include "../Build/finale_fx.inc"

; --- Начала буферов -------------------------------------------------------------
fxBufs:
    dw bufGl0,bufGl1,bufFw0,bufFw1,bufFw2
    dw bufS00,bufS01,bufS02,bufS10,bufS11,bufS12

; --- Описатели снегопадов -------------------------------------------------------
snSys0: db 0
    dw sn0Fl,snInit0
    db 0,FxSn0N0,FxSn0N1,FxSn0N2,FxSn0V,FxSn0Vn,5,SN_REC*FxNSn0
snSys1: db 0
    dw sn1Fl,snInit1
    db 5,FxSn1N0,FxSn1N1,FxSn1N2,FxSn1V,FxSn1Vn,8,SN_REC*FxNSn1

; --- Состояние ----------------------------------------------------------------
fxRng: dw FxSeed
fxState: db 0                   ; ступень + 4 * облик (смена — буферы с нуля)
fxPar: db 0                     ; 0 — следующий тик A, 1 — B
fxLevel: db 0
fxSuper: db 0
fxHx: dw 0                      ; X героя на экране
fwDelay: dw 0                   ; тиков до залпа
fwT: db 255                     ; тик залпа; 255 — залпа нет
fwX: dw 0                       ; центр залпа на экране
fwY: dw 0
fwSc: ds 3                      ; цвет залпа
fwCol: ds 24                    ; 8 ступеней градиента залпа: R, G, B
fwTP: dw 0                      ; пути искр на следующем тике
fwWord: dd #04ffffff            ; COLOR_RGB искр
glPh: dw 0                      ; доля секунды до новой блёстки
glI: db 0                       ; куда следующую
xA: db 0                        ; рабочие ячейки
xT: dw 0
xBX: dw 0
xBY: dw 0
xP: db 0
xC: db 0
xK: db 0
xBuf: db 0
xQ: db 0
xQh: db 0
xV: db 0
xVn: db 0
xN1: db 0
xN2: db 0
xOx: db 0
xOy: db 0
xNb: db 0

; Запас полос, концы буферов и записи классов — в одной странице 256 байт.
    align 256
fxRem: ds 32
fxPtr: ds 32
fwK: ds 32
glK: ds 16

fwPart: ds FW_REC*FxNFw
glPart: ds GL_REC*FxNGl
sn0Fl: ds SN_REC*FxNSn0
sn1Fl: ds SN_REC*FxNSn1
bufGl0: ds 2*FxNGl
bufGl1: ds 2*FxNGl
bufFw0: ds 4*FxNFw
bufFw1: ds 4*FxNFw
bufFw2: ds 4*FxNFw
bufS00: ds 4*FxSn0N0
bufS01: ds 4*FxSn0N1
bufS02: ds 4*FxSn0N2
bufS10: ds 4*FxSn1N0
bufS11: ds 4*FxSn1N1
bufS12: ds 4*FxSn1N2
