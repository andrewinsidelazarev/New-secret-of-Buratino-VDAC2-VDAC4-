; =============================================================================
;  actors.asm — противники и персонажи улиц: кто где появляется, как ходит,
;  что бывает при касании героя. Всё повторяет HeroModule и HeroUnit
;  оригинала (Unity, Android 1.0.2 R8).
; =============================================================================
;
; ГДЕ ЛЕЖИТ ЭТОТ КОД
;
; Не в основном окне кода #5000–#7FFF (там места нет), а в странице мира
; #00 в окне #0000–#3FFF, следом за таблицами world.inc (см. main.asm).
; Эта страница включена всегда, поэтому отсюда можно звать что угодно,
; а отсюда — всё основное. Переменные здесь не держим: запись в #0000–#0FFF
; уходит в регистры TS-Conf, а сам код только читается.
;
; Вызывают: newGame, loadGame, warp, stepStreet (enterRow, enterRowKeepX),
;   update (patrol), animStep (trapCue), render (формат actors — для npcs).

; -----------------------------------------------------------------------------
; enterRow — войти на улицу street в столбце column «с нуля»: герой встаёт
;   в середину столбца, дальше всё, что делает enterRowKeepX.
;   Вызывают: newGame, loadGame, warp.
; enterRowKeepX — войти на улицу, не трогая heroX (подъём или спуск по
;   лестнице сохраняет место в столбце). Вызывает: stepStreet.
; Что делается при входе (как SetupRowAndLayer и CreateHeroesForLayerAndRow
; в Unity):
;   - прежние противники пропадают, из таблицы spawns в actors переносятся
;     те, чьи условия выполнены (не больше ActorSlots);
;   - refresh: тайлы улицы в rowBuf.
; Неуязвимости после входа нет: в Unity её тоже нет.
; Портит все регистры, включая IX.
;
; Запись spawns — 15 байт (Build/world.inc, spawn_records в tools/story.py):
;   +0 улица (255 — конец таблицы); +1 тип; +2, +3 X в логических точках
;   (0..4095); бит 15 = 1 — X задан в тайлах относительно героя: младший
;   байт — сдвиг со знаком (полиция погони); бит 14 = 1 — X берётся из
;   часов Карабаса karabasClock; +4 направление: 1 влево, 2 вправо;
;   +5, +6 скорость в 1/256 точки за кадр (у черепа +5 — угловая скорость,
;   +6 — центр орбиты по высоте); +7, +8 левая граница патруля, +9, +10
;   правая (старший байт #FF — границ нет; у черепа +7, +8 — X центра
;   орбиты); +11, +12 и +13, +14 — два условия: номер предмета и проверка
;   (см. testCond). Противник появляется, если выполнены оба.
; Запись actors — ActorSize = 12 байт, ActorSlots = 10 записей:
;   +0, +1 X (логические точки); +2 тип (0 — место свободно);
;   +3 бит 7 = 1 — смотрит и идёт влево; биты 0..2 — слой рисования
;      (0 — за тайлами; 1 — под героем; 2..5 — над героем: полиция, шипы,
;      паук и скелет, череп; см. npcs в render.asm);
;   +4 дробная часть X в 1/256 точки (у черепа — кадры 0..58: секунда для
;      смены картинки);
;   +5, +6 скорость в 1/256 точки за кадр (у черепа — угол: старший байт
;      and 63 — шаг из 64 на круг; у ловушки +5 — кадр с появления);
;   +7 высота со знаком в единицах по 2 логические точки (меньше нуля —
;      выше земли, 32 единицы = тайл);
;   +8, +9 левая граница патруля (у черепа — X центра орбиты, у ловушки —
;      адрес её таблицы высот); +10, +11 правая граница (у черепа +10 —
;      центр орбиты по высоте, +11 — угловая скорость).
; Типы: 9 — Лиса Алиса, 12 — Карабас, 14 — полицейский, 18 — летающий
;   череп, 20 — шипы, 21 — паук, 22 — Дуремар с топором, 27 — прыгающий
;   скелет, 29 — дух.
; -----------------------------------------------------------------------------
enterRow:
    xor a
    ld (direction),a
    call snapHero
