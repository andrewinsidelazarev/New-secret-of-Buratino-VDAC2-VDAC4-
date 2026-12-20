; =============================================================================
; finale.asm — новогодний финал BU2 у театра «Молния» (Unity: HudEndBu2Tilemap,
; NYTreePart, NYGift). Лежит на странице FinCodePage и работает в окне #C000.
; Таблицы — Build/finale.inc (tools/finale.py), картинки — атласы в RAM_G,
; их заливает upload.asm, пока на экране реплика №143.
;
; Как идёт финал в оригинале (docs/FINALE.md):
;   фаза A — поздравление №154 в окне посреди экрана; за ним сцена в масштабе
;     1: театр, вращающаяся ёлка из 25 частей, Буратино сам ходит от стены
;     к стене;
;   фаза B — огонь закрыл окно: за 2 секунды сцена уменьшается до 0,555, и
;     начинается бесконечная игра: сверху падает подарок, Буратино (клавиши
;     влево и вправо только разворачивают его) должен его поймать. Хороший
;     подарок — очки (номер * 150), череп, паук или скелет либо пропущенный
;     хороший подарок — счёт с нуля. Каждые 4000 очков меняются части ёлки.
;
; tools/finale.py (Model) считает то же самое теми же целыми числами, и
; tools/check.py сравнивает списки отображения слово в слово.
;
; Единицы: L — клетка сцены (64 текселя); на экране клетка — W физических
; точек (W = 128 в фазе A, потом до 71). Экран 1024x768, центр сцены — точка
; (512, 384), ось Y сцены вверх, экрана — вниз.
; =============================================================================

; --- Рабочие таблицы: каждая — своя страница по 256 байт (окно #C000 начинается
; с границы страницы) --------------------------------------------------------
; fKeys — ключи сортировки ёлки, по 4 байта, запись (2 * часть + вид) * 4:
;   порядок + 160, z + 32768 (старший, младший), вид * 32 + часть; с 252 —
;   нулевой ключ-ограничитель (меньше любого).
; fPos — части ёлки, по 8 байт: слово вершины (0 в байте 3 — части не
;   видно), ячейка тела (подробнее — у treeItems).
fKeys: ds 256
fPos: ds 256
    assert low fKeys == 0

; --- Состояние одного финала ---------------------------------------------------
fPhaseB: db 0               ; 0 — фаза A (окно №154), 1 — игра с подарками
fZf: db 0                   ; кадр уменьшения сцены (0..FinZoom)
fW: db 0                    ; шаг тайла W в этом кадре
fRec: dw 0                  ; запись finWRec для W
fTree: ds 12                ; углы четырёх слоёв ёлки: 24 бита (младший первым),
                            ; 65536*256 = 360 градусов
fLight: dw 0                ; дробь секунды: фаза огоньков ёлки
fAnim: ds 48                ; 24 накопителя анимаций тайлов (по 16 бит)
fX: dw 0                    ; X Буратино, 1/4096 L (со знаком)
fLeft: db 0                 ; 1 — идёт влево
fType1: db 0                ; части ёлки: чётные и нечётные (номер картинки)
fType2: db 0
fScore: ds 4                ; счёт: 8 цифр BCD, младший байт первым
fR1: dw 0                   ; счёт mod 4000 и счёт div 4000 (для fType1)
fQ1: db 0
fR2: dw 2000                ; (счёт + 2000) mod 4000 и div 4000 (для fType2)
fQ2: db 0
fStarF: dw 0                ; кадр мерцания звёзд театра 0..4095 (finStars)
fGreetT: dw 0               ; кадров фазы B, пока поздравление держится
                            ; вместо счёта (finText)
fD: db 0                    ; итог подарка в кадре: 0, 255 — сброс, иначе номер
fEnglish: db 0              ; 1 — английская вывеска театра
fSuper: db 0                ; 1 — облик «Супер Буратино» (U30)

; --- Живёт, пока работает игра (как поля HudEndBu2Tilemap) --------------------
fMax: ds 4                  ; рекорд, BCD
fAccel: ds 4                ; ускорение подарка за кадр^2, 1/2^32 L
fGift: db 0                 ; 1 — подарок уже создан
fGAct: db 0                 ; 1 — подарок падает
fGxi: db 0                  ; столбец появления 0..3 (finGiftXq)
fGtype: db 0                ; вид 0..14: 0..2 — плохие
fGy: ds 4                   ; Y подарка, 1/2^24 L
fGv: ds 4                   ; скорость за кадр, 1/2^24 L
fRng: dw 1                  ; генератор случайных чисел (не 0)
fBoot: db 1                 ; 1 — ещё ни одного финала (ставим fAccel)

; --- Рабочие таблицы кадра ---------------------------------------------------
fOrdS: db 252               ; ограничитель сортировки: смещение нулевого ключа
fOrd: ds 50                 ; порядок рисования ёлки (смещения записей в fKeys)
fSprX: dw 0                 ; спрайт: X, Y левого верхнего угла, размер,
fSprY: dw 0                 ;   ячейка, масштаб
fSprS: db 0
fSprC: db 0
fSprA: db 0

; finYearPut — вписать четыре цифры yearDigits (input.asm) в строку
; поздравления с адреса HL номерами букв шрифта (таблица finDigit).
; Портит A, B, DE, HL.
finYearPut:
    ld de,yearDigits
    ld b,4
.digit:
    ld a,(de)               ; цифра 0..9
    inc de
    push hl
    ld hl,finDigit
    add a,l
    ld l,a
    adc a,h
    sub l
    ld h,a                  ; HL = finDigit + цифра (16-битное сложение)
    ld a,(hl)               ; номер буквы шрифта
    pop hl
    ld (hl),a
    inc hl
    djnz .digit
    ret

; =============================================================================
; finStart — открыто поздравление №154: начало фазы A.
; Портит все регистры.
; =============================================================================
finStart:
    ld hl,fPhaseB
    ld de,fPhaseB+1
    ld bc,fD-fPhaseB-1
    ld (hl),0
    ldir                    ; всё состояние финала — нули
    ld hl,2000
    ld (fR2),hl
    ld hl,FinX0
    ld (fX),hl
    ; Год в поздравлении — по часам ZX Evolution (clockYear, input.asm):
    ; четыре цифры в строку каждого языка вместо собранных 2027.
    call clockYear
    ld hl,finGreetRu+1+FinYearRu
    call finYearPut
    ld hl,finGreetEn+1+FinYearEn
    call finYearPut
    ld a,(language)
    ld (fEnglish),a
    ld a,(flags+30)
    and 2                   ; Сувенир использован (U30)
    rrca
    ld (fSuper),a
    ld hl,finOrd0           ; порядок частей ёлки при угле 0
    ld de,fOrd
    ld bc,50
    ldir
    ld a,(fBoot)
    or a
    jr z,.seed
    xor a
    ld (fBoot),a
    ld hl,finAccel0
    ld de,fAccel
    ld bc,4
    ldir
.seed:
    ; В Unity генератор заведён от часов. Здесь — счётчик регенерации R
    ; и счётчик кадров: при каждом финале подарки идут по-другому.
    ld a,r
    ld hl,fRng
    xor (hl)
    ld (hl),a
    ld a,(tick)
    inc hl
    xor (hl)
    ld (hl),a
    dec hl
    ld a,(hl)
    inc hl
    or (hl)
    ret nz
    ld (hl),1               ; ноль генератор не выводит из нуля
    ret

; finBeginB — огонь закрыл №154: игра с подарками, сцена начинает уменьшаться.
finBeginB:
    ld a,1
    ld (fPhaseB),a
    xor a
    ld (fZf),a
    ld hl,FinGreet          ; поздравление — не меньше 10 секунд
    ld (fGreetT),hl
    ret

; =============================================================================
; finStep — один кадр логики (UpdateFinalScene). Вход: pressed (input.asm).
; Портит все регистры.
; =============================================================================
finStep:
    ; Кадр мерцания звёзд театра (finStars): 0..4095 по кругу.
    ld hl,(fStarF)
    inc hl
    ld a,h
    and #0f                 ; старший байт — 4 бита: остаток от деления на 4096
    ld h,a
    ld (fStarF),hl
    ; Время: углы слоёв ёлки, фаза огоньков, анимации тайлов.
    ld hl,fTree
    ld de,finLayers
    ld b,4
.layer:
    push bc
    ld a,(de)               ; N частей слоя
    add a,a
    add a,7
    ld c,a                  ; длина записи слоя: 7 + 2N
    push de
    inc de
    inc de
    inc de
    inc de                  ; DE -> шаг угла (3 байта)
    ld a,(de)
    add a,(hl)
    ld (hl),a
    inc hl
    inc de
    ld a,(de)
    adc a,(hl)
    ld (hl),a
    inc hl
    inc de
    ld a,(de)
    adc a,(hl)
    ld (hl),a
    inc hl
    pop de
    ex de,hl
    ld b,0
    add hl,bc
    ex de,hl                ; следующий слой
    pop bc
    djnz .layer
    ld hl,(fLight)
    ld bc,FinLightStep
    add hl,bc
    ld (fLight),hl
    ld hl,fAnim
    ld de,finAnimStep
    ld b,24
