; =============================================================================
; upload.asm — подкачка блока R памяти FT812 (RAM_G): зимний и новогодний
; облик улиц.
;
; Вся графика (1 МБ) заливается в RAM_G один раз при запуске. Свободного
; места там нет, поэтому зимним и новогодним спрайтам отдан блок R в конце
; RAM_G (tools/video.py): обычно там два фона подземелья и картинка
; заставки. Когда наряды нужны (монета 1000 — зима, ордер 28 — Новый год),
; в блок R заливается Build/skins.bin (страницы SkinPage...), а подземелья
; живут на месте фона школы — по очереди со школой: улицы со школой и с
; подземельем разные, и при смене нужного фона он заливается заново.
; Когда наряды больше не нужны (заставка, новая игра) — блок R и школа
; возвращаются из страниц графики (VideoBase...): там лежит копия RAM_G.
;
; Когда наряды становятся нужны посреди игры (монету или ордер дали в
; реплике), заливка идёт в фоне (skinMode = 2): по 2 КБ за проход главного
; цикла, а мир рисуется как обычно, ещё без нарядов. Если герой в
; подземелье, его фон сначала переезжает на место школы (slotHolds = 1), и
; только потом наряды переписывают блок R. Зима и Новый год появляются,
; когда залито всё. В Unity спрайты нарядов всегда в памяти, и окно
; реплики появляется сразу — так и здесь.
; Облик улиц, как в Unity, меняется не в момент, когда дали предмет, а в
; MapModule.SetRowAndLayerAndMap: при смене ряда или слоя и в конце
; действия (FinishLogicInteraction) — то есть когда реплику закрыли и снова
; идёт игра. Для этого флаги 15 и 28 запоминаются в sF15 и sF28 только в
; режиме 1 и при смене улицы. Реплику обычно читают дольше 2 с, и наряды к
; её концу уже залиты; если нет — остаток дозаливается сразу.
; В остальных случаях (вход со заставки, выход, смена фона школы и
; подземелья) заливка идёт кусками по 8 КБ, по куску на кадр экрана: между
; кусками играет музыка (sound), а на экране — пустой кадр с нижней
; панелью (blankFrame), чтобы не было видно, как меняется картинка.
; =============================================================================

; skinUpdate — каждый проход главного цикла после update: решить, нужны ли
; наряды, и при необходимости залить нужное в RAM_G.
; Выход: winterOn, nyOn, skinMode, slotHolds. Портит все регистры и PAGE3.
skinUpdate:
    ld a,(finMode)          ; финал: облика улиц нет, блок R и область F
    or a                    ; заняты его картинками
    jr z,.noFin
    xor a
    ld (winterOn),a
    ld (nyOn),a
    ld a,(finMode)
    dec a
    ret nz                  ; 2 — уже залит
    call finFeed            ; заливка в фоне, пока открыта реплика №143
    ret nz
    jp finDone
.noFin:
    ld a,(skLast)           ; skPrev — шла ли игра в прошлом проходе
    ld (skPrev),a
    ld a,(mode)
    or a
    jr z,.last
    ld a,1
.last:
    ld (skLast),a
    xor a
    ld (winterOn),a
    ld (nyOn),a
    ld a,(mode)
    or a
    jr nz,.game
    ld (sF15),a             ; заставка: облик сброшен, A = 0 — наряды не нужны
    ld (sF28),a
    jr .want
.game:
    ld a,(street)           ; улица сменилась — запомнить облик
    ld hl,sStreet
    cp (hl)
    ld (hl),a
    jr nz,.latch
    ld a,(mode)             ; идёт игра (реплику закрыли) — тоже
    dec a
    jr nz,.season
.latch:
    ld a,(flags+15)
    ld (sF15),a
    ld a,(flags+28)
    ld (sF28),a
.season:
    ld a,(sF28)             ; ордер 28 есть или был — Новый год на всех улицах
    or a
    jr z,.noNy
    ld a,1
    ld (nyOn),a
.noNy:
    ld a,(sF15)             ; монета 1000 есть или была — зима, но только
    or a                    ; в слое 0 (улицы 0..15)
    jr z,.noWinter
    ld a,(street)
    cp 16
    jr nc,.noWinter
    ld a,1
    ld (winterOn),a