enterRowKeepX:
    xor a
    ld (trapPending),a      ; ловушки прежней улицы не переносим
    call clearActors
    ; Перебор spawns: HL — запись таблицы, IX — следующая запись actors,
    ; C — сколько мест в actors осталось.
    ld hl,spawns
    ld ix,actors
    ld c,ActorSlots
.scan:
    ld a,(hl)
    cp 255
    jp z,refresh            ; конец таблицы
    ld a,(street)
    cp (hl)
    jr nz,.skip             ; другая улица
    push hl
    ld de,11
    add hl,de               ; HL — на условия (+11)
    call testCond           ; первое условие
    jr z,.fail
    call testCond           ; второе
.fail:
    pop hl
    jr z,.skip              ; условие не выполнено — этого противника нет
    push bc
    call loadActor
    pop bc
    ld de,ActorSize
    add ix,de
    dec c
    jp z,refresh            ; все места заняты
.skip:
    ld de,15
    add hl,de               ; следующая запись spawns
    jr .scan

; -----------------------------------------------------------------------------
; clearActors — освободить все записи actors (тип 0).
; Портит A, B, HL.
; -----------------------------------------------------------------------------
clearActors:
    ld hl,actors
    ld b,ActorSlots*ActorSize
    xor a
.clr:
    ld (hl),a
    inc hl
    djnz .clr
    ret

; -----------------------------------------------------------------------------
; testCond — проверить одно условие появления: HL указывает на пару байт
;   «номер предмета, проверка»; на выходе HL сдвинут на 2.
; Состояние предмета — байт flags+N: бит 0 — в сумке (I в Unity), бит 1 —
; использован (U). H — «есть или был»: байт не 0.
; Проверки: 0 — условия нет; 1 H; 2 I; 3 U; 4 не H; 5 не I; 6 не U;
;   7 — цепочка Дуремара (34681 ActivateHeroOnSpawnPosition), по улице.
; Выход: Z = 1 — условие НЕ выполнено, Z = 0 — выполнено.
; Портит A, DE.
; -----------------------------------------------------------------------------
testCond:
    ld e,(hl)               ; E = номер предмета
    inc hl
    ld a,(hl)               ; A = проверка
    inc hl
    or a
    jr z,.yes               ; 0 — условия нет
    cp 7
    jr z,duremarHere
    ld d,high flags
    push af
    ld a,(de)
    ld e,a                  ; E = состояние предмета
    pop af
    ; Проверки 4..6 — отрицания 1..3: выполним прямую и обернём ответ.
    cp 4
    jr c,.direct
    sub 3
    call .direct
    jr z,.yes
.no:
    xor a                   ; Z = 1
    ret
.direct:
    dec a
    jr z,.h                 ; 1: H — состояние не 0
    dec a
    ld a,e
    jr z,.i                 ; 2: I — бит 0
    and 2                   ; 3: U — бит 1
    jr z,.no
    jr .yes
.i:
    and 1
    jr z,.no
.yes:
    or 1                    ; Z = 0
    ret
.h:
    ld a,e
    or a
    ret

; -----------------------------------------------------------------------------
; duremarHere — есть ли Дуремар на улице street (слой 0), точно как в
; ActivateHeroOnSpawnPosition: H28 — нигде; H43 — на всех; H44 — на
; нечётных; H10 — на чётных; H9 — на 9-й и там, где номер mod 4 = 2;
; H23 — на 9-й и там, где номер mod 4 = 0; иначе только на 9-й.
; Выход: Z = 1 — нет, Z = 0 — есть. Портит A, DE.
; -----------------------------------------------------------------------------
duremarHere:
    ld a,(flags+28)
    or a
    jr nz,testCond.no
    ld a,(flags+43)
    or a
    jr nz,testCond.yes
    ld a,(street)
    ld e,a                  ; E = улица
    ld a,(flags+44)
    or a
    jr z,.even
    ld a,e
    and 1                   ; нечётная — Z = 0
    ret
.even:
    ld a,(flags+10)
    or a
    jr z,.nine
    ld a,e
    and 1
    jr nz,testCond.no
    jr testCond.yes
.nine:
    ld a,e
    cp 9
    jr z,testCond.yes
    ld d,2                  ; H9: остаток 2
    ld a,(flags+9)
    or a
    jr nz,.mod4
    ld d,0                  ; H23: остаток 0
    ld a,(flags+23)
    or a
    jr z,testCond.no