.anim:
    ld a,(de)
    add a,(hl)
    ld (hl),a
    inc hl
    inc de
    ld a,(de)
    adc a,(hl)
    ld (hl),a
    inc hl
    inc de
    djnz .anim
    ; Части ёлки по счёту в начале кадра: (счёт / 4000) mod 16 и
    ; ((счёт - 2000) / 4000) mod 16, пока счёт меньше 2001 — 0.
    ld a,(fQ1)
    and 15
    ld (fType1),a
    call scoreBelow2001
    ld a,0
    jr c,.t2
    ld a,(fQ2)
    dec a
    and 15
.t2:
    ld (fType2),a
    ld a,(fPhaseB)
    or a
    jr z,.walk
    ; Фаза B: сцена уменьшается, клавиши разворачивают Буратино (обе —
    ; вправо).
    ld a,(fZf)
    cp FinZoom
    jr nc,.zoomed
    inc a
    ld (fZf),a
.zoomed:
    ld hl,(fGreetT)         ; время поздравления: минус кадр, пока не 0
    ld a,h
    or l
    jr z,.greetOff
    dec hl
    ld (fGreetT),hl
.greetOff:
    ld a,(pressed)
    and 3                   ; Kempston: 1 — вправо, 2 — влево
    jr z,.walk
    and 1
    xor 1
    ld (fLeft),a
.walk:
    ; ControlBuratino: идёт всегда; у стены (5,5 L) разворачивается. Две
    ; проверки подряд, как в Unity: развернулся — в этом же кадре шаг назад.
    ld a,(fLeft)
    or a
    jr nz,.goLeft
    ld hl,(fX)
    ld bc,FinStep
    add hl,bc
    ld (fX),hl
    ld bc,FinWall
    call cmpS               ; HL > BC?
    jr c,.goLeft
    jr z,.goLeft
    ld (fX),bc
    ld a,1
    ld (fLeft),a
.goLeft:
    ld a,(fLeft)
    or a
    jr z,.moved
    ld hl,(fX)
    ld bc,-FinStep
    add hl,bc
    ld (fX),hl
    ld bc,-FinWall
    call cmpS               ; HL < BC?
    jr nc,.moved
    ld (fX),bc
    xor a
    ld (fLeft),a
.moved:
    ld a,(fPhaseB)
    or a
    ret z
    call gifts
; Эффекты (finale_fx.asm, страница FxPage): после зума — ступень счёта,
; облик и X героя на экране (512 + W * X >> 12, как heroDraw); до конца зума
; они в начальном состоянии.
    ld a,(fZf)
    cp FinZoom
    ld a,0
    jr c,.fx
    call fxLevelA
    ld c,a
    ld a,(fSuper)
    or a
    ld a,c
    jr z,.ns
    or 4
.ns:
    or 8
    push af
    ld hl,(fX)
    ld a,FinWMin
    call mulS
    ld b,4
.shr:
    sra a
    rr h
    rr l
    djnz .shr
    ld l,h
    ld h,a
    ld bc,512
    add hl,bc
    ex de,hl
    pop af
.fx:
    ld hl,fxStep
    jp inFx

; fxLevelA — A = ступень счёта для эффектов: 0 — меньше 12800, 1 — от 12800,
; 2 — от 64000, 3 — от 128000. Счёт в BCD, поэтому байты сравниваются как
; обычные числа. Портит DE, HL.
fxLevelA:
    ld a,(fScore+3)
    or a
    ld a,3
    ret nz
    ld hl,(fScore+1)        ; H — десятки и сотни тысяч, L — тысячи и сотни
    ld de,#1280
    call .ge
    ld a,3
    ret nc
    ld de,#0640
    call .ge
    ld a,2
    ret nc
    ld de,#0128
    call .ge
    ld a,1
    ret nc
    xor a
    ret
.ge:
    push hl
    or a
    sbc hl,de               ; C = 1, если HL < DE
    pop hl
    ret

; cmpS — сравнить HL и BC со знаком. Выход: C = 1, если HL < BC; Z = 1, если
; равны. Портит A.
cmpS:
    ld a,h
    xor b
    jp p,.same              ; знаки одинаковые — обычное вычитание
    ld a,h
    rla                     ; C = знак HL: HL отрицательное — оно меньше
    ret                     ; (Z = 0: числа разные)
.same:
    push hl
    or a
    sbc hl,bc
    pop hl
    ret

; scoreBelow2001 — C = 1, если счёт меньше 2001. Портит A.
scoreBelow2001:
    ld a,(fScore+3)
    ld hl,fScore+2
    or (hl)
    jr nz,.no               ; 10000 и больше
    ld a,(fScore+1)
    cp #20
    ret c                   ; меньше 2000
    jr nz,.no
    ld a,(fScore)
    cp 1
    ret                     ; 2000 — меньше 2001 (C), 2001.. — нет
.no:
    or a
    ret

; =============================================================================
; gifts — подарок (UpdateNewYearGifts, NYGift.ActivateToDrop, UpdateGift).
; =============================================================================
gifts:
    xor a
    ld (fD),a
    ld a,(fGift)
    ld hl,fGAct
    and (hl)
    jr z,.drop              ; подарка нет или не падает — бросить новый
    ; Пойман? |X подарка - X героя| <= 0,75 L и |Y подарка - (-3,1)| <= 0,75 L.
    ld a,(fGxi)
    add a,a
    ld l,a
    ld h,0
    ld bc,finGiftXq
    add hl,bc
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a                  ; HL = X подарка
    ld bc,(fX)
    call absDiff
    jr nz,.fall             ; далеко
    call giftYq             ; HL = Y подарка, 1/4096 L
    ld bc,FinHeroY
    call absDiff
    jr nz,.fall
    ; Пойман: хороший — номер * 150 очков, плохой — сброс.
    ld a,(fGtype)
    cp 3
    jr nc,.good
    ld a,255
.good:
    ld (fD),a
    xor a
    ld (fGAct),a
    jr .apply               ; UpdateGift: не падает — не двигается
.drop:
    ld a,1
    ld (fGift),a
    ld (fGAct),a
    ld a,4
    call rand
    ld (fGxi),a
    ld hl,finGiftY0
    ld de,fGy
    ld bc,4
    ldir
    ld a,15
    call rand
    ld (fGtype),a
    ld hl,fAccel
    ld de,finAccelStep
    call add32
    ld hl,0
    ld (fGv),hl
    ld (fGv+2),hl
.fall:
    ld a,(fGAct)
    or a
    jr z,.apply
    ; Скорость -= ускорение / 256, Y += скорость (полуявный Эйлер, как в
    ; Unity: speed.y -= dt*accelY; pos += speed*dt).
    ; Вычитание по байтам: fGv -= fAccel >> 8.
    ld hl,fGv
    ld de,fAccel+1
    call sub24from32
    ld hl,fGy
    ld de,fGv
    call add32
    ; Ниже -8 L: подарок пропал; пропущенный хороший — сброс счёта.
    ; -8 L = #F8000000: Y < -8 L, когда старший байт #80..#F7.
    ld a,(fGy+3)
    cp #80
    jr c,.apply             ; Y >= 0
    cp #f8
    jr nc,.apply            ; -8 L <= Y < 0
    xor a
    ld (fGAct),a
    ld a,(fGtype)
    cp 3
    jr c,.lost
    ld a,255
    ld (fD),a
.lost:
    xor a
    ld (fGtype),a
.apply:
    ld a,(fD)
    or a
    ret z
    inc a
    jp z,scoreReset
    ; Очки: номер * 150 — в BCD и двоично (для частей ёлки).
    ld a,(fD)
    sub 3
    add a,a
    ld l,a
    ld h,0
    push hl
    ld bc,finPtsBcd
    add hl,bc
    ld a,(fScore)
    add a,(hl)
    daa
    ld (fScore),a
    inc hl
    ld a,(fScore+1)
    adc a,(hl)
    daa
    ld (fScore+1),a
    ld a,(fScore+2)
    adc a,0
    daa
    ld (fScore+2),a
    ld a,(fScore+3)
    adc a,0
    daa
    ld (fScore+3),a
    pop hl
    ld bc,finPtsBin
    add hl,bc
    ld c,(hl)
    inc hl
    ld b,(hl)               ; BC = очки двоично
    push bc
    ld hl,fR1
    call add4000
    pop bc
    ld hl,fR2
    call add4000
    ; Рекорд: если fMax < fScore — fMax = fScore (BCD сравнивается побайтно
    ; со старшего).
    ld hl,fMax+3
    ld de,fScore+3
    ld b,4
.cmp:
    ld a,(de)
    cp (hl)
    jr c,.keep              ; счёт меньше рекорда
    jr nz,.newMax           ; больше
    dec hl
    dec de
    djnz .cmp
    ret                     ; равны
.newMax:
    ld hl,fScore
    ld de,fMax
    ld bc,4
    ldir
.keep:
    ret

