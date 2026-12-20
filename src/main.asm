; =============================================================================
; main.asm — главный файл игры «Новая тайна Буратино» для ZX Evolution
; (конфигурация TS-Conf) с видеокартой на FT812 (VDAC2 или VDAC4 в режиме Slot 1).
;
; Этот файл получает на вход ассемблер sjasmplus: tools/assemble.py запускает
; его как src/main.asm из корня проекта. Все остальные исходники подключаются
; отсюда директивой include, поэтому вся игра — одна программа с общими
; метками: метка из game.asm видна в hud.asm и наоборот.
;
; ОБЩАЯ КАРТИНА
; Z80 сам ничего не рисует. Картинку строит графический чип FT812, а Z80
; только составляет для него «список отображения» (display list, DL): массив
; 32-битных команд вроде «возьми картинку из памяти FT812 и нарисуй её в
; точке X,Y». Этот список Z80 передаёт в FT812 по шине SPI. Вся графика
; (1 МБ) копируется в память FT812 (RAM_G) один раз при запуске, а каждый
; кадр передаётся только короткий список команд.
;
; ЗАПУСК (метка start)
;  1. Настройка TS-Conf: процессор 14 МГц, кэш, страницы памяти, прерывание
;     кадра (оно нужно только для пауз HALT, пока запускается FT812).
;  2. Запуск FT812, режим 1024×768 59 Гц, первый список — чёрный экран.
;  3. Видеовыход переключается на FT812, пауза 0,5 с, прерывания выключаются.
;  4. upload: 64 страницы графики (#10–#4F) копируются в RAM_G FT812.
;  5. ready: поиск звуковых карт (soundInit), клавиатура PS/2 (inputInit),
;     начальное состояние игры (gameInit).
;
; ГЛАВНЫЙ ЦИКЛ (метка loop) — один проход на одно обновление экрана (59 Гц):
;  1. Ждём, пока FT812 начнёт показывать предыдущий список (REG_DLSWAP = 0).
;  2. scan   (input.asm)  — опрос клавиатуры PS/2, клавиатуры Спектрума, Kempston.
;  3. update (game.asm)   — логика игры: герой, сцены, диалоги, инвентарь.
;  4. sound  (sound.asm)  — один шаг музыки и эффектов.
;  5. render (render.asm) — построение списка отображения в буфере dl (#4200).
;  6. schemeDraw (hud.asm) дописывает в конец списка надпись звуковой схемы
;     на заставке; hudDraw собирает кусок оверлея замера (клавиша D), когда
;     его текст сменился.
;  7. Список передаётся в RAM_DL FT812 через DMA TS-Conf (dlSend), за ним —
;     кусок оверлея (hudSend), а запись REG_DLSWAP = FRAME велит FT812
;     показать список с начала следующего кадра.
;  8. hudAccount (hud.asm) — учёт времени для оверлея замера.
;  Между шагами hudStamp запоминает показания часов FT812 (hudT0..hudT4),
;  по ним оверлей замера считает, сколько длится каждая часть прохода.
;
; ПАМЯТЬ: четыре окна Z80 по 16 КБ и страницы, включённые в них
;   #0000–#3FFF  страница #00: с #0800 — данные мира и код противников (world.bin)
;   #4000–#7FFF  страница #05: таблица векторов прерываний с #4000 (только
;                при запуске; потом там кусок оверлея замера HudBuf), буфер
;                списка с #4200, стек ниже #4FFF, код с #5000 (core.bin)
;   #8000–#BFFF  страница #06: карты BU2_L0/L1 и куски списков (data.bin)
;   #C000–#FFFF  переключается по ходу дела (порт PAGE3): графика при
;                загрузке, музыка, тексты, движения героя и т. д.
; Полный список страниц — в README.md, раздел «Банки памяти».
; =============================================================================

; DEVICE: виртуальная машина sjasmplus с 4096 КБ памяти. Код собирается в её
; память по адресам из org, а savebin в конце файла сохраняет нужные куски.
    DEVICE ZXSPECTRUM4096
; С этим определением макросы TSLib (SetPage0, Video_Setting, INT_Setting и др.)
; пишут регистры TS-Conf не командой OUT, а записью в память через окно
; регистров (его открывает FMapAddrInit, см. ниже).
    define MAPPING_REGISTERS
TSLibPage equ #00                   ; страница для окна #0000, её ставит FMapAddrInit
; Номера страниц, которые раскладывает сборка (tools/assemble.py пишет этот
; файл): VideoBase, MusicBase, DialogPage, FmPage0..7, GsBase и т. д.
    include "../Build/layout.inc"
InterruptVA equ #4000               ; таблица векторов прерываний IM 2 (старший байт -> регистр I)
ResolutionWidthPtr equ #41f3        ; сюда FT_RESOLUTION пишет ширину экрана (2 байта) ...
ResolutionHeightPtr equ #41f5       ; ... а сюда, следом, высоту
; Библиотека TSLib (из проекта R-Type, путь задаёт ключ --inc): порты TS-Conf
; и макросы для памяти, кэша, видео, прерываний, частоты процессора и FT812.
    include "TSConf.inc"            ; номера портов и константы TS-Conf
    include "Memory/Include.inc"    ; страницы памяти: SetPage0..SetPage2, FMapAddrInit
    include "Cache/Macro.inc"       ; Cache_Setting — кэш процессора
    include "Video/Macro.inc"       ; Video_Setting — видеорежим TS-Conf
    include "INT/Macro.inc"         ; INT_Setting — какие прерывания разрешены
    include "System/Macro.inc"      ; System_Setting — частота процессора, кэш
    include "FT/DL  Macro.inc"      ; макросы команд списка отображения FT812
    include "FT/812 Macro.inc"      ; макросы обмена с FT812: FT_RD_REG8, FT_WR_REG8, FT_DELAY...
; Загрузчик SPG начинает выполнение с адреса #5000 (Start = 0x5000 в
; tools/assemble.py). Сразу за переходом лежит библиотека FT812, поэтому
; первой командой её перепрыгиваем.
    org #5000
    jp start
    include "FT/81x Const.inc"      ; адреса памяти и регистров FT812, коды команд
