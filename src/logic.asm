; =============================================================================
;  logic.asm — сюжет: что делает огонь у тайла, сумка с предметами, замены
;  тайлов по состоянию сюжета. Точная копия LogicModule и
;  LogicBuratino2Actions оригинала (Unity, Android 1.0.2 R8).
; =============================================================================
;
; КАК ЭТО УСТРОЕНО В ОРИГИНАЛЕ
;
; Огонь (34676 OnFirePressed) перебирает клетки рядом с героем: ряды 3, 2,
; 1, 0 (снизу вверх), в каждом столбцы героя, левее, правее. Для тайла
; клетки 34828 OnClickNearObject строит цепочку шагов (LogicInteractionData).
; Первая непустая цепочка запускается. Если пусто везде — открывается сумка,
; где ни один предмет не «верный».
; Шаги цепочки выполняются по очереди (34946 StartLogicInteraction,
; 34947 FinishLogicInteraction): взять предмет, использовать, выбрать
; предмет в сумке, показать реплику... После каждого шага улица
; перерисовывается с заменами тайлов (34830 TileReplacement) — так
; открываются двери и пропадают взятые вещи.
;
; ЧТО ЛЕЖИТ В ПОРТЕ
;
; Таблицы делает tools/story.py из tools/logic.py (Build/world.inc):
;   clickTable — тройки «тайл, адрес программы», 0 — конец;
;   программы — байт-код дерева условий (см. buildChain);
;   rules, ruleIndex — замены тайлов (см. replaceTiles);
;   wrongTable — ответы на неверный предмет (см. bagKeys).
; Состояние сюжета — массив flags (game.asm): байт предмета n — бит 0
; «в сумке» (I), бит 1 «использован» (U); монеты (предмет 4) ещё и
; счётчик coins. introduced — 256 бит «тайл осмотрен» (T).
;
; Код лежит в странице мира (окно #0000), как actors.asm.
; =============================================================================

ChainMax equ 8              ; шагов в цепочке не больше (в оригинале до 6)

; -----------------------------------------------------------------------------
; testLogic — проверить условие: A — код, E — аргумент (tools/logic.py):
;   1 H(E) — предмет есть или был; 2 I(E) — в сумке; 3 U(E) — использован;
;   4..6 — их отрицания; 7 T(E) — тайл осмотрен; 8 — не осмотрен;
;   9 улица = E; 10 герой в подземелье (зона 3); 11 лето (на слое 0 после
;   Тысячи сольдо — зима); 12 ряд тайла (ruleY) = E.
; cond0 — то же, но код 0 значит «условия нет» (выполнено).
; Выход: Z = 0 — выполнено, Z = 1 — нет. Портит A, D; testLogic с кодом 10
; ещё BC и HL (getZoneBg).
; -----------------------------------------------------------------------------
cond0:
    or a
    jr nz,testLogic
    inc a                   ; A = 1, Z = 0
    ret
testLogic:
    dec a
    jr z,.h
    dec a
    jr z,.i
    dec a
    jr z,.u
    dec a
    jr z,.nh
    dec a
    jr z,.ni
    dec a
    jr z,.nu
    dec a
    jr z,.t
    dec a
    jr z,.nt
    dec a
    jr z,.street
    dec a
    jr z,.zone3
    dec a
    jr z,.summer
    ld a,(ruleY)            ; 12: ряд тайла
    cp e
    jr .eq
.street:
    ld a,(street)
    cp e
.eq:
    jr z,.yes
.no:
    xor a                   ; Z = 1
    ret
.yes:
    or 1                    ; Z = 0
    ret
.h:
    call itemState
    or a
    ret
.i:
    call itemState
    and 1
    ret
.u:
    call itemState
    and 2
    ret
.nh:
    call itemState
    or a
    jr z,.yes
    jr .no
.ni:
    call itemState
    and 1
    jr z,.yes
    jr .no
.nu:
    call itemState
    and 2
    jr z,.yes
    jr .no
.t:
    jp introBit
.nt:
    call introBit
    jr z,.yes
    jr .no
.zone3:
    call getZoneBg
    cp 3
    jr .eq
.summer:
    ; GetMapSeason: зима — слой 0 и Тысяча сольдо есть или была.
    ld a,(street)
    and 16
    jr nz,.yes
    ld a,(flags+15)
    or a
    jr z,.yes
    jr .no

; itemState — A = байт состояния предмета E. Портит D.
itemState:
    ld d,high flags
    ld a,(de)
    ret

; -----------------------------------------------------------------------------
; introBit — осмотрен ли тайл E: A = байт introduced and маска, Z = 0 — да.
; introSet — отметить тайл E осмотренным (IntroduceTile).
; Не портят ничего, кроме A и флагов.
; -----------------------------------------------------------------------------
introBit:
    push hl
    call introAddr
    and (hl)
    pop hl
    ret
introSet:
    push hl
    call introAddr
    or (hl)
    ld (hl),a
    pop hl
    ret
; introAddr — HL = introduced + E / 8, A = 1 << (E and 7).
introAddr:
    push bc
    ld a,e
    rrca
    rrca
    rrca
    and 31
    ld c,a
    ld b,0
    ld hl,introduced
    add hl,bc
    ld a,e
    and 7
    ld b,a
    ld a,1
    jr z,.got
.shift:
    add a,a
    djnz .shift
.got:
    pop bc
    ret

; -----------------------------------------------------------------------------
; replaceTiles — замены тайлов улицы в rowBuf (34830 TileReplacement,
; вызывается из 35128 MakeTileReplacementsOnMapRow для каждой клетки).
; ruleIndex[тайл] — номер первого правила этого тайла (255 — правил нет).
; Правило rules — 8 байт: тайл, три условия (код, аргумент; код 0 — нет),
; новый тайл. Правила одного тайла идут подряд; действует первое, у
; которого выполнены все условия. Замены не цепляются: каждая клетка берёт
; тайл карты (refresh только что скопировал его).
; Портит A, BC, DE, HL, IX.
; -----------------------------------------------------------------------------
replaceTiles:
    ld hl,rowBuf            ; rowBuf выровнен на 256: L — номер клетки
.cell:
    ld e,(hl)               ; тайл клетки
    ld d,high ruleIndex     ; ruleIndex выровнен на 256: DE = ruleIndex + тайл
    ld a,(de)
    inc a
    jr z,.next              ; 255 — у тайла правил нет (так почти у всех)
    dec a
    ld d,a
    ld a,e
    ld (ruleTile),a
    ld a,d
    push hl
    ld l,a
    ld h,0
    add hl,hl
    add hl,hl
    add hl,hl               ; номер * 8
    ld de,rules
    add hl,de
    push hl
    pop ix                  ; IX — первое правило тайла
    pop hl
    ld a,l
    rlca
    rlca
    and 3
    ld (ruleY),a            ; ряд клетки 0..3
.rule:
    ld a,(ruleTile)
    cp (ix+0)
    jr nz,.next             ; правила тайла кончились — тайл остаётся
    ld a,(ix+1)
    ld e,(ix+2)
    call cond0
    jr z,.nextRule
    ld a,(ix+3)
    ld e,(ix+4)
    call cond0
    jr z,.nextRule
    ld a,(ix+5)
    ld e,(ix+6)
    call cond0
    jr z,.nextRule
    ld a,(ix+7)
    ld (hl),a               ; новый тайл
    jr .next
.nextRule:
    ld de,8
    add ix,de
    jr .rule
.next:
    inc l
    jr nz,.cell
    ret
    assert low ruleIndex == 0

; -----------------------------------------------------------------------------
; darkness — зима в слое 0 и темнота подземелья (35129 UpdateRowTileMap).
; Зима: см. ниже. Темнота: если герой
; в зоне 3, а очки не использованы (нет U22), логические тайлы rowBuf
; меняются — по ним герой ходит и нажимает огонь:
;   все, кроме 81, 162, 211 и 255, становятся стеной 0, а в нижнем ряду
;   столбцы 36..58 — травой 226 (идти и подниматься можно);
;   в (36, ряд 3), если там не 255 и нет H44, — сверчок 77: огонь у него
;   даёт подсказку №132 и отметку 44 (после неё книга Пьеро откроет очки).
; darkRow = 1 — render рисует 0 и 226 чёрной дырой 127.
; Портит A, BC, HL.
; -----------------------------------------------------------------------------
darkness:
    xor a
    ld (darkRow),a
    ; Зима (GetMapSeason, 35129): в слое 0 (улицы 0..15), когда Тысяча
    ; сольдо есть или была (H15), вода фонтанов 67 и 195 замерзает —
    ; становится 255 (пусто, проходимо во все стороны, огонь не действует).
    ld a,(street)
    cp 16
    jr nc,.dungeon
    ld a,(flags+15)
    or a
    ret z
    ld hl,rowBuf
.ice:
    ld a,(hl)
    cp 67
    jr z,.frozen
    cp 195
    jr nz,.water
.frozen:
    ld (hl),255
.water:
    inc l
    jr nz,.ice
    ret
.dungeon:
    call getZoneBg
    cp 3
    ret nz
    ld a,(flags+22)
    and 2
    ret nz
    inc a
    ld (darkRow),a
    ld hl,rowBuf
.cell:
    ld a,(hl)
    cp 255
    jr z,.next
    cp 81
    jr z,.cricket
    cp 162
    jr z,.cricket
    cp 211
    jr z,.cricket
    ld c,0
    ld a,l
    sub 192+36
    cp 23                   ; нижний ряд, столбцы 36..58
    jr nc,.wall
    ld c,226
.wall:
    ld (hl),c
.cricket:
    ld a,l
    cp 192+36
    jr nz,.next
    ld a,(flags+44)
    or a
    jr nz,.next
    ld (hl),77
.next:
    inc l
    jr nz,.cell
    ret

; -----------------------------------------------------------------------------
; fireKey — огонь в игре: щелчок Menu_Navigate_00, затем fire.
; bagKey — I/Esc в игре (в оригинале такой клавиши нет): щелчок и сумка,
;   как огонь там, где действий нет.
; Сюда переходит update (jp).
; -----------------------------------------------------------------------------
fireKey:
    ld a,2
    call playSfx
    jr fire
bagKey:
    ld a,2
    call playSfx
    jr defaultBag

; -----------------------------------------------------------------------------
; fire — огонь в игре (OnFirePressed): найти у героя тайл с действием и
; запустить его цепочку. Портит всё.
; Клетки: ряды 3, 2, 1, 0; в каждом столбцы column, column - 1, column + 1.
; Ничего нет — сумка без «верного» предмета (defaultBag).
; -----------------------------------------------------------------------------
fire:
    ld b,3                  ; B — ряд
.row:
    ld c,0                  ; C — номер сдвига: 0, -1, +1
.dx:
    push bc
    ld e,c
    ld d,0
    ld hl,fireOffsets
    add hl,de
    ld a,(column)
    add a,(hl)
    and 63
    ld e,a                  ; E = столбец
    ld a,b
    rrca
    rrca                    ; ряд * 64
    or e
    ld l,a
    ld h,high rowBuf
    ld a,(hl)               ; тайл клетки
    call buildChain
    pop bc
    jp nz,startChain        ; цепочка не пустая — запускаем
    inc c
    ld a,c
    cp 3
    jr c,.dx
    dec b
    jp p,.row
; defaultBag — открыть сумку, где «верного» предмета нет (тайл 255,
; ApplyInventory(0)). Сюда же ведёт I/Esc.
defaultBag:
    ld a,255
    ld (chainTile),a
    ld hl,chain
    ld (hl),3               ; шаг «выбрать предмет»
    inc hl
    ld (hl),0               ; верный предмет — «ничего»
    inc hl
    xor a
    ld (hl),a
    inc hl
    ld (hl),a
    inc hl
    ld (hl),a
    inc a
    ld (chainLen),a
    jp startChain
fireOffsets: db 0,-1,1

; -----------------------------------------------------------------------------
; buildChain — построить цепочку для тайла A (OnClickNearObject).
; Выход: Z = 0 — шаги есть (chainLen > 0). Портит всё, кроме IX.
; Программа тайла — байт-код (tools/story.py, click_program):
;   0               конец;
;   1 код арг N     если условие не выполнено — пропустить N байт;
;   2 N             пропустить N байт (конец ветки «то» перед «иначе»);
;   3 тип предмет реплика(2) звук — добавить шаг (5 байт, как в chain);
;                   шаг «осмотреть» (тип 7) добавляется, только если тайл
;                   ещё не осмотрен — так делает построитель IntroduceTile;
;   4 тайл          тайл шагов (у 195 — 67).
; -----------------------------------------------------------------------------
buildChain:
    ld (chainTile),a
    ld c,a
    xor a
    ld (chainLen),a
    ld hl,clickTable
.find:
    ld a,(hl)
    or a
    ret z                   ; тайла нет в таблице: пусто (Z = 1)
    inc hl
    cp c
    jr z,.found
    inc hl
    inc hl
    jr .find
.found:
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a                  ; HL — программа тайла
.op:
    ld a,(hl)
    inc hl
    or a
    jr z,.end
    dec a
    jr z,.if
    dec a
    jr z,.skip
    dec a
    jr z,.step
    ld a,(hl)               ; 4: тайл шагов
    inc hl
    ld (chainTile),a
    jr .op
.if:
    ld a,(hl)               ; код условия
    inc hl
    ld e,(hl)               ; аргумент
    inc hl
    push hl
    call testLogic
    pop hl
    ld a,(hl)               ; N (ld и inc флаги не меняют)
    inc hl
    jr nz,.op               ; выполнено — дальше по ветке «то»
.jump:
    ld e,a
    ld d,0
    add hl,de
    jr .op
.skip:
    ld a,(hl)
    inc hl
    jr .jump
.step:
    ld a,(hl)
    cp 7
    jr nz,.add
    ld a,(chainTile)
    ld e,a
    call introBit
    jr z,.add               ; ещё не осмотрен — шаг нужен
    ld de,5
    add hl,de               ; осмотрен: шаг не добавляем
    jr .op
.add:
    push hl
    ld a,(chainLen)
    ld e,a
    add a,a
    add a,a
    add a,e                 ; * 5
    ld e,a
    ld d,0
    ld hl,chain
    add hl,de
    ex de,hl                ; DE — место шага
    pop hl
    ld bc,5
    ldir                    ; HL уже за шагом
    ld a,(chainLen)
    inc a
    ld (chainLen),a
    jr .op
.end:
    ld a,(chainLen)
    or a
    ret

; -----------------------------------------------------------------------------
; Выполнение цепочки. Шаг chain — 5 байт: тип, предмет, адрес реплики
; (0 — без окна), звук. Типы (InteractionType): 0 взять, 1 взять и сразу
; использовать, 2 использовать, 3 выбрать в сумке (верный — использовать),
; 4 выбрать (оставить), 5 выбрать (убрать), 6 убрать, 7 осмотреть тайл,
; 8 реплика, 10 особый шаг (предмет: 1 — три монеты, 2 — враги ряда заново).
; startChain — с первого шага; runStep — шаг номер chainStep;
; nextStep — следующий (после закрытия реплики или выбора в сумке).
; После каждого шага улица перерисовывается (SetupRowAndLayer).
; -----------------------------------------------------------------------------
startChain:
    xor a
    ld (chainStep),a
runStep:
    ld a,(chainStep)
    ld hl,chainLen
    cp (hl)
    jr nc,endChain
    call stepPtr
    ld a,(ix+4)             ; звук шага
    or a
    call nz,playSfx
    ld a,(ix+0)
    cp 2
    jr c,.get               ; 0, 1
    jr z,.use               ; 2
    cp 6
    jp c,openBagStep        ; 3, 4, 5
    jr z,.clear             ; 6
    cp 8
    jr c,.intro             ; 7
    jr z,.message           ; 8
    ld a,(ix+1)             ; 10: особый шаг
    dec a
    jr nz,.respawn
    ld a,4                  ; 1: три монеты (b__0 у тайла 97)
    call pick
    call pick
    call pick
    jr nextStep
.respawn:
    ; 2 (b__2 у тайла 205): враги ряда заново (теперь есть 15 — черепа),
    ; герой в середину своего тайла.
    call enterRowKeepX
    call snapHero
    jr nextStep
.get:
    ld a,(ix+1)
    call pick
    ld a,(ix+0)
    or a
    jr z,.message           ; 0: только взять
    ld a,(ix+1)
    call useItem
    jr .message
.use:
    ld a,(ix+1)
    call useItem
    jr nextStep
.clear:
    ld a,(ix+1)
    call clearItem
    jr nextStep
.intro:
    ld a,(chainTile)
    ld e,a
    call introSet
.message:
    ld l,(ix+2)
    ld h,(ix+3)
    ld a,h
    or l
    jr z,nextStep           ; без окна — сразу дальше
    jp show                 ; реплика; закроют — update вызовет nextStep
nextStep:
    ; Тайлы улицы между шагами не перестраиваются: в Unity замены тайлов
    ; (SetupRowAndLayer) идут только в конце действия (FinishLogicInteraction,
    ; здесь endChain) и при смене ряда. Шаги цепочки от тайлов не зависят,
    ; а .respawn перестраивает улицу сам.
    ld hl,chainStep
    inc (hl)
    jp runStep
endChain:
    xor a
    ld (chainLen),a
    ld (bagRefused),a
    ld a,1
    ld (mode),a
    call refresh
    ; Автосохранение после каждой цепочки, если игрок не сохранялся сам
    ; (бит 1 в hasSave — ручное сохранение клавишей S).
    ld a,(hasSave)
    bit 1,a
    ret nz
    jp saveQuiet

; stepPtr — IX = шаг chainStep. Портит A, DE.
stepPtr:
    ld a,(chainStep)
    ld e,a
    add a,a
    add a,a
    add a,e
    ld e,a
    ld d,0
    ld ix,chain
    add ix,de
    ret

; -----------------------------------------------------------------------------
; Предметы (34871 PickItem, 34872 UseInventoryItem, ClearInventoryItem).
; Вход: A — номер предмета (не меняется). Портят HL.
; Монета (4) — счётчик coins: взять — +1, использовать — -1; бит «в сумке»
; держится, пока монеты есть; «использована» ставится и остаётся.
; -----------------------------------------------------------------------------
pick:
    ld h,high flags
    ld l,a
    cp 4
    jr nz,.plain
    bit 0,(hl)
    jr z,.first
    ld hl,coins
    inc (hl)
    ret
.first:
    ld hl,coins
    ld (hl),1
    ld hl,flags+4
.plain:
    ld (hl),1               ; в сумке (у монеты «использована» снимается)
    ret
useItem:
    ld h,high flags
    ld l,a
    cp 4
    jr nz,.plain
    set 1,(hl)              ; монета: «использована»
    ld hl,coins
    dec (hl)
    ret nz
    ld hl,flags+4
    res 0,(hl)              ; монет не осталось
    ret
.plain:
    ld (hl),2               ; из сумки — в использованные
    ret
clearItem:
    ld h,high flags
    ld l,a
    res 0,(hl)
    ret

; -----------------------------------------------------------------------------
; forgetOnRow — снять «использован» с предметов «на ряд» 32, 33, 42
; (34874 ForgetItemsUsedOnRow): калитки, открытые на время, снова закрыты.
; Портит HL.
; -----------------------------------------------------------------------------
forgetOnRow:
    ld hl,flags+32
    res 1,(hl)
    inc hl
    res 1,(hl)
    ld hl,flags+42
    res 1,(hl)
    ret

; -----------------------------------------------------------------------------
; openBagStep — шаг «выбрать предмет» (OpenInventoryMenu): список сумки —
; «ничего», затем предметы в сумке по возрастанию номера. Курсор на
; «ничего». Если в сумке пусто — реплика 49, и цепочка на ней кончается.
; -----------------------------------------------------------------------------
openBagStep:
    ld hl,bagList
    ld (hl),0
    inc hl
    ld b,1                  ; B — длина списка
    ld c,1                  ; C — предмет
.fill:
    ld d,high flags
    ld e,c
    ld a,(de)
    and 1
    jr z,.skip
    ld (hl),c
    inc hl
    inc b
.skip:
    inc c
    ld a,c
    cp 45
    jr c,.fill
    ld a,b
    ld (bagCount),a
    cp 2
    jr nc,.open
    ld a,(chainStep)
    inc a
    ld (chainLen),a         ; после реплики цепочка кончится
    ld hl,msgNoItems        ; «Я пуст» (I2_NO_ITEMS)
    jp show
.open:
    xor a
    ld (bagIndex),a
    ld (bagRefused),a
    ld (item),a
    ld a,3
    ld (mode),a
    ret

; -----------------------------------------------------------------------------
; bagKeys — кнопки в сумке (mode 3). Сюда переходит update (jp).
; Влево/вверх и вправо/вниз — по кругу по списку; огонь — выбор
; (FinishLogicInteraction). После отказа («?») работает только огонь.
; -----------------------------------------------------------------------------
bagKeys:
    ld a,(pressed)
    bit 6,a                 ; I/Esc (в оригинале нет) — закрыть, как «ничего»
    jp nz,endChain
    bit 4,a
    jr nz,.fire
    ld c,a
    ld a,(bagRefused)
    or a
    ret nz
    ld a,c
    and 15
    ret z
    ld c,a
    ld a,9                  ; Menu_Navigate_01
    call playSfx
    ld a,(bagCount)
    ld b,a
    ld a,c
    and 10                  ; влево (бит 1) или вверх (бит 3)
    ld a,(bagIndex)
    jr z,.forward
    or a
    jr nz,.back
    ld a,b
.back:
    dec a
    jr .set
.forward:
    inc a
    cp b
    jr c,.set
    xor a
.set:
    ld (bagIndex),a
    ld e,a
    ld d,0
    ld hl,bagList
    add hl,de
    ld a,(hl)
    ld (item),a
    ret
.fire:
    ld a,(bagRefused)
    or a
    jp nz,endChain          ; после «?» огонь закрывает сумку
    ld a,(item)
    or a
    jp z,endChain           ; «ничего» — отмена, цепочка обрывается
    call stepPtr
    ld a,(item)
    cp (ix+1)
    jr nz,.wrong
    ld a,(ix+0)
    cp 4
    jr z,.after             ; 4: предмет остаётся
    ld a,(item)
    jr c,.used              ; 3: использован
    call clearItem          ; 5: пропадает
    jr .after
.used:
    call useItem
.after:
    ; Звук верного предмета (PostProcessAppliedItem, rejected = false).
    ld a,(item)
    cp 25
    ld a,8                  ; Ключ Пьеро — Jingle_Achievement_01
    jr z,.sfx
    ld a,(item)
    cp 10
    jr nz,.done
    ld a,(flags+10)
    and 1
    jr z,.done              ; Абонемент — только если остался в сумке
    ld a,1                  ; Collect_Point_01
.sfx:
    call playSfx
.done:
    ld a,1
    ld (mode),a
    jp nextStep
.wrong:
    ; wrongTable: предмет, тайл (255 — любой), условие (код, аргумент),
    ; реплика (2 байта), звук, предмет «убрать после» (0 — нет); 255 — конец.
    ld hl,wrongTable
.w:
    ld a,(hl)
    cp 255
    jr z,.refuse
    ld b,a
    ld a,(item)
    cp b
    jr nz,.wnext
    inc hl
    ld a,(hl)
    dec hl
    cp 255
    jr z,.wtile
    ld b,a
    ld a,(chainTile)
    cp b
    jr nz,.wnext
.wtile:
    push hl
    inc hl
    inc hl
    ld a,(hl)
    inc hl
    ld e,(hl)
    call cond0
    pop hl
    jr z,.wnext
    ; Свой ответ: новая цепочка «реплика» (и «убрать предмет»), старая
    ; брошена.
    push hl
    pop ix
    ld hl,chain
    ld (hl),8
    inc hl
    ld (hl),0
    inc hl
    ld a,(ix+4)
    ld (hl),a
    inc hl
    ld a,(ix+5)
    ld (hl),a
    inc hl
    ld a,(ix+6)
    ld (hl),a
    inc hl
    ld b,1
    ld a,(ix+7)
    or a
    jr z,.one
    ld (hl),6
    inc hl
    ld (hl),a
    inc hl
    xor a
    ld (hl),a
    inc hl
    ld (hl),a
    inc hl
    ld (hl),a
    inc b
.one:
    ld a,b
    ld (chainLen),a
    jp startChain
.wnext:
    ld de,8
    add hl,de
    jr .w
.refuse:
    ; Ответа нет: значок «?», звук Menu_Navigate_03, сумка ждёт огня.
    ld a,1
    ld (bagRefused),a
    ld a,3
    jp playSfx

; -----------------------------------------------------------------------------
; gameFinished — 34827 OnGameFinished, каждый кадр игры: когда Ордер
; с печатью использован (полиция в театре его приняла), а игра не кончена,
; — реплика 154 и конец игры (флаг 60, финальная музыка): новогодний финал
; у театра (finale.asm), фаза A — сцена за окном №154.
; Выход: Z = 1 — ничего не случилось. Портит все регистры и PAGE3.
; -----------------------------------------------------------------------------
gameFinished:
    ld a,(flags+60)
    or a
    jr nz,.no
    ld a,(flags+28)
    and 2
    ret z
    ld a,1
    ld (flags+60),a
    ld hl,msgU154
    call finish
    call finSync            ; картинки финала в RAM_G (upload.asm)
    ld hl,finStart
    call inFin
    or 1                    ; Z = 0
    ret
.no:
    xor a
    ret

; -----------------------------------------------------------------------------
; chooseMusic — 34824 RestoreBackgroundMusic, каждый кадр: трек по месту
; героя и по реплике на экране. Треки порта (tools/music.py): 1 Exploring
; the Unknown, 2 Take some rest, 3 Mysterious Dungeon, 4 The Icy Cave,
; 5 Minigame, 7 And the Journey Begins (финал), 9 загрузка с ленты ZX.
; Портит A, BC, DE, HL.
; -----------------------------------------------------------------------------
chooseMusic:
    ld a,(flags+60)
    or a
    ld a,7
    jr nz,.set              ; игра кончена — финал
    ld a,(mode)
    cp 2
    jr nz,.zone
    ld hl,(msgStart)
    ld de,msgU101
    call .same
    ld a,5
    jr z,.set               ; черепаха с абонементом — Minigame
    ld de,msgTheatreMusic
    call .same
    ld a,5
    jr z,.set               ; шкатулка (реплика 46)
    ld de,msgU96
    call .same
    ld a,9
    jr z,.set               ; кассета ZX — загрузка с ленты
.zone:
    call getZoneBg
    cp 4
    ld b,1
    jr z,.setB              ; клуб
    cp 3
    jr nz,.notDungeon
    ld b,3
    ld a,(flags+24)
    and 2
    jr z,.setB
    ld a,(flags+15)
    or a
    jr nz,.setB
    ld b,5                  ; отмычки использованы, сольдо ещё нет
    jr .setB
.notDungeon:
    cp 2
    ld b,4
    jr z,.setB              ; школа
    ld b,2
    ld a,(street)
    cp 21
    jr z,.icy
    cp 22
    jr nz,.setB
.icy:
    ld b,4                  ; слой 1, ряды 5 и 6 — The Icy Cave
.setB:
    ld a,b
.set:
    ld (track),a
    ret
.same:
    ; Z = 1, если HL = DE (HL не меняется).
    push hl
    or a
    sbc hl,de
    pop hl
    ret