.mod4:
    ld a,e
    and 3
    cp d
    jr nz,testCond.no
    jr testCond.yes

; -----------------------------------------------------------------------------
; loadActor — заполнить запись actors (IX) по записи spawns (HL).
; HL не меняет. Портит A, BC, DE.
; -----------------------------------------------------------------------------
loadActor:
    push hl
    inc hl
    ld a,(hl)
    ld (ix+2),a             ; тип
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)               ; DE = X или особый признак
    inc hl
    bit 7,d
    jr nz,.relX
    bit 6,d
    jr nz,.clockX
.gotX:
    ld (ix+0),e
    ld (ix+1),d
    ld a,(hl)               ; направление: 1 влево, 2 вправо
    inc hl
    rrca                    ; 1 -> бит 7 (влево), 2 -> бит 0 (вправо)
    and 128
    ld b,a
    ; Слой рисования — по типу (порядок спрайтов в Unity).
    ld a,(ix+2)
    ld c,1                  ; Лиса, Карабас, Дуремар, дух — под героем
    cp 14
    jr nz,.notCop
    ld c,2                  ; полиция — над героем
.notCop:
    cp 18
    jr nz,.notSkull
    ld c,5                  ; череп — выше всех
.notSkull:
    ld a,b
    or c
    ld (ix+3),a
    xor a
    ld (ix+4),a             ; дробь X (у черепа — кадр секунды)
    ld (ix+7),a             ; на земле
    ld a,(hl)
    ld (ix+5),a             ; скорость
    inc hl
    ld a,(hl)
    ld (ix+6),a
    inc hl
    ld a,(hl)
    ld (ix+8),a             ; границы патруля (у черепа — X центра)
    inc hl
    ld a,(hl)
    ld (ix+9),a
    inc hl
    ld a,(hl)
    ld (ix+10),a
    inc hl
    ld a,(hl)
    ld (ix+11),a
    ld a,(ix+2)
    cp 18
    jr nz,.done
    ; Череп: угловая скорость и центр лежат в поле скорости записи spawns.
    ; Угол начинается с -пи/2 (низ круга): 48 шагов из 64.
    ld a,(ix+5)
    ld (ix+11),a
    ld a,(ix+6)
    ld (ix+10),a
    xor a
    ld (ix+5),a
    ld (ix+6),48
    call skullPlace
.done:
    pop hl
    ret
.relX:
    ; X = ((int)heroX + сдвиг) тайлов: левый край тайла, как в Unity.
    ld a,(column)
    add a,e                 ; E — сдвиг со знаком
    and 63
    ld d,0
    ld e,a
    call .tiles             ; DE = столбец * 64
    jr .gotX
.clockX:
    ; Карабас на 12-й: X = часы karabasClock; если он оказался бы между
    ; heroX - 3 и heroX + 1 (без кольца, как сравнение float в Unity),
    ; встаёт в heroX + 1.
    push hl
    ld de,(karabasClock+1)
    ld a,(column)
    sub 3
    ld l,a
    sbc a,a                 ; знак: столбец - 3 может быть меньше нуля
    ld h,a
    call .hlTiles           ; HL = (столбец - 3) * 64 со знаком
    ; X > HL? (знаковое сравнение: X >= 0, HL может быть < 0)
    bit 7,h
    jr nz,.above
    or a
    sbc hl,de               ; HL - X < 0 <=> X > HL
    jr nc,.clockDone
.above:
    ld a,(column)
    inc a
    ld l,a
    ld h,0
    call .hlTiles           ; HL = (столбец + 1) * 64 (может быть 4096)
    push hl
    or a
    sbc hl,de               ; X < HL?
    pop hl
    jr c,.clockDone
    jr z,.clockDone
    ld a,h
    and 15
    ld d,a
    ld e,l                  ; X = (столбец + 1) * 64 по кольцу
.clockDone:
    pop hl
    jp .gotX
.tiles:
    ex de,hl
    call .hlTiles
    ex de,hl
    ret
.hlTiles:
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl               ; * 64
    ret