.noWinter:
    ld a,(flags+15)         ; заливать — сразу, как дали предмет
    ld b,a
    ld a,(flags+28)
    or b                    ; A не 0 — наряды нужны (на любом слое: чтобы не
.want:                      ; заливать их заново на каждой лестнице)
    or a
    jr z,.flag
    ld a,1
.flag:
    ld c,a                  ; C = нужны ли наряды
    ld a,(skinMode)
    cp 2
    jr z,.loading           ; идёт фоновая заливка
    cp c
    jp z,.slot              ; режим тот же
    ld a,c
    or a
    jp z,.leave
    ; Войти. Посреди игры — в фоне, со заставки — сразу, за пустыми кадрами.
    ld a,(skPrev)
    or a
    jr nz,.background
    ld a,1
    ld (skinMode),a
    ; Блок R <- наряды; школа пока на своём месте.
    call blankFrame
    xor a
    ld (slotHolds),a
    ld hl,cpSkins
    call copyFrom
    jp .slot
.background:
    ld a,2
    ld (skinMode),a
    ld hl,0
    ld (bgNext),hl
    call getZoneBg
    ld hl,cpSkins
    cp 3
    jr nz,.first
    ld a,(slotHolds)
    or a
    jr nz,.first
    ld (bgNext),hl          ; герой в подземелье: сначала оно — на место школы
    ld hl,cpDung
.first:
    ld (bgCur),hl
    call bgStart
    ld c,1
.loading:
    ld a,c
    or a
    jr z,.abort
    ld a,(winterOn)         ; облик уже нужен на экране — дозалить сразу
    ld hl,nyOn
    or (hl)
    jr nz,.sync
    ; Фон зоны героя должен быть цел: школа — пока на её место не пишется
    ; подземелье, подземелье — пока блок R не тронут или оно уже у школы.
    ; Иначе дозаливаем всё сразу, за пустыми кадрами.
    call getZoneBg
    cp 2
    jr z,.zSchool
    cp 3
    jr nz,.step
    ld a,(slotHolds)
    or a
    jr nz,.step
    call bgIsDung
    jr z,.step
    jr .sync
.zSchool:
    ld a,(slotHolds)
    or a
    jr nz,.sync
    call bgIsDung
    jr z,.sync
.step:
    ld bc,2048
    call ramgChunk          ; кусок без пустого кадра
    jr nz,.hide
    call bgDone             ; запись залита: Z = 1 — всё залито
    jr z,.loaded
.hide:
    xor a                   ; пока заливка не кончилась — без нарядов
    ld (winterOn),a
    ld (nyOn),a
    ret
.sync:
    call blankFrame
    call ramgCopy
.syncNext:
    call bgDone
    jr z,.loaded
    call blankFrame
    call ramgCopy
    jr .syncNext
.loaded:
    ld a,1
    ld (skinMode),a
    jr .slot
.abort:
    ; Наряды больше не нужны (заставка, новая игра): вернуть то, что уже
    ; переписано. Если на место школы писалось подземелье — вернуть и школу.
    call bgIsDung
    jr nz,.leave
    ld a,1
    ld (slotHolds),a
.leave:
    xor a
    ld (skinMode),a
    ; Выйти: блок R и школа — как при запуске.
    call blankFrame
    ld hl,cpBaseR
    call copyFrom
    ld a,(slotHolds)
    or a
    ret z
    xor a
    ld (slotHolds),a
    ld hl,cpSchool
    jp copyFrom
.slot:
    ; С нарядами место школы занято школой (slotHolds = 0) или подземельем
    ; (1). Нужный фон — по зоне героя (getZoneBg: 2 — школа, 3 — подземелье).
    ld a,(skinMode)
    cp 1
    jr z,.slotOn
    xor a                   ; без нарядов облика нет
    ld (winterOn),a
    ld (nyOn),a
    ret
.slotOn:
    call getZoneBg
    cp 2
    jr z,.school
    cp 3
    ret nz
    ld a,(slotHolds)
    or a
    ret nz
    inc a
    ld (slotHolds),a
    call blankFrame
    ld hl,cpDung
    jp copyFrom