; add4000 — (HL) = 16-бит остаток, (HL+2) = частное: остаток += BC; если
; >= 4000, вычесть 4000 и частное + 1. Портит A, BC, DE, HL.
add4000:
    ld e,(hl)
    inc hl
    ld d,(hl)
    ex de,hl
    add hl,bc
    push hl
    ld bc,4000
    or a
    sbc hl,bc
    jr c,.less
    ex (sp),hl              ; остаток - 4000
    ex de,hl
    inc hl
    inc (hl)                ; частное + 1
    dec hl
    pop de
    ld (hl),d
    dec hl
    ld (hl),e
    ret
.less:
    pop hl
    ex de,hl
    ld (hl),d
    dec hl
    ld (hl),e
    ret

; scoreReset — счёт с нуля (части ёлки тоже с начала).
scoreReset:
    ld hl,0
    ld (fScore),hl
    ld (fScore+2),hl
    ld (fR1),hl
    xor a
    ld (fQ1),a
    ld (fQ2),a
    ld hl,2000
    ld (fR2),hl
    ret

; absDiff — Z = 1, если |HL - BC| <= FinCatch (0,75 L). Портит A, HL.
absDiff:
    or a
    sbc hl,bc
    jp p,.pos
    ld a,h
    cpl
    ld h,a
    ld a,l
    cpl
    ld l,a
    inc hl                  ; HL = -HL
.pos:
    ld bc,FinCatch+1
    or a
    sbc hl,bc               ; C = 1: |разность| <= FinCatch
    jr nc,.far
    xor a                   ; Z = 1: близко
    ret
.far:
    or 1                    ; Z = 0: далеко
    ret

; giftYq — HL = Y подарка в 1/4096 L (fGy >> 12, со знаком). Портит A.
giftYq:
    ld hl,(fGy+2)
    ld a,(fGy+1)
    ; HL:A >> 4 — четыре раза сдвиг вправо со знаком.
    sra h
    rr l
    rra
    sra h
    rr l
    rra
    sra h
    rr l
    rra
    sra h
    rr l
    rra
    ld h,l
    ld l,a
    ret

; add32 — 32-битное (HL) += (DE). Портит A, B, DE, HL.
add32:
    or a
    ld b,4
.loop:
    ld a,(de)
    adc a,(hl)
    ld (hl),a
    inc hl
    inc de
    djnz .loop
    ret

; sub24from32 — 32-битное (HL) -= 24-битное (DE) (старший байт вычитаемого
; — 0, ускорение положительное). Портит A, BC, DE, HL.
sub24from32:
    or a
    ld b,3
.loop:
    ld a,(de)
    ld c,a
    ld a,(hl)
    sbc a,c
    ld (hl),a
    inc hl
    inc de
    djnz .loop
    ld a,(hl)
    sbc a,0
    ld (hl),a
    ret

; rand — A = случайное 0..A-1: сдвиговый генератор xorshift (7, 9, 8; Джон
; Меткалф), затем (старший байт * A) / 256. Портит BC, HL.
rand:
    push af
    ld hl,(fRng)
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
    ld (fRng),hl
    pop af
    ld b,a                  ; B = n
    ld c,h
    ld hl,0
    ld a,8                  ; HL = C * B: восемь шагов «сдвинуть и сложить»
.mul:
    add hl,hl
    sla c
    jr nc,.skip
    push de
    ld e,b
    ld d,0
    add hl,de
    pop de
.skip:
    dec a
    jr nz,.mul
    ld a,h
    ret

fZFwd: db 0                 ; кадр зума: номер слова Fwd от начала куска
fZRec: dw 0,0               ; запись для tileTail: слово куска, подмены
finNoSubs: dw #ffff         ; пустой список подмен

; =============================================================================
; finDraw — список сцены финала (за StartDL, до окна №154 и DISPLAY).
; Вход: DE — конец списка. Выход: DE сдвинут. Портит все остальные регистры.
; Порядок, как sortingOrder в Unity: ёлка < Bgnd < Bgnd_Lights < подарок <
; ноги < тело < Fwd < Fwd_Lights < текст. Ещё раньше всех — звёзды театра
; (finStars): их рисует камера фона, а сцену — камера поверх неё.
; =============================================================================
finDraw:
    ld a,(fZf)
    ld l,a
    ld h,0
    ld bc,finWz
    add hl,bc
    ld a,(hl)
    ld (fW),a               ; W этого кадра
    sub FinWMin
    ld l,a
    ld h,0
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl               ; * 32 — длина записи
    ld bc,finWRec
    add hl,bc
    ld (fRec),hl
    call finStars           ; звёзды театра — позади всей сцены
    push de
    call treeItems
    call treeSort
    pop de
    call treeDraw
    ; W = 128 (фаза A) и W = FinWMin (фаза B): тайлы лежат хвостами в RAM_DL,
    ; в список идёт только CALL (tileTail). Записи finTT: Bgnd и Fwd при
    ; W = 128, потом при W = FinWMin, по 4 байта.
    ld hl,finSubQ
    ld (finSubP),hl         ; очередь подмен ячеек этого кадра пуста
    ld hl,finTTRu
    ld a,(fEnglish)
    or a
    jr z,.lang
    ld hl,finTTEn
.lang:
    ld a,(fW)
    cp 128
    jr z,.tailA
    cp FinWMin
    jr nz,.slow
    ld bc,8
    add hl,bc               ; записи при W = FinWMin
    push hl
    call tileTail           ; Bgnd, Bgnd_Lights
    ld hl,fxDraw0           ; снег 1 (finale_fx.asm)
    call inFx
    call giftDraw
    call heroDraw
    ld hl,fxDraw1           ; блёстки Супер Буратино
    call inFx
    pop hl
    ld bc,4
    add hl,bc
    call tileTail           ; Fwd, Fwd_Lights
    ld hl,fxDraw2           ; снег 2, фейерверк
    call inFx
    jp .text
.tailA:
    push hl
    call tileTail           ; Bgnd, Bgnd_Lights
    call giftDraw
    call heroDraw
    pop hl
    ld bc,4
    add hl,bc
    call tileTail           ; Fwd, Fwd_Lights
    jp .text
.slow:
    ; Кадры зума (W от FinZoomW0 до 127): тайлы этого W — готовым куском со
    ; страниц FinZoomPage* (tools/finale.py zoom_tail). dlTail (upload.asm)
    ; пишет его в RAM_DL с байта FinZTOfs, а за ним — ячейки кадра анимаций
    ; (подмены лежат сразу за куском, ячейки групп — в finZCell). Кадр зовёт
    ; Bgnd и Fwd командой CALL. Каталог finZoom*: 6 байт на W — страница,
    ; адрес куска, длина, номер слова Fwd от начала куска.
    sub FinZoomW0
    ld l,a
    ld h,0
    add hl,hl
    ld c,l
    ld b,h
    add hl,hl
    add hl,bc               ; * 6
    ld bc,finZoomRu
    ld a,(fEnglish)
    or a
    jr z,.zru
    ld bc,finZoomEn
.zru:
    add hl,bc               ; запись каталога
    ld a,(hl)
    inc hl
    ld (finZPage),a
    ld c,(hl)
    inc hl
    ld b,(hl)
    inc hl
    ld (finZAddr),bc
    ld c,(hl)
    inc hl
    ld b,(hl)
    inc hl
    ld (finZLen),bc         ; кусок — в очередь dlTail
    ld a,(hl)
    ld (fZFwd),a
    ; Ячейки кадра анимированных групп (finZGr*: заголовки групп в finAnim).
    push de
    ld hl,finZGrRu
    ld a,(fEnglish)
    or a
    jr z,.zgr
    ld hl,finZGrEn
.zgr:
    ld de,finZCell
.zcell:
    ld c,(hl)
    inc hl
    ld b,(hl)
    inc hl                  ; BC — заголовок группы
    ld a,b
    or c
    jr z,.zdone             ; 0 — групп больше нет
    push hl
    push de
    ld a,(bc)
    inc bc
    call animCell           ; A — ячейка кадра
    pop de
    ld (de),a
    inc de
    pop hl
    jr .zcell
.zdone:
    pop de
    ld hl,FinZTOfs / 4
    ld (fZRec),hl
    ld hl,finNoSubs
    ld (fZRec+2),hl
    ld hl,fZRec
    call tileTail           ; CALL Bgnd, Bgnd_Lights
    call giftDraw
    call heroDraw
    ld a,(fZFwd)
    ld l,a
    ld h,0
    ld bc,FinZTOfs / 4
    add hl,bc
    ld (fZRec),hl
    ld hl,fZRec
    call tileTail           ; CALL Fwd, Fwd_Lights
.text:
    ld a,(fPhaseB)
    or a
    ret z
    jp finText