; =============================================================================
; patrol — ход всех противников улицы и их касание героя, точно как
; HeroModule.UpdateHeroes и HeroUnit.UpdateUnit в Unity (R8):
;   1. часы Карабаса karabasClock идут всегда, пока идёт игра;
;   2. ловушки, о которых сообщила анимация тайлов (trapPending), выходят
;      из своих тайлов рядом с героем (spawnTraps);
;   3. каждый противник из actors проверяет касание и делает шаг: наземные
;      сначала проверяют касание, потом идут (так в Unity), летающие и
;      ловушки сначала двигаются, потом проверяют;
;   4. если задели несколько — отвечает последний (Unity запоминает
;      последний результат), реакция — в react.
; Сюда переходят (jp) все ветки движения героя в update, раз в кадр игры.
; Портит все регистры, включая IX.
; =============================================================================
patrol:
    ; Часы Карабаса: где был бы Карабас, если бы шёл со скоростью 0,777
    ; с начала игры: 0,777 * 4 тайла/с = 3,367 точки за кадр = 3 + 94/256.
    ld a,(karabasClock)
    add a,94
    ld (karabasClock),a
    ld hl,(karabasClock+1)
    ld bc,3
    adc hl,bc
    ld a,h
    and 15                  ; по кругу 4096 точек (64 тайла)
    ld h,a
    ld (karabasClock+1),hl
    ld a,(trapPending)
    or a
    call nz,spawnTraps
    ld hl,0
    ld (hitActor),hl        ; пока никто не задел
    ld ix,actors
    ld b,ActorSlots
.loop:
    push bc
    ld a,(ix+2)             ; тип
    or a
    jr z,.next              ; место свободно
    cp 18
    jr z,.skull
    cp 20
    jr z,.trap
    cp 21
    jr z,.trap
    cp 27
    jr z,.trap
    call groundHit          ; наземный: касание до шага, как в Unity
    call groundMove
.next:
    pop bc
    ld de,ActorSize
    add ix,de
    djnz .loop
    ld ix,(hitActor)
    ld a,ixh
    or ixl
    ret z                   ; никто не задел
    jp react
.skull:
    call skullStep
    call freeHit
    jr .next
.trap:
    call trapStep
    jr .next

; -----------------------------------------------------------------------------
; groundHit — касание наземного противника (IX): CheckIntersectionOf-
; GroundObjectWithBuratino. Пока герой на лестнице, касаний нет. Иначе
; касание, если |X - pixel| < 1 тайла (64 точки), у Дуремара < 0,55 тайла
; (35,2 точки, то есть до 35 целых). Расстояние считается без кольца:
; в Unity это разность двух чисел 0..64.
; Выход: hitActor = IX, если задел. Портит A, DE, HL.
; -----------------------------------------------------------------------------
groundHit:
    ld a,(ix+2)
    cp 22
    ld a,64
    jr nz,hitAt
    ld a,36
    ; дальше hitAt
; hitAt — общая часть: A = порог по X (касание при |dx| < A).
hitAt:
    ld e,a
    ld a,(direction)
    cp 4
    ret nc                  ; 4 или 8 — на лестнице
    ld l,(ix+0)
    ld h,(ix+1)
    push de
    ld de,(pixel)
    or a
    sbc hl,de               ; HL = X - pixel
    pop de
    jr nc,.abs
    ; HL < 0: HL = -HL (0 - L, затем 0 - H с заёмом)
    xor a
    sub l
    ld l,a
    sbc a,a
    sub h
    ld h,a
.abs:
    ld a,h
    or a
    ret nz                  ; 256 точек и дальше
    ld a,l
    cp e
    ret nc                  ; |dx| >= порога
    ld (hitActor),ix
    ret

; -----------------------------------------------------------------------------
; freeHit — касание летающего черепа или ловушки (IX):
; CheckIntersectionOfFreeObjectWithBuratino. Не на лестнице, |dx| < 0,75
; тайла (48 точек) и |высота| < 0,75 тайла (24 единицы): герой стоит
; на высоте 0. Портит A, DE, HL.
; -----------------------------------------------------------------------------
freeHit:
    ld a,(ix+7)
    bit 7,a
    jr z,.up
    neg                     ; -128 даст 128: как беззнаковое — далеко