.school:
    ld a,(slotHolds)
    or a
    ret z
    xor a
    ld (slotHolds),a
    call blankFrame
    ld hl,cpSchool
    jp copyFrom

; Что куда копировать: страница Z80, смещение в ней, адрес RAM_G (3 байта),
; длина (3 байта). Копия RAM_G в страницах графики: адрес RAM_G A лежит на
; странице VideoBase + A/16384 со смещением A mod 16384.
SkinCopy equ (SkinBytes+3) & -4
cpSkins:
    db SkinPage
    dw 0
    dw SkinBase & #ffff
    db SkinBase >> 16
    dw SkinCopy & #ffff
    db SkinCopy >> 16
cpBaseR:
    db VideoBase + SkinBase / 16384
    dw SkinBase % 16384
    dw SkinBase & #ffff
    db SkinBase >> 16
    dw SkinSize & #ffff
    db SkinSize >> 16
cpSchool:
    db VideoBase + SchoolBase / 16384
    dw SchoolBase % 16384
    dw SchoolBase & #ffff
    db SchoolBase >> 16
    dw SchoolSize & #ffff
    db SchoolSize >> 16
cpDung:                     ; подземелья из блока R (как при запуске) — на место школы
    db VideoBase + SkinBase / 16384
    dw SkinBase % 16384
    dw SchoolBase & #ffff
    db SchoolBase >> 16
    dw DungSize & #ffff
    db DungSize >> 16

; Финал (finale.asm, tools/finale.py): картинки области F и начала блока R
; лежат сжатыми (zlib) в страницах FinDataPage... — готовыми командами
; сопроцессора FT812: CMD_INFLATE, адрес в RAM_G, поток zlib (Build/finz.bin,
; tools/assemble.py). 31 страница картинок сжимается в 3. Z80 дописывает эти
; байты в кольцо команд RAM_CMD (4 КБ), а распаковывает их сам FT812.
; Обратно — из копии RAM_G в страницах графики.
cpFinBack:                  ; область F — как при запуске
    db VideoBase + FinFBase / 16384
    dw FinFBase % 16384
    dw FinFBase & #ffff
    db FinFBase >> 16
    dw FinFLen & #ffff
    db FinFLen >> 16

; finLoad — начать фоновую заливку финала (реплика №143: Ордер с печатью
; принят). Улица под этим окном не видна (оно на всё поле), и картинки улиц
; в области F можно переписывать. Портит A, BC, DE, HL.
finLoad:
    ld a,(finMode)
    or a
    ret nz
    ld a,2
    ld (finTailN),a         ; хвост RAM_DL со звёздами — в двух кадрах (dlTail)
    ld a,1
    ld (finMode),a
    ld a,FinDataPage
    ld (czPage),a
    ld hl,#c000
    ld (czPtr),hl
    ld hl,FinZLen
    ld (czLen),hl
    ; Куда писать в кольце: сопроцессор стоит, его REG_CMD_WRITE (12 бит) —
    ; конец прежних команд (после запуска — 0).
    FT_RD_REG16 FT_REG_CMD_WRITE
    ld (czWr),bc
    ret

; finFeed — дописать в кольцо команд следующую порцию сжатого финала: не
; больше свободного места в кольце, остатка до конца кольца и до конца
; страницы; всегда кратно 256. Тогда в REG_CMD_WRITE меняется только старший
; байт: регистр пишется побайтно, и сопроцессор не увидит указатель
; недописанным (поток в Build/finz.bin добит до кратного 256).
; Выход: Z = 1 — всё отправлено и сопроцессор всё распаковал (или встал с
; ошибкой: тогда финал покажется как есть, но игра не зависнет).
; Портит все регистры и PAGE3.
finFeed:
    FT_RD_REG16 FT_REG_CMD_READ     ; BC — докуда дочитал сопроцессор
    push bc
    FT_RD_REG16 FT_REG_CMD_READ     ; ещё раз: байты могли смениться между
    pop hl                          ; чтениями младшего и старшего
    or a
    sbc hl,bc
    jr nz,finFeed
    ld h,b
    ld l,c
    inc hl
    bit 4,h
    jr nz,.fault            ; #FFF — ошибка сопроцессора
    ld hl,(czLen)
    ld a,h
    or l                    ; CF = 0
    jr nz,.send
    ld hl,(czWr)            ; всё отправлено: ждём, пока дочитает
    sbc hl,bc               ; Z = 1 — дочитал
    ret