; -----------------------------------------------------------------------------
; finStars — звёзды театра за сценой (в Unity их рисует камера фона).
; Сами звёзды лежат в хвосте RAM_DL (Build/stars.inc, tools/finale.py
; star_plan): каждая — битмап 1x1 тексель, растянутый до 4x4 точек, со своей
; ячейкой в полосе мерцания FinStarBase в RAM_G. Байт полосы — цвет звезды
; или прозрачный. Здесь в список идут только два слова:
;   BITMAP_SOURCE(FinStarBase + fStarF) — полоса сдвинута на кадр, и FT812
;     сам выбирает, какие звёзды горят;
;   CALL — вход хвоста: AB при W = 128 (фаза A) и W = FinWMin (фаза B),
;     Z в кадрах уменьшения (там сквозь сцену видно больше звёзд).
; Вход: DE — конец списка, fW. Выход: DE сдвинут на 8. Портит A, BC, HL.
; -----------------------------------------------------------------------------
finStars:
    ld hl,(fStarF)
    ld bc,FinStarBase & #ffff
    add hl,bc               ; HL = младшие 16 бит адреса, флаг C — перенос
    ld a,FinStarBase >> 16
    adc a,0                 ; A = биты 16..21 адреса
    ex de,hl                ; HL — указатель списка, DE — младшие биты адреса
    ld (hl),e
    inc hl
    ld (hl),d
    inc hl
    ld (hl),a
    inc hl
    ld (hl),#01             ; BITMAP_SOURCE
    inc hl
    ld bc,FinStarAB
    ld a,(fW)
    cp 128
    jr z,.call
    cp FinWMin
    jr z,.call
    ld bc,FinStarZ
.call:
    ld (hl),c               ; CALL: номер слова RAM_DL
    inc hl
    ld (hl),b
    inc hl
    ld (hl),0
    inc hl
    ld (hl),#1d             ; CALL
    inc hl
    ex de,hl                ; DE — снова конец списка
    ret

; recW — HL = адрес поля записи W со смещением A. Портит BC.
recW:
    ld hl,(fRec)
    ld c,a
    ld b,0
    add hl,bc
    ret

; --- Слова списка -------------------------------------------------------------
; finPut4 — слово из HL (младшие байты) и BC (старшие) в список.
finPut4:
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

; sizeWord — BITMAP_SIZE(w, h): B = w (до 255), HL = h (до 511). Портит A.
; Слово: биты 17..9 — w, 8..0 — h.
sizeWord:
    ld a,l
    ld (de),a
    inc de
    ld a,b
    add a,a                 ; биты w 0..6 -> 1..7
    or h                    ; бит 8 высоты
    ld (de),a
    inc de
    ld a,b
    rlca
    and 1                   ; бит 7 w -> бит 0 третьего байта
    ld (de),a
    inc de
    ld a,#08
    ld (de),a
    inc de
    ret

; scaleWords — BITMAP_TRANSFORM_A(A) и BITMAP_TRANSFORM_E(A) (A < 256).
scaleWords:
    ld (de),a
    inc de
    ld b,a
    xor a
    ld (de),a
    inc de
    ld (de),a
    inc de
    ld a,#15
    ld (de),a
    inc de
    ld a,b
    ld (de),a
    inc de
    xor a
    ld (de),a
    inc de
    ld (de),a
    inc de
    ld a,#19
    ld (de),a
    inc de
    ret

; cellWord — CELL(A).
cellWord:
    ld (de),a
    inc de
    xor a
    ld (de),a
    inc de
    ld (de),a
    inc de
    ld a,#06
    ld (de),a
    inc de
    ret

; v2f — VERTEX2F(HL = x, BC = y), целые точки (VERTEX_FORMAT 0).
; Байты: y[7:0]; y[14:8] и x[0] в бите 7; x[8:1]; #40 | x[14:9].
v2f:
    ld a,c
    ld (de),a
    inc de
    ld a,l
    rrca                    ; бит 0 x -> бит 7
    and #80
    ld (fTmp),a
    ld a,b
    and #7f
    push hl
    ld hl,fTmp
    or (hl)
    pop hl
    ld (de),a
    inc de
    ld a,h
    rra                     ; x >> 1: бит 0 старшего байта -> перенос
    ld a,l
    rra
    ld (de),a
    inc de
    ld a,h
    sra a                   ; x >> 9 (со знаком)
    and #3f
    or #40
    ld (de),a
    inc de
    ret
fTmp: db 0

; translateX — VERTEX_TRANSLATE_X(A * 256 точек / 16): A = 0 или #10 (256)
; или #20 (512). Слово #2B00a000 >> ... : байты 0, A, 0, #2B.
translateX:
    ld b,a
    xor a
    ld (de),a
    inc de
    ld a,b
    ld (de),a
    inc de
    xor a
    ld (de),a
    inc de
    ld a,#2b
    ld (de),a
    inc de
    ret