.up:
    cp 24
    ret nc
    ld a,48
    jr hitAt

; -----------------------------------------------------------------------------
; groundMove — шаг наземного противника (IX): UpdatePositionAndDirection.
; X (с дробью +4) меняется на скорость (+5, +6, в 1/256 точки за кадр)
; в сторону бита 7 байта +3, по кругу 4096 точек. Потом граница патруля:
; идёт влево и X <= левой (+8, +9) — поворачивает вправо; идёт вправо
; и X >= правой (+10, +11) — поворачивает влево. Без границ (старший байт
; левой #FF) — идёт, не сворачивая (полиция погони, Карабас на 12-й).
; Портит A, DE, HL.
; -----------------------------------------------------------------------------
groundMove:
    ld l,(ix+0)
    ld h,(ix+1)
    ld e,(ix+5)
    ld d,(ix+6)             ; DE = скорость: D — целые точки, E — 1/256
    ld a,(ix+4)
    bit 7,(ix+3)
    jr nz,.left
    add a,e
    ld (ix+4),a
    ld a,l
    adc a,d
    ld l,a
    ld a,h
    adc a,0
    jr .wrap
.left:
    sub e
    ld (ix+4),a
    ld a,l
    sbc a,d
    ld l,a
    ld a,h
    sbc a,0
.wrap:
    and 15                  ; по кругу 4096 точек
    ld h,a
    ld (ix+0),l
    ld (ix+1),h
    ld a,(ix+9)
    inc a
    ret z                   ; #FF — границ нет
    bit 7,(ix+3)
    jr z,.right
    ld e,(ix+8)
    ld d,(ix+9)
    ex de,hl                ; HL = левая граница, DE = X
    or a
    sbc hl,de               ; граница - X: заёма нет <=> X <= границы
    ret c
    res 7,(ix+3)            ; теперь вправо
    ret
.right:
    ld e,(ix+10)
    ld d,(ix+11)
    or a
    sbc hl,de               ; X - граница: заёма нет <=> X >= границы
    ret c
    set 7,(ix+3)            ; теперь влево
    ret

; -----------------------------------------------------------------------------
; skullStep — полёт черепа (IX) по кругу радиусом 2 тайла: угол растёт на
; угловую скорость (+11, в 1/128 шага; шаг — 1/64 круга) каждый кадр:
; при way 1 — -3,2 рад/с, при way 2 — +1,6 рад/с. Кадр картинки +4 идёт
; по кругу 0..58 (одна секунда). Затем skullPlace.
; skullPlace — поставить череп по углу: X = центр + 2 cos(угол) тайла,
; высота = центр + 2 sin(угол) тайла вверх (в единицах порта:
; центр - sin64, sin64 = 64 * sin — как раз 2 тайла по 32 единицы).
; Высота за пределами байта (-128..127) срезается: так высоко череп всё
; равно за верхним краем экрана. Портит A, BC, DE, HL.
; -----------------------------------------------------------------------------
skullStep:
    ld a,(ix+4)
    inc a
    cp 59
    jr c,.frame
    xor a
.frame:
    ld (ix+4),a
    ld a,(ix+11)            ; угловая скорость со знаком
    ld e,a
    add a,a
    sbc a,a
    ld d,a                  ; DE = скорость с расширением знака
    sla e
    rl d                    ; * 2: в 1/256 шага
    ld l,(ix+5)
    ld h,(ix+6)
    add hl,de
    ld (ix+5),l
    ld (ix+6),h
skullPlace:
    ld a,(ix+6)
    and 63
    ld c,a                  ; C = шаг угла 0..63
    ld e,a
    ld d,0
    ld hl,sin64
    add hl,de
    ld e,(hl)               ; E = sin
    ld a,(ix+10)            ; центр орбиты по высоте
    sub e
    jp po,.height           ; P/V = 0 — переполнения нет
    ld a,(ix+10)
    rla                     ; знак центра в C
    ld a,127                ; центр >= 0: результат больше 127
    jr nc,.height
    ld a,-128               ; центр < 0: меньше -128
.height:
    ld (ix+7),a
    ld a,c
    add a,16                ; cos = sin со сдвигом на четверть круга
    and 63
    ld e,a
    ld hl,sin64
    add hl,de               ; D всё ещё 0
    ld a,(hl)
    ld l,a
    add a,a
    sbc a,a
    ld h,a
    add hl,hl               ; 2 * cos: -128..128 точек
    ld e,(ix+8)
    ld d,(ix+9)
    add hl,de               ; + X центра
    ld a,h
    and 15
    ld h,a
    ld (ix+0),l
    ld (ix+1),h
    ret

; -----------------------------------------------------------------------------
; trapStep — ловушка (IX): высота по её таблице (+8, +9) на кадр +5 с
; появления. Байт 127 в таблице — ловушка исчезла (в Unity — ниже y = -3
; или, у шипов, через 1,15 с). Скелет первую секунду (60 кадров) рисуется
; за тайлами (sortingOrder -1), потом над ними (24). Затем freeHit.
; Портит A, DE, HL.
; -----------------------------------------------------------------------------
trapStep:
    inc (ix+5)
    ld e,(ix+5)
    ld d,0
    ld l,(ix+8)
    ld h,(ix+9)
    add hl,de
    ld a,(hl)
    cp 127
    jr nz,.alive
    ld (ix+2),0             ; ушла: место свободно
    ret
.alive:
    ld (ix+7),a
    ld a,(ix+2)
    cp 27
    jp nz,freeHit
    ld a,(ix+3)
    and #f8
    ld e,a
    ld a,(ix+5)
    cp 60
    ld a,e
    jr c,.behind            ; меньше секунды — за тайлами (слой 0)
    or 4                    ; дальше — слой 4
.behind:
    ld (ix+3),a
    jp freeHit

; -----------------------------------------------------------------------------
; trapCue — вызывает animStep, когда анимация тайла вернулась на кадр 0
; (на месте снова тайл карты). Для тайлов 243 (паук), 244 (скелет) и
; 239 (шипы) это момент, когда в Unity ловушки выходят из тайлов:
; ставим бит в trapPending (0 — паук, 1 — скелет, 2 — шипы), а выпустит
; их patrol. Вход: IX — запись animDefs. Не портит ничего, кроме флагов.
; -----------------------------------------------------------------------------
trapCue:
    push af
    push bc
    ld a,(ix+0)
    ld b,1
    cp 243
    jr z,.cue
    ld b,2
    cp 244
    jr z,.cue
    ld b,4
    cp 239
    jr nz,.none
.cue:
    ld a,(trapPending)
    or b
    ld (trapPending),a
.none:
    pop bc
    pop af
    ret

; -----------------------------------------------------------------------------
; spawnTraps — выпустить ловушки, о которых сообщил trapCue
; (ActivateSpikes, ActivateFallenSpiders, ActivateJumpingSkeletons → 34677
; ActivateFreeHero). Для каждого вида: перебор столбцов героя со сдвигами
; trapOffsets, в каждом ряды снизу вверх (3, 2, 1, 0); на каждый найденный
; тайл выходит одна ловушка, пока в пуле Unity есть свободные (пауков 3,
; скелетов 3, шипов 4). Ловушка встаёт в середину столбца.
; Портит все регистры, кроме IX.
; -----------------------------------------------------------------------------
spawnTraps:
    push ix
    ld a,(trapPending)
    ld c,a
    xor a
    ld (trapPending),a
    bit 0,c
    ld hl,243*256+21        ; тайл 243, тип 21 (паук)
    ld b,3
    call nz,trapKind
    bit 1,c
    ld hl,244*256+27        ; тайл 244, тип 27 (скелет)
    ld b,3
    call nz,trapKind
    bit 2,c
    ld hl,239*256+20        ; тайл 239, тип 20 (шипы)
    ld b,4
    call nz,trapKind
    pop ix
    ret

; trapKind — H = тайл, L = тип, B = размер пула. C не портит.
trapKind:
    push bc
    ; Свободно в пуле = размер - уже живые этого типа.
    ld ix,actors
    ld de,ActorSize
    ld c,ActorSlots
.count:
    ld a,(ix+2)
    cp l
    jr nz,.other
    dec b
.other:
    add ix,de
    dec c
    jr nz,.count
    ld a,b
    or a
    jr z,.out               ; пул занят
    ld (trapPool),a
    ld (trapType),hl        ; trapType = тип, trapTile = тайл
    ld hl,trapOffsets
.offset:
    ld a,(hl)
    cp 128
    jr z,.out               ; сдвиги кончились
    push hl
    ld b,a
    ld a,(column)
    add a,b
    and 63
    ld c,a                  ; C = столбец
    ld b,3                  ; ряд 3 (низ), 2, 1, 0
.row:
    ld a,b
    rrca
    rrca                    ; ряд * 64: два старших бита
    or c
    ld l,a
    ld h,high rowBuf
    ld a,(trapTile)
    cp (hl)
    call z,trapAt
    ld a,(trapPool)
    or a
    jr z,.full
    dec b
    jp p,.row
    pop hl
    inc hl
    jr .offset
.full:
    pop hl
.out:
    pop bc
    ret

; trapAt — выпустить ловушку типа trapType в столбце C, ряду B.
; Портит A, DE, HL, IX; trapPool - 1.
trapAt:
    push bc
    ; Таблица высот для (тайл, ряд): trapTables — тайл, ряд, адрес; 0 — конец.
    ld hl,trapTables
.find:
    ld a,(hl)
    or a
    jr z,.none              ; такого ряда на картах нет
    inc hl
    ld e,a
    ld a,(trapTile)
    cp e
    jr nz,.skip
    ld a,(hl)
    cp b
    jr z,.found
.skip:
    inc hl
    inc hl
    inc hl
    jr .find
.found:
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)               ; DE = таблица
    ; Свободная запись actors.
    ld ix,actors
    ld b,ActorSlots
