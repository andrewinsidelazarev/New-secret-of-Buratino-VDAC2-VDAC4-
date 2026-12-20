; =============================================================================
; window.asm — окно сообщения, как в Unity (MenuTilemapView.SetMenu 35161..35164).
;
; Сообщение в Unity — одно окно поверх игрового поля: прямоугольник клеток 8x8
; на экране 32x24 (клетка = 32 физические точки, 16 логических по X). В окне:
;   заливка цветом 0 внутри рамки;
;   рамка в одну клетку по краю: узор (тонкая линия и шашечки) цветом 2 на
;     фоне цвета 3;
;   если есть значок — рамка значка 6x6 клеток справа (узор цветом 4 на фоне
;     цвета 5), внутри чёрный квадрат и картинка значка;
;   весь текст сразу, буквами цвета 1.
; Окно целиком описывает заголовок сообщения (делает tools/story.py, window):
;   +0 x, +1 y, +2 w, +3 h — прямоугольник в клетках;
;   +4 цвет заливки, +5 цвет букв — номера в WinColorsDL (video.py);
;   +6 палитра рамки, +7 палитра рамки значка — номера в WinPalettes;
;   +8 значок (номер в winIcons, 255 — без значка);
;   +9 верхняя строка текста (клетка); +10 звук при открытии огнём.
; За заголовком — строки текста в формате lines (render.asm).
;
; Как рисуем на FT812 (все размеры — физические точки, X вершины — логический):
;   заливки — картинка 1x1 точка нужного цвета (WinTexelDL), растянутая
;     BITMAP_SIZE на весь прямоугольник (масштаб A = E = 0);
;   рамка — восемь готовых кусков (углы и средние полосы, video.py) с
;     палитрой из двух цветов: 0 — фон рамки, 1 — узор. Так на каждой строке
;     экрана рамка — одна картинка, а не фон и узор поверх него.
; =============================================================================

WinHeader equ 11            ; байт заголовка окна

; -----------------------------------------------------------------------------
; window — нарисовать окно текущего сообщения (message).
; Вход:  message, language, DE — конец списка. Выход: DE сдвинут.
; Портит всё, кроме DE; окно PAGE3 = банк текста.
; Вызывает: render (mode 2 и 4).
; -----------------------------------------------------------------------------
window:
    call winLoad            ; заголовок -> winX..winSound
; Заливка внутри рамки (рамка свою клетку по краю закрасит сама).
    emit WinTexelDL, WinTexelDLLen
    ld a,(winFill)
    ld hl,(winX)            ; L = x, H = y
    inc l
    inc h
    ld bc,(winW)            ; C = w, B = h
    dec c
    dec c
    dec b
    dec b
    call cellRect
    ld a,(winFramePal)
    ld hl,(winX)
    ld bc,(winW)
    call frame
    ld a,(winIcon)
    inc a                   ; 255 -> 0: значка нет
    call nz,iconBox
; Текст: шрифт FontDL (белые буквы), COLOR_RGB — цвет букв.
    emit FontDL, FontDLLen
    ld a,(winInk)
    call winColor
    ld a,32
    ld (linePitch),a        ; строки через клетку (32 физ. точки)
    ld a,(winTop)
    call times32
    ld b,h
    ld c,l                  ; BC = Y первой строки
    ld hl,(message)
    push bc
    ld bc,WinHeader
    add hl,bc               ; строки — сразу за заголовком
    pop bc
    call lines
    emit WhiteDL, WhiteDLLen
    ret

; -----------------------------------------------------------------------------
; winLoad — скопировать заголовок окна текущего сообщения в winX..winSound.
; Портит A, BC, HL; окно PAGE3 = банк текста. DE сохраняется.
; Вызывают: window, render (проверка, закрывает ли окно всё поле).
; -----------------------------------------------------------------------------
winLoad:
    ld hl,(message)
    call mapText            ; HL -> окно #C000
    push de
    ld de,winX
    ld bc,WinHeader
    ldir
    pop de
    ret

