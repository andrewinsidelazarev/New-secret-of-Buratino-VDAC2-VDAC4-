НОВАЯ ТАЙНА БУРАТИНО, версия 1.1
Порт для ZX Evolution с конфигурацией TS-Conf и видеокартой на FT812
(VDAC2 или VDAC4 в режиме Slot 1). Файл игры: Buratino_VDAC2_4.spg
Оригинал игры (Copper Feet):
https://copperfeetgames.itch.io/the-new-secret-of-pinocchio
Музыка - xDeviruchi, набор 8-Bit Fantasy & Adventure Music Pack:
https://xdeviruchi.itch.io/8-bit-fantasy-adventure-music-pack

ЧТО В АРХИВЕ И КАК ЗАПУСТИТЬ

  Buratino_VDAC2_4.spg   игра целиком: код, графика, музыка, тексты
  readme.txt             это описание
  LICENSE                лицензия (MIT)

Распакуйте Buratino_VDAC2_4.spg в любую папку на карте SD и запустите его
из Wild Commander или другого загрузчика SPG. Больше ничего скачивать
не нужно. Старый файл игры замените новым: сохранений на карте нет.


ЧТО НОВОГО В 1.1

  - Исправлена графика, которая на некоторых платах иногда ломалась при
    запуске: заставка сжималась в полоску, вместо сцены были голубое поле
    и куски чужих картинок. Игра не задавала FT812 старшие биты длины
    строки картинки, и чип брал те, что остались в нём раньше.
  - TurboSound FM: перед записью в YM2203 игра ждёт, пока чип
    освободится. Раньше на реальной плате часть записей терялась, и
    тембры могли меняться от запуска к запуску.
  - Финал: поздравление с Новым годом держится на экране не меньше
    10 секунд игры с подарками.


КЛАВИАТУРА
Работают и клавиатура PS/2, и клавиатура Спектрума.

  Вверх ................ стрелка вверх, Q, 7, цифра 8 на цифровом блоке
  Вниз ................. стрелка вниз,  A, 6, цифра 2 на цифровом блоке
  Влево ................ стрелка влево, O, 5, цифра 4 на цифровом блоке
  Вправо ............... стрелка вправо, P, 8, цифра 6 на цифровом блоке

  Действие, начать,      Пробел, Enter, 0
  следующая страница

  Быстрый ход            Alt или левый Shift на PS/2;
  (держать)              Symbol Shift или один Caps Shift на Спектруме
                         (Caps Shift вместе с цифрами 5-8 даёт стрелки,
                         а не быстрый ход)

  Инвентарь, назад,      I или Esc
  пропуск текста,
  авторы на заставке

  Сохранить ............ S
  Загрузить ............ L   (сохранение живёт в памяти до перезапуска)

  Музыка ............... M   выключить и включить; эффекты продолжают
                             звучать, музыка включается с начала трека

  Замер ................ D   включить и выключить строку замера времени
                             в левом верхнем углу


