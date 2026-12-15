"""Текст справки Clavdius preme — русский и английский.

Формат: список (kind, text), где kind:
  title — крупный заголовок
  sub   — подзаголовок
  head  — раздел
  body  — обычный текст
  list  — маркированный пункт
  space — пустая строка
  about_title   — название в «О программе»
  about_version — версия
"""

HELP_RU = [
    ("title", "Clavdius preme"),
    ("sub", "Имитатор нажатий клавиш"),
    ("space", ""),
    ("body",
     "Программа нажимает выбранные вами клавиши через заданный интервал времени. "
     "Работает в фоне: можно свернуть окно и заниматься своими делами."),
    ("space", ""),
    ("head", "Как пользоваться"),
    ("space", ""),
    ("body",
     "1. Нажмите кнопку «Нажмите клавишу…» — она станет «Жду…». "
     "Теперь нажмите на клавиатуре нужную клавишу. Она запишется."),
    ("space", ""),
    ("body",
     "2. Введите интервал в секундах — от 1 до 600 (10 минут). "
     "Справа сразу появится подсказка по-человечески: например, "
     "«2 мин 20 сек»."),
    ("space", ""),
    ("body",
     "3. Поле «±» — случайность. 0 значит «строго одинаковый интервал». "
     "Если поставить 5, интервал будет случайно отличаться на ±5 секунд. "
     "Это нужно, чтобы нажатия не выглядели машинными."),
    ("space", ""),
    ("body",
     "4. Кнопка «+ Добавить клавишу» добавляет ещё одну строку. "
     "Все клавиши работают одновременно, каждая со своим интервалом."),
    ("space", ""),
    ("head", "Какие клавиши можно использовать"),
    ("space", ""),
    ("body", "Поддерживаются почти все клавиши клавиатуры:"),
    ("space", ""),
    ("list", "буквы A–Z и цифры 0–9 (верхний ряд);"),
    ("list", "функциональные клавиши F1–F24;"),
    ("list", "стрелки ← ↑ → ↓;"),
    ("list", "Page Up, Page Down, Home, End;"),
    ("list", "Insert, Delete, Backspace, Tab, Enter, Esc, Пробел;"),
    ("list", "знаки препинания: ; = , - . / [ ] \\ ' `;"),
    ("list", "цифровая клавиатура (Numpad): 0–9, * + - . /;"),
    ("list", "PrintScreen, Num Lock, Scroll Lock, Pause;"),
    ("list", "громкость: Mute, Громкость −, Громкость +;"),
    ("list", "Win, Меню (правая клавиша мыши на клавиатуре)."),
    ("space", ""),
    ("head", "Что выбрать нельзя"),
    ("space", ""),
    ("body",
     "Некоторые клавиши недоступны — это ограничение Windows, "
     "а не программы:"),
    ("space", ""),
    ("list",
     "Shift, Ctrl, Alt — это модификаторы. Они используются только "
     "в комбинациях запуска строк (Ctrl+F1…Ctrl+F10), но не как основная клавиша."),
    ("list",
     "Numpad Enter — в Windows это та же клавиша, что обычный Enter. "
     "Программа не может их различить и будет нажимать обычный Enter."),
    ("list",
     "Левый и правый Shift — для системы это одна клавиша."),
    ("space", ""),
    ("body",
     "Как назначить клавишу: нажмите кнопку «Нажмите клавишу…» "
     "и нажмите нужную клавишу на клавиатуре."),
    ("space", ""),
    ("head", "Запуск и остановка"),
    ("space", ""),
    ("body",
     "У каждой строки своя комбинация — от Ctrl+F1 до Ctrl+F10. Нажали её — "
     "строка пошла, нажали ещё раз — встала. Комбинации работают из любой "
     "программы, даже если окно Clavdius preme свёрнуто, и строки не мешают "
     "друг другу: можно запустить сразу несколько."),
    ("space", ""),
    ("body",
     "Назначить комбинацию: нажмите кнопку в конце строки (на ней прочерк, "
     "пока комбинации нет), затем нажмите Ctrl+F1…Ctrl+F10. Одна комбинация — "
     "одна строка: если она уже занята, перейдёт новой строке."),
    ("space", ""),
    ("body",
     "Кнопка «Старт / стоп» запускает и останавливает все строки сразу. "
     "Во время записи макроса комбинации не срабатывают."),
    ("space", ""),
    ("head", "Один раз или по кругу"),
    ("space", ""),
    ("body",
     "В конце каждой строки есть переключатель. Выключен — строка сработает "
     "один раз (одно нажатие или один проход макроса) и встанет. Включён — "
     "нажатия повторяются по кругу, пока не остановишь комбинацией или пока "
     "не кончится число в поле «нажатий» («циклов»); 0 — бесконечно."),
    ("space", ""),
    ("head", "Пресеты строк"),
    ("space", ""),
    ("body",
     "Если наборов строк несколько, сохраните их как пресеты: внизу окна кнопка "
     "«Пресет: …» открывает меню. «Сохранить как…» спросит название и запомнит "
     "текущие строки, «Удалить» уберёт текущий набор (последний удалить нельзя)."),
    ("space", ""),
    ("body",
     "Переключение сразу заменяет строки выбранного пресета, а текущий набор "
     "сохраняется сам. Пока строки работают, переключение запрещено — сначала "
     "остановите их кнопкой «Старт / стоп»."),
    ("space", ""),
    ("body",
     "Макросы общие для всех пресетов: пресет — это набор строк панели со своими "
     "комбинациями и переключателями. Строки сохраняются сами при выходе "
     "и при сворачивании в трей; кнопка «Сохранить» нужна для записи сразу."),
    ("space", ""),
    ("head", "Запись макроса: F11 и F12"),
    ("space", ""),
    ("body",
     "Откройте «Редактор макросов» и нажмите кнопку «● Запись» внизу слева. "
     "Программа ждёт F11: переключитесь в свою программу или игру и нажмите "
     "F11 — запись пошла. Нажимайте клавиши как обычно: программа запоминает "
     "каждое нажатие и отпускание и паузы между ними (до 10 минут). Можно "
     "держать одну клавишу и жать другие — так и проиграется."),
    ("space", ""),
    ("body",
     "F12 — закончить запись. Записанное допишется в конец открытого "
     "редактора, окно редактора всплывёт: паузы можно поправить, затем OK "
     "и название. Закончить можно и кнопкой «■ Стоп» в редакторе."),
    ("space", ""),
    ("list", "Без кнопки «● Запись» программа F11 и F12 не трогает: в браузере "
             "F11 разворачивает окно, как обычно."),
    ("list", "Пока программа ждёт F11, повторный щелчок по кнопке отменяет ожидание."),
    ("list", "Закрыли редактор во время ожидания или записи — всё сбрасывается."),
    ("list", "Мышь не записывается — только клавиатура."),
    ("list", "Пока идёт проигрывание, F11 запись не начинает."),
    ("space", ""),
    ("head", "Автозагрузка"),
    ("space", ""),
    ("body",
     "«Запускать вместе с Windows» — программа запустится сама при входе "
     "в Windows (права администратора не нужны). «Запускать свёрнутым в трей» — "
     "при запуске окно сразу уходит в трей, открыть — двойной клик по значку. "
     "Если файл программы перенесли в другую папку, запустите его один раз "
     "вручную — автозагрузка запомнит новое место."),
    ("space", ""),
    ("head", "Человечность"),
    ("space", ""),
    ("body",
     "Галочка «Человечность» делает нажатия похожими на работу "
     "живого человека. Это маскировка: программа не выглядит роботом. "
     "Работает так:"),
    ("space", ""),
    ("list", "пауза 1–3 секунды перед первым нажатием;"),
    ("list", "клавиша удерживается 50–150 миллисекунд (как живая рука);"),
    ("list", "примерно каждое 50-е нажатие пропускается — человек ошибается;"),
    ("list", "иногда ритм резко сбивается (в 2 раза чаще или реже);"),
    ("list", "мелкое дрожание в несколько миллисекунд."),
    ("space", ""),
    ("body",
     "Если галочку снять, программа будет нажимать строго по расписанию, "
     "без отклонений. Галочка включена по умолчанию."),
    ("space", ""),
    ("head", "Тёмная и светлая тема"),
    ("space", ""),
    ("body", "Переключатель вверху справа:"),
    ("space", ""),
    ("list", "Светлая — белый фон."),
    ("list", "Тёмная — чёрный фон с оранжевыми элементами."),
    ("list", "Как в системе — подстраивается под тему Windows."),
    ("space", ""),
    ("body", "Выбранная тема запоминается."),
    ("space", ""),
    ("head", "Сворачивание в трей"),
    ("space", ""),
    ("body",
     "Нажмите крестик — окно свернётся в область уведомлений "
     "(правый нижний угол, рядом с часами). Двойной клик по иконке вернёт окно. "
     "Программа при этом продолжает работать. Правый клик по иконке — меню: "
     "Развернуть / Старт / Стоп / Закрыть."),
    ("space", ""),
    ("head", "Несколько копий"),
    ("space", ""),
    ("body",
     "Программу нельзя запустить дважды. При повторном запуске "
     "откроется уже работающее окно."),
    ("space", ""),
    ("head", "Версия и информация о компьютере"),
    ("space", ""),
    ("body",
     "Внизу окна мелким серым текстом показаны данные о компьютере: "
     "процессор, память, видеокарта, материнская плата и версия Windows. "
     "Эти сведения собираются один раз при запуске."),
    ("space", ""),
    ("head", "О программе"),
    ("space", ""),
    ("about_title", "Clavdius preme"),
    ("about_version", "Версия"),
    ("space", ""),
    ("body",
     "Имитатор нажатий клавиш с настраиваемым интервалом "
     "и случайностью. Работает в фоне, не мешает другим программам."),
    ("space", ""),
    ("body", "Автор: Алексей Кудря"),
    ("body", "Соавтор: Илья Белых"),
    ("space", ""),
    ("head", "Благодарность"),
    ("space", ""),
    ("body",
     "Если вам понравилась программа и вы хотите отблагодарить автора, "
     "то вы можете это сделать через QR на Boosty или Сбер."),
    ("qr", ""),
]