; -----------------------------------------------------------------------------
; iconBox — рамка значка и картинка в ней.
; Рамка значка 6x6 клеток: X = x + w - 8, Y = y + (h - 6) / 2 (GetIconArea,
; 35172); у всех окон игры это клетка (24, 5). Внутри — чёрный квадрат 4x4
; (в Unity за значком лежит чёрный тайл 127), на нём картинка: 64x64 логич.
; точки — тайл или предмет, 80x80 — фигура героя (её края закроет рамка).
; Рамка рисуется после картинки, чтобы закрыть края фигур.
; Вход: winX..winIcon, language, DE. Портит всё, кроме DE.
; -----------------------------------------------------------------------------
iconBox:
    ld a,(winX)
    ld hl,winW
    add a,(hl)
    sub 8
    ld (boxX),a
    ld a,(winH)
    sub 6
    srl a                   ; (h - 6) / 2
    ld hl,winY
    add a,(hl)
    ld (boxY),a
; Чёрный квадрат внутри (цвет 0 — чёрный).
    emit WinTexelDL, WinTexelDLLen
    ld hl,(boxX)
    inc l
    inc h
    ld bc,#0404
    xor a
    call cellRect
; Картинка: запись winIcons — 5 байт: адрес описателя (русский), адрес
; описателя (английский), вид (0 — 64x64, 1 — 80x80).
    ld a,(winIcon)
    ld l,a
    ld h,0
    ld b,h
    ld c,l
    add hl,hl
    add hl,hl
    add hl,bc               ; HL = номер * 5
    ld bc,winIcons
    add hl,bc
    ld a,(language)
    or a
    jr z,.ru
    inc hl
    inc hl
.ru:
    ld c,(hl)
    inc hl
    ld b,(hl)               ; BC = адрес описателя
    inc hl
    ld a,(language)
    or a
    jr nz,.en
    inc hl
    inc hl
.en:
    ld a,(hl)               ; вид
    push bc
    or a
    jr nz,.figure
    emit TileSizeDL, TileSizeDLLen   ; 64x64 и CELL(0)
    ld bc,0                 ; сдвиг от угла квадрата: 0
    jr .draw
.figure:
    emit ActorsDL, ActorsDLLen       ; 80x80 и CELL(0)
    ld bc,#0810             ; на 8 логич. левее и 16 физ. выше
.draw:
    pop hl                  ; HL = адрес описателя
    push bc
    ld bc,16
    ldir                    ; описатель картинки (16 байт)
    pop bc
    push bc
    ld a,(boxY)
    inc a
    call times32
    pop bc
    ld a,l
    sub c
    ld l,a
    ld a,h
    sbc a,0
    ld h,a
    ld (drawY),hl           ; Y = (boxY + 1) * 32 - сдвиг
    push bc
    ld a,(boxX)
    inc a
    call times16
    pop bc
    ld a,l
    sub b
    ld l,a
    ld a,h
    sbc a,0
    ld h,a                  ; X = (boxX + 1) * 16 - сдвиг
    call vertex
    ld a,(winIconPal)
    ld hl,(boxX)
    ld bc,#0606
    jp frame                ; рамка значка

; -----------------------------------------------------------------------------
; cellRect — залить прямоугольник клеток цветом A (до этого — WinTexelDL).
; Вход: A — номер цвета, L = x, H = y, C = w, B = h (клетки), DE.
; Выход: DE += 16 (BITMAP_SOURCE, BITMAP_SIZE_H, BITMAP_SIZE, VERTEX2F).
; Портит A, BC, HL.
; -----------------------------------------------------------------------------
cellRect:
    push hl
    push bc
    call texel              ; BITMAP_SOURCE картинки цвета A
    pop bc
    push bc
    ld a,b
    call times32
    ex (sp),hl              ; (SP) = h*32, HL = BC со стека
    ld a,l                  ; L = C = w
    call times32            ; HL = w*32
    pop bc                  ; BC = h*32
    call bsize
    pop hl                  ; L = x, H = y
; cellVertex — VERTEX2F левого верхнего угла клетки (L, H): X = x*16
; (логич.), Y = y*32 (физ.). Портит A, BC, HL.
cellVertex:
    ld a,h
    push af
    ld a,l
    call times16            ; X = x*16 (логич.)
    pop af
    push hl
    call times32            ; Y = y*32 (физ.)
    ld b,h
    ld c,l
    pop hl
    jp packVertex