.free:
    ld a,(ix+2)
    or a
    jr z,.got
    push de
    ld de,ActorSize
    add ix,de
    pop de
    djnz .free
    jr .none                ; мест нет
.got:
    ld (ix+8),e
    ld (ix+9),d
    ld a,(de)
    ld (ix+7),a             ; высота кадра 0
    ld a,(trapType)
    ld (ix+2),a
    ; Слой: шипы 3, паук 4, скелет 0 (первую секунду за тайлами).
    ld e,3
    cp 20
    jr z,.layer
    ld e,4
    cp 21
    jr z,.layer
    ld e,0
.layer:
    ld (ix+3),e
    ld (ix+5),255           ; patrol в этом же кадре сделает кадр 0
    ; X = столбец * 64 + 32 (середина столбца).
    ld l,c
    ld h,0
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    ld de,32
    add hl,de
    ld (ix+0),l
    ld (ix+1),h
    ld hl,trapPool
    dec (hl)
.none:
    pop bc
    ret

; Порядок столбцов поиска (34686 HeroModule..cctor): от героя наружу.
trapOffsets: db 0,-1,1,2,-2,-3,3,4,-4,-5,5,6,-6,128

; =============================================================================
; react — ответ на касание противника (IX), как ProcessHeroActionResult
; (34833) в Unity. Каждая ветка кончается на show или finish.
; =============================================================================
react:
    ld a,(ix+2)
    cp 9
    jp z,.fox
    cp 12
    jp z,.karabas
    cp 14
    jp z,.cop
    cp 22
    jr z,.axe
    cp 29
    jp z,.spirit
    ; Череп 146, шипы 147, паук 144, скелет 145: номер угрозы 0..3.
    ld c,0
    cp 18
    jr z,.threat
    inc c
    cp 20
    jr z,.threat
    inc c
    cp 21
    jr z,.threat
    inc c