; module FT: все метки внутри получают приставку «FT.», например FT.WriteDL,
; FT.WriteMem, — так они не путаются с метками игры.
    module FT
    include "FT/812 Func.asm"
    endmodule

; -----------------------------------------------------------------------------
; start — точка входа. Настраивает TS-Conf, запускает FT812, загружает
; графику и уходит в главный цикл. Обратно не возвращается.
; -----------------------------------------------------------------------------
start:
    di                              ; пока всё не настроено — без прерываний
    ld sp,#4fff                     ; стек растёт вниз от #4FFF, под кодом
    ; Макрос TSLib: открывает окно регистров TS-Conf (FMADDR = FM_EN). Пока
    ; оно открыто, запись по адресу #0400 + старший байт номера порта попадает
    ; в регистр TS-Conf (PAGE0 = #10AF -> #0410); так работают макросы ниже.
    ; Ещё он включает ОЗУ в окно #0000 с разрешённой записью и ставит туда
    ; страницу TSLibPage.
    FMapAddrInit
    System_Setting SYS_ZCLK14 | SYS_CACHEEN     ; процессор на 14 МГц, кэш включён
    ; Кэш — все четыре окна, и #C000 тоже. В метке строки кэша TS-Conf есть
    ; номер страницы ({page, A13..A9}, zmem.v), поэтому смена страницы в
    ; окне не даёт старых байтов: другая страница — просто промах. Без кэша
    ; каждое чтение на 14 МГц ждёт память, и код финала в #C000 шёл в
    ; полтора раза медленнее. Устаревшие байты мог бы дать только DMA, а он
    ; в игре не используется.
    Cache_Setting EN_0000 | EN_4000 | EN_8000 | EN_C000   ; кэшировать окна #0000–#FFFF
    SetPage0 #00                    ; #0000: мир — переходы, события, зоны, позиции, анимация
    SetPage1 #05                    ; #4000: векторы, буфер списка, стек, код
    SetPage2 #06                    ; #8000: карты и куски списков отображения
    Video_Setting VID_NOGFX         ; своя графика TS-Conf выключена, на выходе пока не FT812
    ; Прерывание кадра TS-Conf нужно только для пауз FT_DELAY: этот макрос
    ; ждёт командой HALT, а HALT заканчивается лишь по прерыванию.
    ; Режим IM 2: при прерывании Z80 берёт адрес обработчика из ячейки
    ; I*256 + байт, который выдаёт устройство. TS-Conf для прерывания кадра
    ; выдаёт INT_VEC_FRAME = #FF, значит адрес лежит в #40FF–#4100.
    ld hl,frameIrq
    ld (InterruptVA+INT_VEC_FRAME),hl   ; (#40FF) = адрес обработчика frameIrq
    ld a,high InterruptVA
    ld i,a                          ; I = #40 — старший байт адреса таблицы
    im 2
    INT_Setting INT_MSK_FRAME       ; разрешить только прерывание кадра
    ei
    ; Запуск FT812 (макросы TSLib). FT_BOOT_UP будит чип (команды ACTIVE,
    ; внешняя частота), ждёт, пока регистр REG_ID станет #7C (чип готов) и
    ; REG_CPURESET — 0, и задаёт начальные настройки. FT_CMD_RESET сбрасывает
    ; сопроцессор FT812 и его очередь команд.
    FT_BOOT_UP
    FT_CMD_RESET
    ; Видеорежим 1024×768 59 Гц: тайминги развёртки, а ширина 1024 и высота
    ; 768 записываются в ResolutionWidthPtr и ResolutionHeightPtr.
    FT_RESOLUTION VM_1024_768_59Hz,ResolutionWidthPtr
    ; Первый список отображения — чёрный экран (black, 8 байт) в RAM_DL с
    ; начала (смещение DE = 0). FT.WriteDL: HL — откуда, BC — сколько байт.
    ld hl,black
    ld bc,8
    ld de,0
    call FT.WriteDL
    ; REG_DLSWAP = DLSWAP_FRAME (2): показать новый список с начала
    ; следующего кадра. Когда FT812 переключится, регистр снова станет 0.
    FT_WR_REG8 FT_REG_DLSWAP,FT_DLSWAP_FRAME
    ; Включаем M_SEL (VID_FT812) до FT_DELAY 25 (500 мс), чтобы Slot 1 платы
    ; Tang в VDAC4 не вернулся в Slot 0 по таймеру SWITCH_IDLE_MS (500 мс,
    ; пока M_SEL = 0) и не сбросил этим FT812.
    Video_Setting VID_FT812 | VID_NOGFX
    FT_DELAY 25                     ; 25 прерываний кадра по 20 мс = 0,5 с
    ; Запуск закончен: прерывания больше не нужны, главный цикл сам ждёт
    ; FT812 по регистру REG_DLSWAP.
    di
    INT_Setting 0
    ; Закрываем окно регистров (FMADDR = 0): запись в #0000–#0FFF снова идёт
    ; в ОЗУ. Дальше порты TS-Conf — только командой OUT.
    ; out (c),a выводит A в порт, полный 16-битный адрес которого лежит в BC.
    xor a                           ; xor a — быстрый способ сделать A = 0 (1 байт вместо 2 у ld a,0)
    ld bc,FMADDR
    out (c),a

; -----------------------------------------------------------------------------
; upload — копирует всю графику в RAM_G FT812: VideoPages = 64 страницы по
; 16 КБ (страницы VideoBase..VideoBase+63 = #10–#4F), то есть 1 МБ.
; Каждая страница по очереди включается в окно #C000 (порт PAGE3) и
; передаётся по SPI в FT812.
; Адрес в памяти FT812 24-битный и хранится в A:DE (A — старший байт,
; DE — младшие 16 бит). FT.WriteMem возвращает A:DE, уже увеличенный на
; число переданных байт, поэтому страницы ложатся в RAM_G подряд с адреса 0.
; -----------------------------------------------------------------------------
upload:
    xor a
    ld de,0                         ; A:DE = 0 — начало RAM_G
    ld b,VideoPages                 ; B — счётчик страниц: 64, 63, ..., 1
; Метка с точкой (.next) — локальная: на самом деле она называется
; upload.next, и в других подпрограммах можно снова завести свою .next.
.next:
    push bc                         ; сохранить счётчик: WriteMem портит BC
    push af                         ; сохранить A — старший байт адреса FT812
    ld a,VideoPages+VideoBase
    sub b                           ; страница = 80 - B: при B = 64 это #10, при B = 1 — #4F
    ld bc,PAGE3
    out (c),a                       ; включить эту страницу в окно #C000
    pop af
    ld hl,#c000                     ; откуда: начало окна
    ld bc,#4000                     ; сколько: 16384 байта, вся страница
    call FT.WriteMem                ; в RAM_G по адресу A:DE; A:DE += #4000
    pop bc
    djnz .next                      ; djnz: B = B - 1 и переход, если B не 0

; Инициализация остальных частей игры.
ready:
    call soundInit                  ; sound.asm: найти YM2203, второй AY, General Sound; загрузить сэмплы
    call inputInit                  ; input.asm: очистить буфер клавиатуры PS/2
    call gameInit                   ; game.asm: заставка (mode 0), начальные переменные

; -----------------------------------------------------------------------------
; loop — главный цикл. Один проход — один кадр игры. Порядок шагов описан в
; шапке файла. Регистры между вызовами не хранят ничего важного, кроме DE
; после render: это адрес конца списка отображения в буфере dl.
; -----------------------------------------------------------------------------
loop:
    ; Ждём, пока FT812 переключится на список, переданный в прошлом проходе:
    ; REG_DLSWAP = 2 — ещё не переключился, 0 — переключился. Только после
    ; этого RAM_DL можно переписывать. Так цикл идёт не чаще 59 раз в секунду.
    FT_RD_REG8 FT_REG_DLSWAP
    or a                            ; or a: A не меняется, но флаг Z = 1, если A = 0
    jr nz,loop
    ld hl,hudT0
    call hudStamp                   ; T0 — начало прохода (замер, hud.asm)
    call scan                       ; клавиши и джойстик -> held, pressed, extraPressed
    call update                     ; логика игры
    call skinUpdate                 ; зима и Новый год: подкачка RAM_G (upload.asm)
    call snowUpdate                 ; снегопад зимой (upload.asm, snow.asm)
    ld hl,hudT1
    call hudStamp                   ; T1 — после логики
    call sound                      ; музыка и эффекты
    ld hl,hudT2
    call hudStamp                   ; T2 — после звука
    call render                     ; список отображения в dl; на выходе DE = его конец
    ld hl,hudT3
    call hudStamp                   ; T3 — после render (hudStamp сохраняет DE)
    call schemeDraw                 ; звуковая схема на заставке (дописывает в список)
    call hudDraw                    ; оверлей замера: собрать его кусок, если текст сменился
    ; Длина списка BC = DE - dl. У Z80 нет 16-битного вычитания без заёма,
    ; поэтому сначала or a (сбрасывает флаг переноса C), потом sbc hl,de.
    ld hl,dl
    ex de,hl                        ; HL = конец списка, DE = dl (начало)
    or a
    sbc hl,de                       ; HL = длина в байтах
    ld b,h
    ld c,l                          ; BC = длина
    push bc
    ld a,#05                        ; страница окна #4000, где лежит буфер dl
    ld hl,dl-#4000                  ; смещение буфера в этой странице
    ld de,0                         ; DE = 0 — с начала RAM_DL
    call dlSend                     ; передать список в RAM_DL FT812 через DMA
    pop de                          ; DE = длина списка кадра
    call hudSend                    ; оверлей замера — вслед за ним, если включён (hud.asm)
    call dlTail                     ; хвост со звёздами финала, если пора (upload.asm)
    FT_WR_REG8 FT_REG_DLSWAP,FT_DLSWAP_FRAME   ; показать его с начала следующего кадра
    call hudAccount                 ; замер: T4, максимумы, клавиша D
    jp loop

; -----------------------------------------------------------------------------
; dlSend — записать BC байт из памяти в RAM_DL FT812 с адреса DE через DMA
; TS-Conf (режим RAM -> SPI). DMA сам выдаёт байты в порт SPI один за другим:
; 17 тактов 28 МГц на байт (около 8,5 такта Z80 на 14 МГц), а OTIR в
; FT.WriteDL тратит 21 такт Z80 на байт. Источник DMA задаётся не адресом
; Z80, а страницей памяти и смещением в ней (14 бит).
; Кэш процессора TS-Conf пишет сквозь в память, поэтому DMA читает то, что
; Z80 только что записал.
; Вход:  A = страница источника, HL = смещение в ней (#0000..#3FFF, чётное),
;        DE = смещение в RAM_DL, BC = длина (чётная, до 128 КБ).
; Портит: A, BC, HL, флаги. DE не меняет.
; Передача идёт пакетами: DMANUM + 1 пакетов по DMALEN + 1 слов (2 байта).
; Сначала — полные пакеты по 256 слов (512 байт), потом остаток одним
; пакетом. Адрес источника между пусками DMA продолжается сам.
; -----------------------------------------------------------------------------
dlSend:
    push bc
    push af
    ld a,SPI_FT_CS_ON
    out (SPI_CTRL),a                ; выбрать FT812 на шине SPI
    ld a,#b0                        ; запись (биты 7..6 = 10) по адресу #30xxxx:
    out (SPI_DATA),a                ; RAM_DL = #300000
    ld a,d
    out (SPI_DATA),a
    ld a,e
    out (SPI_DATA),a                ; ещё 16 бит адреса — смещение DE
    ld a,l
    ld bc,DMASADDRL
    out (c),a                       ; источник: младший байт смещения
    ld a,h
    and #3f
    ld b,high DMASADDRH
    out (c),a                       ; биты 13..8 смещения
    pop af
    ld b,high DMASADDRX
    out (c),a                       ; страница
    pop hl
    srl h
    rr l                            ; HL = длина в словах
    ld a,h
    or a
    jr z,.tail                      ; меньше 256 слов — только остаток
    dec a
    ld b,high DMANUM
    out (c),a                       ; пакетов: H
    ld a,#ff
    ld b,high DMALEN
    out (c),a                       ; по 256 слов
    ld a,DMA_RAM_SPI
    ld b,high DMACTR
    out (c),a                       ; пуск
.wait1:
    in a,(c)                        ; DMASTATUS — тот же порт #27AF
    rlca                            ; бит 7 (DMA_WNR) -> флаг C
    jr c,.wait1                     ; 1 — передача ещё идёт
.tail:
    ld a,l
    or a
    jr z,.done
    dec a
    ld b,high DMALEN
    out (c),a                       ; остаток: L слов
    xor a
    ld b,high DMANUM
    out (c),a                       ; одним пакетом
    ld a,DMA_RAM_SPI
    ld b,high DMACTR
    out (c),a
.wait2:
    in a,(c)
    rlca
    jr c,.wait2
.done:
    ld a,SPI_FT_CS_OFF
    out (SPI_CTRL),a                ; конец транзакции
    ret

; Обработчик прерывания кадра: только будит HALT в FT_DELAY во время запуска.
; ei снова разрешает прерывания, reti — возврат из обработчика.
frameIrq:
    ei
    reti
; Список отображения «чёрный экран»:
;   #26000007 — CLEAR(1,1,1): очистить буферы цвета, трафарета (stencil) и
;               меток (tag) — биты 2, 1, 0; цвет очистки после сброса чёрный
;   0         — DISPLAY: конец списка
black: dd #26000007,0
; Буфер списка отображения в памяти Z80: render собирает его здесь с #4200,
; потом список целиком уходит в FT812.
dl equ #4200
; Остальные части игры. Всё это код и данные, которые лежат после #5000.
    include "input.asm"             ; клавиатура PS/2, клавиатура Спектрума, Kempston
    include "game.asm"              ; логика игры, сцены, диалоги, инвентарь
    include "sound.asm"             ; музыка (AY, TurboSound, FM) и эффекты
    include "gs.asm"                ; драйвер General Sound
    include "render.asm"            ; построение списка отображения
    include "hud.asm"               ; оверлей замера и надпись звуковой схемы
CodeEnd:
; display печатает при сборке адрес конца кода (/h — шестнадцатерично).
; assert останавливает сборку, если код залез в #8000, где уже другое окно.
    display "End of code: ",/h,CodeEnd
    assert CodeEnd <= #8000
    savebin "Build/core.bin",#5000,CodeEnd-#5000    ; код: страница #05 с адреса #5000
; Данные окна #8000 (страница #06): карты двух уровней BU2 и куски списков
; отображения, созданные сборкой (Build/video.inc).
    org #8000
maps:
    incbin "../assets/maps/BU2_L0.bin"
    incbin "../assets/maps/BU2_L1.bin"
    include "../Build/video.inc"
DataEnd:
    display "End of data: ",/h,DataEnd
    assert DataEnd <= #c000         ; данные должны уместиться в окно #8000–#BFFF
    savebin "Build/data.bin",#8000,DataEnd-#8000    ; страница #06
; Данные окна #0000 (страница #00) с адреса #0800: мир игры и куски списков
; для интерфейса (тоже создаются сборкой), за ними код противников actors.asm
; и движок квеста logic.asm.
    org #0800
    include "../Build/world.inc"
    include "../Build/video_ui.inc"
    include "actors.asm"            ; противники: код, который не влез в #5000–#7FFF
    include "logic.asm"             ; движок квеста оригинала (огонь, сумка, замены)
    include "window.asm"            ; окно сообщения, как в Unity
    include "upload.asm"            ; подкачка блока R памяти FT812 (наряды)
WorldEnd:
    display "End of world: ",/h,WorldEnd
    assert WorldEnd <= #4000        ; мир должен уместиться в окно #0000–#3FFF
    savebin "Build/world.bin",#0800,WorldEnd-#0800  ; страница #00 с адреса #0800
; Страница SkinCodePage (окно #C000): код и таблицы зимнего и новогоднего
; облика (skin.asm) и их куски списка (Build/video_skin.inc). Собирается в
; свободную страницу виртуальной машины sjasmplus.
    slot 3
    page 200
    org #c000
    include "skin.asm"
    include "../Build/skin.inc"
    include "../Build/video_skin.inc"
SkinCodeEnd:
    display "End of skin page: ",/h,SkinCodeEnd
    assert SkinCodeEnd <= #10000
    assert DungMag1SDL-DungMag1DL == DungRed0SDL-DungRed0DL
    savebin "Build/skin.bin",#c000,SkinCodeEnd-#c000
; Страница SnowPage (окно #C000): снегопад (snow.asm) — код и оглавление
; записи снегопада Build/snow.inc (сама запись — на страницах SnowRec0..).
    slot 3
    page 201
    org #c000
    include "snow.asm"
    include "../Build/snow.inc"
SnowCodeEnd:
    display "End of snow page: ",/h,SnowCodeEnd
    assert SnowCodeEnd <= #10000
    savebin "Build/snow.bin",#c000,SnowCodeEnd-#c000
; Страница FinCodePage (окно #C000): новогодний финал у театра «Молния»
; (finale.asm) и его таблицы Build/finale.inc (tools/finale.py).
    slot 3
    page 202
    org #c000
    include "finale.asm"
    include "../Build/finale.inc"
FinCodeEnd:
    display "End of finale page: ",/h,FinCodeEnd
    assert FinCodeEnd <= #10000
    savebin "Build/fincode.bin",#c000,FinCodeEnd-#c000
; Страница FxPage (окно #C000): эффекты финала — фейерверк, снегопады,
; блёстки (finale_fx.asm) и их таблицы Build/finale_fx.inc (tools/finale_fx.py).
    slot 3
    page 203
    org #c000
    include "finale_fx.asm"
FxCodeEnd:
    display "End of effects page: ",/h,FxCodeEnd
    assert FxCodeEnd <= #10000
    savebin "Build/fx.bin",#c000,FxCodeEnd-#c000
; Страница FinTailPage (окно #C000): хвосты RAM_DL с тайлами финала для
; обоих языков (Build/fintail.inc, tools/finale.py tile_tails); их пишет
; dlTail (upload.asm).
    slot 3
    page 204
    org #c000
    include "../Build/fintail.inc"
    include "../Build/stars.inc"    ; хвост RAM_DL со звёздами финала (tools/finale.py)
FinTailEnd:
    display "End of finale tail page: ",/h,FinTailEnd
    assert FinTailEnd <= #10000
    savebin "Build/fintail.bin",#c000,FinTailEnd-#c000