; -----------------------------------------------------------------------------
; frame — рамка (узор outline из tools/video.py) по краю прямоугольника.
; Куски (video.py): четыре угла 8x8 текселей (32x32 точки), средняя полоса
; для верха и низа и средняя полоса для левого и правого края — от полос
; берём часть длиной w - 2 или h - 2 клеток. Цвета — палитра A из
; WinPalettes (пара «фон, узор» окна), после рамки — снова палитра игры.
; Вход: A — номер палитры, L = x, H = y, C = w, B = h (клетки), DE.
; Портит всё, кроме DE.
; -----------------------------------------------------------------------------
frame:
    ld (frmXY),hl
    ld (frmWH),bc
; PALETTE_SOURCE(WinPalettes + 4 * A): адрес — 24 бита, считаем с переносом.
    ld l,a
    ld h,0
    add hl,hl
    add hl,hl
    ld bc,WinPalettes & #ffff
    add hl,bc
    ld a,WinPalettes >> 16
    adc a,0
    ex de,hl                ; HL = конец списка, DE = адрес палитры
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld (hl),a
    inc hl
    ld (hl),#2a             ; код PALETTE_SOURCE
    inc hl
    ex de,hl
; Углы: раскладка 8x8, масштаб 4, размер 32x32 — общие; у каждого свой
; BITMAP_SOURCE (WinCornersDL: левый верхний, правый верхний, левый
; нижний, правый нижний).
    emit WinCornerDL, WinCornerDLLen
    ld hl,WinCornersDL
    ld (frmSrc),hl
    ld hl,(frmXY)
    call .corner            ; левый верхний
    ld hl,(frmXY)
    call .right
    call .corner            ; правый верхний
    ld hl,(frmXY)
    call .down
    call .corner            ; левый нижний
    ld hl,(frmXY)
    call .right
    call .down
    call .corner            ; правый нижний
; Верх и низ: средняя полоса шириной w - 2 клетки.
    emit WinMidHDL, WinMidHDLLen
    ld a,(frmWH)
    sub 2
    call times32
    ld bc,32
    call bsize
    ld hl,(frmXY)
    inc l
    call cellVertex         ; верх
    ld hl,(frmXY)
    inc l
    call .down
    call cellVertex         ; низ
; Лево и право: средняя полоса высотой h - 2 клетки.
    emit WinMidVDL, WinMidVDLLen
    ld a,(frmWH+1)
    sub 2
    call times32
    ld b,h
    ld c,l
    ld hl,32
    call bsize
    ld hl,(frmXY)
    inc h
    call cellVertex         ; лево
    ld hl,(frmXY)
    inc h
    call .right
    call cellVertex         ; право
    emit PalGameDL, 4       ; снова палитра игры
    ret
; Угол: BITMAP_SOURCE из (frmSrc), frmSrc += 4; вершина в клетке (L, H).
.corner:
    push hl
    ld hl,(frmSrc)
    ldi
    ldi
    ldi
    ldi                     ; 4 байта команды (BC не нужен)
    ld (frmSrc),hl
    pop hl
    jp cellVertex
; L += w - 1 (правый столбец клеток).
.right:
    ld a,(frmWH)
    dec a
    add a,l
    ld l,a
    ret
; H += h - 1 (нижний ряд клеток).
.down:
    ld a,(frmWH+1)
    dec a
    add a,h
    ld h,a
    ret
PalGameDL:
    dd #2A000000            ; PALETTE_SOURCE(0) — палитра игры