ДЖОЙСТИК KEMPSTON (порт #1F)

  Направления .......... ходьба, лестницы, выбор в меню
  Огонь (бит 4) ........ действие, начать, следующая страница
  Кнопка 2 (бит 5) ..... быстрый ход, пока нажата
  Кнопка 3 (бит 6) ..... инвентарь, назад, пропуск текста,
                         авторы на заставке
  Start (бит 7) ........ начать игру на заставке

Курсорный джойстик (Protek, AGF) тоже работает: это клавиши 5, 6, 7, 8
и 0. Джойстик Sinclair не поддерживается.


КАК ИГРАТЬ

Заставка. Через две секунды появляется выбор языка, по умолчанию
русский. Влево и вправо сразу меняют язык (русский или английский),
огонь запускает вступление. I, Esc или кнопка 3 открывают страницы
авторов; огонь листает их и возвращает на заставку.

Вступление. Пять страниц, огонь листает. В конце выберите «Игра»
кнопкой вниз и нажмите огонь. Чтобы сразу перейти к театру, нажмите
I, Esc или кнопку 3.

Игра. В начале герой стоит в половине клетки слева от двери: сделайте
короткий шаг вправо и нажмите вверх, чтобы войти. Обычный шаг - 4 клетки
в секунду, быстрый ход вдвое быстрее. Рядом с предметом или человеком
огонь выполняет действие. Если поблизости действия нет, огонь открывает
выбор предмета с вариантом «Ничего»; направления показывают вещи.

Инвентарь. Влево и вправо выбирают предмет, огонь или кнопка 3
возвращают в игру.

Финал. Год в поздравлении берётся из часов ZX Evolution, как в
оригинале: с августа поздравляют со следующим годом. Если часы не
установлены, будет 2027. Огонь закрывает поздравление, и начинается
праздник у ёлки. Буратино ходит сам, влево и вправо разворачивают
его. Ловите подарки, за каждый начисляются очки. Череп, паук или
скелет обнуляют счёт, пропущенный подарок тоже. Наверху слева счёт,
справа рекорд. С 12 800 очков начинается фейерверк, с 64 000 и
128 000 — снегопад. I, Esc или кнопка 3 возвращают на заставку.


ЗВУК
Звуковые карты игра находит сама при запуске.

  Что найдено                          Музыка      Эффекты
  ZX-MultiSound или TurboSound FM      FM          General Sound
  вместе с General Sound
  General Sound без YM2203             AY          General Sound
  TurboSound FM без General Sound      FM          SSG-часть YM2203
  TurboSound (два AY)                  два AY      канал C второго AY
  один AY, без TurboSound              один AY     канал C этого AY

На одном AY музыка играет в три голоса; ударные и эффекты занимают
канал C и на это время заглушают его голос.

На заставке в правом верхнем углу написано, что найдено: TSFM (два
YM2203), TS (TurboSound, два AY) или AY (один AY), и +GS, если есть
General Sound, например TSFM+GS.

Клавиша D показывает в конце первой строки замера четыре буквы: на чём
играет музыка (FM, AY или A1 - один AY) и на чём эффекты (GS, AY или
A1), например FMGS или A1A1.


СТРОКА ЗАМЕРА (клавиша D)
Раз в 59 обновлений экрана: UPS - сколько проходов главного цикла
успело пройти (при полной скорости 59), UPD - опрос и логика, SND - звук,
REN - сборка изображения, DL - его передача, ALL - весь проход; время
в миллисекундах, на одно обновление экрана приходится 16,9 мс.


------------------------------------------------------------------------

BURATINO: NEW SECRET, version 1.1
A port for the ZX Evolution with the TS-Conf configuration and an FT812
video card (VDAC2, or VDAC4 in Slot 1 mode). Game file: Buratino_VDAC2_4.spg
Original game (Copper Feet):
https://copperfeetgames.itch.io/the-new-secret-of-pinocchio
Music by xDeviruchi, 8-Bit Fantasy & Adventure Music Pack:
https://xdeviruchi.itch.io/8-bit-fantasy-adventure-music-pack

WHAT IS IN THE ARCHIVE AND HOW TO START

  Buratino_VDAC2_4.spg   the whole game: code, graphics, music, texts
  readme.txt             this file
  LICENSE                the licence (MIT)

Unpack Buratino_VDAC2_4.spg to any folder on the SD card and start it from
Wild Commander or another SPG loader. Nothing else has to be downloaded.
Replace the old game file with the new one: no saves are kept on the card.


WHAT IS NEW IN 1.1

  - Fixed graphics that were sometimes broken from the start on some
    boards: the title squeezed into a strip, a cyan field and pieces of
    other pictures instead of the scene. The game did not set the high
    bits of the bitmap line length in the FT812, so the chip used the ones
    left in it from before.
  - TurboSound FM: the game waits until the YM2203 is ready before each
    write. On a real board some writes used to be lost, and the timbres
    could change from start to start.
  - Finale: the New Year greeting stays on the screen for at least
    10 seconds of the gift game.


KEYBOARD (PS/2 and the Spectrum keyboard)

  Up ................... arrow up,    Q, 7, keypad 8
  Down ................. arrow down,  A, 6, keypad 2
  Left ................. arrow left,  O, 5, keypad 4
  Right ................ arrow right, P, 8, keypad 6
  Action, start,         Space, Enter, 0
  next page
  Run (hold) ........... Alt or left Shift on PS/2; Symbol Shift, or
                         Caps Shift alone, on the Spectrum keyboard
  Inventory, back,       I or Esc
  skip text, credits
  Save / Load .......... S / L (kept in memory until the next start)
  Music ................ M, off and on; the effects keep playing
  Timing line .......... D


KEMPSTON JOYSTICK (port #1F)

  Directions ........... walk, stairs, menus
  Fire (bit 4) ......... action, start, next page
  Button 2 (bit 5) ..... run while held
  Button 3 (bit 6) ..... inventory, back, skip text, credits
  Start (bit 7) ........ start the game on the title screen

A cursor joystick (Protek, AGF: keys 5, 6, 7, 8 and 0) works too.
Sinclair joysticks are not supported.


HOW TO PLAY

Title: after two seconds a language choice appears (Russian by
default); left and right switch it, fire starts the prologue. I, Esc or
button 3 show the credits. Prologue: five pages, fire turns them; at the
end choose "Game" with down and press fire, or press I, Esc or button 3
to go straight to the theatre. In the game the hero starts half a tile
left of the door: step right and press up to go in. Fire acts on what is
near; with nothing near it opens the item choice ("None"). In the
inventory left and right choose an item, fire or button 3 return.
Finale: fire closes the congratulations and the party by the tree
begins. Buratino walks by himself; left and right turn him. Catch the
gifts for points; a skull, a spider or a skeleton, or a missed gift,
resets the score. Score top left, record top right. I, Esc or button 3
return to the title.


SOUND
The game finds the sound cards by itself: FM music on a ZX-MultiSound or
TurboSound FM, two AY on a TurboSound, three voices on a single AY;
effects on General Sound if there is one. Key D shows what it found,
e.g. FMGS (music FM, effects GS) or A1A1 (one AY).
The title screen shows the scheme found in its top right corner: TSFM,
TS (TurboSound, two AY) or AY (one AY), with +GS for General Sound.