; =============================================================================
; Ёлка (UpdateNewYearTreeLayer, NYTreePart.UpdateTree): 25 частей в четырёх
; слоях. У части угол a; X = R*cos(a), z = -R*sin(a); Y центра = cy слоя +
; 0,1*R*sin(a); порядок рисования trunc(-50*sin a) - 100 + deltaLayer, при
; равном порядке дальняя (больше z) раньше. Над каждой частью — её огоньки
; (порядок на 1 больше): готовая ячейка 16 + фаза.
; В слое из N = 4M частей часть i + M повёрнута от части i ровно на 90°
; (смещения углов — finLayers), а таблица cosTab точно симметрична: cos и
; sin повёрнутой — это -sin и cos исходной. Поэтому умножения нужны только
; для M опорных частей слоя, остальные три четверти — перестановки и знаки
; (с тем же округлением вниз, что у модели: произведение со знаком >> 9).
; При W = 128 и W = FinWMin (всё время, кроме кадров зума) считать не нужно
; вовсе: treeTab берёт записи частей из готовых таблиц (tools/finale.py
; tree_tables) по слою и углу части.
; Запись части в fPos (8 байт, с fPos + 8 * номер): байты 0..3 — слово
; вершины: VERTEX2II без ячейки (байт 3 >= #80), VERTEX2F (#40..#7F) или 0 в
; байте 3 — части не видно; байт 4 — ячейка тела. Огоньки — та же вершина.
; =============================================================================
fLcell: db 0                ; ячейка огоньков этого кадра
fLayP: dw 0                 ; запись слоя в finLayers
fOfsP: dw 0                 ; смещение угла следующей опорной части
fAccP: dw 0                 ; накопитель угла слоя
fBase: dw 0                 ; угол слоя (старшие 16 бит)
fWq: dw 0                   ; W * 2R
fR2q: db 0                  ; 2R
fOrdB: db 0                 ; deltaLayer + 60: ключ порядка при sin a = 0
fYc: dw 0                   ; Y верха ячейки при sin a = 0
fX0: dw 0                   ; X - 256 верха ячейки при cos a = 0: 256 - W/2
fIdx: db 0                  ; номер первой части слоя
fN: db 0                    ; частей в слое
fM: db 0                    ; опорных частей (N / 4)
fCnt: db 0                  ; опорных частей осталось
fPart: db 0                 ; номер опорной части
fQIdx: db 0                 ; номер части четверти
fLayN: db 0                 ; слоёв осталось
fC: dw 0                    ; cos и sin угла опорной части (* 256)
fS: dw 0
fMulSgn: db 0               ; prodPair: знак множителя
; Четыре четверти опорной части, по 8 байт: dx (2), dy (1, со знаком),
; o (1, со знаком: -sign(s) * trunc(50 |s|)), z = 2R * s (2).
fRot: ds 32

treeItems:
    ld a,(fLight+1)
    ld l,a
    ld h,0
    ld c,l
    ld b,h
    add hl,hl
    add hl,bc               ; H = (дробь секунды * 3) >> 8 — фаза 0..2
    ld a,h
    add a,16
    ld (fLcell),a
    ld a,8
    call recW
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld (fTreeH),hl          ; высота ячейки ёлки при этом W
    ld hl,finTreeT
    ld a,(fW)
    cp 128
    jp z,treeTab
    ld hl,finTreeT+14
    cp FinWMin
    jp z,treeTab
    srl a
    ld c,a
    ld b,0
    ld hl,256
    or a
    sbc hl,bc
    ld (fX0),hl
    ld hl,finLayers
    ld (fLayP),hl
    ld hl,fTree
    ld (fAccP),hl
    xor a
    ld (fIdx),a
    ld a,4
    ld (fLayN),a
.layer:
    ld hl,(fLayP)
    ld a,(hl)
    ld (fN),a               ; N частей
    rrca
    rrca
    and #3f
    ld (fM),a               ; N / 4 (у слоя из одной части — 0)
    inc hl
    ld a,(hl)
    ld (fR2q),a
    inc hl
    ld a,(hl)               ; k — номер Y слоя в записи W
    add a,a
    add a,10
    push hl
    call recW
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld (fYc),hl
    pop hl
    inc hl
    ld a,(hl)
    add a,60                ; порядок - 100 + 160
    ld (fOrdB),a
    ld bc,4
    add hl,bc               ; смещения углов частей
    ld (fOfsP),hl
    ld hl,(fAccP)
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld (fAccP),hl           ; следующий накопитель
    ld (fBase),de           ; угол слоя: старшие 16 бит из 24
    ld a,(fW)
    ld e,a
    ld d,0
    ld hl,0
    ld a,(fR2q)
    or a
    jr z,.wq
.wqAdd:
    add hl,de
    dec a
    jr nz,.wqAdd
.wq:
    ld (fWq),hl
    ld a,(fM)
    or a
    jr nz,.quads
    ; Одна часть на оси (2R = 0): dx = dy = z = o = 0.
    ld hl,fRot
    ld b,6
.zero:
    ld (hl),a
    inc hl
    djnz .zero
    ld a,(fIdx)
    ld (fQIdx),a
    ld ix,fRot
    call partOut
    jp .next
.quads:
    ld (fCnt),a
    ld a,(fIdx)
    ld (fPart),a
.base:
    ld hl,(fOfsP)
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld (fOfsP),hl
    ld hl,(fBase)
    add hl,de               ; угол опорной части
    ld a,l
    and #c0
    ld l,a
    srl h
    rr l
    srl h
    rr l
    srl h
    rr l
    srl h
    rr l
    srl h
    rr l                    ; HL = (угол >> 6) * 2 — смещение в cosTab
    push hl
    ld de,cosTab
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld (fC),de
    pop hl
    ld de,-512              ; sin(a) = cos(a - 90°): индекс - 256
    add hl,de
    ld a,h
    and 7
    ld h,a
    ld de,cosTab
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld (fS),de
    ; dx четвертей: q0 = (W2R*c) >> 9, q1 = (W2R*(-s)) >> 9, q2 = (W2R*(-c))
    ; >> 9, q3 = (W2R*s) >> 9; dy: q0 — от (W2R*s) >> 9, q1 — от c, q2 —
    ; от -s, q3 — от -c.
    ld de,(fC)
    call prodPair           ; HL = A (от c), BC = An (от -c)
    ld (fRot+0),hl
    ld (fRot+16),bc
    push bc
    call dyOf
    ld (fRot+8+2),a         ; q1: dy от A
    pop hl
    call dyOf
    ld (fRot+24+2),a        ; q3: dy от An
    ld de,(fS)
    call prodPair           ; HL = B (от s), BC = Bn (от -s)
    ld (fRot+24),hl
    ld (fRot+8),bc
    push bc
    call dyOf
    ld (fRot+0+2),a         ; q0: dy от B
    pop hl
    call dyOf
    ld (fRot+16+2),a        ; q2: dy от Bn
    ; o и z: q0 — от s, q1 — от c, q2 — от -s, q3 — от -c.
    ld hl,(fS)
    call oz
    ld (fRot+0+3),a
    ld (fRot+0+4),hl
    neg
    ld (fRot+16+3),a
    call negHL
    ld (fRot+16+4),hl
    ld hl,(fC)
    call oz
    ld (fRot+8+3),a
    ld (fRot+8+4),hl
    neg
    ld (fRot+24+3),a
    call negHL
    ld (fRot+24+4),hl
    ; Четыре части: номер опорной + q * M.
    ld a,(fPart)
    ld (fQIdx),a
    ld ix,fRot
    ld b,4
.rot:
    push bc
    call partOut
    ld a,(fQIdx)
    ld hl,fM
    add a,(hl)
    ld (fQIdx),a
    ld de,8
    add ix,de
    pop bc
    djnz .rot
    ld hl,fPart
    inc (hl)
    ld hl,fCnt
    dec (hl)
    jp nz,.base
.next:
    ld hl,fN
    ld a,(fIdx)
    add a,(hl)
    ld (fIdx),a
    ld a,(hl)
    add a,a
    add a,7
    ld e,a
    ld d,0
    ld hl,(fLayP)
    add hl,de
    ld (fLayP),hl
    ld hl,fLayN
    dec (hl)
    jp nz,.layer
    ret

; treeTab — treeItems при W = 128 или W = FinWMin: записи частей — из таблиц
; (Build/fintree.bin, tools/finale.py tree_tables). Таблица слоя — 1024 записи
; по 8 байт по углу части (a >> 6): слово вершины без ячейки, порядок + 160,
; z ^ #8000. Страница таблиц на время работы — в окне #8000 (там обычно
; страница #06 с картами; прерываний нет, а финалу она здесь не нужна).
; HL — finTreeT этого W: запись оси (8 байт), потом страница и старший байт
; адреса таблиц слоёв 1..3. Портит все регистры.
; -----------------------------------------------------------------------------
fTabP: dw 0                 ; по записям finTreeT
fTabH: db 0                 ; старший байт адреса таблицы слоя
treeTab:
    xor a
    ld (fQIdx),a
    call partCopy           ; часть 0 — на оси; HL — за её записью
    ld (fTabP),hl
    ld hl,finLayers+9       ; слой 1 (слой 0: 7 байт и одно смещение угла)
    ld (fLayP),hl
    ld hl,fTree+3
    ld (fAccP),hl
    ld a,1
    ld (fQIdx),a
    ld a,3
    ld (fLayN),a
.layer:
    ld hl,(fTabP)
    ld a,(hl)               ; страница таблицы
    inc hl
    ld e,(hl)               ; старший байт её адреса: #80 или #A0
    inc hl
    ld (fTabP),hl
    ld bc,PAGE2
    out (c),a
    ld a,e
    ld (fTabH),a
    ld hl,(fLayP)
    ld a,(hl)               ; N частей
    ld (fN),a
    ld bc,7
    add hl,bc
    ld (fOfsP),hl           ; смещения углов частей
    ld hl,(fAccP)
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld (fAccP),hl           ; следующий накопитель
    ld (fBase),de           ; угол слоя: старшие 16 бит из 24
    ld a,(fN)
    ld b,a
.part:
    push bc
    ld hl,(fOfsP)
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld (fOfsP),hl
    ld hl,(fBase)
    add hl,de               ; угол части
    srl h
    rr l
    srl h
    rr l
    srl h
    rr l                    ; >> 3
    ld a,l
    and #f8
    ld l,a                  ; L = (a >> 6) * 8, младший байт
    ld a,h
    and #1f
    ld h,a
    ld a,(fTabH)
    or h
    ld h,a                  ; HL — запись в таблице
    call partCopy
    ld hl,fQIdx
    inc (hl)
    pop bc
    djnz .part
    ld hl,(fOfsP)
    ld (fLayP),hl           ; запись следующего слоя — сразу за смещениями
    ld hl,fLayN
    dec (hl)
    jr nz,.layer
    ld a,#06                ; в окно #8000 — снова страница карт (main.asm)
    ld bc,PAGE2
    out (c),a
    ret

; partCopy — запись части fQIdx из таблицы HL (8 байт) в fPos и ключи тела и
; огоньков в fKeys. Выход: HL — за записью. Портит A, BC, DE.
partCopy:
    ld a,(fQIdx)
    add a,a
    add a,a
    add a,a
    ld e,a
    ld d,high fPos
    ldi
    ldi
    ldi
    ldi                     ; слово вершины
    ld a,(fQIdx)
    add a,low finTypeSel
    ld c,a
    ld b,high finTypeSel    ; таблица не пересекает границу страницы
    ld a,(bc)
    or a                    ; чётная часть слоя — fType1, нечётная — fType2
    ld a,(fType1)
    jr z,.t1
    ld a,(fType2)
.t1:
    ld (de),a               ; +4: ячейка тела
    ld a,e
    and #f8
    ld e,a
    ld d,high fKeys
    ld a,(hl)               ; порядок
    ld (de),a
    inc e
    inc a
    ld b,a                  ; порядок огоньков — на 1 больше
    inc hl
    ld a,(hl)
    ld (de),a
    inc e
    ld c,a                  ; z, старший байт (^ #80)
    inc hl
    ld a,(hl)
    ld (de),a
    inc e                   ; z, младший
    inc hl
    inc hl                  ; HL — за записью
    push hl
    ld l,a
    ld a,(fQIdx)
    ld (de),a
    inc e
    ld h,a
    ld a,b
    ld (de),a
    inc e
    ld a,c
    ld (de),a
    inc e
    ld a,l
    ld (de),a
    inc e
    ld a,h
    add a,32
    ld (de),a               ; огоньки: номер + 32
    pop hl
    ret

; partOut — части fQIdx: в fPos запись части (слово вершины и ячейка тела,
; см. выше), в fKeys ключи тела и огоньков. IX — четверть в fRot.
; Портит A, BC, DE, HL.
partOut:
    ld l,(ix+0)
    ld h,(ix+1)
    ld bc,(fX0)
    add hl,bc
    ex de,hl                ; DE = X - 256
    ld a,(ix+2)
    ld c,a
    rla
    sbc a,a
    ld b,a                  ; BC = dy
    ld hl,(fYc)
    or a
    sbc hl,bc
    ld b,h
    ld c,l                  ; BC = Y
    ld a,(fQIdx)
    add a,a
    add a,a
    add a,a
    ld l,a
    ld h,high fPos
    ld a,d
    or b
    and #fe
    jr nz,.noII             ; X - 256 или Y вне 0..511
    inc l                   ; +1: байты 1..3 VERTEX2II
    ld a,c
    add a,a
    add a,a
    add a,a
    add a,a
    ld (hl),a               ; (y & 15) << 4
    inc l
    ld a,c
    srl b
    rra
    rrca
    rrca
    rrca
    and 31
    ld b,a                  ; y >> 4
    ld a,e
    and 7
    rrca
    rrca
    rrca
    or b
    ld (hl),a               ; (x & 7) << 5 | y >> 4
    inc l
    ld a,e
    srl d
    rra
    rrca
    rrca
    and #3f
    or #80
    ld (hl),a               ; #80 | x >> 3
    jr .cell
.noII:
    ; Видна ли вообще: X + W > 0, X < 1024, Y + h > 0, Y < 768 (X = X' + 256).
    push hl
    ld a,(fW)
    ld l,a
    ld h,1
    dec hl                  ; W + 255
    add hl,de
    bit 7,h
    jr nz,.off
    ld hl,-768
    add hl,de
    bit 7,h
    jr z,.off
    ld hl,(fTreeH)
    dec hl
    add hl,bc
    bit 7,h
    jr nz,.off
    ld hl,-768
    add hl,bc
    bit 7,h
    jr z,.off
    pop hl
    ex de,hl                ; DE — запись, HL = X - 256
    call v2f                ; VERTEX2F(X - 256, Y) в байты 0..3
    ex de,hl                ; HL — запись + 4
    jr .cell
.off:
    pop hl
    inc l
    inc l
    inc l
    ld (hl),0               ; байт 3 = 0: части не видно
.cell:
    ld a,l
    and #f8
    or 4
    ld l,a                  ; +4: ячейка тела
    ld a,(fQIdx)
    add a,low finTypeSel
    ld e,a
    ld d,high finTypeSel    ; таблица не пересекает границу страницы
    ld a,(de)
    or a                    ; чётная часть слоя — fType1, нечётная — fType2
    ld a,(fType1)
    jr z,.t1
    ld a,(fType2)
.t1:
    ld (hl),a
    ld a,l
    and #f8
    ld l,a
    ld h,high fKeys
    ld a,(fOrdB)
    add a,(ix+3)
    ld b,a
    ld (hl),a
    inc l
    ld a,(ix+5)
    xor #80
    ld c,a
    ld (hl),a
    inc l
    ld e,(ix+4)
    ld (hl),e
    inc l
    ld a,(fQIdx)
    ld (hl),a
    inc l
    inc b
    ld (hl),b               ; огоньки: порядок на 1 больше
    inc l
    ld (hl),c
    inc l
    ld (hl),e
    inc l
    add a,32
    ld (hl),a
    ret

; prodPair — DE = v (cos или sin * 256, -256..256): HL = (W2R * v) >> 9,
; BC = (W2R * (-v)) >> 9 (со знаком, вниз). Портит A, DE.
prodPair:
    ld a,d
    ld (fMulSgn),a
    or a
    jp p,.pos
    xor a
    sub e
    ld e,a
    sbc a,a
    sub d
    ld d,a                  ; DE = |v|
.pos:
    ld hl,(fWq)
    ld a,d
    or a
    jr z,.mul
    ld b,h                  ; |v| = 256: P = W2R * 256
    ld h,l
    ld l,0
    jr .got
.mul:
    ex de,hl                ; DE = W2R, HL = |v|
    ld a,l
    call mul16x8            ; A:HL = P
    ld b,a
.got:
    ld a,h
    and 1
    or l
    ld c,a                  ; C не 0 — у P / 512 есть остаток
    srl b
    rr h
    ld l,h
    ld h,b                  ; HL = q = P >> 9
    ld a,c
    or a
    jr z,.exact
    ld a,l
    cpl
    ld c,a
    ld a,h
    cpl
    ld b,a                  ; BC = -q - 1
    jr .sign
.exact:
    xor a
    sub l
    ld c,a
    sbc a,a
    sub h
    ld b,a                  ; BC = -q
.sign:
    ld a,(fMulSgn)
    or a
    ret p
    push hl                 ; v < 0: наоборот
    ld h,b
    ld l,c
    pop bc
    ret

; dyOf — A = (HL * 26) >> 8 (HL = -192..192, вниз), по таблице. Портит HL, DE.
dyOf:
    ld de,finDy26+192
    add hl,de
    ld a,(hl)
    ret

; oz — HL = v (cos или sin * 256): A = -sign(v) * trunc(50 |v| / 256),
; HL = 2R * v. Портит BC, DE.
oz:
    push hl
    ld a,h
    or a
    jp p,.abs
    call negHL
.abs:
    ld de,finO50
    add hl,de
    ld c,(hl)               ; trunc(50 |v| / 256)
    pop hl
    ld a,h
    or l
    ld a,c
    jr z,.z
    bit 7,h
    jr nz,.z                ; v < 0: порядок положительный
    neg
.z:
    ld e,l
    ld d,h
    ld hl,0
    ld b,a
    ld a,(fR2q)
.zAdd:
    add hl,de
    dec a
    jr nz,.zAdd             ; в слоях четвертей 2R >= 1
    ld a,b
    ret

; negHL — HL = -HL. Портит флаги.
negHL:
    push af
    xor a
    sub l
    ld l,a
    sbc a,a
    sub h
    ld h,a
    pop af
    ret

; mul16x8 — A:HL = DE * A (без знака, произведение до 2^24). Портит C.
; Восемь шагов «сдвинуть и сложить» без цикла.
mul16x8:
    ld hl,0
    ld c,l
    rept 8
    add hl,hl
    rl c
    add a,a                 ; старший бит множителя -> перенос
    jr nc,1f
    add hl,de
    jr nc,1f
    inc c
1:
    endr
    ld a,c
    ret

; mulS — A:HL = HL (со знаком) * A (без знака), 24 бита со знаком.
; Портит BC; DE сохраняет.
mulS:
    push de
    ld b,h                  ; знак
    push bc
    bit 7,h
    jr z,.pos
    ex de,hl
    ld hl,0
    or a
    sbc hl,de               ; HL = |HL| (A не трогаем)
.pos:
    ex de,hl
    call mul16x8
    pop bc
    bit 7,b
    jr z,.done
    ld b,a
    xor a
    sub l
    ld l,a
    ld a,0
    sbc a,h
    ld h,a
    ld a,0
    sbc a,b
.done:
    pop de
    ret

; --- Сортировка вставками: порядок прошлого кадра почти верный -------------
; fOrd — смещения записей в fKeys; перед fOrd — смещение нулевого ключа
; (меньше любого), поэтому проверять начало списка не нужно.
fT: db 0                    ; вставляемая запись
treeSort:
    ld hl,fOrd+1
    ld b,49
.outer:
    ld a,(hl)
    ld (fT),a
    ld e,a
    ld d,high fKeys         ; DE — ключ вставляемой
    push hl
.inner:
    dec hl
    ld c,(hl)               ; запись слева
    push hl
    ld l,c
    ld h,d                  ; HL — её ключ
    ld a,(de)
    cp (hl)
    jr nz,.cmpd
    push de                 ; порядки равны: z, потом вид и номер
    inc e
    inc l
    ld a,(de)
    cp (hl)
    jr nz,.cmp2
    inc e
    inc l
    ld a,(de)
    cp (hl)
    jr nz,.cmp2
    inc e
    inc l
    ld a,(de)
    cp (hl)
.cmp2:
    pop de
.cmpd:
    pop hl
    jr nc,.stop             ; вставляемая не меньше — место найдено
    inc hl
    ld (hl),c               ; левая — на место правее
    dec hl
    jr .inner
.stop:
    inc hl
    ld a,(fT)
    ld (hl),a
    pop hl
    inc hl
    djnz .outer
    ret

; --- Ёлка в список ---------------------------------------------------------
; Вершина VERTEX2II (одно слово, своя ячейка), если левый верхний угол в
; окне 256..767 x 0..511 (VERTEX_TRANSLATE_X = 256); иначе CELL и VERTEX2F.
; Слово вершины и видимость части уже в её записи fPos (treeItems).
fTreeH: dw 0
fGLen: db 0
treeDraw:
    ld hl,finSetTR
    ld bc,12
    ldir
    ld hl,(fTreeH)          ; высота ячейки (treeItems)
    ld a,(fW)
    ld b,a
    call sizeWord
    ld a,1
    call recW
    ld a,(hl)
    call scaleWords
    ld a,#10
    call translateX
    ld bc,fOrd
    ld a,50
.item:
    push af
    ld a,(bc)
    inc bc
    push bc
    ld l,a
    ld h,high fPos
    bit 2,l
    jr nz,.light
    set 2,l                 ; +4: ячейка тела
    ld c,(hl)
    jr .cell
.light:
    ld a,(fLcell)           ; огоньки: смещение уже +4
    ld c,a
.cell:
    dec l                   ; +3: байт 3 слова вершины
    ld a,(hl)
    or a
    jr z,.next              ; части не видно
    ld b,a
    jp m,.ii
    ld a,c                  ; VERTEX2F: сначала CELL
    call cellWord
    dec l
    dec l
    dec l                   ; +0
    ld a,(hl)
    ld (de),a
    inc de
    inc l
    jr .tail
.ii:
    ld a,c
    ld (de),a               ; VERTEX2II: ячейка в байте 0
    inc de
    dec l
    dec l                   ; +1
.tail:
    ld a,(hl)
    ld (de),a
    inc de
    inc l
    ld a,(hl)
    ld (de),a
    inc de
    ld a,b
    ld (de),a
    inc de
.next:
    pop bc
    pop af
    dec a
    jp nz,.item
    xor a
    jp translateX

fNf: db 0                   ; animCell: кадров в группе

; animCell — ячейка текущего кадра анимации: A = 128 + номер анимации, BC —
; на числе кадров n, за ним n ячеек. Кадр: ((накопитель >> 8) * n >> 8) + 1
; по модулю n. Выход: A — ячейка, BC — за ячейками кадров. Портит DE, HL.
animCell:
    and #7f
    add a,a
    ld e,a
    ld d,0
    ld hl,fAnim+1
    add hl,de
    ld e,(hl)               ; E = старший байт накопителя
    ld a,(bc)               ; кадров
    inc bc
    ld (fNf),a
    push bc
    ld b,a
    ld hl,0
.mul:
    add hl,de
    djnz .mul
    pop bc
    ld a,h
    inc a
    ld hl,fNf
    cp (hl)
    jr c,.mod
    xor a
.mod:
    ld l,a
    ld h,0
    add hl,bc
    ld e,(hl)               ; ячейка кадра
    ld a,(fNf)
    add a,c
    ld c,a
    adc a,b
    sub c
    ld b,a                  ; BC — за ячейками кадров
    ld a,e
    ret

; -----------------------------------------------------------------------------
; tileTail — тайлы при W = 128 (фаза A) или W = FinWMin (фаза B): кусок
; хвоста RAM_DL (Build/fintail.inc, tools/finale.py tile_tails), который
; dlTail (upload.asm) заранее записал в оба буфера списка FT812. Кадр зовёт
; его командой CALL, кусок кончается командой RETURN.
; HL — запись [номер первого слова куска в RAM_DL, список подмен], DE —
; список. Подмена: смещение байта ячейки (младший байт слова CELL анимации)
; в RAM_DL и заголовок группы в finAnim (128 + анимация, n, ячейки); конец —
; #FFFF. Ячейку текущего кадра каждой анимации tileTail ставит в очередь
; finSubQ (3 байта: смещение, ячейка), а dlTail пишет её в хвост того буфера,
; который заполняется в этом кадре. Выход: DE сдвинут на 4. Портит всё
; остальное. Копировать и передавать по SPI кусок каждый кадр больше не
; нужно: около 1200 байт списка в фазе B.
; -----------------------------------------------------------------------------
tileTail:
    ld c,(hl)
    inc hl
    ld b,(hl)
    inc hl                  ; BC — номер слова куска в RAM_DL
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a                  ; HL — подмены
    ex de,hl
    ld (hl),c
    inc hl
    ld (hl),b
    inc hl
    ld (hl),0
    inc hl
    ld (hl),#1d             ; CALL
    inc hl
    ex de,hl
.sub:
    ld c,(hl)
    inc hl
    ld b,(hl)
    inc hl                  ; BC — смещение байта ячейки в RAM_DL
    ld a,b
    and c
    inc a
    ret z                   ; #FFFF — подмен больше нет
    push de                 ; конец списка
    ex de,hl                ; DE — по подменам
    ld hl,(finSubP)
    ld (hl),c
    inc hl
    ld (hl),b
    inc hl                  ; HL — куда ячейку
    push hl
    ex de,hl                ; HL — по подменам
    ld c,(hl)
    inc hl
    ld b,(hl)
    inc hl                  ; BC — заголовок группы
    push hl
    ld a,(bc)
    inc bc
    call animCell           ; A — ячейка кадра
    pop de                  ; DE — по подменам
    pop hl
    ld (hl),a
    inc hl
    ld (finSubP),hl
    ex de,hl
    pop de
    jr .sub

; -----------------------------------------------------------------------------
; sprite — одна картинка: HL — начало секции (12 байт: палитра, адрес,
; раскладка), fSprX/Y — левый верхний угол, fSprS — размер, fSprA —
; масштаб, fSprC — ячейка. Если картинки не видно, ничего не пишет.
; -----------------------------------------------------------------------------
sprite:
    push hl
    ld a,(fSprS)
    ld c,a
    ld b,0
    ld hl,(fSprX)
    add hl,bc
    dec hl
    bit 7,h
    jr nz,.off              ; x + s - 1 < 0
    ld hl,(fSprX)
    ld bc,-1024
    add hl,bc
    bit 7,h
    jr z,.off               ; x >= 1024
    ld hl,(fSprY)
    ld a,(fSprS)
    ld c,a
    ld b,0
    add hl,bc
    dec hl
    bit 7,h
    jr nz,.off
    ld hl,(fSprY)
    ld bc,-768
    add hl,bc
    bit 7,h
    jr z,.off
    pop hl
    ld bc,12
    ldir
    ld a,(fSprS)
    ld b,a
    ld l,a
    ld h,0
    call sizeWord
    ld a,(fSprA)
    call scaleWords
    ld a,(fSprC)
    call cellWord
    ld hl,(fSprX)
    ld bc,(fSprY)
    jp v2f
.off:
    pop hl
    ret

; spritePos — fSprX = HL - s/2, fSprY = BC - s/2 (s = fSprS). Портит A, HL.
spritePos:
    ld a,(fSprS)
    srl a
    push de
    ld e,a
    ld d,0
    or a
    sbc hl,de
    ld (fSprX),hl
    ld h,b
    ld l,c
    or a
    sbc hl,de
    ld (fSprY),hl
    pop de
    ret

; portSize — для текстуры порта (запись finSetBody/finSetBad, байт 12 —
; 1, если 80x80 точек, 0 — если 40x40): fSprS, fSprA по W. HL — запись.
portSize:
    push hl
    ld bc,12
    add hl,bc
    ld a,(hl)
    or a
    ld a,4                  ; s40
    ld b,0                  ; A32
    jr z,.small
    ld a,3                  ; s80
    ld b,1                  ; A64
.small:
    push bc
    call recW
    ld a,(hl)
    ld (fSprS),a
    pop bc
    ld a,b
    call recW
    ld a,(hl)
    ld (fSprA),a
    xor a
    ld (fSprC),a
    pop hl
    ret

; --- Подарок -------------------------------------------------------------------
giftDraw:
    ld a,(fGift)
    or a
    ret z
    ld a,(fGy+3)            ; ниже -6 L (#FA000000) — не виден
    cp #80
    jr c,.vis
    cp #fa
    ret c
.vis:
    ; Y на экране = 384 - (W * (Y >> 12)) >> 12.
    call giftYq
    ld a,(fW)
    call mulS               ; A:HL
    ld b,4
.shr:
    sra a
    rr h
    rr l
    djnz .shr               ; (A:HL) >> 4; дальше берём A:H — ещё >> 8
    ld l,h
    ld h,a
    ld b,h
    ld c,l
    ld hl,384
    or a
    sbc hl,bc
    push hl                 ; Y центра
    ld a,(fGxi)
    add a,a
    add a,20                ; gx в записи W
    call recW
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a                  ; HL = X центра
    pop bc                  ; BC = Y центра
    ld a,(fGtype)
    cp 3
    jr c,.bad
    sub 3
    push hl
    push bc
    ld c,a
    ld b,0
    ld hl,finGiftCell
    add hl,bc
    ld a,(hl)
    ld (fSprC),a
    ld a,6
    call recW
    ld a,(hl)
    ld (fSprS),a
    ld a,2
    call recW
    ld a,(hl)
    ld (fSprA),a
    pop bc
    pop hl
    call spritePos
    ld hl,finSetLT
    jp sprite
.bad:
    push hl
    push bc
    add a,a
    add a,a
    add a,a
    add a,a                 ; * 16 — длина записи finSetBad
    ld c,a
    ld b,0
    ld hl,finSetBad
    add hl,bc
    push hl
    call portSize
    pop hl
    pop bc
    ex (sp),hl              ; HL = X, на стеке — запись
    call spritePos
    pop hl
    jp sprite

; --- Буратино: задняя нога, передняя, тело ---------------------------------------
fHx: dw 0
fHy: dw 0
fHr: dw 0                   ; запись finHero
fJ: db 0                    ; нога: 0 — задняя, 1 — передняя
fLegP: dw 0
fLegX: dw 0
heroDraw:
    ; Клип bur_right по X: t = (X или -X) + 1/30 с, по модулю 4 L.
    ld hl,(fX)
    ld a,(fLeft)
    or a
    jr z,.right
    ld b,h
    ld c,l
    ld hl,0
    or a
    sbc hl,bc
.right:
    ld bc,FinTOfs
    add hl,bc
    ld a,h
    and #3f                 ; mod 16384
    ld h,a
    add hl,hl
    add hl,hl               ; H = t >> 6 — номер записи
    ld l,h
    ld h,0
    ld b,h
    ld c,l
    add hl,hl
    add hl,hl
    add hl,hl
    or a
    sbc hl,bc               ; * 7
    ld bc,finHero
    add hl,bc
    ld (fHr),hl
    ; Центр: X = 512 + (W * X) >> 12, Y — из записи W.
    ld hl,(fX)
    ld a,(fW)
    call mulS
    ld b,4
.shr:
    sra a
    rr h
    rr l
    djnz .shr
    ld l,h
    ld h,a
    ld bc,512
    add hl,bc
    ld (fHx),hl
    ld a,18
    call recW
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld (fHy),hl
    ; Ноги: ячейка ((j + 2 * супер) * 2 + влево) * FinAngles + поворот.
    ld a,5
    call recW
    ld a,(hl)
    ld (fSprS),a
    xor a
    call recW
    ld a,(hl)
    ld (fSprA),a
    xor a
    ld (fJ),a
.leg:
    ld a,(fJ)
    ld c,a
    add a,a
    add a,c
    ld c,a
    ld b,0
    ld hl,(fHr)
    add hl,bc               ; запись + 3j
    ld (fLegP),hl
    ld a,(hl)               ; dx
    call wTimes             ; HL = (W * dx) >> 7
    ld a,(fLeft)
    or a
    jr z,.lr
    ld b,h
    ld c,l
    ld hl,0
    or a
    sbc hl,bc               ; влево — зеркально
.lr:
    ld bc,(fHx)
    add hl,bc
    ld (fLegX),hl
    ld hl,(fLegP)
    inc hl
    ld a,(hl)               ; dy
    call wTimes
    ld b,h
    ld c,l
    ld hl,(fHy)
    or a
    sbc hl,bc
    push hl                 ; Y центра ноги
    ld a,(fSuper)
    add a,a
    ld hl,fJ
    add a,(hl)
    add a,a
    ld hl,fLeft
    add a,(hl)
    ld c,a
    add a,a
    add a,a
    add a,a
    add a,a
    sub c
    sub c
    sub c                   ; * 13 (FinAngles)
    ld hl,(fLegP)
    inc hl
    inc hl
    add a,(hl)              ; + поворот
    ld (fSprC),a
    pop bc
    ld hl,(fLegX)
    call spritePos
    ld hl,finSetFL
    call sprite
    ld hl,fJ
    inc (hl)
    ld a,(hl)
    cp 2
    jr c,.leg
    ; Тело: текстура порта, центр выше на dy тела.
    ld a,(fSuper)
    add a,a
    ld hl,fLeft
    add a,(hl)
    add a,a
    add a,a
    add a,a
    add a,a                 ; * 16 — длина записи finSetBody
    ld c,a
    ld b,0
    ld hl,finSetBody
    add hl,bc
    push hl
    call portSize
    ld hl,(fHr)
    ld bc,6
    add hl,bc
    ld a,(hl)
    call wTimes
    ld b,h
    ld c,l
    ld hl,(fHy)
    or a
    sbc hl,bc
    ld b,h
    ld c,l
    ld hl,(fHx)
    call spritePos
    pop hl
    jp sprite

; wTimes — HL = (W * A) >> 7, A — со знаком (1/128 L). Портит A, BC, DE.
wTimes:
    ld l,a
    rla
    sbc a,a
    ld h,a                  ; HL = A со знаком
    ld a,(fW)
    call mulS               ; A:HL
    add hl,hl
    rla                     ; << 1, дальше A:H — это >> 7
    ld l,h
    ld h,a
    ret

; =============================================================================
; finText — строка 0 (у Unity — строка -1 над полем): первые 10 секунд
; фазы B (fGreetT) и дальше до первого очка — поздравление зелёным (у Unity
; только до первого очка), потом счёт (с 3-го столбца; жёлтый, голубой —
; если это рекорд, белый — ноль) и рекорд красным (с 21-го столбца).
; Восемь цифр с нулями впереди.
; =============================================================================
finText:
    ld hl,0
    ld bc,#2a00
    call finPut4               ; PALETTE_SOURCE(0) — палитра шрифта
    emit FontDL, FontDLLen
    ld hl,(fGreetT)
    ld a,h
    or l
    jr nz,.greetOn          ; 10 секунд ещё не прошли
    ld hl,fMax
    ld a,(hl)
    inc hl
    or (hl)
    inc hl
    or (hl)
    inc hl
    or (hl)
    jr nz,.score
.greetOn:
    ld hl,finGreetRu
    ld a,(fEnglish)
    or a
    jr z,.greet
    ld hl,finGreetEn
.greet:
    ld a,(hl)
    inc hl
    ld (fGLen),a            ; букв в строке (17..32)
    push hl
    ; Бумага: у Unity эта строка (-1) лежит на чёрном поле над картинкой,
    ; у порта она поверх верхней рамки — под буквы кладём чёрные квадраты.
    ld hl,0
    ld bc,#0400
    call finPut4            ; COLOR_RGB(чёрный)
    ld bc,#1000             ; B = 16 клеток, C = столбец 0
    call paper
    ld a,#20
    call translateX
    ld a,(fGLen)
    sub 16
    ld b,a
    ld c,0
    call paper              ; столбцы 16 и дальше
    xor a
    call translateX
    ld hl,#ff00             ; зелёный: B = 0, G = #FF
    ld bc,#0400
    call finPut4
    pop hl
    ld c,0                  ; столбец
.gl:
    ld a,c
    cp 16
    jr nz,.gn
    push hl
    push bc
    ld a,#20
    call translateX
    pop bc
    pop hl
.gn:
    ld a,(hl)
    inc hl
    cp 255
    jr z,.gs
    ld b,a
    ld a,c
    and 15
    call glyph
.gs:
    inc c
    ld a,(fGLen)
    cp c
    jr nz,.gl
    jr .end
.score:
    ; Чёрная бумага под счётом (столбцы 3..10) и рекордом (21..28).
    ld hl,0
    ld bc,#0400
    call finPut4            ; COLOR_RGB(чёрный)
    ld bc,#0803
    call paper
    ld a,#20
    call translateX
    ld bc,#0805
    call paper
    xor a
    call translateX
    ; Цвет счёта: 0 — белый, меньше рекорда — жёлтый, иначе голубой.
    ld hl,fScore
    ld a,(hl)
    inc hl
    or (hl)
    inc hl
    or (hl)
    inc hl
    or (hl)
    ld hl,#ffff
    ld bc,#04ff             ; белый #FFFFFF
    jr z,.colour
    push de
    ld hl,fScore+3
    ld de,fMax+3
    ld b,4
.cmp:
    ld a,(de)               ; рекорд
    cp (hl)                 ;   - счёт
    jr nz,.cmpd
    dec hl
    dec de
    djnz .cmp
    xor a                   ; равны: C = 0, Z = 1
.cmpd:
    pop de
    ld hl,#ffff
    ld bc,#0400             ; голубой #00FFFF: счёт и есть рекорд
    jr c,.colour
    jr z,.colour
    ld hl,#eb04
    ld bc,#04ff             ; жёлтый #FFEB04
.colour:
    call finPut4
    ld hl,fScore+3
    ld c,3
    call digits
    ld hl,#0000
    ld bc,#04ff             ; красный
    call finPut4
    ld a,#20
    call translateX
    ld hl,fMax+3
    ld c,5
    call digits
.end:
    xor a
    call translateX
    ld hl,#ffff
    ld bc,#04ff
    jp finPut4                 ; COLOR_RGB(белый)

; digits — 8 цифр BCD с адреса HL вниз (старший байт первым) с местного
; столбца C. Портит A, B, HL.
digits:
    ld b,4
.byte:
    ld a,(hl)
    rrca
    rrca
    rrca
    rrca
    and 15
    call digit
    ld a,(hl)
    and 15
    call digit
    dec hl
    djnz .byte
    ret
; digit — цифра A в местный столбец C, потом C + 1. B и HL сохраняет.
digit:
    push hl
    push bc
    ld l,a
    ld h,0
    ld bc,finDigit
    add hl,bc
    ld a,(hl)               ; ячейка цифры
    pop bc
    push bc
    ld b,a
    ld a,c
    call glyph
    pop bc
    pop hl
    inc c
    ret

; paper — B клеток 0 шрифта (сплошной квадрат 32x32) в строке 0 с местного
; столбца C (0..15, B > 0, C + B <= 16): чёрная бумага под буквами, цвет
; ставит вызывающий. Портит A, B, C.
paper:
    ld a,c
    add a,a
    add a,a
    or #80
    ld c,a                  ; старший байт VERTEX2II: #80 | x >> 3
.cell:
    xor a
    ld (de),a               ; ячейка 0
    inc de
    ld (de),a
    inc de
    ld (de),a
    inc de
    ld a,c
    ld (de),a
    inc de
    add a,4                 ; следующий столбец: x + 32
    ld c,a
    djnz .cell
    ret

; glyph — VERTEX2II(32 * A, 0, 0, B): ячейка B, столбец A (0..15 в своей
; половине экрана). Портит A.
glyph:
    add a,a
    add a,a                 ; x >> 3 = 4 * столбец
    or #80
    push af
    ld a,b
    ld (de),a
    inc de
    xor a
    ld (de),a
    inc de
    ld (de),a
    inc de
    pop af
    ld (de),a
    inc de
    ret