; -----------------------------------------------------------------------------
; bsize — BITMAP_SIZE_H и BITMAP_SIZE для размера HL x BC (физ. точки, < 2048).
;   BITMAP_SIZE_H: биты 3..2 — ширина >> 9, биты 1..0 — высота >> 9;
;   BITMAP_SIZE: биты 17..9 — ширина and 511, биты 8..0 — высота and 511
;   (фильтр NEAREST, без повтора).
; Портит A, C. HL и B сохраняются.
; -----------------------------------------------------------------------------
bsize:
    push bc
    ld a,h
    and #fe                 ; ширина >> 9 стоит в битах 7..1 регистра H
    add a,a                 ; (ширина >> 9) << 2
    ld c,a
    ld a,b
    srl a                   ; высота >> 9
    or c
    ld (de),a               ; байт 0 BITMAP_SIZE_H
    inc de
    xor a
    ld (de),a
    inc de
    ld (de),a
    inc de
    ld a,#29                ; код BITMAP_SIZE_H
    ld (de),a
    inc de
    pop bc
    ld a,c                  ; биты 7..0: младшие биты высоты
    ld (de),a
    inc de
    ld a,b
    and 1
    ld c,a                  ; бит 8 высоты
    ld a,l
    add a,a                 ; биты 6..0 ширины -> биты 7..1
    or c
    ld (de),a               ; байт 1
    inc de
    ld a,l
    rlca
    and 1                   ; бит 7 ширины -> бит 0
    ld c,a
    ld a,h
    and 1                   ; бит 8 ширины
    add a,a                 ; -> бит 1
    or c
    ld (de),a               ; байт 2
    inc de
    ld a,#08                ; код BITMAP_SIZE
    ld (de),a
    inc de
    ret

; -----------------------------------------------------------------------------
; texel — BITMAP_SOURCE картинки 1x1 цвета A; winColor — COLOR_RGB цвета A.
; WinColorsDL (video.py): по 8 байт на цвет — эти две команды.
; Портят A, BC, HL.
; -----------------------------------------------------------------------------
texel:
    ld bc,WinColorsDL
    jr winColor.copy
winColor:
    ld bc,WinColorsDL+4
.copy:
    ld l,a
    ld h,0
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,bc
    ld bc,4
    ldir
    ret

; -----------------------------------------------------------------------------
; times16 / times32: HL = A * 16 / A * 32. A сохраняется, портят флаги.
; -----------------------------------------------------------------------------
times32:
    ld l,a
    ld h,0
    add hl,hl
    jr times16.x16
times16:
    ld l,a
    ld h,0
.x16:
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    ret

; -----------------------------------------------------------------------------
; winCullSet — границы окна для пропуска тайлов под ним (render):
;   ряд тайлов (128 физ. точек) целиком под окном, если
;     cullTop = y*32 <= drawY <= cullBottom = (y+h)*32 - 128;
;   тайл (64 логич. точки) — если cullLo = x*16 + 1 <= drawX <= cullHi =
;     (x+w)*16 - 64 (лишняя точка слева — на случай сдвига мира на полточки).
; Вход: winX..winH. Портит A, BC, HL.
; -----------------------------------------------------------------------------
winCullSet:
    ld a,(winY)
    call times32
    ld (cullTop),hl
    ld a,(winY)
    ld hl,winH
    add a,(hl)
    call times32
    ld bc,-128
    add hl,bc
    ld (cullBottom),hl
    ld a,(winX)
    call times16
    inc hl
    ld (cullLo),hl
    ld a,(winX)
    ld hl,winW
    add a,(hl)
    call times16
    ld bc,-64
    add hl,bc
    ld (cullHi),hl
    ld a,1
    ld (winCull),a
    ret

; Переменные окна (только для рисования, логика их не читает).
winCull: db 0               ; 1 — пропускать тайлы под окном (render)
rowCull: db 0               ; 1 — текущий ряд тайлов целиком под окном
cullTop: dw 0               ; границы, см. winCullSet
cullBottom: dw 0
cullLo: dw 0
cullHi: dw 0
winX: db 0                  ; заголовок текущего окна (копия, см. winLoad):
winY: db 0                  ;   прямоугольник в клетках
winW: db 0
winH: db 0
winFill: db 0               ;   цвет заливки
winInk: db 0                ;   цвет букв
winFramePal: db 0           ;   палитра рамки
winIconPal: db 0            ;   палитра рамки значка
winIcon: db 0               ;   значок (255 — нет)
winTop: db 0                ;   верхняя строка текста
winSound: db 0              ;   звук при открытии огнём
boxX: db 0                  ; рамка значка: клетка левого верхнего угла
boxY: db 0
frmXY: dw 0                 ; frame: угол (L = x, H = y) и размер (w, h)
frmWH: dw 0
frmSrc: dw 0                ; frame: следующий BITMAP_SOURCE угла