.threat:
    ; OnIntersectionWithEnemy (34834): все противники пропадают. В зоне 3
    ; (подземелье) — на 18/25, реплика угрозы и вторая из 149, 150, 151 по
    ; кругу (счётчик общий на всю жизнь программы). В других зонах — на
    ; 8/21, вторая всегда 149.
    push bc
    call getZoneBg
    pop bc
    ld b,0                  ; вторая реплика: 0 — 149
    cp 3
    ld a,8
    ld e,21
    jr nz,.where
    ld a,(threatCycle)
    ld b,a
    inc a
    cp 3
    jr c,.cyc
    xor a
.cyc:
    ld (threatCycle),a
    ld a,18
    ld e,25
.where:
    push bc
    call warp
    pop bc
    ; hitTexts[угроза * 3 + вторая]
    ld a,c
    add a,a
    add a,c
    add a,b
    add a,a
    ld e,a
    ld d,0
    ld hl,hitTexts
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    push de
    ld a,4
    call playSfx
    pop hl
    jp show
.axe:
    ; OnIntersectionWithLumberjack (34835): на 4/24, X = 24 + случайное
    ; -0,1..1,1 тайла, реплика 148 и вторая из 153, 152 по очереди.
    ld a,4
    ld e,24
    call warp
    ; heroX = 24 * 256 - 26 + rnd * 1,195. rnd 0..255 — генератор
    ; rnd = rnd * 5 + 1 + tick: тот же результат при повторе тех же нажатий
    ; (регистр R для этого не годится), а от времени удара зависит.
    ld a,(rnd)
    ld b,a
    add a,a
    add a,a
    add a,b
    inc a
    ld b,a
    ld a,(tick)
    add a,b
    ld (rnd),a
    ld e,a
    ld d,0
    ld hl,24*256-26
    add hl,de               ; + rnd
    srl a
    srl a
    srl a
    ld e,a
    add hl,de               ; + rnd / 8
    srl a
    ld e,a
    add hl,de               ; + rnd / 16
    srl a
    srl a
    srl a
    ld e,a
    add hl,de               ; + rnd / 128
    ld (heroX),hl
    ld a,h
    ld (column),a
    call syncCell
    ld a,(axeCycle)
    xor 1
    ld (axeCycle),a
    ld hl,textAxe0
    jr nz,.axeText          ; было 0 — первая (153)
    ld hl,textAxe1
