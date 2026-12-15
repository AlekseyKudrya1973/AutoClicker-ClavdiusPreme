# Clavdius preme

<img src="claudius.png" align="right" width="110" alt="Значок Clavdius preme">

![Версия 2.11.2](docs/badges/release.svg) ![Windows 10/11](docs/badges/platform.svg) ![Лицензия AGPL-3.0](docs/badges/license.svg) ![193 проверки](docs/badges/tests.svg)

**Скачать:** [ClavdiusPreme.exe](https://github.com/AlekseyKudrya1973/AutoClicker-ClavdiusPreme/releases/download/v2.11.2/ClavdiusPreme.exe) · [контрольная сумма SHA-256](https://github.com/AlekseyKudrya1973/AutoClicker-ClavdiusPreme/releases/download/v2.11.2/SHA256SUMS.txt) · [все выпуски](https://github.com/AlekseyKudrya1973/AutoClicker-ClavdiusPreme/releases)

**Автокликер для Windows.** Нажимает выбранные клавиши через заданные интервалы,
проигрывает записанные макросы, маскируется под человека и работает в трее.

![Главное окно, тёмная тема](screenshots/main-dark.png)

| Светлая тема | Редактор макросов |
|---|---|
| ![Главное окно, светлая тема](screenshots/main-light.png) | ![Редактор макросов](screenshots/editor-dark.png) |

## Что умеет

- **Клавиши по интервалам** — каждая строка со своим интервалом 1–600 секунд
  (подсказка словами: «2 мин 20 сек») и случайным разбросом `±`.
- **Макросы** — запись с клавиатуры (F11 — начало, F12 — конец), редактор с
  виртуальной клавиатурой ISO и русскими подписями, паузы отдельными строками.
- **Своя комбинация у каждой строки** — Ctrl+F1 … Ctrl+F10. Нажатие запускает
  только свою строку, повторное — останавливает. Строки идут одновременно.
- **Тумблер «один раз / по кругу»** — одно срабатывание или повтор с лимитом
  нажатий (0 — бесконечно).
- **«Человечность»** — пауза 1–3 секунды перед стартом, разная длительность
  нажатия, редкие пропуски и сбой ритма, дрожание задержек.
- **Пресеты строк** — разные наборы клавиш под разные задачи, переключаются одним
  щелчком, сохраняются автоматически.
- **Две темы** (светлая и тёмная) и «как в системе», **русский и английский**.
- **Трей и одна копия** — сворачивается в область уведомлений, вторая копия не
  запускается, а разворачивает уже работающую.

## Скачать

Готовая программа — один файл [`ClavdiusPreme.exe`](https://github.com/AlekseyKudrya1973/AutoClicker-ClavdiusPreme/releases/download/v2.11.2/ClavdiusPreme.exe)
(Windows 10/11 x64), ничего устанавливать не нужно. Все выпуски —
[**Releases**](../../releases/latest), контрольная сумма файла —
[`SHA256SUMS.txt`](https://github.com/AlekseyKudrya1973/AutoClicker-ClavdiusPreme/releases/download/v2.11.2/SHA256SUMS.txt).

**Только Windows:** программа пользуется низкоуровневым хуком клавиатуры
(`WH_KEYBOARD_LL`), реестром и треем Windows.

**Про SmartScreen:** файл не подписан сертификатом, поэтому Windows может
показать «Windows защитила ваш компьютер» — «Подробнее» → «Выполнить в любом
случае». Так бывает у любой программы, собранной PyInstaller без платной подписи.

## Как пользоваться

Подробное руководство со всеми кнопками — [ИНСТРУКЦИЯ.md](ИНСТРУКЦИЯ.md).
Самое короткое:

1. Запустить `ClavdiusPreme.exe`.
2. «+ Добавить клавишу / макрос» → выбрать действие и клавишу.
3. Задать интервал, при желании `±` и лимит нажатий.
4. «Старт / стоп» внизу — запускает и останавливает все строки;
   Ctrl+F1…Ctrl+F10 — отдельные строки.

Настройки лежат в `%APPDATA%\AutoKey\settings.json`.

## Собрать самому

Нужен Python 3.12+ и Windows.

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install pyinstaller
python -m PyInstaller --noconfirm --clean --distpath . ClavdiusPreme.spec
```

Готовый `ClavdiusPreme.exe` появится рядом со `auto_key.py`.
Без `claudius.ico` сборка падает — файл нужен и при сборке, и в работе.

Запуск прямо из исходников, без сборки:

```powershell
python auto_key.py
```

Пересобрать иконку из `claudius_source.png`:

```powershell
python make_icon.py
```

## Проверки

193 проверки в 7 файлах (`tests\`), запускаются по одному:

```powershell
python -X utf8 tests\test_autokey.py
python -X utf8 tests\test_presets.py
```

Часть тестов помечена как ожидаемо падающая (`x` в выводе) — это известные
ограничения, а не поломки.

## Файлы

| Файл | Что это |
|---|---|
| `auto_key.py` | главное окно, строки, запуск и остановка |
| `macro_editor.py` | редактор макросов |
| `recorder.py` | запись F11/F12, разбор событий |
| `keyhook.py` | глобальный хук клавиатуры |
| `keyboard_layout.py` | раскладка ISO для редактора |
| `i18n.py`, `help_texts.py` | переводы и справка (ru/en) |
| `make_icon.py`, `claudius_source.png` | сборка иконки |
| `bump_version.py` | поднять версию перед сборкой |
| `tests\` | проверки |
| `ИНСТРУКЦИЯ.md`, `РЕШЕНИЯ.md` | руководство и журнал решений |

## Лицензия

[GNU AGPL-3.0](LICENSE). Программу можно свободно использовать, изучать, менять и
распространять; если изменённая версия предоставляется по сети, её исходники
тоже должны быть открыты.
