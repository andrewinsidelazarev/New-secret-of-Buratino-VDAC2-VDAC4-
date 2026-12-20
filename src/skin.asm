; =============================================================================
; skin.asm — зимний и новогодний облик улиц, как в Unity (MapModule:
; UpdateWinterSkinMap, UpdateNewYearSkinMap, TileAnimatedReplacement).
; Лежит на странице SkinCodePage и работает в окне #C000. Таблицы —
; Build/skin.inc (tools/story.py), фрагменты списка — Build/video_skin.inc
; (tools/video.py), картинки — в блоке R памяти FT812 (upload.asm).
;
; Порядок рисования в Unity: тайлы (0) < зима ряд 0 (1) < ряд 1 (2) < ряд 2
; и снег (3) < ряд 3 (4) < Новый год (5) < все актёры (14..26). render
; вызывает skinPass сразу после тайлов, до героя и актёров.
; =============================================================================

; skinPass — render после тайлов (страница уже в окне #C000).
; Вход: DE — конец списка. Выход: DE сдвинут. Портит всё, кроме DE.
skinPass:
    ; Без окна сообщения (winCull = 0) клетки 9 видимых столбцов один раз
    ; разбираются в буфер wCells: оба прохода берут спрайты прямо из него.
    ; С окном — прежний путь (rowCullCalc, cellHidden) по каждой клетке.
    ld a,(winCull)
    or a
    call z,wBuild
    ld a,(winterOn)
    or a
    call nz,winterPass
    ld a,(nyOn)
    or a
    ret z
    jp nyPass

; -----------------------------------------------------------------------------
; winterPass — зимние спрайты 64x80 логических точек (32x40 точек картинки
; с удвоением) поверх тайлов: на 8 точек выше и ниже клетки. Ряды сверху
; вниз — нижний закрывает свес верхнего. Каждый спрайт — одно слово
; VERTEX2II (ячейка = номер спрайта, ручка 0). VERTEX2II знает только
; X 0..511, поэтому 9 столбцов идут группами 0-3, 4-7 и 8, а для каждой
; группы VERTEX_TRANSLATE_X сдвигает начало на 512 точек. Спрайты разных
; столбцов не перекрываются, так что порядок «группа, ряд, столбец» даёт ту
; же картинку, что «ряд, столбец». Снег (snow.asm) — между рядами 2 и 3:
; пока он идёт, ряды 0..2 и ряд 3 идут двумя проходами.
; -----------------------------------------------------------------------------
winterPass:
    emit WinterSetDL, WinterSetDLLen
    ld hl,#ff00
    ld bc,#2c01             ; VERTEX_TRANSLATE_Y(-256): -16 физ. точек
    call put4
    xor a
    ld (wRowLo),a
    ld a,(visN)
    or a
    ld a,4
    jr z,.all               ; снега не видно — все 4 ряда сразу
    dec a
.all:
    ld (wRowHi),a
    call .rows
    ld a,(wRowHi)
    cp 4
    jr z,.end
    emit SnowSetDL, SnowSetDLLen
    ld hl,snowDraw
    call inSnow             ; снежинки (страница SnowPage)
    emit WinterSetDL, WinterSetDLLen
    ld hl,#ff00
    ld bc,#2c01
    call put4               ; VERTEX_TRANSLATE_Y(-256) снова
    ld a,3
    ld (wRowLo),a
    inc a
    ld (wRowHi),a
    call .rows              ; ряд 3
.end:
    ld hl,0
    ld bc,#2b00
    call put4               ; VERTEX_TRANSLATE_X(0)
    ld hl,0
    ld bc,#2c00
    jp put4                 ; VERTEX_TRANSLATE_Y(0)

; .rows — ряды wRowLo..wRowHi-1 по группам столбцов.
.rows:
    ld hl,(startX)
    add hl,hl               ; X первого столбца в физ. точках (-126..0)
    ld a,(oddPixel)
    or a
    jr z,.even
    dec hl                  ; мир сдвинут на точку влево (см. worldVertex)
.even:
    ld (wBase),hl
    xor a
    ld (wGroup),a
.group:
    ld hl,(wBase)
    ld a,(wGroup)
    add a,a
    add a,h
    ld h,a                  ; + 512 точек на группу
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl               ; в 1/16 точки
    ld a,h
    rla
    sbc a,a
    and 1
    ld c,a                  ; бит 16 — знак
    ld b,#2b                ; VERTEX_TRANSLATE_X
    call put4
    ld a,(wRowLo)
    ld (wRow),a
    ld a,(winCull)
    or a
    jp z,.fRow              ; окна нет — клетки из буфера wCells
.row:
    ; Спрайт ряда r занимает Y = 128r-16 .. 128r+144: под окном он целиком,
    ; только если окно закрывает весь этот промежуток.
    ld a,(wRow)
    ld h,a
    ld l,0
    srl h
    rr l                    ; HL = 256r/2 = 128r
    push hl
    ld bc,16
    add hl,bc
    ld b,h
    ld c,l                  ; BC = низ - 128 (как cullBottom)
    pop hl
    ld a,l
    sub 16
    ld l,a
    jr nc,.top
    dec h                   ; HL = 128r - 16
.top:
    call rowCullCalc
    ld a,(wGroup)
    add a,a
    add a,a
    ld (wCol),a             ; первый столбец группы: 0, 4, 8
.col:
    call mapTile            ; A = тайл, HL портит
    cp 255
    jr z,.next
    ld l,a
    ld h,high winterTab
    ld a,(hl)
    and 127
    cp 127
    jr z,.next              ; у тайла нет зимнего спрайта
    ld c,a
    cp 23                   ; дерево: 23/25 и 24/26 — по столбцу
    jr z,.tree
    cp 24
    jr nz,.cull
.tree:
    ld a,(wMapCol)
    ld l,a
    ld h,high colParity
    ld a,(hl)
    add a,c
    ld c,a
.cull:
    call colX               ; HL = X клетки (логич.)
    call cellHidden
    jr c,.next
    ld a,c
    ld (de),a               ; VERTEX2II: ячейка, ручка 0
    inc de
    xor a
    ld (de),a
    inc de
    ld a,(wRow)
    add a,a
    add a,a
    add a,a
    ld (de),a               ; Y = 128r (биты 12..20 слова)
    inc de
    ld a,(wCol)
    and 3
    rlca
    rlca
    rlca
    rlca
    or #80
    ld (de),a               ; X = 128*(c mod 4) (биты 21..29), код 10
    inc de
.next:
    ld a,(wCol)
    inc a
    ld (wCol),a
    cp 9
    jr z,.rowDone
    and 3
    jr nz,.col
.rowDone:
    ld a,(wRow)
    inc a
    ld (wRow),a
    ld hl,wRowHi
    cp (hl)
    jp c,.row
.groupDone:
    ld a,(wGroup)
    inc a
    ld (wGroup),a
    cp 3
    jp c,.group
    ret

; .fRow — то же без окна: ячейки берутся из wCells (wBuild), те же слова.
; HL идёт по буферу (по 2 байта на клетку), B — столбцов в группе (4, у
; последней группы — 1), C — байт 3 слова: #80 + X = 128*(столбец mod 4).
.fRow:
    ld a,(wRow)
    ld c,a
    add a,a
    add a,a
    add a,a
    ld (wY8),a              ; байт 2 слова: Y = 128r (биты 12..20)
    add a,c                 ; 9r — первая клетка ряда
    ld c,a
    ld a,(wGroup)
    add a,a
    add a,a                 ; + 4 * группа
    add a,c
    ld l,a
    ld h,0
    add hl,hl               ; по 2 байта на клетку
    ld bc,wCells
    add hl,bc
    ld a,(wGroup)
    cp 2
    ld b,4
    jr nz,.fCols
    ld b,1                  ; у третьей группы — только столбец 8
.fCols:
    ld c,#80
.fCol:
    ld a,(hl)               ; зимняя ячейка; 255 — спрайта нет
    inc hl
    inc hl
    cp 255
    jr z,.fNext
    ld (de),a               ; VERTEX2II: ячейка, ручка 0
    inc de
    xor a
    ld (de),a
    inc de
    ld a,(wY8)
    ld (de),a
    inc de
    ld a,c
    ld (de),a
    inc de
.fNext:
    ld a,c
    add a,#10               ; следующий столбец: X + 128 (бит 21 = 16 в байте 3)
    ld c,a
    djnz .fCol
    ld a,(wRow)
    inc a
    ld (wRow),a
    ld hl,wRowHi
    cp (hl)
    jr c,.fRow
    jr .groupDone

; -----------------------------------------------------------------------------
; wBuild — разобрать клетки 9 видимых столбцов (ряды 0..3) для проходов без
; окна. wCells[2*(9r + c)] — зимняя ячейка (номер спрайта; у дерева 23/24 —
; с поправкой colParity по столбцу карты), wCells[2*(9r + c) + 1] — ключ
; новогоднего спрайта (дверь 254 — венок 19 или пряник 27 в рядах 0 и 1);
; 255 — спрайта нет. Так же, как winterPass.col и nyPass.col по mapTile.
; Вход: first (младшие 6 бит — столбец карты экранного столбца 0), rowBuf.
; Портит A, AF', BC, HL; DE сохраняет.
; -----------------------------------------------------------------------------
wBuild:
    push de
    ld de,wCells
    ld b,0                  ; B = 64 * ряд
.row:
    ld a,(first)
    and 63
    ld c,a                  ; C = столбец карты 0..63
    ld a,9
.col:
    ex af,af'               ; A' — сколько столбцов ряда осталось
    ld a,c
    or b
    ld l,a
    ld h,high rowBuf
    ld a,(hl)               ; тайл
    cp 255
    jr z,.none
    ld l,a                  ; L = тайл: индекс в обеих таблицах
    ld h,high winterTab
    ld a,(hl)
    and 127
    cp 127
    jr z,.wNone             ; у тайла нет зимнего спрайта
    cp 23                   ; дерево: 23/25 и 24/26 — по столбцу
    jr z,.tree
    cp 24
    jr nz,.wPut
.tree:
    push hl                 ; L — тайл, он ещё нужен для nyTab
    ld h,high colParity
    ld l,c
    add a,(hl)
    pop hl
.wPut:
    ld (de),a
    inc de
    ld h,high nyTab
    ld a,(hl)
    cp 254
    jr nz,.nPut             ; 255 — нет спрайта, иначе ключ
    ld a,b
    cp #80
    ld a,255
    jr nc,.nPut             ; дверь в рядах 2 и 3 — без спрайта
    ld a,c
    and 7
    cp 3
    ld a,19                 ; венок
    jr nz,.nPut
    ld a,27                 ; пряник
.nPut:
    ld (de),a
    inc de
.next:
    inc c
    res 6,c                 ; C = (C + 1) mod 64
    ex af,af'
    dec a
    jr nz,.col
    ld a,b
    add a,64
    ld b,a
    jr nz,.row              ; после ряда 3: 192 + 64 = 256 -> 0
    pop de
    ret
.wNone:
    ld a,255
    jr .wPut
.none:
    ld a,255
    ld (de),a
    inc de
    ld (de),a
    inc de
    jr .next

; -----------------------------------------------------------------------------
; nyPass — новогодние спрайты (64x64, обрезаны по видимой части) поверх
; зимы. У каждого свой описатель NyDescDL (палитра, картинка, размер) и
; сдвиг NyOffX/NyOffY от угла клетки. Двери 5, 112, 133 (nyTab = 254):
; в рядах 0 и 1 — венок 19, а в столбцах 3, 11, 19... — пряник 27.
; Анимированные — кадр своей группы из nyCur (nyStep).
; -----------------------------------------------------------------------------
nyPass:
    emit NySetDL, NySetDLLen
    ld hl,0
    ld (drawY),hl
    ld hl,wCells+1
    ld (nyPtr),hl           ; ключи из wBuild: каждый второй байт буфера
    xor a
    ld (wRow),a
.row:
    ld hl,(drawY)
    ld b,h
    ld c,l
    call rowCullCalc        ; клетка 64x64 под окном — как у тайлов
    xor a
    ld (wCol),a
.col:
    ld a,(winCull)
    or a
    jr nz,.slow
    ld hl,(nyPtr)           ; окна нет: ключ уже разобран (wBuild)
    ld a,(hl)
    inc hl
    inc hl
    ld (nyPtr),hl
    cp 255
    jr z,.next
    jr .anim
.slow:
    call mapTile
    cp 255
    jr z,.next
    ld l,a
    ld h,high nyTab
    ld a,(hl)
    cp 255
    jr z,.next
    cp 254
    jr nz,.anim
    ld a,(wRow)             ; дверь: только верхняя половина (ряды 0, 1)
    cp 2
    jr nc,.next
    ld a,(wMapCol)
    and 7
    cp 3
    ld a,19                 ; венок
    jr nz,.anim
    ld a,27                 ; пряник
.anim:
    ld l,a
    ld h,high nyCur
    ld b,(hl)
    inc b
    jr z,.static            ; 255 — без анимации
    dec b
    ld a,b
.static:
    ld (wSprite),a
    call colX
    call cellHidden
    jr c,.next
    ld a,(wSprite)
    ld hl,NyDescDL
    call descriptor         ; 16 байт описателя спрайта
    ld a,(wSprite)
    ld c,a
    ld b,0
    ld hl,NyOffY
    add hl,bc
    ld a,(hl)
    add a,a                 ; сдвиг по Y в физ. точках
    ld hl,(drawY)
    push hl
    add a,l
    ld l,a
    jr nc,.y
    inc h
.y:
    ld (drawY),hl
    ld hl,NyOffX
    add hl,bc
    ld c,(hl)
    call colX
    add hl,bc               ; X = клетка + сдвиг (логич.)
    call worldVertex
    pop hl
    ld (drawY),hl
.next:
    ld a,(wCol)
    inc a
    ld (wCol),a
    cp 9
    jp c,.col
    ld hl,(drawY)
    ld bc,128
    add hl,bc
    ld (drawY),hl
    ld a,(wRow)
    inc a
    ld (wRow),a
    cp 4
    jp c,.row
    emit PalGameDL, 4       ; PALETTE_SOURCE(0) — палитра игры
    ret

; mapTile — тайл ряда wRow и экранного столбца wCol: A = rowBuf[ряд*64 +
; (first + столбец) mod 64]; wMapCol = столбец карты. Портит HL.
mapTile:
    ld a,(first)
    ld l,a
    ld a,(wCol)
    add a,l
    and 63
    ld (wMapCol),a
    ld l,a
    ld a,(wRow)
    rrca
    rrca                    ; ряд * 64
    or l
    ld l,a
    ld h,high rowBuf
    ld a,(hl)
    ret

; colX — HL = X клетки экранного столбца wCol: startX + 64*wCol. Портит A.
colX:
    ld a,(wCol)
    ld l,a
    ld h,0
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    push bc
    ld bc,(startX)
    add hl,bc
    pop bc
    ret

; rowCullCalc — wCullRow = 1, если окно (winCull) закрывает строки от HL до
; BC + 128 (физ.): cullTop <= HL и BC <= cullBottom. Портит A, HL.
rowCullCalc:
    xor a
    ld (wCullRow),a
    ld a,(winCull)
    or a
    ret z
    bit 7,h
    ret nz                  ; верх выше экрана — не прячем
    push bc
    ld bc,(cullTop)
    or a
    sbc hl,bc
    pop bc
    ret c
    ld hl,(cullBottom)
    or a
    sbc hl,bc
    ret c
    ld a,1
    ld (wCullRow),a
    ret

; cellHidden — флаг C = 1, если клетка с X = HL (логич.) в ряду под окном
; (wCullRow) целиком спрятана: как у тайлов в render. HL не меняется.
cellHidden:
    ld a,(wCullRow)
    or a
    ret z                   ; C = 0
    bit 7,h
    jr nz,.shown            ; левее экрана
    push bc
    push hl
    ld bc,(cullLo)
    or a
    sbc hl,bc
    pop hl
    jr c,.shownBc
    ld b,h
    ld c,l
    ld hl,(cullHi)
    or a
    sbc hl,bc
    ld h,b
    ld l,c
    pop bc
    ccf                     ; cullHi >= X — спрятана (C = 1)
    ret
.shownBc:
    pop bc
.shown:
    or a
    ret

; put4 — записать в список слово из L, H, C, B. DE += 4.
put4:
    ld a,l
    ld (de),a
    inc de
    ld a,h
    ld (de),a
    inc de
    ld a,c
    ld (de),a
    inc de
    ld a,b
    ld (de),a
    inc de
    ret

; -----------------------------------------------------------------------------
; tilesFast — тайлы карты, когда окна сообщения нет (winCull = 0). Картинка
; та же, что у цикла тайлов в render (render.asm), но проход быстрее:
; - одна команда VERTEX_TRANSLATE_X сдвигает весь слой на X первого столбца,
;   и вершина тайла ряда r и столбца k всегда одна: (128k, 128r) физ. точек.
;   Её готовое слово VERTEX2F берётся из таблицы tVtx;
; - описатель идёт через tileDesc (render.asm): у соседних тайлов с той же
;   раскладкой — одно слово BITMAP_SOURCE;
; - счётчики живут в половинках IX (IXH — индекс тайла в rowBuf, IXL —
;   сколько столбцов ряда осталось), а не в памяти.
; Вход: startX, first, oddPixel, winterOn, darkRow, language, rowBuf,
;       curAnimTile, tileKey = 255, DE. Выход: DE сдвинут, drawY = 512 (как
;       после цикла render). first не меняется. Портит A, BC, HL, IX, флаги.
; -----------------------------------------------------------------------------
tilesFast:
    ld hl,(startX)
    add hl,hl               ; X первого столбца в физ. точках (-126..0)
    ld a,(oddPixel)
    or a
    jr z,.even
    dec hl                  ; мир сдвинут на точку влево (см. worldVertex)
.even:
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl               ; в 1/16 точки
    ld a,h
    rla
    sbc a,a
    and 1
    ld c,a                  ; бит 16 — знак
    ld b,#2b                ; VERTEX_TRANSLATE_X
    call put4
    ld hl,tVtx
    ld (tVp),hl             ; вершина первого тайла
    ld a,(first)
    ld (tRow),a             ; индекс первого тайла ряда 0
.row:
    ld a,(tRow)
    ld ixh,a
    ld ixl,9
.tile:
    ld a,ixh
    ld l,a
    ld h,high rowBuf
    ld c,(hl)               ; C = номер тайла
    inc c
    jr z,.blank             ; 255 — пусто (inc даёт 0)
    dec c
    ld a,(winterOn)
    or a
    jr z,.noSnow
    ld h,high winterTab     ; зимой тайл, целиком закрытый зимним
    ld l,c                  ; спрайтом, не рисуется (бит 7)
    bit 7,(hl)
    jr nz,.blank
.noSnow:
    ld a,(darkRow)
    or a
    jr nz,.dark
.lit:
    ld h,high curAnimTile
    ld l,c
    ld a,(hl)               ; кадр анимации или 255
    cp 255
    jr nz,.anim
    ld a,(language)
    or a
    jr nz,.lang
.base:
    ld a,c
    ld hl,TileDL
.desc:
    call tileDesc           ; описатель номер A из таблицы HL
    ld hl,(tVp)
    ldi
    ldi
    ldi
    ldi                     ; вершина (128k, 128r)
    ld (tVp),hl
.step:
    ; Следующий столбец по кольцу 0..63, ряд (биты 6..7) тот же: из нового
    ; индекса берутся младшие 6 бит, из старого — остальные.
    ld a,ixh
    ld b,a
    inc a
    xor b
    and 63
    xor b
    ld ixh,a
    dec ixl
    jp nz,.tile
    ld a,(tRow)
    add a,64                ; следующий ряд rowBuf
    ld (tRow),a
    ld hl,first
    cp (hl)
    jr nz,.row              ; после ряда 3 индекс вернулся к first
    ld hl,0
    ld bc,#2b00
    call put4               ; VERTEX_TRANSLATE_X(0)
    ld hl,512
    ld (drawY),hl
    ret
.blank:
    ld hl,(tVp)             ; тайл не рисуем: только вершину пропускаем
    ld bc,4
    add hl,bc
    ld (tVp),hl
    jr .step
.dark:
    ; Тёмная улица: стены 0 и проход 226 — чёрная дыра 127.
    ld a,c
    or a
    jr z,.black
    cp 226
    jr nz,.lit
.black:
    ld c,127
    jr .lit
.anim:
    ld hl,AnimDL            ; A = кадр анимации
    jr .desc
.lang:
    ; Английская вывеска: LangTileMap[номер] — номер в LangTileDL или 255.
    ld b,0
    ld hl,LangTileMap
    add hl,bc
    ld a,(hl)
    cp 255
    jr z,.base
    ld hl,LangTileDL
    jr .desc

; tVtx — слова VERTEX2F (128k, 128r) для 4 рядов по 9 столбцов.
tVtx:
    dd #40000000,#40400000,#40800000,#40c00000,#41000000,#41400000,#41800000,#41c00000,#42000000   ; ряд 0
    dd #40000080,#40400080,#40800080,#40c00080,#41000080,#41400080,#41800080,#41c00080,#42000080   ; ряд 1
    dd #40000100,#40400100,#40800100,#40c00100,#41000100,#41400100,#41800100,#41c00100,#42000100   ; ряд 2
    dd #40000180,#40400180,#40800180,#40c00180,#41000180,#41400180,#41800180,#41c00180,#42000180   ; ряд 3
tVp: dw 0                   ; tilesFast: вершина текущего тайла в tVtx
tRow: db 0                  ; tilesFast: индекс первого тайла текущего ряда

; -----------------------------------------------------------------------------
; nyStep — один кадр новогодней анимации (как animStep в game.asm, но кадр
; пишется в nyCur[ключ]). Ключ — значение, которое ставит таблица (кадр 0
; группы; у ёлки внизу — кадр 2, как в Unity). Вызывает update через inSkin.
; -----------------------------------------------------------------------------
nyStep:
    ld a,(nyReady)
    or a
    call z,nyInit
    ld ix,nyDefs
    ld iy,nyState
.loop:
    ld a,(ix+0)
    cp 255
    ret z
    ld l,(iy+0)
    ld h,(iy+1)
    dec hl
    ld (iy+0),l
    ld (iy+1),h
    ld a,h
    or l
    jr nz,.skip
    ld a,(iy+2)
    inc a
    cp (ix+1)
    jr c,.frame
    xor a
.frame:
    ld (iy+2),a
    ld e,a
    add a,a
    add a,a
    add a,e
    add a,2
    ld e,a
    ld d,0
    push ix
    add ix,de               ; IX — на нужный кадр
    ld a,(ix+0)             ; A = картинка
    call animDuration       ; новый счётчик (game.asm, A не портит)
    pop ix
    ld l,(ix+0)
    ld h,high nyCur
    ld (hl),a
.skip:
    ld b,(ix+1)
    inc ix
    inc ix
    ld de,5
.frames:
    add ix,de
    djnz .frames
    add iy,de
    jr .loop

nyInit:
    ld a,1
    ld (nyReady),a
    ld ix,nyDefs
    ld iy,nyState
.def:
    ld a,(ix+0)
    cp 255
    ret z
    ld l,a
    ld b,(ix+1)
    ld a,(ix+2)
    ld h,high nyCur
    ld (hl),a               ; кадр 0
    ld (iy+2),0
    ld (iy+3),low 8462
    ld (iy+4),high 8462
    inc ix
    inc ix
    call animDuration
    ld de,5
.frames:
    add ix,de
    djnz .frames
    add iy,de
    jr .def

wBase: dw 0                 ; X первого столбца (физ.) для зимы
wCells: ds 72               ; wBuild: на клетку (9 столбцов x 4 ряда) зимняя ячейка и ключ Нового года
nyPtr: dw 0                 ; nyPass без окна: следующий ключ в wCells
wY8: db 0                   ; winterPass.fRow: байт 2 слова VERTEX2II (Y ряда)
wGroup: db 0                ; группа столбцов зимы: 0, 1, 2
wRow: db 0                  ; ряд 0..3
wRowLo: db 0                ; winterPass: первый ряд прохода
wRowHi: db 0                ;   ряд после последнего
wCol: db 0                  ; экранный столбец 0..8
wMapCol: db 0               ; столбец карты 0..63
wCullRow: db 0              ; 1 — ряд под окном
wSprite: db 0               ; новогодний спрайт
nyReady: db 0               ; 1 — nyInit уже был