.fault:
    ld hl,0
    ld (czLen),hl
    xor a                   ; Z = 1
    ret
.send:
    ld h,b
    ld l,c
    ld de,(czWr)
    scf
    sbc hl,de
    dec hl
    dec hl
    dec hl
    ld a,h
    and #0f
    ld h,a                  ; HL = (чтение − запись − 4) & #FFF — свободно
    push hl
    ld hl,4096
    or a
    sbc hl,de               ; до конца кольца
    pop de
    call .min
    ld de,(czPtr)
    push hl
    ld hl,0
    or a
    sbc hl,de
    ex de,hl                ; DE = #10000 − адрес — до конца страницы
    pop hl
    call .min
    ld de,(czLen)
    call .min
    ld l,0                  ; кратно 256
    ld a,h
    or a
    jr nz,.put
    inc a                   ; места нет: Z = 0, в следующий раз
    ret
.put:
    ld b,h
    ld c,l                  ; BC — порция
    push bc
    ld a,(czPage)
    ld bc,PAGE3
    out (c),a               ; страница сжатых данных — в окно #C000
    pop bc
    push bc
    ld hl,(czPtr)
    ld de,(czWr)
    ld a,d
    or high (FT_RAM_CMD & #ffff)
    ld d,a
    ld a,FT_RAM_CMD >> 16   ; A:DE = RAM_CMD + запись
    call FT.WriteMem        ; HL += BC, DE += BC
    ld a,d
    and #0f
    ld d,a
    ld (czWr),de            ; запись + порция, по кругу 4096
    ld a,h
    or l
    jr nz,.same             ; страница не кончилась
    ld a,(czPage)
    inc a
    ld (czPage),a
    ld h,#c0
.same:
    ld (czPtr),hl
    ld b,d
    ld c,e
    ld hl,0
    ld de,FT_REG_CMD_WRITE & #ffff
    call FT.WriteReg32      ; REG_CMD_WRITE: сопроцессор, читай дальше
    pop bc
    ld hl,(czLen)
    or a
    sbc hl,bc
    ld (czLen),hl
    or 1                    ; Z = 0: ещё не всё
    ret
.min:                       ; HL = min(HL, DE)
    push hl
    or a
    sbc hl,de
    pop hl
    ret c
    ex de,hl
    ret

; finDone — заливка финала кончилась: залито всё (finMode = 2).
; Выход: Z = 1. Портит A.
finDone:
    ld a,2
    ld (finMode),a
    xor a
    ret

; finSync — дозалить финал сразу (реплику №143 закрыли раньше, чем кончилась
; фоновая заливка): пустые кадры с окном №154 на чёрном. Портит всё и PAGE3.
finSync:
    call finLoad
.next:
    ld a,(finMode)
    cp 2
    ret z
    call finFeed
    jp z,finDone
    call blankFrame
    call sound
    jr .next

; finExit — выйти из финала (I/Esc): за чёрными кадрами вернуть область F
; и блок R из копии RAM_G и показать заставку. Портит всё и PAGE3.
finExit:
    ld a,2
    call playSfx            ; щелчок интерфейса
    xor a
    ld (mode),a             ; пустые кадры — чёрные (blankFrame)
    ld hl,cpFinBack
    call copyFrom
    ld hl,cpBaseR
    call copyFrom
    xor a
    ld (finMode),a
    ld (skinMode),a         ; в блоке R снова подземелья и заставка,
    ld (slotHolds),a        ; на месте школы — школа
    jp gameInit

; inFx — вызвать подпрограмму HL со страницы FxPage (эффекты финала,
; finale_fx.asm), потом вернуть в окно #C000 страницу FinCodePage: зовут
; её из finale.asm. A и DE доходят до подпрограммы, DE возвращается.
inFx:
    push af
    ld a,FxPage
    ld bc,PAGE3
    out (c),a
    pop af
    call .go
    ld a,FinCodePage
    ld bc,PAGE3
    out (c),a
    ret
.go:
    jp (hl)

; inFin — вызвать подпрограмму HL со страницы FinCodePage (окно #C000).
; DE не трогает.
inFin:
    ld a,FinCodePage
    ld bc,PAGE3
    out (c),a
    jp (hl)

; bgIsDung — Z = 1, если фоновая заливка сейчас пишет подземелья на место
; школы (bgCur = cpDung). Портит A, DE, HL.
bgIsDung:
    ld hl,(bgCur)
    ld de,cpDung
    or a
    sbc hl,de
    ret

; bgDone — запись фоновой заливки кончилась: подземелья теперь на месте
; школы (slotHolds = 1), если заливались они; следующая запись — в cp*.
; Выход: Z = 1, если записей больше нет. Портит все регистры.
bgDone:
    call bgIsDung
    jr nz,.next
    ld a,1
    ld (slotHolds),a
.next:
    ld hl,(bgNext)
    ld a,h
    or l
    ret z
    ld (bgCur),hl
    call bgStart
    ld hl,0
    ld (bgNext),hl
    or 1                    ; Z = 0: есть ещё запись
    ret

; copyFrom — HL = одна из записей выше: скопировать её в cpPage..cpLen и
; залить. Портит все регистры и PAGE3.
copyFrom:
    call bgStart
; ramgCopy — залить cpLen байт со страницы cpPage (смещение cpOff) в RAM_G
; по адресу cpDst кусками по 8 КБ; после каждого куска ждём следующий кадр
; экрана и играем звук.
ramgCopy:
    ld bc,8192
    call ramgChunk
    push af
    call blankFrame
    call sound
    pop af
    jr nz,ramgCopy
    ret

; bgStart — HL = одна из записей выше: скопировать её в cpPage..cpLen.
bgStart:
    ld de,cpPage
    ld bc,9
    ldir
    ret

; ramgChunk — залить следующий кусок записи cpPage..cpLen: до BC байт и не
; дальше конца страницы. Выход: Z = 1, если запись залита целиком.
; Портит все регистры и PAGE3.
ramgChunk:
    ld (cpMax),bc
    ld hl,16384
    ld bc,(cpOff)
    or a
    sbc hl,bc               ; HL = сколько осталось до конца страницы
    ld bc,(cpMax)
    push hl
    or a
    sbc hl,bc
    pop hl
    jr c,.page              ; меньше 8 КБ — до конца страницы
    ld h,b
    ld l,c                  ; иначе 8 КБ
.page:
    ld a,(cpLen+2)
    or a
    jr nz,.size             ; осталось 64 КБ и больше
    ld bc,(cpLen)
    push hl
    or a
    sbc hl,bc
    pop hl
    jr c,.size
    ld h,b
    ld l,c                  ; последний кусок
.size:
    ld (cpN),hl
    ld a,(cpPage)
    ld bc,PAGE3
    out (c),a               ; страница-источник — в окно #C000
    ld hl,(cpOff)
    ld a,h
    or #c0
    ld h,a                  ; HL = #C000 + смещение
    ld bc,(cpN)
    ld de,(cpDst)
    ld a,(cpDst+2)
    call FT.WriteMem        ; в RAM_G по адресу A:DE; A:DE += BC
    ld (cpDst),de
    ld (cpDst+2),a
    ld hl,(cpOff)
    ld bc,(cpN)
    add hl,bc
    bit 6,h                 ; дошли до 16384 — следующая страница
    jr z,.same
    ld hl,0
    ld a,(cpPage)
    inc a
    ld (cpPage),a
.same:
    ld (cpOff),hl
    ld hl,(cpLen)
    ld bc,(cpN)
    or a
    sbc hl,bc
    ld (cpLen),hl
    ld a,(cpLen+2)
    sbc a,0
    ld (cpLen+2),a
    ld hl,(cpLen)
    ld a,h
    or l
    ld hl,cpLen+2
    or (hl)
    ret

; blankFrame — показать кадр без мира (только нижняя панель, на заставке
; и в «Об игре» — просто чёрный) и дождаться, пока FT812 на него перейдёт.
; После этого RAM_G можно переписывать: старый кадр её уже не читает.
; Портит все регистры и PAGE3.
blankFrame:
    ld de,dl
    emit StartDL, StartDLLen
    ld a,(mode)
    or a
    jr z,.black
    cp 5
    jr z,.black
    call panel              ; нижняя панель, как в обычном кадре (render.asm)
.black:
    xor a
    ld b,4
.end:
    ld (de),a               ; DISPLAY — конец списка (слово 0)
    inc de
    djnz .end
    ld hl,dl
    ex de,hl
    or a
    sbc hl,de
    ld b,h
    ld c,l                  ; BC = длина списка
    ex de,hl                ; HL = dl
    ld de,0
    call FT.WriteDL
    call dlTail             ; хвост со звёздами финала, если пора
    FT_WR_REG8 FT_REG_DLSWAP,FT_DLSWAP_FRAME
.swap:
    FT_RD_REG8 FT_REG_DLSWAP
    or a
    jr nz,.swap
    ret

; dlTail — дописать в конец RAM_DL хвосты финала: звёзды театра
; (finStarTail, Build/stars.inc; finale.asm finStars) и тайлы фаз A и B
; языка игры (страница FinTailPage, Build/fintail.inc; finale.asm tileTail).
; Кадр финала зовёт их командой CALL. У FT812 два буфера списка: запись идёт
; в тот, что сейчас не показывается, а DLSWAP меняет их местами. Поэтому
; хвосты пишутся в двух кадрах подряд (finTailN = 2 ставит finLoad) — так
; они есть в обоих. Остальные списки короче 3072 байт (verify.Budget) и
; хвосты не задевают. В кадрах зума — кусок тайлов этого W (finZLen), потом
; очередь подмен finSubQ, которую собрал tileTail: ячейки кадра анимаций
; театра в хвосты этого буфера.
; Зовут сразу после записи списка кадра, до DLSWAP. Портит A, BC, DE, HL и
; PAGE3.
dlTail:
    ld a,(finTailN)
    or a
    jr z,.zoom
    dec a
    ld (finTailN),a
    ; Хвосты лежат на странице FinTailPage; DMA (dlSend, main.asm) берёт их
    ; прямо оттуда, включать страницу в окно не нужно.
    ld a,FinTailPage
    ld hl,finStarTail
    ld de,FinStarOfs
    ld bc,FinStarLen
    call dlSend             ; звёзды театра
    ld hl,finTailRu
    ld de,FinTTOfsRu
    ld bc,FinTTLenRu
    ld a,(language)
    or a
    jr z,.ru
    ld hl,finTailEn
    ld de,FinTTOfsEn
    ld bc,FinTTLenEn
.ru:
    ld a,FinTailPage
    call dlSend             ; тайлы фаз A и B этого языка
.zoom:
    ; Кадр зума: кусок тайлов этого W (finZPage:finZAddr, finZLen байт;
    ; finale.asm finDraw) — в RAM_DL с FinZTOfs, потом его подмены (лежат
    ; за куском: смещение в RAM_DL, номер группы; ячейка — из finZCell).
    ld hl,(finZLen)
    ld a,h
    or l
    jr z,.subs
    ld b,h
    ld c,l
    ld hl,0
    ld (finZLen),hl         ; дальше куска нет, пока finDraw не поставит новый
    ld hl,(finZAddr)        ; dlSend берёт из адреса только смещение в странице
    push hl
    push bc
    ld a,(finZPage)
    ld de,FinZTOfs
    call dlSend             ; кусок — через DMA прямо из его страницы
    ld a,(finZPage)
    ld bc,PAGE3
    out (c),a               ; подмены за куском читает уже Z80: страницу — в окно #C000
    pop bc
    pop hl
    add hl,bc               ; HL — за куском: его подмены
.zsub:
    ld e,(hl)
    inc hl
    ld a,(hl)
    inc hl
    cp #ff
    jr z,.subs              ; #FFFF — подмен больше нет
    ld d,a                  ; DE — смещение байта ячейки в RAM_DL
    ld a,(hl)               ; номер группы
    inc hl
    push hl
    ld hl,finZCell
    add a,l
    ld l,a
    adc a,h
    sub l
    ld h,a                  ; HL — ячейка кадра группы
    ld bc,1
    call FT.WriteDL
    pop hl
    jr .zsub
.subs:
    ld hl,(finSubP)
    ld de,finSubQ
    or a
    sbc hl,de
    ret z                   ; очередь пуста
    ld (finSubP),de         ; дальше она снова пуста
    ld a,l                  ; A — байт в очереди, по 3 на подмену
    ex de,hl                ; HL — начало очереди
.sub:
    push af
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl                  ; DE — смещение байта ячейки в RAM_DL
    ld bc,1
    call FT.WriteDL         ; байт (HL) — в RAM_DL; HL += 1
    pop af
    sub 3
    jr nz,.sub
    ret
finTailN: db 0              ; сколько ещё кадров писать хвосты
finZPage: db 0              ; кусок зума для dlTail: страница,
finZAddr: dw 0              ; адрес в окне #C000,
finZLen: dw 0               ; длина (0 — куска нет)
finZCell: ds 32             ; ячейки кадра анимированных групп (finDraw)
finSubP: dw finSubQ         ; конец очереди подмен (tileTail дописывает)
finSubQ: ds 3*24            ; очередь подмен: смещение в RAM_DL, ячейка

; inSkin — вызвать подпрограмму HL со страницы SkinCodePage (окно #C000).
inSkin:
    ld a,SkinCodePage
    ld bc,PAGE3
    out (c),a
    jp (hl)

; snowUpdate — каждый проход главного цикла после skinUpdate: кадр снегопада
; (src/snow.asm), пока видна зима. Снегопад записан заранее и всегда в
; установившемся виде (prewarm, как ParticleSystem в Unity при включении):
; шаг — только номер кадра записи. Портит все регистры и PAGE3.
snowUpdate:
    ld a,(winterOn)
    ld (visN),a             ; снег виден, пока видна зима
    or a
    ret z
    ld hl,snowStep
; inSnow — вызвать подпрограмму HL со страницы SnowPage, потом вернуть в
; окно #C000 страницу SkinCodePage (из неё рисует skinPass). DE не трогает.
inSnow:
    ld a,SnowPage
    ld bc,PAGE3
    out (c),a
    call .go
    ld a,SkinCodePage
    ld bc,PAGE3
    out (c),a
    ret
.go:
    jp (hl)

finMode: db 0               ; финал: 0 — нет, 1 — заливается в фоне, 2 — залит
czPage: db 0                ; заливка финала (finFeed): страница сжатых данных,
czPtr: dw #c000             ; адрес в окне #C000,
czLen: dw 0                 ; сколько байт ещё отправить,
czWr: dw 0                  ; позиция записи в кольце RAM_CMD (0..4095)
    assert FinZLen < 65536
skinMode: db 0              ; 1 — в блоке R наряды (зима и Новый год), 2 — заливаются в фоне
winterOn: db 0              ; 1 — рисовать зиму (этот кадр)
nyOn: db 0                  ; 1 — рисовать Новый год (этот кадр)
slotHolds: db 0             ; при нарядах на месте школы: 0 — школа, 1 — подземелье
skLast: db 0                ; 1 — в этом проходе шла игра (не заставка)
sF15: db 0                  ; флаги 15 и 28 для облика улиц: запомнены
sF28: db 0                  ;   в режиме 1 или при смене улицы
sStreet: db 0               ; улица в прошлом проходе
skPrev: db 0                ;   то же в прошлом проходе
bgCur: dw 0                 ; фоновая заливка: текущая запись cp...
bgNext: dw 0                ;   следующая (0 — нет)
cpMax: dw 0                 ; ramgChunk: наибольший кусок
visN: db 0                  ; 1 — снег рисуется в этом кадре (snow.asm)
cpPage: db 0                ; ramgCopy: страница-источник
cpOff: dw 0                 ;   смещение в ней
cpDst: ds 3                 ;   адрес RAM_G
cpLen: ds 3                 ;   сколько осталось
cpN: dw 0                   ;   текущий кусок