HELP_EN = [
    ("title", "Clavdius preme"),
    ("sub", "Keyboard press emulator"),
    ("space", ""),
    ("body",
     "The program presses the keys you choose at a set interval. "
     "It runs in the background: you can minimize the window and keep "
     "working on other things."),
    ("space", ""),
    ("head", "How to use"),
    ("space", ""),
    ("body",
     "1. Click the «Press a key…» button — it becomes «Waiting…». "
     "Now press the key you need on your keyboard. It will be recorded."),
    ("space", ""),
    ("body",
     "2. Enter the interval in seconds — from 1 to 600 (10 minutes). "
     "A human-readable hint appears right next to it: for example, "
     "«2 min 20 sec»."),
    ("space", ""),
    ("body",
     "3. The «±» field sets randomness. 0 means «strictly the same interval». "
     "Set it to 5 and the interval will randomly vary by ±5 seconds. "
     "This makes the presses look less machine-like."),
    ("space", ""),
    ("body",
     "4. The «+ Add key» button adds another row. "
     "All keys work simultaneously, each with its own interval."),
    ("space", ""),
    ("head", "Which keys can be used"),
    ("space", ""),
    ("body", "Almost all keyboard keys are supported:"),
    ("space", ""),
    ("list", "letters A–Z and digits 0–9 (top row);"),
    ("list", "function keys F1–F24;"),
    ("list", "arrow keys ← ↑ → ↓;"),
    ("list", "Page Up, Page Down, Home, End;"),
    ("list", "Insert, Delete, Backspace, Tab, Enter, Esc, Space;"),
    ("list", "punctuation: ; = , - . / [ ] \\ ' `;"),
    ("list", "numeric keypad (Numpad): 0–9, * + - . /;"),
    ("list", "PrintScreen, Num Lock, Scroll Lock, Pause;"),
    ("list", "volume: Mute, Volume −, Volume +;"),
    ("list", "Win, Menu (the context-menu key)."),
    ("space", ""),
    ("head", "What cannot be selected"),
    ("space", ""),
    ("body",
     "Some keys are unavailable — this is a Windows limitation, "
     "not a program limitation:"),
    ("space", ""),
    ("list",
     "Shift, Ctrl, Alt — these are modifiers. They are used only in the row "
     "hotkeys (Ctrl+F1…Ctrl+F10), not as the main key."),
    ("list",
     "Numpad Enter — in Windows this is the same key as the regular Enter. "
     "The program cannot tell them apart and will press the regular Enter."),
    ("list",
     "Left and right Shift — the system treats them as one key."),
    ("space", ""),
    ("body",
     "To assign a key: click the «Press a key…» button and press the key "
     "you want on your keyboard."),
    ("space", ""),
    ("head", "Start and stop"),
    ("space", ""),
    ("body",
     "Every row has its own hotkey — Ctrl+F1 to Ctrl+F10. Press it and the row "
     "runs; press it again and it stops. The hotkeys work from any program, "
     "even if Clavdius preme is minimized, and rows do not get in each other's "
     "way: several can run at once."),
    ("space", ""),
    ("body",
     "To assign a hotkey: click the button at the end of the row (it shows a "
     "dash until a hotkey is set), then press Ctrl+F1…Ctrl+F10. One hotkey "
     "belongs to one row: if it is already taken, it moves to the new row."),
    ("space", ""),
    ("body",
     "The «Start / Stop» button starts and stops all rows at once. Hotkeys do "
     "not fire while a macro is being recorded."),
    ("space", ""),
    ("head", "Once or in a loop"),
    ("space", ""),
    ("body",
     "Each row ends with a switch. Off — the row fires once (one key press or "
     "one macro pass) and stops. On — presses repeat in a loop until you stop "
     "it with the hotkey or until the number in «presses» («cycles») runs out; "
     "0 means endless."),
    ("space", ""),
    ("head", "Row presets"),
    ("space", ""),
    ("body",
     "If you need several sets of rows, save them as presets: the «Preset: …» "
     "button at the bottom opens a menu. «Save as…» asks for a name and remembers "
     "the current rows; «Delete» removes the current set (the last one cannot be "
     "deleted)."),
    ("space", ""),
    ("body",
     "Switching instantly replaces the rows with the chosen preset, and the current "
     "set is saved automatically. While rows are running, switching is disabled — "
     "stop them with «Start / Stop» first."),
    ("space", ""),
    ("body",
     "Macros are shared by all presets: a preset is only a set of panel rows with "
     "their hotkeys and switches. Rows are saved automatically on exit and when "
     "minimizing to tray; the «Save» button writes everything immediately."),
    ("space", ""),
    ("head", "Recording a macro: F11 and F12"),
    ("space", ""),
    ("body",
     "Open the «Macro editor» and press «● Record» at the bottom left. The "
     "program waits for F11: switch to your program or game and press F11 — "
     "recording starts. Press keys as usual: the program remembers every press "
     "and release and the pauses between them (up to 10 minutes). You can hold "
     "one key while pressing others — it plays back the same way."),
    ("space", ""),
    ("body",
     "F12 finishes recording. The recording is appended to the open editor and "
     "the editor pops up: adjust the pauses if needed, then OK and a name. "
     "The «■ Stop» button in the editor finishes recording too."),
    ("space", ""),
    ("list", "Without «● Record» the program leaves F11 and F12 alone: a browser "
             "goes full screen on F11 as usual."),
    ("list", "While the program waits for F11, clicking the button again cancels waiting."),
    ("list", "Closing the editor while waiting or recording discards everything."),
    ("list", "The mouse is not recorded — keyboard only."),
    ("list", "While a macro is playing, F11 does not start recording."),
    ("space", ""),
    ("head", "Startup"),
    ("space", ""),
    ("body",
     "«Start with Windows» — the program starts by itself when you sign in "
     "to Windows (no administrator rights needed). «Start minimized to tray» — "
     "on start the window goes straight to the tray; double-click the icon to "
     "open it. If you move the program file to another folder, run it once by "
     "hand — startup will remember the new place."),
    ("space", ""),
    ("head", "Human-like mode"),
    ("space", ""),
    ("body",
     "The «Human-like» checkbox makes the presses resemble those of a real "
     "person. It is a disguise: the program does not look like a robot. "
     "It works like this:"),
    ("space", ""),
    ("list", "a 1–3 second pause before the first press;"),
    ("list", "each key is held for 50–150 milliseconds (like a real hand);"),
    ("list", "about every 50th press is skipped — people make mistakes;"),
    ("list", "the rhythm sometimes changes sharply (twice faster or slower);"),
    ("list", "tiny jitter of a few milliseconds."),
    ("space", ""),
    ("body",
     "Clear the checkbox and the program will press strictly by schedule, "
     "without deviations. The checkbox is on by default."),
    ("space", ""),
    ("head", "Light and dark theme"),
    ("space", ""),
    ("body", "The switcher is at the top right:"),
    ("space", ""),
    ("list", "Light — white background."),
    ("list", "Dark — black background with orange elements."),
    ("list", "System — follows the Windows theme."),
    ("space", ""),
    ("body", "The selected theme is remembered."),
    ("space", ""),
    ("head", "Minimizing to tray"),
    ("space", ""),
    ("body",
     "Click the close button — the window is hidden to the notification area "
     "(bottom right corner, next to the clock). Double-click the icon to bring "
     "the window back. The program keeps running. Right-click the icon for the "
     "menu: Show / Start / Stop / Quit."),
    ("space", ""),
    ("head", "A single copy"),
    ("space", ""),
    ("body",
     "The program cannot be started twice. If you start it again, "
     "the already running window is shown."),
    ("space", ""),
    ("head", "Version and computer information"),
    ("space", ""),
    ("body",
     "At the bottom of the window, small grey text shows information about "
     "the computer: processor, memory, graphics card, motherboard and the "
     "Windows version. This data is collected once at startup."),
    ("space", ""),
    ("head", "About"),
    ("space", ""),
    ("about_title", "Clavdius preme"),
    ("about_version", "Version"),
    ("space", ""),
    ("body",
     "Keyboard press emulator with a configurable interval and randomness. "
     "Runs in the background and does not interfere with other programs."),
    ("space", ""),
    ("body", "Author: Alexey Kudrya"),
    ("body", "Co-author: Ilya Belykh"),
    ("space", ""),
    ("head", "Thanks"),
    ("space", ""),
    ("body",
     "If you like the program and want to thank the author, you can do it "
     "through the QR codes for Boosty or Sber."),
    ("qr", ""),
]
