; =============================================================================
; snow.asm — снегопад зимой (Unity: WinterSnow, два ParticleSystem «Snow
; Particle System 1/2»). Лежит на странице SnowPage и работает в окне #C000.
;
; Что делает Unity (data.unity3d и libunity.so из Android R8):
; * два эмиттера — диски радиуса 8 клеток в мировой плоскости XZ, на 0,75
;   клетки выше поля. Эмиттер держится рядом с героем прыжками по 32 клетки,
;   а снежинки живут в его локальных координатах (simulationSpace Local).
;   Значит, снегопад повторяется по X через 32 клетки (4096 физ. точек), а
;   центры дисков — на 8-й и 24-й клетке каждого такого периода;
; * по 10 снежинок в секунду на эмиттер; скорость падения 0,45..0,9 клетки
;   в секунду; размер 4,8..16 логических точек; четверть снежинок —
;   кристаллы, крупные из них вращаются со скоростью до 45° в секунду;
; * шум (NoiseModule: сила 0,2, частота 0,26, прокрутка 0,4) — добавка к
;   скорости: curl трёх двумерных полей Перлина;
; * prewarm: снегопад сразу в установившемся виде.
;
; Z80 снежинки не считает. Снегопад на весь период 4096 точек заранее
; посчитан по этим правилам и записан (tools/skins.py, snow_record): петля
; 700 кадров (11,8 с), кадр записи — на каждые 2 кадра игры. Запись лежит на
; свободных страницах памяти SnowRec0.. (tools/assemble.py). В кадре записи
; — готовые слова VERTEX2II (ручка 0, ячейка — вид, размер и поворот)
; по корзинам: 16 корзин по X (по 256 точек мира) и 2 группы по Y. Для
; кадра записи оглавление snowIdx (Build/snow.inc) даёт номер страницы,
; адрес слов в окне #8000 и начала 33 корзин (в словах).
;
; Каждый кадр snowDraw включает страницу кадра записи в окно #8000 и
; копирует в список отображения только корзины, видимые на экране (5 или
; 6). Где окажется корзина, задаёт одна команда VERTEX_TRANSLATE_X, группу
; Y — VERTEX_TRANSLATE_Y. Двигает снежинки FT812. В нечётном кадре игры
; VERTEX_TRANSLATE_Y опускает весь снег на средний шаг падения за кадр,
; округлённый до точки (SnowOddDY): так снег падает 59 раз в секунду, хотя
; кадр записи меняется 29,5 раза.
; =============================================================================

; -----------------------------------------------------------------------------
; snowStep — кадр снегопада (snowUpdate, upload.asm): следующий кадр игры, а
; через кадр — следующий кадр записи, по кругу. Портит A, DE, HL.
; -----------------------------------------------------------------------------
snowStep:
    ld a,(sOdd)
    xor 1
    ld (sOdd),a
    ret nz                  ; нечётный кадр: кадр записи тот же
    ld hl,(sRecP)
    ld de,36
    add hl,de               ; следующая запись оглавления (36 байт)
    ld de,snowIdxEnd
    or a
    sbc hl,de
    add hl,de               ; C = 1, если HL ещё внутри оглавления
    jr c,.keep
    ld hl,snowIdx           ; петля замкнулась
.keep:
    ld (sRecP),hl
    ret