.axeText:
    push hl
    ld a,4
    call playSfx
    pop hl
    jp show
.spirit:
    ; Дух: один раз дарит 43 (берёт и сразу использует) и говорит №123.
    ; Потом молчит.
    ld a,(flags+43)
    and 2
    ret nz
    ld a,2
    ld (flags+43),a
    ld a,2
    call playSfx
    ld hl,textSpirit
    jp show
.cop:
    ; Полиция: все пропадают. С Повесткой в сумке — №140 и к суду, 14/50.
    ; С Ордером в сумке — №139 и на 1/37. С Ордером с печатью — он
    ; использован, №143 и победа. Иначе ничего.
    call clearActors
    ld a,(flags+26)
    and 1
    jr z,.noSummons
    ld a,14
    ld e,50
    call warp
    ld a,2
    call playSfx
    ld hl,textCourt
    jp show
.noSummons:
    ld a,(flags+17)
    and 1
    jr z,.noWarrant
    ld a,1
    ld e,37
    call warp
    ld a,3
    call playSfx
    ld hl,textBan
    jp show
.noWarrant:
    ld a,(flags+28)
    and 1
    ret z
    ; Ордер с печатью отдан: он использован (U28), №143. Когда реплику
    ; закроют, gameFinished увидит U28 и покажет поздравление №154.
    ld a,2
    ld (flags+28),a
    call finLoad            ; пока открыта №143 — заливать картинки финала
    ld hl,msgU143
    jp show
.karabas:
    ; Карабас: все пропадают; с Тысячей сольдо в сумке — №137 и конец
    ; №138, без неё — конец №136. После текста — заставка.
    call clearActors
    ld a,4
    call playSfx
    ld a,(flags+15)
    and 1
    ld hl,textLossCash
    jp nz,finish
    ld hl,textLoss
    jp finish
.fox:
    ; Лиса Алиса. Тысяча сольдо в сумке и осмотрена клетка Пьеро (тайл 191
    ; в introduced) — Лиса уходит, деньги использованы (U15: по ним
    ; открывается камера), №142. Иначе все пропадают, №141 и на 29/25.
    ld a,(flags+15)
    and 1
    jr z,.aliceNo
    ld e,191
    call introBit
    jr z,.aliceNo
    ld (ix+2),0             ; Лиса уходит
    ld a,2
    ld (flags+15),a
    call refresh
    ld a,1
    call playSfx
    ld hl,textRescue
    jp show
.aliceNo:
    call clearActors
    ld a,29
    ld e,25
    call warp
    ld a,3
    call playSfx
    ld hl,textAliceNo
    jp show