; -----------------------------------------------------------------------------
; snowDraw — видимые корзины кадра записи в список отображения (render,
; winterPass в skin.asm: SnowSetDL уже выдан). Вход: DE — конец списка,
; camera, oddPixel. Выход: DE сдвинут. Портит A, BC, HL; окно #8000 на время
; занимает страница записи, потом в нём снова страница карт (#06).
; -----------------------------------------------------------------------------
snowDraw:
    ld hl,(sRecP)
    ld a,(hl)               ; номер страницы записи
    inc hl
    push hl
    ld hl,snowPg
    add a,l
    ld l,a
    adc a,h
    sub l
    ld h,a                  ; HL = snowPg + номер
    ld a,(hl)
    ld bc,PAGE2
    out (c),a               ; страница записи — в окно #8000
    pop hl
    ld c,(hl)
    inc hl
    ld b,(hl)
    inc hl
    ld (sBase),bc           ; адрес слов кадра записи
    ld (sStart),hl          ; начала корзин
    ; X экрана = X мира - (2*camera + 1 при нечётной фазе), как у тайлов
    ; (worldVertex, render.asm). Видны вершины с X экрана от -28.
    ld hl,(camera)
    add hl,hl
    ld a,(oddPixel)
    or a
    jr z,.even
    inc hl
.even:
    ld bc,-28
    add hl,bc               ; X мира самой левой видимой вершины
    ld a,h
    and 15                  ; по кругу 4096 точек: корзина = старший байт
    ld (sXb0),a
    ld a,l                  ; L — сколько точек корзины левее этой вершины
    ld b,5
    cp 229
    jr c,.five
    inc b                   ; корзин 5, а при сдвиге больше 228 — 6
.five:
    ld c,a
    ld a,b
    ld (sNb),a
    ; Левый край первой корзины на экране: X = -28 - сдвиг; в 1/16 точки.
    ld h,0
    ld l,c
    ld bc,28
    add hl,bc
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl               ; HL = (28 + сдвиг) * 16
    xor a
    sub l
    ld l,a
    sbc a,a
    sub h
    ld h,a                  ; HL = -HL
    ld (sT0),hl
    xor a
    ld (sYg),a
.group:
    ; Группа Y: 0 — вершины от -28 (VERTEX_TRANSLATE_Y = -28), 1 — от 484.
    ld hl,-28*16
    ld a,(sYg)
    or a
    jr z,.top
    ld hl,484*16
.top:
    ld a,(sOdd)
    or a
    jr z,.even2
    ld bc,SnowOddDY         ; нечётный кадр: снег на шаг ниже
    add hl,bc
.even2:
    ld b,#2c                ; VERTEX_TRANSLATE_Y
    call sTrans
    ld hl,(sT0)
    ld (sTx),hl
    ld a,(sXb0)
    ld (sXb),a
    ld a,(sNb)
    ld (sK),a
.bucket:
    ld a,(sXb)              ; корзина 2 * X + Y: начало и конец в словах
    add a,a
    ld hl,sYg
    add a,(hl)
    ld hl,(sStart)
    add a,l
    ld l,a
    adc a,h
    sub l
    ld h,a
    ld c,(hl)               ; C = начало
    inc hl
    ld a,(hl)
    sub c                   ; A = слов в корзине
    jr z,.empty
    push af
    push bc
    ld hl,(sTx)
    ld b,#2b                ; VERTEX_TRANSLATE_X: левый край корзины
    call sTrans
    pop bc
    ld l,c
    ld h,0
    add hl,hl
    add hl,hl
    ld bc,(sBase)
    add hl,bc               ; HL = первое слово корзины
    pop af
    ld c,a
    ld b,0
    sla c
    rl b
    sla c
    rl b                    ; BC = байтов
    ldir                    ; слова корзины — в список
.empty:
    ld hl,(sTx)
    ld bc,256*16
    add hl,bc               ; следующая корзина на 256 точек правее
    ld (sTx),hl
    ld a,(sXb)
    inc a
    and 15                  ; по кругу периода
    ld (sXb),a
    ld hl,sK
    dec (hl)
    jr nz,.bucket
    ld a,(sYg)
    xor 1
    ld (sYg),a
    jp nz,.group            ; после группы 0 — группа 1
    ld a,#06                ; в окно #8000 — снова страница карт (main.asm)
    ld bc,PAGE2
    out (c),a
    ret

; sTrans — слово VERTEX_TRANSLATE_X или _Y (код в B) со значением HL (1/16
; точки, со знаком; бит 16 — знак). DE += 4. Портит A, C.
sTrans:
    ld a,l
    ld (de),a
    inc de
    ld a,h
    ld (de),a
    inc de
    rla
    sbc a,a
    and 1
    ld (de),a
    inc de
    ld a,b
    ld (de),a
    inc de
    ret

sRecP: dw snowIdx           ; запись оглавления текущего кадра записи
sOdd: db 0                  ; 1 — нечётный кадр игры
sBase: dw 0                 ; snowDraw: адрес слов кадра записи (окно #8000)
sStart: dw 0                ;   начала корзин
sT0: dw 0                   ;   X первой видимой корзины на экране, 1/16 точки
sTx: dw 0                   ;   X текущей корзины
sXb0: db 0                  ;   первая видимая корзина (0..15)
sXb: db 0                   ;   текущая корзина
sNb: db 0                   ;   видимых корзин: 5 или 6
sK: db 0                    ;   корзин осталось
sYg: db 0                   ;   группа Y: 0 или 1
