"""Clavdius preme — имитация нажатий клавиш по циклу.

Возможности:
  - список пар «клавиша + интервал + рандом (1–600 сек)»;
  - интервал показывается словами («2 мин 20 сек»);
  - рандом: интервал ± случайно от 0 до N секунд (0 = без рандома);
  - настраиваемая комбинация старт/стоп (по умолчанию Ctrl+F10);
  - светлая / тёмная тема (сохраняется);
  - сворачивание в трей (иконка в области уведомлений).

Сборка:
  pyinstaller --onefile --windowed --name AutoKey auto_key.py
"""

import ctypes
import ctypes.wintypes as wintypes
import json
import os
import platform
import random
import sys
import threading
import time

try:
    import macro_editor
    HAS_MACRO_EDITOR = True
except ImportError:
    HAS_MACRO_EDITOR = False

try:
    import keyhook
    import recorder
    HAS_RECORDER = True
except ImportError:
    HAS_RECORDER = False

import queue
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog

try:
    import pystray
    from PIL import Image as PILImage
    HAS_TRAY = True
except ImportError:
    HAS_TRAY = False

# Локализация — относительные импорты в onefile-EXE работают через sys.path
try:
    import i18n
    import help_texts
    HAS_I18N = True
except ImportError:
    i18n = None
    help_texts = None
    HAS_I18N = False

# ================================================================ Версия
# Меняется ТОЛЬКО когда Алекс принял изменение.
# Формат: 1.0.3 → 1.0.4 (патч), 1.0.99 → 1.1.0 (минор), 1.9.99 → 2.0.0 (мажор).
VERSION = "2.11.2"
VERSION_DATE = "15 декабря 2026"

# ================================================================ Константы
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_SCANCODE = 0x0008

MAPVK_VK_TO_VSC = 0
WM_APP = 0x8000

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_LMENU = 0xA4
VK_RMENU = 0xA5
VK_LWIN = 0x5B
VK_RWIN = 0x5C

# Клавиши, которым при нажатии скан-кодом нужен флаг KEYEVENTF_EXTENDEDKEY
# (префикс E0). Список — по документации Windows «Extended-key flag».
# ⚠️ Обычный Enter (0x0D) — НЕ расширенный (расширенный — Enter цифрового блока).
# ⚠️ Numpad * + - . — НЕ расширенные: с флагом Numpad . становится Delete,
#    а Numpad * — PrintScreen (у них общие скан-коды).
EXTENDED_KEYS = {
    0x21, 0x22, 0x23, 0x24,                          # Page Up/Down, End, Home
    0x25, 0x26, 0x27, 0x28,                          # стрелки
    0x2C,                                            # PrintScreen
    0x2D, 0x2E,                                      # Insert, Delete
    0x5B, 0x5C, 0x5D,                                # Win, RWin, Menu
    0x6F,                                            # Numpad /
    0x90,                                            # Num Lock
    0xA3, 0xA5,                                      # правые Ctrl и Alt
}

# Скан-коды, которые MapVirtualKey отдаёт не те, что шлёт клавиатура.
SCAN_OVERRIDES = {
    0x2C: 0x37,    # PrintScreen — E0 37 (MapVirtualKey даёт 0x54 = Alt+SysRq)
}

IGNORED_KEYS = {VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN, VK_RWIN,
                VK_LSHIFT, VK_RSHIFT, VK_LCONTROL, VK_RCONTROL,
                VK_LMENU, VK_RMENU}

# F11 / F12 — запись макроса; для старт/стоп их назначать нельзя
RESERVED_KEYS = {0x7A, 0x7B}

user32 = ctypes.windll.user32
shell32 = ctypes.windll.shell32

SETTINGS_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "AutoKey")
SETTINGS_PATH = os.path.join(SETTINGS_DIR, "settings.json")

MUTEX_NAME = "Local\\ClavdiusPremeInstance"
ERROR_ALREADY_EXISTS = 183
WINDOW_TITLE = "Clavdius preme"


def _resource_path(name):
    """Путь к ресурсу: в onefile-EXE — из временной папки распаковки."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


ICON_FILE = _resource_path("claudius.ico")


# ================================================================ Автозагрузка
# Ключ «Run» текущего пользователя: права администратора не нужны, программа
# видна в Диспетчере задач → «Автозагрузка» (решение 11.12.2026)
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "ClavdiusPreme"


def autostart_command():
    """Строка запуска этой копии программы: путь к exe; без exe (запуск из
    исходников) — pythonw.exe и путь к auto_key.py."""
    if getattr(sys, "frozen", False):
        return '"%s"' % os.path.abspath(sys.executable)
    python = os.path.abspath(sys.executable)
    windowless = os.path.join(os.path.dirname(python), "pythonw.exe")
    if os.path.exists(windowless):
        python = windowless
    return '"%s" "%s"' % (python, os.path.abspath(__file__))


def autostart_get():
    """Что записано в автозагрузке под нашим именем; None — ничего (или
    реестр не читается)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_READ) as key:
            value, kind = winreg.QueryValueEx(key, RUN_VALUE)
        if kind not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
            return None
        return value if isinstance(value, str) and value.strip() else None
    except OSError:
        return None


def autostart_set(on):
    """Включить (записать строку запуска этой копии) или выключить
    автозагрузку. True — получилось."""
    try:
        import winreg
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                                winreg.KEY_SET_VALUE) as key:
            if on:
                winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ,
                                  autostart_command())
            else:
                try:
                    winreg.DeleteValue(key, RUN_VALUE)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


def autostart_refresh():
    """Автозагрузка включена, но указывает не на эту копию (exe перенесли) —
    переписать путь (решение 11.12: путь обновляется при каждом запуске).
    True — автозагрузка включена (после обновления), False — выключена,
    None — включена, но путь обновить не удалось (запись в реестр отказана):
    из автозагрузки запустится старое место программы."""
    current = autostart_get()
    if current is None:
        return False
    if current != autostart_command() and not autostart_set(True):
        return None
    return True

kernel32 = ctypes.windll.kernel32
_mutex_handle = None


def create_single_instance():
    """Создаёт мьютекс. Возвращает True, если это ПЕРВАЯ копия.

    При повторном запуске находит окно уже работающей программы,
    показывает его и возвращает False — новая копия не нужна.
    """
    global _mutex_handle
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, ctypes.c_bool,
                                       ctypes.c_wchar_p)
    # Сбрасываем ошибку, чтобы точно знать результат ЭТОГО вызова
    kernel32.SetLastError(0)
    _mutex_handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    # ctypes.windll загружает DLL без use_last_error, поэтому
    # читаем потоковую ошибку Windows напрямую.
    error = kernel32.GetLastError()
    # NULL (например, «нет доступа» — мьютекс держит копия под другими
    # правами) — считаем, что программа уже запущена
    already = (not _mutex_handle) or error == ERROR_ALREADY_EXISTS

    if not already:
        return True

    # Вторая копия — показать уже открытое окно
    hwnd = user32.FindWindowW(None, WINDOW_TITLE)
    if hwnd:
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)          # SW_RESTORE
        user32.ShowWindow(hwnd, 5)              # SW_SHOW
        user32.SetForegroundWindow(hwnd)
        user32.BringWindowToTop(hwnd)
    return False

# ================================================================ Структуры INPUT
class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG), ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class INPUT_UNION(ctypes.Union):
    # ВАЖНО: все три — иначе размер INPUT будет 32 вместо 40, и SendInput вернёт 0.
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", INPUT_UNION)]


# ================================================================ Ввод клавиш
def key_flags(vk_code, scan=None, ext=None):
    """Скан-код и флаги для клавиши: (scan, flags).

    scan / ext — из записи макроса (как прислала клавиатура); если их нет —
    вычисляются по коду клавиши. scan == 0 (медиа-клавиши: громкость и т.п.) —
    нажимаем по коду клавиши, без скан-кода.
    """
    if scan is None:                    # не записан — вычислить по коду клавиши
        scan = SCAN_OVERRIDES.get(vk_code) or user32.MapVirtualKeyW(vk_code, MAPVK_VK_TO_VSC)
    if ext is None:
        ext = vk_code in EXTENDED_KEYS
    if not scan:
        flags = KEYEVENTF_EXTENDEDKEY if ext else 0
        return 0, flags
    flags = KEYEVENTF_SCANCODE
    if ext:
        flags |= KEYEVENTF_EXTENDEDKEY
    return scan, flags


def _send_key(vk_code, up, scan=None, ext=None):
    """Отправляет одно событие клавиатуры. True — Windows его приняла.

    SendInput возвращает число принятых событий; 0 — отказ (например, фокус
    у программы, запущенной от администратора)."""
    scan, flags = key_flags(vk_code, scan, ext)
    if up:
        flags |= KEYEVENTF_KEYUP
    event = INPUT()
    event.type = INPUT_KEYBOARD
    event.union.ki = KEYBDINPUT(wVk=0 if scan else vk_code, wScan=scan,
                                 dwFlags=flags, time=0, dwExtraInfo=None)
    accepted = user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(INPUT)) == 1
    if accepted:
        _mark_injected(vk_code)     # отказ — нажатия не было, метить нечего
    return accepted


def key_down(vk_code, scan=None, ext=None):
    """Зажать клавишу. True — принято."""
    return _send_key(vk_code, False, scan, ext)


def key_up(vk_code, scan=None, ext=None):
    """Отпустить клавишу. True — принято."""
    return _send_key(vk_code, True, scan, ext)


def press_key(vk_code, hold_ms=0):
    """Нажимает и отпускает клавишу (через общий учёт зажатых клавиш:
    если эту клавишу сейчас держит макрос, её не отпустит).

    hold_ms > 0 — пауза между нажатием и отпусканием (как у живой руки).
    True — нажатие принято Windows; False — отказ (ничего не нажато).
    """
    if hold_key(vk_code) is False:
        return False
    if hold_ms > 0:
        time.sleep(hold_ms / 1000.0)
    # Отпускание не прошло — нажатие не удалось: клавиша остаётся в учёте,
    # её отпустят при следующей попытке (новый запуск / выход)
    return unhold_key(vk_code) is not False


# ================================================================ Учёт зажатых клавиш
# У Windows одно состояние клавиатуры на всех. Если два макроса (или макрос и
# комбинация Ctrl+A) держат одну клавишу, отпускать её можно только когда
# отпустил последний. Здесь — счётчик «сколько раз зажата программой».
# Ограничение: клавиша опознаётся по (код, расширенная), без скан-кода —
# две записи одной клавиши в разных раскладках считаются одной клавишей.
_HELD = {}                  # (vk, ext) -> [сколько раз, scan]
_LAST_INJECTED = {}         # vk -> номер последнего своего нажатия/отпускания
_INJECT_SEQ = [0]           # сквозной счётчик своих нажатий
_HELD_LOCK = threading.RLock()


def _key_id(vk_code, ext):
    if ext is None:
        ext = vk_code in EXTENDED_KEYS
    return (vk_code, bool(ext))


def _mark_injected(vk_code):
    _INJECT_SEQ[0] += 1
    _LAST_INJECTED[vk_code] = _INJECT_SEQ[0]


def program_holds(vk_code):
    """Клавишу сейчас держит сама программа."""
    with _HELD_LOCK:
        return any(key[0] == vk_code for key in _HELD)


def hold_key(vk_code, scan=None, ext=None, fence=None):
    """Зажать с учётом: реальное «нажато» уходит, только если клавиша ещё не
    зажата программой. False — Windows не приняла или fence() запретил.

    fence проверяется ВНУТРИ замка учёта: выход программы (который отпускает
    всё под тем же замком) и новое нажатие не могут разминуться."""
    key = _key_id(vk_code, ext)
    with _HELD_LOCK:
        if fence is not None and fence():
            return False
        entry = _HELD.get(key)
        if entry is not None:
            entry[0] += 1
            return True
        if key_down(vk_code, scan, ext) is False:
            return False
        _HELD[key] = [1, scan]
        return True


def unhold_key(vk_code, scan=None, ext=None):
    """Отпустить с учётом: реальное «отпущено» уходит, когда отпустил
    последний. False — Windows не приняла (клавиша остаётся в учёте)."""
    key = _key_id(vk_code, ext)
    with _HELD_LOCK:
        entry = _HELD.get(key)
        if entry is None:
            # Уже отпущена (например, общей уборкой при выходе) — повторное
            # «отпущено» не слать: оно оборвало бы чужое живое нажатие
            return True
        if entry[0] > 1:
            entry[0] -= 1
            return True
        if key_up(vk_code, scan, ext) is False:
            return False
        _HELD.pop(key, None)
        return True


def release_all_held():
    """Отпустить всё, что программа держит (выход, новый запуск после сбоя).
    Не отпустилось (Windows отказала) — остаётся в учёте для повтора.
    True — учёт пуст."""
    with _HELD_LOCK:
        for key, (_, scan) in list(_HELD.items()):
            vk_code, ext = key
            try:
                accepted = key_up(vk_code, scan, ext)
            except Exception:
                continue
            if accepted is not False:
                _HELD.pop(key, None)
        return not _HELD


# ================================================================ Проигрывание макроса
MAX_EVENT_DELAY_MS = 600000      # 10 минут — предел паузы у события


def wait_or_stop(stop_event, seconds):
    """Ждёт seconds секунд. False — если за это время нажали «стоп»."""
    deadline = time.perf_counter() + max(0.0, seconds)
    while True:
        if stop_event.is_set():
            return False
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            return True
        time.sleep(min(remaining, 0.02))


def _whole(value, allow_negative=False):
    """Целое из настроек: int (не bool, не дробь, не бесконечность) или
    строка из цифр («7» — так бывало в правленных руками настройках).
    Иначе ValueError — вызывающий пропускает испорченную запись."""
    if isinstance(value, str):
        text = value.strip()
        if text.isascii() and text.isdigit():
            return int(text)
        raise ValueError("не целое: %r" % (value,))
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("не целое: %r" % (value,))
    if value < 0 and not allow_negative:
        raise ValueError("отрицательное: %r" % (value,))
    return value


def _limit_from_field(var):
    """Лимит из поля ввода: целое ≥ 0 или None (не число / дробь / минус)."""
    try:
        return _whole(str(var.get()))
    except (ValueError, AttributeError):
        return None


def _as_ms(value):
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError, OverflowError):   # OverflowError — 1e309
        return 0


def macro_event_delay(event, rng=random):
    """Пауза перед событием в секундах: delay ± случайно до jitter (мс),
    итог — от 0 до 10 минут."""
    delay = _as_ms(event.get("delay"))
    jitter = _as_ms(event.get("jitter"))
    if jitter:
        delay += rng.randint(-jitter, jitter)
    return min(max(0, delay), MAX_EVENT_DELAY_MS) / 1000.0


# Подписи модификаторов из старого редактора (до 1.0.10 он писал в событие
# только имя «Ctrl+A», а код клавиши — голой A)
LEGACY_MOD_LABELS = {
    "Ctrl": 0xA2, "RCtrl": 0xA3, "LShift": 0xA0, "RShift": 0xA1,
    "Shift": 0xA0, "Alt": 0xA4, "Win": 0x5B,
}


def event_mods(event):
    """Модификаторы нажатия: поле «mods», а у старых сохранённых макросов —
    из имени вида «Ctrl+A» (Numpad «+» и прочие имена не трогаются)."""
    mods = event.get("mods")
    if mods is not None:
        return [m for m in mods if isinstance(m, int)]
    name = event.get("name")
    if isinstance(name, str) and "+" in name:
        prefix, rest = name.split("+", 1)
        if prefix in LEGACY_MOD_LABELS and rest:
            return [LEGACY_MOD_LABELS[prefix]]
    return []


def _held_add(held, key):
    held[key] = int(held.get(key, 0)) + 1


def _held_remove(held, key):
    count = int(held.get(key, 0)) - 1
    if count > 0:
        held[key] = count
    else:
        held.pop(key, None)


def play_macro_once(events, wait, hold_ms, held, on_press=None,
                    down=None, up=None, fence=None):
    """Один проход макроса.

    События:
      {"vk", "delay", "jitter", "mods": [..]}        — нажать и отпустить
                                                       (с модификаторами);
      {"vk", "delay", "action": "down" | "up",
       "scan", "ext"}                                — зажать / отпустить
                                                       (из записи F11/F12).
    wait(sec) → False, если нажали «стоп».
    fence() → True — нажимать больше нельзя (стоп / выход): проверяется
    прямо перед каждым нажатием.
    held — {(vk, scan, ext): сколько раз зажата этим макросом}; кто вызывает,
    обязан отпустить их в конце (release_held), даже при остановке.
    Возвращает True — проход закончен; False — остановлено ИЛИ Windows не
    приняла нажатие (тогда дальше не жмём: иначе Ctrl+A стал бы голой A).
    """
    # По умолчанию — с общим учётом зажатых клавиш (hold_key / unhold_key).
    # Результат False от down/up — Windows не приняла; None — принято.
    up = up or unhold_key
    if down is None:
        def press(vk, scan, ext):
            # запрет проверяется внутри замка учёта — см. hold_key
            return hold_key(vk, scan, ext, fence=fence) is not False
    else:
        def press(vk, scan, ext):
            if fence is not None and fence():
                return False
            return down(vk, scan, ext) is not False

    for event in events:
        if not wait(macro_event_delay(event)):
            return False
        vk = event.get("vk")
        if not isinstance(vk, int):
            continue                     # пауза без клавиши
        scan = event.get("scan")
        ext = event.get("ext")
        action = event.get("action", "tap")
        key = (vk, scan, ext)

        if action == "down":
            if not press(vk, scan, ext):
                return False
            _held_add(held, key)
            if on_press:
                on_press()
        elif action == "up":
            if key not in held:
                continue                 # не зажимали (или уже отпущена)
            if up(vk, scan, ext) is False:
                return False             # осталась в held — отпустит release_held
            _held_remove(held, key)
        else:
            mods = event_mods(event)
            # Удержание: своё у записанного нажатия («hold», мс), иначе общее
            if "hold" in event:
                hold = min(_as_ms(event.get("hold")), MAX_EVENT_DELAY_MS)
            else:
                hold = hold_ms
            pressed_mods = []
            finished = False
            try:
                for mod in mods:
                    if not press(mod, None, None):
                        return False     # модификатор не нажался — A не жмём
                    pressed_mods.append(mod)
                    _held_add(held, (mod, None, None))
                if not press(vk, scan, ext):
                    return False
                _held_add(held, key)
                try:
                    finished = wait(hold / 1000.0)
                finally:
                    if up(vk, scan, ext) is not False:
                        _held_remove(held, key)
                    else:
                        finished = False
            finally:
                for mod in reversed(pressed_mods):
                    if up(mod, None, None) is not False:
                        _held_remove(held, (mod, None, None))
                    else:
                        finished = False
            if not finished:
                return False
            if on_press:
                on_press()
    return True


def release_held(held, up=None):
    """Отпускает всё, что макрос зажал (чтобы ничего не залипло) — столько
    раз, сколько зажимал. Не отпустилось (Windows отказала) — остаётся в held
    для повтора."""
    up = up or unhold_key
    for key in list(held):
        count = int(held.get(key, 0)) or 1
        for _ in range(count):
            try:
                result = up(*key)
            except Exception:
                break
            if result is False:
                break
            _held_remove(held, key)


_timer_period_on = False


def set_precise_timer(on):
    """Точный таймер Windows (1 мс) на время работы — иначе паузы
    отмеряются шагами ~15 мс, и записанный макрос «плывёт»."""
    global _timer_period_on
    try:
        if on and not _timer_period_on:
            # 0 = TIMERR_NOERROR; отказ — не помечаем и потом не «выключаем»
            _timer_period_on = ctypes.windll.winmm.timeBeginPeriod(1) == 0
        elif not on and _timer_period_on:
            ctypes.windll.winmm.timeEndPeriod(1)
            _timer_period_on = False
    except Exception:
        pass


def vk_to_name(vk):
    """Переводит код клавиши в понятное имя."""
    special = {
        0x08: "Backspace", 0x09: "Tab", 0x0D: "Enter", 0x1B: "Esc",
        0x20: "Пробел", 0x21: "Page Up", 0x22: "Page Down",
        0x23: "End", 0x24: "Home", 0x25: "←", 0x26: "↑",
        0x27: "→", 0x28: "↓", 0x2D: "Insert", 0x2E: "Delete",
        0x60: "Numpad 0", 0x61: "Numpad 1", 0x62: "Numpad 2",
        0x63: "Numpad 3", 0x64: "Numpad 4", 0x65: "Numpad 5",
        0x66: "Numpad 6", 0x67: "Numpad 7", 0x68: "Numpad 8",
        0x69: "Numpad 9", 0x6A: "Numpad *", 0x6B: "Numpad +",
        0x6D: "Numpad -", 0x6E: "Numpad .", 0x6F: "Numpad /",
        0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-",
        0xBE: ".", 0xBF: "/", 0xC0: "`",
        0xDB: "[", 0xDC: "\\", 0xDD: "]", 0xDE: "'",
        # Win-клавиши и контекстное меню
        0x5B: "Win", 0x5C: "Win (правый)", 0x5D: "Меню",
        # Прочее
        0x2C: "PrintScreen", 0x90: "Num Lock", 0x91: "Scroll Lock",
        0x13: "Pause", 0xAD: "Mute", 0xAE: "Громкость −", 0xAF: "Громкость +",
        0x14: "Caps",
        # Модификаторы (появляются в записи макроса)
        0x10: "Shift", 0x11: "Ctrl", 0x12: "Alt",
        0xA0: "LShift", 0xA1: "RShift", 0xA2: "Ctrl", 0xA3: "RCtrl",
        0xA4: "Alt", 0xA5: "RAlt",
    }
    if vk in special:
        return special[vk]
    if 0x70 <= vk <= 0x87:
        return "F%d" % (vk - 0x6F)
    if 0x30 <= vk <= 0x39:
        return chr(vk)
    if 0x41 <= vk <= 0x5A:
        return chr(vk)
    return "0x%X" % vk


def format_interval(seconds):
    """140 → «2 мин 20 сек», 5 → «5 сек»."""
    try:
        total = int(seconds)
    except (TypeError, ValueError):
        return ""
    if total < 60:
        return "%d сек" % total
    minutes, sec = divmod(total, 60)
    if sec == 0:
        return "%d мин" % minutes
    return "%d мин %d сек" % (minutes, sec)


def _run_ps(command, timeout=12):
    """Запускает PowerShell и возвращает вывод (или '')."""
    try:
        import subprocess
        result = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
            capture_output=True, text=True, timeout=timeout,
            creationflags=0x08000000,   # CREATE_NO_WINDOW — без чёрного окна
        )
        return result.stdout.strip()
    except Exception:
        return ""


def collect_sysinfo(lang="ru"):
    """Собирает краткую строку о системе через WMI (PowerShell).

    Возвращает строку вида:
      «i7-12700KF · 31.8 ГБ · RTX 3060 · MSI B760 · Win11»
    или '' при ошибке.
    """
    parts = []

    # ---- CPU
    cpu_raw = _run_ps(
        "(Get-CimInstance Win32_Processor | Select-Object -First 1).Name")
    if cpu_raw:
        name = cpu_raw.split("\n")[0].strip()
        # Убираем мусор: "12th Gen Intel(R) Core(TM) i7-12700KF"
        for junk in ("12th Gen ", "13th Gen ", "14th Gen ",
                     "Intel(R) Core(TM) ", "Intel(R) ", "(R)", "(TM)", "CPU "):
            name = name.replace(junk, "")
        if name:
            parts.append(name)

    # ---- RAM
    ram_raw = _run_ps(
        "[math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 1)")
    if ram_raw:
        try:
            ram_gb = float(ram_raw.split("\n")[0].strip().replace(",", "."))
            unit = "GB" if lang == "en" else "\u0413\u0411"
            parts.append("%.1f %s" % (ram_gb, unit))
        except ValueError:
            pass

    # ---- GPU (первая не-виртуальная)
    gpu_raw = _run_ps(
        "(Get-CimInstance Win32_VideoController | "
        "Where-Object { $_.Name -notmatch 'Virtual|Basic|Remote' } | "
        "Select-Object -First 1).Name")
    if gpu_raw:
        name = gpu_raw.split("\n")[0].strip()
        for junk in ("NVIDIA GeForce ", "AMD Radeon ", "Intel(R) ", "Graphics "):
            name = name.replace(junk, "")
        if name:
            parts.append(name)

    # ---- Материнская плата
    board_raw = _run_ps(
        "(Get-CimInstance Win32_BaseBoard | Select-Object -First 1) | "
        "ForEach-Object { $_.Manufacturer + '|' + $_.Product }")
    if board_raw:
        line = board_raw.split("\n")[0].strip()
        if "|" in line:
            manufacturer, product = line.split("|", 1)
            short = product
            # Micro-Star International Co., Ltd. PRO B760-VC WIFI (MS-7D98)
            for junk in ("Micro-Star International Co., Ltd. ", "ASUSTeK COMPUTER INC. ",
                         "ASRock ", "Gigabyte Technology Co., Ltd. "):
                short = short.replace(junk, "")
            # Убираем «(MS-7D98)» — лишнее
            if "(" in short:
                short = short.split("(")[0].strip()
            # Сокращаем до двух слов
            words = short.split()
            if len(words) > 3:
                short = " ".join(words[:3])
            if short:
                parts.append(short)

    # ---- Windows
    # ⚠️ platform.release() на Windows 11 возвращает "10" — отличаем по build.
    try:
        version = platform.version()            # «10.0.28000»
        build = 0
        if "." in version:
            try:
                build = int(version.split(".")[-1])
            except ValueError:
                build = 0
        if build >= 22000:
            parts.append("Win11")
        elif build > 0:
            parts.append("Win10")
        else:
            parts.append(platform.release())
    except Exception as error:
        # Не глотаем молча — хотя бы в stderr
        try:
            print("sysinfo: Windows не определён: %r" % (error,), file=sys.stderr)
        except Exception:
            pass

    return " · ".join(parts)


def format_hotkey(key_vk, ctrl, alt, shift):
    """Собирает строку вида «Ctrl+F10»."""
    parts = []
    if ctrl:
        parts.append("Ctrl")
    if alt:
        parts.append("Alt")
    if shift:
        parts.append("Shift")
    parts.append(vk_to_name(key_vk))
    return "+".join(parts)


# ── Комбинации строк: только Ctrl+F1…Ctrl+F10 (решение Алекса 12.12).
#    Голые F1–F10 не трогаем: они заняты в играх и программах.
ROW_HOTKEY_VKS = {0x70 + i: "Ctrl+F%d" % (i + 1) for i in range(10)}
ROW_HOTKEY_FROM_TEXT = {text: vk for vk, text in ROW_HOTKEY_VKS.items()}


def _clean_row_hotkey(value):
    """«Ctrl+F3» из настроек — или None, если комбинация не наша."""
    if isinstance(value, str) and value in ROW_HOTKEY_FROM_TEXT:
        return value
    return None


def _apply_row_settings(row, item):
    """Комбинация и режим «один раз/циклически» из настроек строки."""
    _apply_row_hotkey(row, item.get("hotkey"))
    try:
        row.cycle_var.set(item.get("cycle") is not False)
        row.cycle = bool(row.cycle_var.get())
    except Exception:
        pass


def _apply_row_hotkey(row, value):
    """Поставить строке комбинацию из настроек (нет кнопки — просто запомнить)."""
    combo = _clean_row_hotkey(value)
    try:
        row.hotkey = combo
    except Exception:
        return
    try:
        row.hotkey_btn.configure(text=combo or "—")
    except Exception:
        pass


def next_delay(base, jitter):
    """Задержка: base ± random(0..jitter), не меньше 0.3 сек.

    jitter = 0 → строго base (без рандома).
    """
    if jitter <= 0:
        return float(base)
    low = max(0.3, base - jitter)
    high = base + jitter
    return random.uniform(low, high)


# ================================================================ Настройки
def _keep_broken_settings():
    """Битый settings.json не затираем — откладываем рядом с датой,
    чтобы макросы можно было достать руками.

    os.rename на Windows НЕ перезаписывает существующий файл — поэтому две
    копии программы не затрут отложенное друг другу. Отложить не удалось —
    сохранение блокируется (иначе первое же сохранение затрёт единственную
    копию макросов)."""
    global _SAVE_BLOCKED
    base = "%s.broken-%s" % (SETTINGS_PATH, time.strftime("%Y%m%d-%H%M%S"))
    for number in range(1, 1000):
        target = base if number == 1 else "%s-%d" % (base, number)
        try:
            os.rename(SETTINGS_PATH, target)
            return True
        except FileExistsError:
            continue
        except OSError:
            break
    _SAVE_BLOCKED = True
    return False


# Файл настроек есть, но прочитать его не удалось (занят антивирусом,
# нет доступа). Тогда писать поверх НЕЛЬЗЯ: в памяти — пустые настройки,
# а в файле — макросы.
_SAVE_BLOCKED = False


def load_settings():
    global _SAVE_BLOCKED
    defaults = {"theme": "light"}
    data = None
    for attempt in range(3):
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            break
        except FileNotFoundError:
            _SAVE_BLOCKED = False
            return defaults
        except ValueError:              # битый JSON или не UTF-8
            _SAVE_BLOCKED = False
            _keep_broken_settings()     # не удалось отложить — блокирует запись
            return defaults
        except OSError:
            if attempt == 2:
                _SAVE_BLOCKED = True
                return dict(defaults)
            time.sleep(0.2)
    _SAVE_BLOCKED = False
    if not isinstance(data, dict):
        _keep_broken_settings()
        return defaults
    if data.get("theme") not in ("light", "dark", "auto"):
        data["theme"] = "light"
    return data


def save_settings(data):
    """Пишет настройки через временный файл: оборвалась запись —
    старый settings.json остаётся целым. True — сохранено.

    Временный файл у каждого писателя свой (две копии программы не портят
    друг другу запись). Если при запуске файл прочитать не удалось —
    не пишет вовсе (False), чтобы не затереть макросы пустыми настройками.
    """
    if _SAVE_BLOCKED:
        # Без повторной проверки «есть ли файл»: она сама может соврать при
        # том же отказе доступа, и тогда пустые настройки затёрли бы макросы
        return False
    tmp_path = "%s.%d-%d.tmp" % (SETTINGS_PATH, os.getpid(), threading.get_ident())
    try:
        os.makedirs(SETTINGS_DIR, exist_ok=True)
        with open(tmp_path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, SETTINGS_PATH)
        return True
    except (OSError, TypeError, ValueError):
        try:
            os.remove(tmp_path)
        except OSError:
            pass
        return False


# ================================================================ Тема
THEMES = {
    # Светлая — как было
    "light": {
        "bg": "#eef1f5", "fg": "#1b2430", "muted": "#6b7785",
        "accent": "#1565c0", "ok": "#2e7d32",
        "entry_bg": "#ffffff", "entry_fg": "#1b2430",
        "border": "#c6cfda", "btn_bg": "#dfe6ee", "btn_fg": "#1b2430",
        "btn_active": "#cfd9e4",
        "title": "#1b2430", "words": "#1565c0",
        "row_bg": "#ffffff",       # фон списка событий — белый
        "tooltip_bg": "#ffffff",   # фон подсказки — белый
        "tooltip_fg": "#1b2430",   # текст подсказки — тёмный
        "static": "#1565c0",       # статичные — синие
        "static_off": "#7ba7d9",    # приглушённые статичные
        "toggle_off": "#b9c3cf",   # выключенный тумблер — серый
        "toggle_knob": "#ffffff",  # кружок тумблера
        "key_active_bg": "#1565c0",   # нажатая клавиша — синяя
        "key_active_fg": "#ffffff",   # текст на ней — белый
        "dynamic": "#1b2430",      # меняющиеся — тёмные
    },
    # Тёмная в стиле ED Market Connector — много оранжевого
    "dark": {
        "bg": "#131313", "fg": "#d0d0d0", "muted": "#b8b8b8",
        "accent": "#ff9d00", "ok": "#7ecb52",
        "entry_bg": "#1a1a1a", "entry_fg": "#f0a72a",
        "border": "#ff9d00",          # оранжевые рамки везде
        "btn_bg": "#1f1f1f", "btn_fg": "#ff9d00",
        "btn_active": "#332200",
        "title": "#ff9d00", "words": "#ff9d00",
        "static": "#ff9d00",       # статичные надписи — оранжевые
        "static_off": "#8a5500",    # приглушённые статичные (F11/F12)
        "toggle_off": "#4a4a4a",   # выключенный тумблер — серый
        "toggle_knob": "#e0e0e0",  # кружок тумблера
        "tooltip_bg": "#2a2a2a",   # фон подсказки — тёмный
        "tooltip_fg": "#f0f0f0",   # текст подсказки — светлый
        "key_active_bg": "#ff9d00",   # нажатая клавиша — оранжевая
        "key_active_fg": "#131313",   # текст на ней — чёрный
        "dynamic": "#ffffff",      # меняющиеся — белые
        "btn_hover": "#3a2600",
        "group_border": "#ff9d00",
        "label_accent": "#ff9d00",
        "muted_accent": "#c98a1e",
        "row_bg": "#101010",
        "indicator": "#ff9d00",
        "scrollbar": "#4a3200",
    },
    # Системная тёмная Windows 11 — серо-синяя, НЕ оранжевая
    "sysdark": {
        "bg": "#202020", "fg": "#e0e0e0", "muted": "#a0a0a0",
        "accent": "#4cc2ff", "ok": "#6ccb5f",
        "entry_bg": "#2d2d2d", "entry_fg": "#e0e0e0",
        "border": "#4a4a4a",
        "btn_bg": "#3a3a3a", "btn_fg": "#e0e0e0",
        "btn_active": "#4a4a4a",
        "title": "#4cc2ff", "words": "#4cc2ff",
        "static": "#4cc2ff",       # статичные — синие
        "static_off": "#2a6a8a",    # приглушённые статичные
        "toggle_off": "#4a4a4a",   # выключенный тумблер — серый
        "toggle_knob": "#e0e0e0",  # кружок тумблера
        "tooltip_bg": "#2d2d2d",   # фон подсказки
        "tooltip_fg": "#e8e8e8",   # текст подсказки
        "key_active_bg": "#4cc2ff",   # нажатая клавиша — голубая
        "key_active_fg": "#202020",   # текст на ней — тёмный
        "dynamic": "#e0e0e0",      # меняющиеся — серые
        "btn_hover": "#464646",
        "group_border": "#4a4a4a",
        "label_accent": "#a0a0a0",
        "muted_accent": "#8c8c8c",
        "row_bg": "#1c1c1c",
        "indicator": "#4cc2ff",
        "scrollbar": "#4a4a4a",
    },
}

# Порядок в переключателе
THEME_CHOICES = ("light", "dark", "auto")
THEME_LABELS = {"light": "Светлая", "dark": "Тёмная", "auto": "Как в системе"}


def system_theme():
    """Читает тему Windows: 'light' или 'dark'.

    HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize
      AppsUseLightTheme = 1 → светлая, 0 → тёмная.
    """
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize")
        try:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        finally:
            winreg.CloseKey(key)
        return "light" if int(value) == 1 else "dark"
    except Exception:
        return "light"


def resolve_theme(choice):
    """Превращает выбор в конкретную палитру.

    light   → "light"    — своя светлая
    dark    → "dark"     — ED-стиль (оранжевый на чёрном)
    auto    → Windows тёмная   → "sysdark" (серо-синяя Win11)
              Windows светлая  → "light"
    """
    if choice == "auto":
        return "sysdark" if system_theme() == "dark" else "light"
    if choice in ("light", "dark", "sysdark"):
        return choice
    return "light"


def apply_theme(root, name):
    """Применяет светлую или тёмную тему.

    Для Spinbox/Entry обязательно fieldbackground — иначе на тёмном фоне
    поля остаются белыми.
    """
    palette = THEMES.get(name, THEMES["light"])
    style = ttk.Style(root)

    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    bg = palette["bg"]
    fg = palette["fg"]
    entry_bg = palette["entry_bg"]
    entry_fg = palette["entry_fg"]
    border = palette["border"]
    accent = palette["accent"]

    root.configure(bg=bg)

    style.configure(".", background=bg, foreground=fg, fieldbackground=entry_bg)
    style.configure("TFrame", background=bg)
    style.configure("TLabel", background=bg, foreground=fg)
    style.configure("Muted.TLabel", background=bg,
                    foreground=palette.get("muted_accent", palette["muted"]))
    style.configure("Title.TLabel", background=bg,
                    foreground=palette.get("title", fg),
                    font=("Segoe UI", 13, "bold"))
    style.configure("Status.TLabel", background=bg, foreground=palette["muted"],
                    font=("Segoe UI", 11, "bold"))
    style.configure("StatusOn.TLabel", background=bg, foreground=palette["ok"],
                    font=("Segoe UI", 11, "bold"))
    style.configure("Counter.TLabel", background=bg, foreground=fg,
                    font=("Segoe UI", 10))
    style.configure("Words.TLabel", background=bg,
                    foreground=palette.get("words", accent),
                    font=("Segoe UI", 9))

    # ── Статичные надписи — акцентный цвет темы
    style.configure("Static.TLabel", background=bg,
                    foreground=palette.get("static", accent))

    # ── Меняющиеся значения — нейтральный контрастный
    style.configure("Dynamic.TLabel", background=bg,
                    foreground=palette.get("dynamic", fg),
                    font=("Segoe UI", 10, "bold"))
    style.configure("DynamicOn.TLabel", background=bg,
                    foreground=palette.get("ok", "#2e7d32"),
                    font=("Segoe UI", 10, "bold"))

    group_border = palette.get("group_border", border)
    style.configure("TLabelframe", background=bg, foreground=fg,
                    bordercolor=group_border, relief="solid", borderwidth=1)
    style.configure("TLabelframe.Label", background=bg,
                    foreground=palette.get("label_accent", palette["muted"]),
                    font=("Segoe UI", 9, "bold"))

    btn_fg = palette.get("btn_fg", fg)
    hover = palette.get("btn_hover", palette["btn_active"])
    style.configure("TButton", background=palette["btn_bg"],
                    foreground=btn_fg, bordercolor=border,
                    focuscolor=border, lightcolor=border, darkcolor=border,
                    padding=(6, 3))
    style.map("TButton",
              background=[("pressed", hover), ("active", hover)],
              foreground=[("pressed", btn_fg), ("active", btn_fg)],
              bordercolor=[("active", accent), ("pressed", accent)])

    style.configure("TEntry", fieldbackground=entry_bg, foreground=entry_fg,
                    bordercolor=border, insertcolor=fg, padding=(4, 2))
    style.map("TEntry",
              fieldbackground=[("!disabled", entry_bg)],
              foreground=[("!disabled", entry_fg)])

    style.configure("TSpinbox", fieldbackground=entry_bg, foreground=entry_fg,
                    bordercolor=border, arrowcolor=fg, insertcolor=fg,
                    background=entry_bg, padding=(4, 2))
    style.map("TSpinbox",
              fieldbackground=[("!disabled", entry_bg)],
              foreground=[("!disabled", entry_fg)],
              background=[("!disabled", entry_bg)],
              arrowcolor=[("!disabled", fg)],
              bordercolor=[("focus", accent)])

    # ---------- внутренние элементы Spinbox и Entry (ключевое для темной темы!)
    # В теме 'clam' поле ввода — отдельный элемент виджета. Без этой
    # настройки поле остаётся белым даже при тёмных цветах темы.
    for element_name in ("Spinbox.field", "Entry.field", "TEntry.field"):
        try:
            style.configure(element_name, background=entry_bg,
                             foreground=entry_fg, bordercolor=border)
        except tk.TclError:
            pass
        try:
            style.map(element_name, background=[("!disabled", entry_bg)])
        except tk.TclError:
            pass

    for element_name in ("Spinbox.arrow", "Entry.arrow"):
        try:
            style.configure(element_name, background=entry_bg,
                             arrowcolor=fg, bordercolor=border)
        except tk.TclError:
            pass

    # Картинка поля Spinbox (если есть) — тоже подменить
    try:
        style.configure("Spinbox", background=entry_bg)
    except tk.TclError:
        pass

    style.configure("TCanvas", background=bg, bordercolor=border)
    style.configure("TSeparator", background=border)
    indicator = palette.get("indicator", accent)

    # Статичный чекбокс — акцентным цветом
    style.configure("Static.TCheckbutton", background=bg,
                    foreground=palette.get("static", accent))

    style.configure("TRadiobutton", background=bg,
                    foreground=palette.get("static", accent),
                    focuscolor=bg)
    style.map("TRadiobutton",
              background=[("active", bg)],
              foreground=[("active", accent)],
              indicatorcolor=[("selected", indicator),
                              ("!selected", border if name != "light" else entry_bg)])
    style.configure("Vertical.TScrollbar",
                    background=palette.get("scrollbar", palette["btn_bg"]),
                    troughcolor=bg, bordercolor=border,
                    arrowcolor=palette.get("btn_fg", fg))

    return palette


# ================================================================ Трей (pystray)
class TrayIcon:
    """Иконка в области уведомлений через pystray.

    Левый клик → показать окно.
    Правый клик → меню: Старт / Стоп / Развернуть / Закрыть.
    """

    def __init__(self, app, icon_path=None):
        self.app = app
        self.icon = None
        self.active = False

        if not HAS_TRAY:
            return

        # Готовим картинку для иконки
        image = None
        if icon_path and os.path.exists(icon_path):
            try:
                image = PILImage.open(icon_path)
                image.load()
            except Exception:
                image = None

        if image is None:
            # Запасная — зелёный круг
            image = PILImage.new("RGBA", (64, 64), (0, 0, 0, 0))
            from PIL import ImageDraw
            draw = ImageDraw.Draw(image)
            draw.ellipse((4, 4, 60, 60), fill=(76, 194, 255, 255))

        self.menu = pystray.Menu(
            pystray.MenuItem(
                self._text("tray_show"), self._on_show, default=True),
            pystray.MenuItem(
                self._text("tray_start"), self._on_start),
            pystray.MenuItem(
                self._text("tray_stop"), self._on_stop),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                self._text("tray_quit"), self._on_quit),
        )

        self.icon = pystray.Icon(
            "ClavdiusPreme", image, "Clavdius preme", self.menu)

    # ---------------------------------------------------------- текст
    def _text(self, key):
        """Текст на языке приложения."""
        try:
            return self.app.tr(key)
        except Exception:
            return key

    def rebuild_menu(self, app):
        """Пересоздаёт меню после смены языка."""
        try:
            self.app = app
            self.menu = pystray.Menu(
                pystray.MenuItem(self._text("tray_show"), self._on_show, default=True),
                pystray.MenuItem(self._text("tray_start"), self._on_start),
                pystray.MenuItem(self._text("tray_stop"), self._on_stop),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(self._text("tray_quit"), self._on_quit),
            )
            if self.icon is not None:
                self.icon.menu = self.menu
                self.icon.update_menu()
        except Exception:
            pass

    # ---------------------------------------------------------- действия
    def set_active(self, active):
        """Меняет подсказку в трее: работает / остановлено."""
        self.active = active
        self.set_title(self._text("tray_title_work")
                       if active else self._text("tray_title_idle"))

    def set_title(self, text):
        if self.icon is not None:
            try:
                self.icon.title = text
            except Exception:
                pass

    def _on_show(self, icon=None, item=None):
        self.app.root.after(0, self.app.show_window)

    def _on_start(self, icon=None, item=None):
        self.app.root.after(0, self.app.start)

    def _on_stop(self, icon=None, item=None):
        self.app.root.after(0, self.app.stop)

    def _on_quit(self, icon=None, item=None):
        self.app.root.after(0, self.app.quit_app)

    # ---------------------------------------------------------- запуск/остановка
    def run(self):
        """Запускает иконку в отдельном потоке (pystray сам создаёт поток)."""
        if self.icon is None:
            return
        try:
            self.icon.run_detached()
        except Exception:
            try:
                threading.Thread(target=self.icon.run, daemon=True).start()
            except Exception:
                # Значка в трее нет — пусть окно знает об этом и не прячется
                # туда, откуда его не достать
                self.icon = None

    def remove(self):
        if self.icon is not None:
            try:
                self.icon.stop()
            except Exception:
                pass


# ================================================================ Всплывающие подсказки
class ToolTip:
    """Всплывающая подсказка при наведении на виджет.

    Через TIP_DELAY_MS миллисекунд после наведения показывается окно
    с текстом. Пропадает при уходе мыши.

    Использование:
        ToolTip(widget, lambda: app.tr("tip_key_button"))
    """

    TIP_DELAY_MS = 500
    # Цвета берутся из палитры приложения (см. _show)

    def __init__(self, widget, text_provider, app=None):
        self.widget = widget
        self.text_provider = text_provider  # функция, возвращает текст
        self.app = app
        self.tip_window = None
        self.after_id = None

        widget.bind("<Enter>", self._on_enter, add="+")
        widget.bind("<Leave>", self._on_leave, add="+")
        widget.bind("<ButtonPress>", self._on_leave, add="+")

    def _on_enter(self, event=None):
        self._schedule()

    def _on_leave(self, event=None):
        self._cancel()
        self._hide()

    def _schedule(self):
        self._cancel()
        self.after_id = self.widget.after(self.TIP_DELAY_MS, self._show)

    def _cancel(self):
        if self.after_id is not None:
            try:
                self.widget.after_cancel(self.after_id)
            except Exception:
                pass
            self.after_id = None

    def _show(self):
        self.after_id = None
        try:
            text = self.text_provider()
        except Exception:
            return
        if not text:
            return
        self._hide()

        try:
            x = self.widget.winfo_rootx() + 12
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        except tk.TclError:
            return

        self.tip_window = tw = tk.Toplevel(self.widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry("+%d+%d" % (x, y))
        # Цвета — из текущей темы
        palette = getattr(self.app, "palette", {}) if self.app else {}
        bg = palette.get("tooltip_bg", "#2a2a2a")
        fg = palette.get("tooltip_fg", "#f0f0f0")
        border = palette.get("accent", "#ff9d00")

        tw.configure(bg=border)

        label = tk.Label(
            tw, text=text, justify="left",
            background=bg, foreground=fg,
            relief="flat", borderwidth=0,
            font=("Segoe UI", 9), padx=8, pady=4, wraplength=380)
        label.pack(padx=1, pady=1)
        tw.wm_attributes("-topmost", True)

    def _hide(self):
        if self.tip_window is not None:
            try:
                self.tip_window.destroy()
            except Exception:
                pass
            self.tip_window = None

    def set_app(self, app):
        """Сменить приложение (для переводов)."""
        self.app = app


# ================================================================ Тумблер
class ToggleSwitch(tk.Frame):
    """Галочка в виде тумблера: включён — акцентный цвет, выключен — серый.

    Для остального кода ведёт себя как прежний ttk.Checkbutton: есть variable
    и command, надпись меняется методом set_text(). Цвета берутся из текущей
    темы через apply_palette().
    """

    TRACK_W = 38
    TRACK_H = 20
    KNOB = 14

    def __init__(self, parent, text="", variable=None, command=None,
                 palette=None, font=("Segoe UI", 9)):
        super().__init__(parent, bd=0, highlightthickness=0)
        self.var = variable if variable is not None else tk.BooleanVar(value=False)
        self.command = command
        self._palette = dict(palette or THEMES["light"])
        self.canvas = tk.Canvas(self, width=self.TRACK_W, height=self.TRACK_H,
                                bd=0, highlightthickness=0, cursor="hand2")
        self.canvas.pack(side="left")
        self.label = tk.Label(self, text=text, bd=0, cursor="hand2", font=font)
        self.label.pack(side="left", padx=(7, 0))

        for widget in (self.canvas, self.label):
            widget.bind("<Button-1>", self._on_click)
            # подсказка висит на рамке — пробрасываем вход/выход курсора
            widget.bind("<Enter>", lambda _e: self.event_generate("<Enter>"), add="+")
            widget.bind("<Leave>", lambda _e: self.event_generate("<Leave>"), add="+")

        self.var.trace_add("write", lambda *_a: self.redraw())
        self.apply_palette(self._palette)

    def set_text(self, text):
        """Сменить надпись (при смене языка)."""
        self.label.configure(text=text)

    def apply_palette(self, palette):
        """Перекрасить под текущую тему."""
        self._palette = dict(palette)
        self.configure(bg=self._palette["bg"])
        self.canvas.configure(bg=self._palette["bg"])
        self.label.configure(bg=self._palette["bg"], fg=self._palette["fg"])
        self.redraw()

    def _on_click(self, _event=None):
        self.var.set(not bool(self.var.get()))
        if self.command is not None:
            self.command()

    def redraw(self):
        """Дорожка и кружок: включено — акцентный цвет, выключено — серый."""
        canvas = self.canvas
        canvas.delete("all")
        on = bool(self.var.get())
        pal = self._palette
        track = pal.get("accent", "#1565c0") if on else pal.get("toggle_off", "#b9c3cf")
        knob = pal.get("toggle_knob", "#ffffff")
        w, h, d = self.TRACK_W, self.TRACK_H, self.KNOB
        r = h / 2
        canvas.create_oval(0, 0, h, h, fill=track, outline=track)
        canvas.create_oval(w - h, 0, w, h, fill=track, outline=track)
        canvas.create_rectangle(r, 0, w - r, h, fill=track, outline=track)
        y = (h - d) / 2
        x = (w - d - 3) if on else 3
        canvas.create_oval(x, y, x + d, y + d, fill=knob, outline=knob)


# ================================================================ Строка с клавишей
class MacroRow(ttk.Frame):
    """Строка макроса на главной панели: имя + удалить.

    Время и нажатия прописаны внутри макроса — на панели не нужны.
    """

    def __init__(self, parent, app, macro_name, macro_index, hotkey=None, cycle=True):
        super().__init__(parent)
        self.app = app
        self.macro_name = macro_name
        self.macro_index = macro_index
        self.on_remove = None
        self.hotkey = hotkey
        self.cycle = bool(cycle)

        # ── Те же ширины колонок, что в KeyRow
        self.grid_columnconfigure(0, minsize=125)
        self.grid_columnconfigure(1, minsize=52)
        self.grid_columnconfigure(2, minsize=30)
        self.grid_columnconfigure(3, minsize=100)
        self.grid_columnconfigure(4, minsize=22)
        self.grid_columnconfigure(5, minsize=44)
        self.grid_columnconfigure(6, minsize=30)
        self.grid_columnconfigure(7, minsize=74)
        self.grid_columnconfigure(8, minsize=64)
        self.grid_columnconfigure(9, minsize=46)
        self.grid_columnconfigure(10, minsize=46)
        self.grid_columnconfigure(11, minsize=46)
        self.grid_columnconfigure(12, minsize=72)
        self.grid_columnconfigure(13, minsize=44)

        # ── Колонки 0-6: имя макроса (как клавиша + поля)
        self.name_label = ttk.Label(
            self, text="▶ " + macro_name, anchor="w",
            style="Words.TLabel")
        self.name_label.grid(row=0, column=0, columnspan=7,
                             padx=(0, 3), sticky="w")

        # ── Колонки 7-8: циклов: [0]
        self.cycles_label = ttk.Label(self, text=app.tr("macro_cycles"),
                                       style="Static.TLabel", anchor="e",
                                       width=9)
        self.cycles_label.grid(row=0, column=7, padx=(0, 3), sticky="e")

        self.cycles_var = tk.StringVar(value="0")
        self.cycles_spin = ttk.Spinbox(
            self, from_=0, to=9999, textvariable=self.cycles_var,
            width=6, font=("Segoe UI", 9))
        self.cycles_spin.grid(row=0, column=8, padx=(0, 3), sticky="w")

        # ── Колонки 9-11: ✎ ✕ 🗑
        self.edit_btn = ttk.Button(self, text="✎", width=3,
                                    command=self.edit)
        self.edit_btn.grid(row=0, column=9, padx=(0, 3))

        self.remove_btn = ttk.Button(self, text="✕", width=3,
                                      command=self.remove)
        self.remove_btn.grid(row=0, column=10, padx=(0, 3))

        self.delete_btn = ttk.Button(self, text="🗑", width=3,
                                      command=self.delete_macro)
        self.delete_btn.grid(row=0, column=11)

        # ── Колонка 12: комбинация запуска макроса (Ctrl+F1…Ctrl+F10)
        self.hotkey_btn = ttk.Button(self, text=self.hotkey or "—", width=9,
                                     command=self.start_hotkey_capture)
        self.hotkey_btn.grid(row=0, column=12, padx=(4, 0))

        # ── Колонка 13: один раз / циклически (12.12)
        self.cycle_var = tk.BooleanVar(value=self.cycle)
        self.cycle_switch = ToggleSwitch(self, text="", variable=self.cycle_var,
                                         palette=app.palette, font=("Segoe UI", 9))
        self.cycle_switch.grid(row=0, column=13, padx=(8, 0))
        self.cycle_var.trace_add(
            "write", lambda *_a: self._on_cycle_changed())

        # ── Всплывающие подсказки
        self.tooltips = [
            ToolTip(self.name_label, lambda: app.tr("tip_macro_edit"), app),
            ToolTip(self.cycles_spin, lambda: app.tr("tip_cycles"), app),
            ToolTip(self.edit_btn, lambda: app.tr("tip_macro_edit"), app),
            ToolTip(self.remove_btn, lambda: app.tr("tip_macro_remove"), app),
            ToolTip(self.delete_btn, lambda: app.tr("tip_macro_delete"), app),
            ToolTip(self.hotkey_btn, lambda: app.tr("tip_row_hotkey"), app),
            ToolTip(self.cycle_switch, lambda: app.tr("tip_row_cycle"), app),
        ]

    def _on_cycle_changed(self):
        self.cycle = bool(self.cycle_var.get())

    def start_hotkey_capture(self):
        """Назначить комбинацию этому макросу."""
        if hasattr(self.app, "start_row_hotkey_capture"):
            self.app.start_row_hotkey_capture(self)

    def get_interval(self):
        """Интервал не используется — макрос воспроизводится целиком."""
        return 0

    def get_jitter(self):
        return 0

    def get_cycles(self):
        """Сколько циклов проиграть. 0 — бесконечно.
        None — в поле не целое число ≥ 0 («0.5», «-1», пусто): такое
        нельзя молча считать «бесконечно»."""
        return _limit_from_field(self.cycles_var)

    def edit(self):
        """Открыть редактор с событиями этого макроса."""
        if hasattr(self.app, "edit_macro"):
            self.app.edit_macro(self.macro_index)

    def delete_macro(self):
        """Удалить макрос СОВСЕМ — с подтверждением."""
        if hasattr(self.app, "delete_macro"):
            self.app.delete_macro(self.macro_index, self)

    def remove(self):
        """Убрать только строку с панели (макрос остаётся)."""
        self.on_remove(self)


class KeyRow(ttk.Frame):
    """Одна строка: клавиша + интервал + рандом + удаление."""

    def __init__(self, parent, app, vk_code=None, interval=5, jitter=0, hotkey=None,
                 cycle=True):
        super().__init__(parent)
        self.app = app
        self.vk_code = vk_code
        self.capturing = False
        self.on_remove = None
        self.hotkey = hotkey          # «Ctrl+F3» — своя комбинация у строки
        self.cycle = bool(cycle)      # True — повторять, False — один раз

        # ── Одинаковые ширины колонок (для выравнивания с MacroRow)
        self.grid_columnconfigure(0, minsize=125)
        self.grid_columnconfigure(1, minsize=52)
        self.grid_columnconfigure(2, minsize=30)
        self.grid_columnconfigure(3, minsize=100)
        self.grid_columnconfigure(4, minsize=22)
        self.grid_columnconfigure(5, minsize=44)
        self.grid_columnconfigure(6, minsize=30)
        self.grid_columnconfigure(7, minsize=74)
        self.grid_columnconfigure(8, minsize=64)
        self.grid_columnconfigure(9, minsize=46)
        self.grid_columnconfigure(10, minsize=46)
        self.grid_columnconfigure(11, minsize=46)
        self.grid_columnconfigure(12, minsize=72)
        self.grid_columnconfigure(13, minsize=44)

        # ── Колонка 0: клавиша
        self.key_btn = ttk.Button(self, text=app.tr("press_key"), width=13,
                                  command=self.start_capture)
        self.key_btn.grid(row=0, column=0, padx=(0, 3), sticky="w")

        # ── Колонки 1-2: интервал + «сек»
        self.interval_var = tk.StringVar(value=str(interval))
        self.interval_spin = ttk.Spinbox(
            self, from_=1, to=600, textvariable=self.interval_var,
            width=4, command=self._update_words)
        self.interval_spin.grid(row=0, column=1, padx=(0, 3))
        self.interval_spin.bind("<KeyRelease>", lambda e: self._update_words())

        self.unit_label_1 = ttk.Label(self, text=app.tr("sec"))
        self.unit_label_1.grid(row=0, column=2, sticky="w")

        # ── Колонка 3: словами
        self.words_var = tk.StringVar(value="")
        self.words_label = ttk.Label(self, textvariable=self.words_var,
                                      style="Words.TLabel")
        self.words_label.grid(row=0, column=3, padx=(0, 3), sticky="w")

        # ── Колонки 4-6: ± рандом + «сек»
        ttk.Label(self, text="±").grid(row=0, column=4, sticky="w")
        self.jitter_var = tk.StringVar(value=str(jitter))
        self.jitter_spin = ttk.Spinbox(
            self, from_=0, to=10, textvariable=self.jitter_var, width=3,
            command=self._update_words)
        self.jitter_spin.grid(row=0, column=5, padx=(0, 3))
        self.jitter_spin.bind("<KeyRelease>", lambda e: self._update_words())

        self.unit_label_2 = ttk.Label(self, text=app.tr("sec"))
        self.unit_label_2.grid(row=0, column=6, sticky="w")

        # ── Колонки 7-8: нажатий: [0]
        self.presses_label = ttk.Label(self, text=app.tr("key_presses"),
                                        style="Static.TLabel", anchor="e",
                                        width=9)
        self.presses_label.grid(row=0, column=7, padx=(0, 3), sticky="e")

        self.presses_var = tk.StringVar(value="0")
        self.presses_spin = ttk.Spinbox(
            self, from_=0, to=999999, textvariable=self.presses_var, width=6)
        self.presses_spin.grid(row=0, column=8, padx=(0, 3), sticky="w")

        # ── Колонки 9-10: 💾 ✕
        self.save_btn = ttk.Button(self, text="💾", width=3, command=self.save_row)
        self.save_btn.grid(row=0, column=9, padx=(0, 3))

        self.remove_btn = ttk.Button(self, text="✕", width=3, command=self.remove)
        self.remove_btn.grid(row=0, column=10)

        # ── Колонка 12: комбинация запуска этой строки (Ctrl+F1…Ctrl+F10)
        self.hotkey_btn = ttk.Button(self, text=self.hotkey or "—", width=9,
                                     command=self.start_hotkey_capture)
        self.hotkey_btn.grid(row=0, column=12, padx=(4, 0))

        # ── Колонка 13: один раз / циклически (12.12)
        self.cycle_var = tk.BooleanVar(value=self.cycle)
        self.cycle_switch = ToggleSwitch(self, text="", variable=self.cycle_var,
                                         palette=app.palette, font=("Segoe UI", 9))
        self.cycle_switch.grid(row=0, column=13, padx=(8, 0))
        self.cycle_var.trace_add(
            "write", lambda *_a: self._on_cycle_changed())

        if vk_code is not None:
            self.key_btn.configure(text=vk_to_name(vk_code))

        # ── Всплывающие подсказки
        self.tooltips = [
            ToolTip(self.key_btn, lambda: app.tr("tip_key_button"), app),
            ToolTip(self.interval_spin, lambda: app.tr("tip_interval"), app),
            ToolTip(self.jitter_spin, lambda: app.tr("tip_jitter"), app),
            ToolTip(self.words_label, lambda: app.tr("tip_words"), app),
            ToolTip(self.save_btn, lambda: app.tr("tip_save_row"), app),
            ToolTip(self.remove_btn, lambda: app.tr("tip_remove_row"), app),
            ToolTip(self.presses_spin, lambda: app.tr("tip_presses"), app),
            ToolTip(self.hotkey_btn, lambda: app.tr("tip_row_hotkey"), app),
            ToolTip(self.cycle_switch, lambda: app.tr("tip_row_cycle"), app),
        ]

        self._update_words()

    def _on_cycle_changed(self):
        self.cycle = bool(self.cycle_var.get())

    def start_hotkey_capture(self):
        """Назначить комбинацию этой строке (нажимается на главном экране)."""
        if hasattr(self.app, "start_row_hotkey_capture"):
            self.app.start_row_hotkey_capture(self)

    def get_presses(self):
        """Сколько нажатий сделать. 0 — бесконечно.
        None — в поле не целое число ≥ 0 (см. MacroRow.get_cycles)."""
        return _limit_from_field(self.presses_var)

    def _update_words(self):
        words = format_interval(self.interval_var.get())
        jitter = self.get_jitter()
        if not words:
            self.words_var.set("")
            return
        if jitter > 0:
            self.words_var.set(words + " ±%d" % jitter)
        else:
            self.words_var.set(words)

    def start_capture(self):
        if self.capturing:
            return
        self.capturing = True
        self.key_btn.configure(text=self.app.tr("waiting"))
        threading.Thread(target=self._capture_loop, daemon=True).start()

    def _capture_loop(self):
        time.sleep(0.2)
        deadline = time.time() + 2.0
        while self.capturing and time.time() < deadline:
            any_down = any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in range(8, 256))
            if not any_down:
                break
            time.sleep(0.03)

        while self.capturing:
            for vk in range(8, 256):
                if vk in IGNORED_KEYS:
                    continue
                if user32.GetAsyncKeyState(vk) & 0x8000:
                    for _ in range(20):
                        if not (user32.GetAsyncKeyState(vk) & 0x8000):
                            self._set_key(vk)
                            return
                        time.sleep(0.01)
                    self._set_key(vk)
                    return
            time.sleep(0.02)

    def _set_key(self, vk):
        self.capturing = False
        self.vk_code = vk
        self.after(0, lambda: self.key_btn.configure(text=vk_to_name(vk)))

    def get_interval(self):
        try:
            value = int(self.interval_var.get())
            if 1 <= value <= 600:
                return value
        except (ValueError, TypeError):
            pass
        return 5

    def get_jitter(self):
        try:
            value = int(self.jitter_var.get())
            if 0 <= value <= 10:
                return value
        except (ValueError, TypeError):
            pass
        return 0

    def save_row(self):
        """Сохраняет список строк (вместе с этой) в settings.json.
        Значок «сохранено» — только если запись действительно удалась."""
        try:
            saved = self.app.save_all()
        except Exception:
            saved = False
        if saved is not True:
            return
        try:
            # Меняем иконку на «сохранено» на 1.5 сек
            self.save_btn.configure(text="✅", state="disabled")

            def restore():
                try:
                    self.save_btn.configure(text="💾", state="normal")
                except tk.TclError:
                    pass

            self.after(1500, restore)
        except Exception:
            pass

    def remove(self):
        if self.on_remove:
            self.on_remove(self)


# ================================================================ Основное окно
class AutoKeyApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Clavdius preme")

        self.rows = []
        self.running = False
        self.threads = []
        self.stop_events = []
        self._workers = []          # все потоки нажатий (и уже остановленные)
        self._run_id = 0            # номер запуска: «стоп» от старого не трогает новый
        self.total_frames = 0
        self.lock = threading.Lock()

        self.settings = load_settings()
        self.settings_unreadable = _SAVE_BLOCKED
        # Испорченные записи макросов (не словари) заменяем пустышкой:
        # номера остальных макросов при этом не сдвигаются
        macros = self.settings.get("macros")
        if isinstance(macros, list):
            self.settings["macros"] = [
                m if isinstance(m, dict) else {"name": "?", "events": []}
                for m in macros]
        # Язык: ru / en
        self.lang = self.settings.get("lang", "ru")
        if self.lang not in ("ru", "en"):
            self.lang = "ru"

        # self.theme — это ВЫБОР (light / dark / auto),
        # а окно красится в resolve_theme(self.theme).
        self.theme = self.settings.get("theme", "light")
        if self.theme not in ("light", "dark", "auto"):
            self.theme = "light"

        # ── Пресеты строк (12.12): короткие наборы «Игра», «Работа»
        self._rows_loaded = False
        self.load_presets()

        self.hotkey_key = 0x79
        self.hotkey_ctrl = True
        self.hotkey_alt = False
        self.hotkey_shift = False
        self.capturing_hotkey = False
        self.hotkey_running = True
        # ── Свои комбинации у строк (12.12): строка → «Ctrl+F3»
        self._capture_row = None        # строке назначают комбинацию
        self._capture_deadline = 0.0
        self._capture_was_down = True
        self._active_rows = {}          # id(строка) -> stop_event
        self._error_said = set()
        self.macro_editor = None
        self._macro_cycles = {}
        self._load_hotkey()

        # Запись макроса F11 / F12 — глобальный перехватчик клавиатуры
        self._rec_queue = queue.Queue()
        self.recorder = None
        self.key_hook = None
        if HAS_RECORDER:
            self.recorder = recorder.RecorderState(
                can_start=lambda: not self.running and not self.capturing_hotkey,
                notify=self._rec_queue.put)
            self.key_hook = keyhook.KeyboardHook(self.recorder.on_key)
            if not self.key_hook.start():
                self.key_hook = None

        self.tray = None
        self.theme_var = tk.StringVar(value=self.theme)
        self.human_var = tk.BooleanVar(value=True)

        # Автозагрузка — по факту реестра (exe перенесли — путь обновится);
        # «свёрнутым» — из настроек
        try:
            autostart_on = autostart_refresh()
        except Exception:
            autostart_on = False
        # None — запись есть (галочка стоит), но указывает на старое место
        self.autostart_var = tk.BooleanVar(value=autostart_on is not False)
        self.autostart_stale = autostart_on is None
        self.start_minimized = self.settings.get("start_minimized") is True
        self.start_min_var = tk.BooleanVar(value=self.start_minimized)
        if self.start_minimized:
            # Окно не показываем вовсе — уйдёт в трей, как только появится значок
            try:
                self.root.withdraw()
            except Exception:
                pass

        self.palette = apply_theme(self.root, resolve_theme(self.theme))
        self._build_ui()
        self._rebuild_add_menu()
        self.status_var.set(self._idle_status())
        if self.settings_unreadable:
            messagebox.showwarning(self.tr("app_title"), self.tr("settings_unreadable"))
        if self.autostart_stale:
            messagebox.showwarning(self.tr("app_title"), self.tr("err_autostart_moved"))

        threading.Thread(target=self._row_hotkey_loop, daemon=True).start()
        self.root.after(50, self._poll_recorder)

        self.root.update_idletasks()
        self.root.update()
        self._setup_tray()
        if self.start_minimized:
            self._finish_start_minimized()

        self.root.protocol("WM_DELETE_WINDOW", self.hide_to_tray)

        # Sysinfo — собираем в фоне, чтобы не тормозить запуск
        threading.Thread(target=self._load_sysinfo, daemon=True).start()

    def _idle_status(self):
        """Статус «остановлено»; если перехватчик не встал — с пометкой,
        что запись F11 недоступна."""
        text = self.tr("stopped")
        if HAS_RECORDER and self.key_hook is None:
            text += " · " + self.tr("rec_unavailable")
        return text

    def _load_sysinfo(self):
        """Собирает sysinfo в фоне и обновляет метку через root.after."""
        try:
            info = collect_sysinfo(self.lang)
        except Exception:
            info = ""
        if info:
            self.root.after(0, lambda: self.sysinfo_var.set(info))

    def tr(self, key):
        """Текст по ключу на текущем языке."""
        if HAS_I18N and i18n is not None:
            return i18n.get(self.lang, key)
        fallback = {
            "app_title": "Clavdius preme", "theme": "Тема:",
            "theme_light": "Светлая", "theme_dark": "Тёмная",
            "theme_auto": "Как в системе", "help_button": "Справка",
        }
        return fallback.get(key, key)

    def _build_ui(self):
        self.root.minsize(900, 160)

        # ════════════════════════════════════════════════════════
        # ЗАГОЛОВОК
        # ════════════════════════════════════════════════════════
        top = ttk.Frame(self.root)
        top.pack(fill="x", padx=12, pady=(10, 4))

        self.title_label = ttk.Label(top, text=self.tr("app_title"), style="Title.TLabel")
        self.title_label.pack(side="left")

        # Справка — самая правая в шапке
        self.help_button = ttk.Button(top, text=self.tr("help_button"), width=9,
                                      command=self.show_help)
        self.help_button.pack(side="right", padx=(8, 0))

        # Сохранить — левее справки
        self.save_all_button = ttk.Button(top, text=self.tr("save_all"), width=12,
                                          command=self.save_all)
        self.save_all_button.pack(side="right", padx=(8, 0))

        # Редактор макросов — левее
        self.macro_button = ttk.Button(top, text=self.tr("macro_button"), width=20,
                                        command=self.open_macro_editor)
        self.macro_button.pack(side="right", padx=(8, 0))

        # Переключатель языка
        self.lang_var = tk.StringVar(value=self.lang)
        lang_box = ttk.Frame(top)
        lang_box.pack(side="right", padx=(8, 0))
        self.lang_buttons = []
        for code_lang, label in (("ru", "Rus"), ("en", "Eng")):
            rb = ttk.Radiobutton(lang_box, text=label, value=code_lang,
                                 variable=self.lang_var,
                                 command=self.on_language_change)
            rb.pack(side="left", padx=(0, 4))
            self.lang_buttons.append(rb)

        # Тема
        theme_box = ttk.Frame(top)
        theme_box.pack(side="right")
        self.theme_label = ttk.Label(theme_box, text=self.tr("theme"), style="Static.TLabel")
        self.theme_label.pack(side="left", padx=(0, 6))
        self.theme_buttons = {}
        theme_texts = {
            "light": self.tr("theme_light"),
            "dark": self.tr("theme_dark"),
            "auto": self.tr("theme_auto"),
        }
        for choice in THEME_CHOICES:
            button = ttk.Radiobutton(theme_box, text=theme_texts[choice], value=choice,
                                     variable=self.theme_var,
                                     command=self.on_theme_change)
            button.pack(side="left", padx=(0, 6))
            self.theme_buttons[choice] = button

        # ════════════════════════════════════════════════════════
        # Человечность + подсказка трея
        # ════════════════════════════════════════════════════════
        options_row = ttk.Frame(self.root)
        options_row.pack(fill="x", padx=12, pady=(0, 6))

        self.human_check = ToggleSwitch(
            options_row, text=self.tr("humanize"), variable=self.human_var,
            palette=self.palette)
        self.human_check.pack(side="left")

        # 11.12.2026: «Человечность» — всегда слева (относится к клавишам),
        # автозагрузка и трей — прижаты к правому краю (настройки программы)
        self.start_min_check = ToggleSwitch(
            options_row, text=self.tr("start_minimized"), variable=self.start_min_var,
            command=self.on_start_minimized_toggle, palette=self.palette)
        self.start_min_check.pack(side="right")

        self.autostart_check = ToggleSwitch(
            options_row, text=self.tr("autostart"), variable=self.autostart_var,
            command=self.on_autostart_toggle, palette=self.palette)
        self.autostart_check.pack(side="right", padx=(0, 24))

        # ════════════════════════════════════════════════════════
        # Строки клавиш — БЕЗ прокрутки (максимум 12 строк)
        # ════════════════════════════════════════════════════════
        self.rows_frame = ttk.Frame(self.root)
        self.rows_frame.pack(fill="x", padx=12, pady=(0, 2))

        # Кнопка «+ Добавить клавишу / макрос» — отдельной строкой
        add_row = ttk.Frame(self.root)
        add_row.pack(fill="x", padx=12, pady=(4, 0))

        self.add_button = tk.Menubutton(
            add_row, text=self.tr("add_key"),
            relief="raised", borderwidth=1, padx=8, pady=2)
        self.add_button.pack(side="left")

        self.add_menu = tk.Menu(self.add_button, tearoff=0)
        self.add_button.configure(menu=self.add_menu)

        # ════════════════════════════════════════════════════════
        # СТАРТ / СТОП — всё в одну строку внутри рамки
        # ════════════════════════════════════════════════════════
        self.hotkey_frame = ttk.Frame(self.root, relief="solid", borderwidth=1)
        # ⚠️ side="bottom" — панель «Старт / стоп» всегда внизу, над sysinfo
        self.hotkey_frame.pack(fill="x", side="bottom", padx=12, pady=(4, 4))

        hotkey_row = ttk.Frame(self.hotkey_frame)
        hotkey_row.pack(fill="x", padx=8, pady=6)

        # ── Пресеты строк (12.12): короткие наборы «Игра», «Работа»
        self.preset_label = ttk.Label(hotkey_row, text=self.tr("preset"),
                                      style="Static.TLabel")
        self.preset_label.pack(side="left", padx=(0, 6))

        self.preset_btn = ttk.Button(hotkey_row, text=self.preset_name, width=16,
                                     command=self._open_preset_menu)
        self.preset_btn.pack(side="left", padx=(0, 6))

        self.preset_save_btn = ttk.Button(hotkey_row, text=self.tr("preset_save"),
                                          command=self.preset_save_as)
        self.preset_save_btn.pack(side="left", padx=(0, 4))

        
        self.status_var = tk.StringVar(value=self.tr("stopped"))
        self.status_label = ttk.Label(hotkey_row, textvariable=self.status_var,
                                       style="Dynamic.TLabel")
        self.status_label.pack(side="right", padx=(6, 0))

        # «нажатий:» — статично (акцент), число — меняется (белый)
        self.counter_word_label = ttk.Label(hotkey_row, text=self.tr("counter_word"),
                                             style="Static.TLabel")
        self.counter_word_label.pack(side="right", padx=(6, 0))

        self.counter_var = tk.StringVar(value="0")
        self.counter_label = ttk.Label(hotkey_row, textvariable=self.counter_var,
                                        style="Dynamic.TLabel")
        self.counter_label.pack(side="right", padx=(6, 0))

        # ════════════════════════════════════════════════════════
        # SYSINFO
        # ════════════════════════════════════════════════════════
        self.sysinfo_var = tk.StringVar(value="")
        self.sysinfo_label = tk.Label(
            self.root,
            textvariable=self.sysinfo_var,
            font=("Segoe UI", 8),
            anchor="center",
            background=self.palette["bg"],
            foreground=self.palette.get("static", self.palette["accent"]))
        self.sysinfo_label.pack(fill="x", side="bottom", padx=12, pady=(0, 6))

        # ⚠️ Перепаковываем «Старт/стоп» ПОСЛЕ sysinfo:
        #    в Tk первый bottom-виджет оказывается ниже, значит hotkey встанет
        #    НАД sysinfo — как требует Алекс.
        self.hotkey_frame.pack_forget()
        self.hotkey_frame.pack(fill="x", side="bottom", padx=12, pady=(4, 4))

        # ── Размер по умолчанию: 920x440 (как на скрине Алекса).
        #    Если строк много — окно вырастет (см. _fit_window).
        self.DEFAULT_WIDTH = 920
        self.DEFAULT_HEIGHT = 440
        self.root.minsize(920, 160)
        self.root.update_idletasks()
        try:
            screen_width = self.root.winfo_screenwidth()
            screen_height = self.root.winfo_screenheight()
            x = (screen_width - self.DEFAULT_WIDTH) // 2
            y = (screen_height - self.DEFAULT_HEIGHT) // 2
            self.root.geometry("%dx%d+%d+%d" % (
                self.DEFAULT_WIDTH, self.DEFAULT_HEIGHT,
                max(x, 0), max(y, 0)))
        except Exception:
            pass

        # ════════════════════════════════════════════════════════
        # ПОДСКАЗКИ
        # ════════════════════════════════════════════════════════
        tr = self.tr
        self.tooltips = [
            ToolTip(self.human_check, lambda: tr("tip_humanize"), self),
            ToolTip(self.autostart_check, lambda: tr("tip_autostart"), self),
            ToolTip(self.start_min_check, lambda: tr("tip_start_minimized"), self),
            ToolTip(self.help_button, lambda: tr("tip_help"), self),
            ToolTip(self.save_all_button, lambda: tr("tip_save_all"), self),
            ToolTip(self.add_button, lambda: tr("tip_add_key"), self),
            ToolTip(self.sysinfo_label, lambda: tr("tip_sysinfo"), self),
            ToolTip(self.status_label, lambda: tr("tip_status"), self),
        ]
        for radiobutton in self.theme_buttons.values():
            self.tooltips.append(ToolTip(radiobutton, lambda: tr("tip_theme"), self))
        for radiobutton in self.lang_buttons:
            self.tooltips.append(ToolTip(radiobutton, lambda: tr("tip_lang"), self))

    def _fit_window(self):
        """Растит окно, если содержимое выше текущей высоты (ничего не обрезать)."""
        try:
            self.root.update_idletasks()
            req_h = self.root.winfo_reqheight()
            cur_h = self.root.winfo_height()
            default_h = getattr(self, "DEFAULT_HEIGHT", 440)
            default_w = getattr(self, "DEFAULT_WIDTH", 920)
            need_h = max(req_h, default_h)
            need_w = max(self.root.winfo_width(), default_w)
            if req_h > cur_h or cur_h < default_h:
                self.root.geometry("%dx%d" % (need_w, need_h))
        except Exception:
            pass

    def show_help(self):
        """Открывает окно справки."""
        window = tk.Toplevel(self.root)
        window.title(self.tr("help_title"))
        window.geometry("620x680")
        window.minsize(520, 480)
        window.transient(self.root)
        window.grab_set()

        palette = self.palette
        try:
            if os.path.exists(ICON_FILE):
                window.iconbitmap(ICON_FILE)
        except Exception:
            pass

        window.configure(bg=palette["bg"])

        # Панель с названием программы и QR-кодами справа.
        if HAS_I18N and help_texts is not None:
            source = help_texts.HELP_EN if self.lang == "en" else help_texts.HELP_RU
            help_title = next((value for kind, value in source if kind == "title"),
                              self.tr("app_title"))
            help_sub = next((value for kind, value in source if kind == "sub"), "")
        else:
            help_title = self.tr("app_title")
            help_sub = ""
        window._qr_images = []
        window._qr_labels = []
        head = tk.Frame(window, bg=palette["entry_bg"])
        head.pack(fill="x", padx=16, pady=(14, 0))
        titles_head = tk.Frame(head, bg=palette["entry_bg"])
        titles_head.pack(side="left", fill="x", expand=True)
        tk.Label(titles_head, text=help_title, bg=palette["entry_bg"],
                 fg=palette.get("title", palette["fg"]),
                 font=("Segoe UI", 18, "bold"), anchor="w").pack(fill="x", pady=(8, 0))
        if help_sub:
            tk.Label(titles_head, text=help_sub, bg=palette["entry_bg"],
                     fg=palette["muted"], font=("Segoe UI", 10),
                     anchor="w").pack(fill="x")
        qr_box = tk.Frame(head, bg=palette["entry_bg"])
        qr_box.pack(side="right", padx=(8, 10), pady=(4, 4))
        suffix = "_orange" if resolve_theme(self.theme) == "light" else ""
        from PIL import ImageTk
        for label, filename in (("Boosty", f"qr_boosty{suffix}.png"),
                                ("Сбер" if self.lang != "en" else "Sber",
                                 f"qr_sber{suffix}.png")):
            path = _resource_path(filename)
            if not os.path.exists(path):
                continue
            try:
                im = PILImage.open(path).convert("RGBA")
                im.thumbnail((80, 80), PILImage.LANCZOS)
                photo = ImageTk.PhotoImage(im)
            except Exception:
                continue
            window._qr_images.append(photo)
            block = tk.Frame(qr_box, bg=palette["entry_bg"])
            block.pack(side="left", padx=(0, 10))
            lbl = tk.Label(block, text=label, bg=palette["entry_bg"],
                           fg=palette["accent"], font=("Segoe UI", 9, "bold"))
            lbl.pack()
            window._qr_labels.append(lbl)
            tk.Label(block, image=photo, bg=palette["entry_bg"], bd=0).pack(pady=(2, 0))
        tk.Frame(window, bg=palette["border"], height=1).pack(fill="x", padx=16)

        text_frame = ttk.Frame(window)
        text_frame.pack(fill="both", expand=True, padx=16, pady=(8, 6))

        text = tk.Text(
            text_frame,
            wrap="word",
            font=("Segoe UI", 10),
            background=palette["entry_bg"],
            foreground=palette["fg"],
            insertbackground=palette["fg"],
            relief="flat",
            borderwidth=1,
            highlightthickness=1,
            highlightbackground=palette["border"],
            highlightcolor=palette["border"],
            padx=12,
            pady=10,
        )
        scrollbar = ttk.Scrollbar(text_frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scrollbar.set)
        # Полоса прокрутки справки — яркая, чтобы её было видно на тёмной теме
        try:
            ttk.Style(window).configure(
                "Help.Vertical.TScrollbar",
                background=palette["accent"], troughcolor=palette["entry_bg"],
                bordercolor=palette["border"], arrowcolor=palette["bg"],
                width=14, borderwidth=0)
            scrollbar.configure(style="Help.Vertical.TScrollbar")
        except Exception:
            pass

        # Сначала полоса — иначе текст с expand забирает всю ширину и ей
        # остаётся 1 пиксель (проверено 12.12: ширина была 1, не видна)
        scrollbar.pack(side="right", fill="y", padx=(8, 0))
        text.pack(side="left", fill="both", expand=True)

        # Колесо мыши над любым местом окна листает справку
        def on_wheel(event):
            text.yview_scroll(int(-1 * (event.delta / 120)), "units")
            return "break"

        window.bind("<MouseWheel>", on_wheel)
        text.bind("<MouseWheel>", on_wheel)

        # Текст справки — из help_texts (ru / en)
        if HAS_I18N and help_texts is not None:
            source = help_texts.HELP_EN if self.lang == "en" else help_texts.HELP_RU
            content = []
            for kind, value in source:
                if kind == "about_version" and value in ("Версия", "Version"):
                    content.append((kind, "%s %s" % (value, VERSION)))
                else:
                    content.append((kind, value))
        else:
            content = [("title", "Clavdius preme"), ("body", "Help unavailable")]

        # Заголовок и подзаголовок уже в верхней панели.
        content = [item for item in content if item[0] not in ("title", "sub")]
        while content and content[0][0] == "space":
            content.pop(0)

        for kind, value in content:
            if kind == "head":
                text.insert("end", value + "\n", "head")
            elif kind == "body":
                text.insert("end", value + "\n", "body")
            elif kind == "list":
                text.insert("end", "•  " + value + "\n", "body")
            elif kind == "about_title":
                text.insert("end", value + "\n", "about_title")
            elif kind == "about_version":
                text.insert("end", value + "\n", "about_version")
            else:
                text.insert("end", "\n")

        text.tag_configure("title", font=("Segoe UI", 18, "bold"),
                           foreground=palette.get("title", palette["fg"]),
                           spacing3=2)
        text.tag_configure("sub", font=("Segoe UI", 10),
                           foreground=palette.get("muted_accent", palette["muted"]),
                           spacing3=8)
        text.tag_configure("head", font=("Segoe UI", 12, "bold"),
                           foreground=palette.get("words", palette["accent"]),
                           spacing1=6, spacing3=2)
        text.tag_configure("body", font=("Segoe UI", 10),
                           foreground=palette["fg"], lmargin1=4, lmargin2=4,
                           spacing1=2, spacing3=2)
        text.tag_configure("about_title", font=("Segoe UI", 14, "bold"),
                           foreground=palette.get("title", palette["fg"]),
                           spacing1=4, spacing3=2)
        text.tag_configure("about_version", font=("Segoe UI", 10),
                           foreground=palette.get("muted_accent", palette["muted"]),
                           lmargin1=4, lmargin2=4)

        text.configure(state="disabled")

        # Кнопка «Закрыть»
        buttons = ttk.Frame(window)
        buttons.pack(fill="x", padx=16, pady=(0, 14))

        close_button = ttk.Button(buttons, text=self.tr("help_close"),
                                  command=window.destroy)
        close_button.pack(side="right")

        window.bind("<Escape>", lambda event: window.destroy())
        close_button.focus_set()

    def on_language_change(self):
        """Сменили язык — применяем ко всем надписям."""
        self.lang = self.lang_var.get()
        self.settings["lang"] = self.lang
        save_settings(self.settings)
        self._apply_language()

    def _apply_language(self):
        """Обновляет все текстовые надписи на текущем языке."""
        try:
            self.title_label.configure(text=self.tr("app_title"))
            self.help_button.configure(text=self.tr("help_button"))
            self.save_all_button.configure(text=self.tr("save_all"))
            self.theme_label.configure(text=self.tr("theme"))
            self.human_check.set_text(self.tr("humanize"))
            self.autostart_check.set_text(self.tr("autostart"))
            self.start_min_check.set_text(self.tr("start_minimized"))
            self.add_button.configure(text=self.tr("add_key"))
            self.counter_word_label.configure(text=self.tr("counter_word"))
            self.preset_label.configure(text=self.tr("preset"))
            self.preset_save_btn.configure(text=self.tr("preset_save"))
            self._refresh_preset_box()
            self.macro_button.configure(text=self.tr("macro_button"))
            theme_texts = {
                "light": self.tr("theme_light"),
                "dark": self.tr("theme_dark"),
                "auto": self.tr("theme_auto"),
            }
            for choice, button in self.theme_buttons.items():
                button.configure(text=theme_texts[choice])
        except Exception:
            pass

        # Статус
        self._show_record_status()
        self._update_counter()

        # Строки клавиш — тексты «сек» и кнопки
        for row in self.rows:
            try:
                row.unit_label_1.configure(text=self.tr("sec"))
                row.unit_label_2.configure(text=self.tr("sec"))
                if row.vk_code is None and row.key_btn.cget("text") in ("Жду…", "Waiting…"):
                    row.key_btn.configure(text=self.tr("waiting"))
                elif row.vk_code is None:
                    row.key_btn.configure(text=self.tr("press_key"))
                else:
                    row.key_btn.configure(text=vk_to_name(row.vk_code))
            except Exception:
                pass

        # Меню трея
        if self.tray is not None:
            try:
                self.tray.rebuild_menu(self)
            except Exception:
                pass

        # Статический текст подсказки по умолчанию

    # ════════════════════════════════════════════════════════════
    #  МАКРОСЫ
    # ════════════════════════════════════════════════════════════
    def open_macro_editor(self):
        """Открывает редактор макросов."""
        if not HAS_MACRO_EDITOR:
            return
        if self.macro_editor is not None:
            try:
                self.macro_editor.window.lift()
                self.macro_editor.window.focus_force()
            except Exception:
                pass
            return
        try:
            self.macro_editor = macro_editor.MacroEditor(self, [])
        except Exception:
            self.macro_editor = None

    def on_macro_accepted(self, events, name=None, editing_index=None):
        """Вызывается редактором при сохранении макроса.

        True — сохранено на диск. False — не удалось: в памяти макрос
        остаётся, редактор НЕ закрывается (иначе запись пропала бы).
        """
        macros = self.settings.get("macros")
        if not isinstance(macros, list):
            macros = []

        if name is None:
            name = "%s %d" % (self.tr("macro_default_name"), len(macros) + 1)

        # Изменения готовятся на КОПИИ настроек и становятся «живыми» только
        # после успешной записи на диск: неудачный OK не оставляет следов
        # (повтор не создаст второй макрос, Отмена после ошибки — настоящая)
        events = [dict(event) for event in events]
        new_macros = [dict(m) if isinstance(m, dict) else m for m in macros]
        editing = editing_index is not None and 0 <= editing_index < len(new_macros)
        if editing:
            new_macros[editing_index]["name"] = name
            new_macros[editing_index]["events"] = events
        else:
            new_macros.append({"name": name, "events": events})
        new_settings = dict(self.settings)
        new_settings["macros"] = new_macros

        if not save_settings(new_settings):
            messagebox.showerror(self.tr("app_title"), self.tr("err_save"))
            return False

        self.settings = new_settings
        if editing:
            for row in self.rows:
                if isinstance(row, MacroRow) and row.macro_index == editing_index:
                    row.macro_name = name
                    row.name_label.configure(text="▶ " + name)
        self._rebuild_add_menu()
        self.macro_editor = None
        return True

    def _rows_to_settings(self):
        """Строки панели → список для settings.json (порядок сохраняется).
        None — в каком-то поле лимита не целое число (сохранять нельзя)."""
        data = []
        for row in self.rows:
            if isinstance(row, MacroRow):
                cycles = row.get_cycles()
                if cycles is None:
                    return None
                entry = {"type": "macro", "macro": row.macro_index,
                         "cycles": cycles}
                if getattr(row, "hotkey", None):
                    entry["hotkey"] = row.hotkey
                if getattr(row, "cycle", True) is False:
                    entry["cycle"] = False
                data.append(entry)
            elif row.vk_code is not None:
                presses = row.get_presses()
                if presses is None:
                    return None
                entry = {"vk": row.vk_code,
                         "interval": row.get_interval(),
                         "jitter": row.get_jitter(),
                         "presses": presses}
                if getattr(row, "hotkey", None):
                    entry["hotkey"] = row.hotkey
                if getattr(row, "cycle", True) is False:
                    entry["cycle"] = False
                data.append(entry)
        return data

    def restore_rows(self):
        """Восстанавливает строки панели из settings.json. Возвращает число строк."""
        saved = self.settings.get("keys")
        if not isinstance(saved, list):
            return 0
        macros = self.settings.get("macros", [])
        if not isinstance(macros, list):
            macros = []
        for item in saved:
            if not isinstance(item, dict):
                continue
            # Сначала проверить и перевести ВСЕ числа, потом создавать строку:
            # испорченный лимит не должен превратиться в «0 = бесконечно»
            # Лимиты — только целые ≥ 0 (0 = бесконечно — его нельзя получить
            # «случайно» из -1, 0.5 или испорченного числа); строку с плохим
            # числом пропускаем целиком
            try:
                if item.get("type") == "macro":
                    index = _whole(item.get("macro", -1), allow_negative=True)
                    cycles = _whole(item.get("cycles", 0))
                    if not (0 <= index < len(macros)):
                        continue
                    self.add_macro_row(index)
                    self.rows[-1].cycles_var.set(str(cycles))
                    _apply_row_settings(self.rows[-1], item)
                else:
                    vk = item.get("vk")
                    if not isinstance(vk, int) or isinstance(vk, bool) or not (8 <= vk <= 255):
                        continue
                    interval = _whole(item.get("interval", 5))
                    jitter = _whole(item.get("jitter", 0))
                    presses = _whole(item.get("presses", 0))
                    if len(self.rows) >= 12:
                        continue
                    self.add_row(vk, interval, jitter)
                    self.rows[-1].presses_var.set(str(presses))
                    _apply_row_settings(self.rows[-1], item)
            except (TypeError, ValueError, OverflowError):
                continue
        return len(self.rows)

    def _load_hotkey(self):
        """Комбинация старт/стоп из settings.json (если сохранена)."""
        hotkey = self.settings.get("hotkey")
        if not isinstance(hotkey, dict):
            return
        vk = hotkey.get("vk")
        # F11/F12 заняты записью макроса — такую комбинацию не берём
        if (isinstance(vk, int) and 8 <= vk <= 255 and vk not in IGNORED_KEYS
                and vk not in RESERVED_KEYS):
            self.hotkey_key = vk
            self.hotkey_ctrl = bool(hotkey.get("ctrl"))
            self.hotkey_alt = bool(hotkey.get("alt"))
            self.hotkey_shift = bool(hotkey.get("shift"))

    # ── Пресеты строк (решение Алекса 12.12)
    def _presets(self):
        """Словарь пресетов: имя → список строк. Всегда возвращает словарь."""
        presets = self.settings.get("presets")
        if not isinstance(presets, dict):
            presets = {}
            self.settings["presets"] = presets
        return presets

    def load_presets(self):
        """Пресеты из настроек. Старый файл без пресетов — один «Основной»."""
        presets = self.settings.get("presets")
        if not isinstance(presets, dict):
            presets = {}
        if not presets:
            keys = self.settings.get("keys")
            presets[self.tr("preset_default")] = (
                list(keys) if isinstance(keys, list) else [])
        for name in list(presets):
            if not isinstance(presets[name], list):
                presets[name] = []
        current = self.settings.get("preset")
        if current not in presets:
            current = next(iter(presets))
        self.settings["presets"] = presets
        self.preset_name = current
        self.settings["preset"] = current
        self.settings["keys"] = presets[current]

    def _refresh_preset_box(self):
        """Обновить подпись кнопки пресета."""
        try:
            self.preset_btn.configure(text=self.preset_name)
        except Exception:
            pass

    def _open_preset_menu(self):
        """Меню пресетов: переключение, сохранение, удаление."""
        menu = tk.Menu(self.root, tearoff=0)
        colors = self.palette
        try:
            menu.configure(background=colors["bg"], foreground=colors["fg"],
                           activebackground=colors["accent"],
                           activeforeground=colors["bg"], borderwidth=1)
        except Exception:
            pass
        for name in self._presets():
            mark = "● " if name == self.preset_name else "   "
            menu.add_command(label=mark + name,
                             command=lambda n=name: self.switch_preset(n))
        menu.add_separator()
        menu.add_command(label=self.tr("preset_save"), command=self.preset_save_as)
        menu.add_command(label=self.tr("preset_delete"), command=self.preset_delete)
        try:
            x = self.preset_btn.winfo_rootx()
            y = self.preset_btn.winfo_rooty() + self.preset_btn.winfo_height()
            menu.tk_popup(x, y)
        finally:
            try:
                menu.grab_release()
            except Exception:
                pass

    def _rebuild_rows(self):
        """Перерисовать панель из settings["keys"] (смена пресета)."""
        for row in list(self.rows):
            try:
                row.destroy()
            except Exception:
                pass
        self.rows = []
        self.restore_rows()
        self._fit_window()
        self._update_counter()

    def switch_preset(self, name):
        """Переключить набор строк. Текущий набор сохраняется."""
        presets = self._presets()
        if name == self.preset_name or name not in presets:
            self._refresh_preset_box()
            return
        if self.running:
            messagebox.showwarning(self.tr("app_title"),
                                   self.tr("preset_need_stop"))
            self._refresh_preset_box()
            return
        rows = self._rows_to_settings()
        if rows is None:
            messagebox.showerror(self.tr("app_title"), self.tr("err_bad_limit"))
            self._refresh_preset_box()
            return
        presets[self.preset_name] = rows
        self.settings["preset"] = name
        self.settings["keys"] = presets[name]
        self.preset_name = name
        self._rebuild_rows()
        self._refresh_preset_box()
        save_settings(self.settings)

    def preset_save_as(self):
        """Сохранить текущие строки как новый пресет (или заменить старый)."""
        name = simpledialog.askstring(self.tr("preset_save"),
                                      self.tr("preset_new_name"),
                                      parent=self.root)
        if name is None:
            return
        name = name.strip()
        if not name:
            return
        rows = self._rows_to_settings()
        if rows is None:
            messagebox.showerror(self.tr("app_title"), self.tr("err_bad_limit"))
            return
        presets = self._presets()
        if name in presets and not messagebox.askyesno(
                self.tr("preset_save"), self.tr("preset_overwrite") % name):
            self._refresh_preset_box()
            return
        presets[name] = rows
        self.settings["preset"] = name
        self.preset_name = name
        self.settings["keys"] = rows
        self._refresh_preset_box()
        save_settings(self.settings)

    def preset_delete(self):
        """Удалить текущий пресет (последний удалять нельзя)."""
        presets = self._presets()
        if len(presets) <= 1:
            messagebox.showinfo(self.tr("preset_delete"),
                                self.tr("preset_last"))
            return
        if not messagebox.askyesno(self.tr("preset_delete"),
                                   self.tr("preset_confirm") % self.preset_name):
            return
        presets.pop(self.preset_name, None)
        name = next(iter(presets))
        self.settings["preset"] = name
        self.preset_name = name
        self.settings["keys"] = presets[name]
        self._rebuild_rows()
        self._refresh_preset_box()
        save_settings(self.settings)

    def _autosave_rows(self):
        """Тихо сохранить строки (выход, сворачивание). Плохие числа — не пишем."""
        if not getattr(self, "_rows_loaded", False):
            return False
        try:
            rows = self._rows_to_settings()
            if rows is None:
                return False
            self.settings["keys"] = rows
            presets = self.settings.get("presets")
            if (isinstance(presets, dict)
                    and getattr(self, "preset_name", None) in presets):
                presets[self.preset_name] = rows
            self.settings["theme"] = self.theme
            self.settings["lang"] = self.lang
            return bool(save_settings(self.settings))
        except Exception:
            return False

    def _remember_preset(self, rows):
        """Записать строки в текущий пресет (для save_all)."""
        presets = self.settings.get("presets")
        if isinstance(presets, dict) and getattr(self, "preset_name", None) in presets:
            presets[self.preset_name] = rows

    def save_all(self):
        """Сохраняет ВСЁ: клавиши и макросы панели, тему, язык, комбинацию."""
        rows = self._rows_to_settings()
        if rows is None:
            messagebox.showerror(self.tr("app_title"), self.tr("err_bad_limit"))
            return False
        self.settings["keys"] = rows
        self._remember_preset(rows)
        self.settings["theme"] = self.theme
        self.settings["lang"] = self.lang
        self.settings["hotkey"] = {
            "vk": self.hotkey_key,
            "ctrl": self.hotkey_ctrl,
            "alt": self.hotkey_alt,
            "shift": self.hotkey_shift,
        }
        if not save_settings(self.settings):
            messagebox.showerror(self.tr("app_title"), self.tr("err_save"))
            return False

        # Визуальная обратная связь
        try:
            original = self.save_all_button.cget("text")
            self.save_all_button.configure(text="✅ " + self.tr("saved"), state="disabled")

            def restore():
                try:
                    self.save_all_button.configure(text=original, state="normal")
                except tk.TclError:
                    pass

            self.root.after(1500, restore)
        except Exception:
            pass
        return True

    def on_theme_change(self):
        self.theme = self.theme_var.get()          # light / dark / auto
        self.palette = apply_theme(self.root, resolve_theme(self.theme))
        try:
            self.sysinfo_label.configure(
                background=self.palette["bg"],
                foreground=self.palette.get("static", self.palette["accent"]))
        except Exception:
            pass
        self.settings["theme"] = self.theme
        save_settings(self.settings)
        # тумблеры рисуются на Canvas — перекрашиваем их вручную
        for row in getattr(self, "rows", []):
            try:
                row.cycle_switch.apply_palette(self.palette)
            except Exception:
                pass
        for widget in (getattr(self, "human_check", None),
                       getattr(self, "autostart_check", None),
                       getattr(self, "start_min_check", None)):
            if widget is not None:
                try:
                    widget.apply_palette(self.palette)
                except Exception:
                    pass

    def _setup_tray(self):
        """Создаёт иконку в трее через pystray."""
        try:
            self.tray = TrayIcon(self, ICON_FILE)
            self.tray.run()
        except Exception:
            self.tray = None

    def hide_to_tray(self):
        """Прячет окно в трей. Нет работающей и ВИДИМОЙ иконки в трее —
        только сворачивает: иначе окно не вернуть и программу не закрыть
        (pystray запускает значок в своём потоке и может тихо не справиться)."""
        self._autosave_rows()
        icon = getattr(self.tray, "icon", None) if self.tray is not None else None
        if icon is None or not getattr(icon, "visible", False):
            self.root.iconify()
            return
        self.root.withdraw()

    def on_autostart_toggle(self):
        """Галочка «Запускать вместе с Windows»: пишет или убирает ключ Run.
        Не вышло — сообщение, а галочка возвращается к тому, что в реестре."""
        want = bool(self.autostart_var.get())
        if not autostart_set(want):
            messagebox.showerror(self.tr("app_title"), self.tr("err_autostart"))
        self.autostart_var.set(autostart_get() is not None)

    def on_start_minimized_toggle(self):
        """Галочка «Запускать свёрнутым в трей» — в настройки (на следующий запуск)."""
        want = bool(self.start_min_var.get())
        settings = dict(self.settings, start_minimized=want)
        if not save_settings(settings):
            self.start_min_var.set(self.start_minimized)
            messagebox.showerror(self.tr("app_title"), self.tr("err_start_minimized"))
            return
        self.settings = settings
        self.start_minimized = want

    START_MIN_WAIT = 3.0     # сек: дольше значок в трее не ждём

    def _finish_start_minimized(self, deadline=None):
        """Запуск свёрнутым: окно скрыто с самого начала. Значок в трее
        появился — так и остаёмся (открыть — двойной клик по значку).
        Не появился за START_MIN_WAIT — окно сворачивается на панель задач:
        иначе его не вернуть и программу не закрыть."""
        if deadline is None:
            deadline = time.monotonic() + self.START_MIN_WAIT
        icon = getattr(self.tray, "icon", None) if self.tray is not None else None
        if icon is not None and getattr(icon, "visible", False):
            return
        if time.monotonic() < deadline:
            try:
                self.root.after(100, self._finish_start_minimized, deadline)
                return
            except Exception:
                pass
        try:
            self.root.deiconify()
            self.root.iconify()
        except Exception:
            pass

    def show_window(self):
        """Показывает окно из трея."""
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def quit_app(self):
        """Полный выход: останавливает работу, убирает иконку, закрывает окно."""
        self._autosave_rows()       # строки не потеряются, если забыли «Сохранить»
        self._quitting = True       # новых запусков и нажатий больше нет
        self.running = False
        self.hotkey_running = False
        for event in self.stop_events:
            event.set()
        set_precise_timer(False)
        if self.recorder is not None:
            self.recorder.cancel()
        if self.key_hook is not None:
            self.key_hook.stop()
        if self.tray is not None:
            try:
                self.tray.remove()
            except Exception:
                pass
        # Окно закрываем, только когда потоки нажатий отпустили клавиши
        # (ждём до 1 сек, не блокируя окно: потоки сами зовут root.after)
        self._quit_deadline = time.monotonic() + 1.0
        self._finish_quit()

    def _finish_quit(self):
        alive = [t for t in self._workers + list(self.threads)
                 if getattr(t, "is_alive", lambda: False)() is True]
        if alive and time.monotonic() < self._quit_deadline:
            try:
                self.root.after(20, self._finish_quit)
                return
            except Exception:
                pass
        # Что не успели отпустить потоки — отпустить. Windows отказала —
        # повторять, пока не вышло время (до 1 сек от «Закрыть»)
        if not release_all_held() and time.monotonic() < self._quit_deadline:
            try:
                self.root.after(20, self._finish_quit)
                return
            except Exception:
                pass
        try:
            self.root.destroy()
        except Exception:
            pass

    def _rebuild_add_menu(self):
        """Заполняет меню «Добавить»: клавиша + сохранённые макросы."""
        try:
            menu = self.add_menu
            menu.delete(0, "end")
        except Exception:
            return

        menu.add_command(label=self.tr("add_key_item"), command=self.add_row)

        macros = self.settings.get("macros", [])
        if not isinstance(macros, list):
            macros = []

        if macros:
            menu.add_separator()
            for index, macro in enumerate(macros):
                name = macro.get("name", "?") if isinstance(macro, dict) else "?"
                menu.add_command(label=name,
                                  command=lambda i=index: self.add_macro_row(i))
        else:
            menu.add_separator()
            menu.add_command(label=self.tr("add_macro_empty"), state="disabled")

    def add_macro_row(self, macro_index):
        """Добавляет строку-макрос в список на главной панели."""
        macros = self.settings.get("macros", [])
        if not (0 <= macro_index < len(macros)):
            return

        macro = macros[macro_index]
        name = macro.get("name", "?") if isinstance(macro, dict) else "?"

        row = MacroRow(self.rows_frame, self, name, macro_index)
        row.pack(fill="x", pady=2)
        row.on_remove = self.remove_row
        self.rows.append(row)
        self._fit_window()

    def add_row(self, vk_code=None, interval=None, jitter=0):
        # Лимит 12 строк — прокрутка не нужна
        if len(self.rows) >= 12:
            return

        row = KeyRow(self.rows_frame, self, vk_code, interval or 5, jitter)
        row.pack(fill="x", pady=2)
        row.on_remove = self.remove_row
        self.rows.append(row)
        self._fit_window()
        if vk_code is None:
            self.root.after(100, row.start_capture)

    def edit_macro(self, macro_index):
        """Открыть редактор макросов с загруженными событиями."""
        if not HAS_MACRO_EDITOR:
            return
        if self.macro_editor is not None:
            try:
                self.macro_editor.window.lift()
                self.macro_editor.window.focus_force()
            except Exception:
                pass
            return

        macros = self.settings.get("macros", [])
        if not isinstance(macros, list):
            macros = []
        if not (0 <= macro_index < len(macros)):
            return

        events = list(macros[macro_index].get("events", []))
        try:
            self.macro_editor = macro_editor.MacroEditor(
                self, events, editing_index=macro_index)
        except TypeError:
            # старая сигнатура без editing_index
            try:
                self.macro_editor = macro_editor.MacroEditor(self, events)
            except Exception:
                self.macro_editor = None
        except Exception:
            self.macro_editor = None

    def delete_macro(self, macro_index, row_widget=None):
        """Удалить макрос совсем, после подтверждения."""
        macros = self.settings.get("macros", [])
        if not isinstance(macros, list):
            return
        if not (0 <= macro_index < len(macros)):
            return

        name = macros[macro_index].get("name", "?")

        # Подтверждение — свой диалог, чтобы был на русском
        answer = self._ask_delete_macro(name)
        if not answer:
            return

        del macros[macro_index]
        self.settings["macros"] = macros

        # Сохранённый список панели ссылается на макросы по номеру — сдвинуть
        saved_rows = self.settings.get("keys")
        if isinstance(saved_rows, list):
            kept = []
            for item in saved_rows:
                if isinstance(item, dict) and item.get("type") == "macro":
                    try:
                        index = int(item.get("macro", -1))
                    except (TypeError, ValueError):
                        continue
                    if index == macro_index:
                        continue
                    if index > macro_index:
                        item = dict(item, macro=index - 1)
                kept.append(item)
            self.settings["keys"] = kept

        # Открытый редактор этого (или следующего) макроса — сдвинуть номер,
        # иначе OK перезапишет чужой макрос
        editor = self.macro_editor
        if editor is not None and editor.editing_index is not None:
            if editor.editing_index == macro_index:
                editor.editing_index = None      # сохранится как новый
            elif editor.editing_index > macro_index:
                editor.editing_index -= 1

        save_settings(self.settings)

        # Убрать ВСЕ строки этого макроса с панели и сдвинуть индексы
        for other in list(self.rows):
            if isinstance(other, MacroRow):
                other_index = getattr(other, "macro_index", None)
                if other_index == macro_index:
                    if other in self.rows:
                        self.rows.remove(other)
                    try:
                        other.destroy()
                    except Exception:
                        pass
                elif other_index is not None and other_index > macro_index:
                    other.macro_index = other_index - 1

        self._rebuild_add_menu()
        self._update_counter()

    def _ask_delete_macro(self, name):
        """Свой диалог подтверждения — в цветах темы."""
        palette = self.palette
        bg = palette["bg"]
        fg = palette.get("dynamic", palette.get("fg", "#ffffff"))

        dialog = tk.Toplevel(self.root)
        dialog.title(self.tr("macro_delete_title"))
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.resizable(False, False)
        dialog.configure(bg=bg)

        width, height = 480, 190
        self.root.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - width) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - height) // 2
        dialog.geometry("%dx%d+%d+%d" % (width, height, max(x, 0), max(y, 0)))

        # Иконка программы
        try:
            if os.path.exists(ICON_FILE):
                dialog.iconbitmap(ICON_FILE)
        except Exception:
            pass

        # Рамка вокруг содержимого
        outer = tk.Frame(dialog, bg=bg)
        outer.pack(fill="both", expand=True, padx=1, pady=1)

        # Текст вопроса — по центру
        question = self.tr("macro_delete_question").replace("{name}", name)
        tk.Label(
            outer, text=question,
            bg=bg, fg=fg,
            font=("Segoe UI", 10),
            wraplength=430, justify="center", anchor="center"
        ).pack(padx=24, pady=(26, 20), fill="both", expand=True)

        result = {"yes": False}

        def on_yes():
            result["yes"] = True
            dialog.destroy()

        def on_no():
            dialog.destroy()

        # Кнопки — по центру
        button_row = tk.Frame(outer, bg=bg)
        button_row.pack(pady=(0, 22))

        yes_btn = ttk.Button(button_row, text=self.tr("dlg_yes"),
                              command=on_yes, width=14)
        yes_btn.pack(side="left", padx=(0, 10))

        no_btn = ttk.Button(button_row, text=self.tr("dlg_no"),
                             command=on_no, width=14)
        no_btn.pack(side="left")

        dialog.bind("<Return>", lambda e: on_yes())
        dialog.bind("<Escape>", lambda e: on_no())
        no_btn.focus_set()

        self.root.wait_window(dialog)
        return result["yes"]

    def remove_row(self, row):
        """Убрать строку с панели. Макрос при этом остаётся сохранённым."""
        if row in self.rows:
            self.rows.remove(row)
        try:
            row.destroy()
        except Exception:
            pass
        self._fit_window()
        self._update_counter()

    # ── Комбинации строк: назначение и запуск (решение Алекса 12.12)
    def row_hotkey_text(self, row):
        return getattr(row, "hotkey", None) or "—"

    def start_row_hotkey_capture(self, row):
        """Ждём Ctrl+F1…Ctrl+F10 и отдаём комбинацию этой строке."""
        if self._capture_row is not None:
            return
        self._capture_row = row
        self._capture_deadline = time.time() + 15.0
        self._capture_was_down = True
        try:
            row.hotkey_btn.configure(text=self.tr("press_combo"))
        except Exception:
            pass

    def _cancel_row_capture(self):
        row, self._capture_row = self._capture_row, None
        if row is not None:
            try:
                row.hotkey_btn.configure(text=self.row_hotkey_text(row))
            except Exception:
                pass

    def _finish_row_capture(self, vk):
        row = self._capture_row
        self._capture_row = None
        if row is None:
            return
        combo = ROW_HOTKEY_VKS.get(vk)
        if combo is None:
            self._cancel_row_capture()
            return
        for other in self.rows:                  # одна комбинация — одна строка
            if other is not row and getattr(other, "hotkey", None) == combo:
                other.hotkey = None
                try:
                    other.hotkey_btn.configure(text="—")
                except Exception:
                    pass
        row.hotkey = combo
        try:
            row.hotkey_btn.configure(text=combo)
        except Exception:
            pass
        rows = self._rows_to_settings()
        if rows is not None:
            self.settings["keys"] = rows
            save_settings(self.settings)

    def _pressed_row_combo(self):
        """Нажали ли сейчас Ctrl+F1…Ctrl+F10 (по фронту) — VK или None."""
        ctrl = bool(user32.GetAsyncKeyState(VK_CONTROL) & 0x8000)
        pressed = None
        for vk in ROW_HOTKEY_VKS:
            is_down = bool(user32.GetAsyncKeyState(vk) & 0x8000)
            if is_down and not self._capture_was_down and ctrl:
                pressed = vk
            self._capture_was_down = is_down
            if pressed is not None:
                return pressed
        return None

    def _row_hotkey_loop(self):
        """Ctrl+F1…Ctrl+F10: у каждой строки своя комбинация.

        Нажали — строка пошла; нажали ещё раз — встала. Строки независимы.
        Во время записи макроса комбинации не срабатывают.
        """
        was_down = {}
        rec = getattr(self, "recorder", None)
        stops_seen = getattr(rec, "stop_count", 0)
        while self.hotkey_running:
            time.sleep(0.02)
            rec = getattr(self, "recorder", None)
            recording = rec is not None and getattr(rec, "recording", False)
            stops_now = getattr(rec, "stop_count", 0) if rec is not None else 0
            if recording or stops_now != stops_seen:
                was_down.clear()
                stops_seen = stops_now
            if self._capture_row is not None:
                vk = self._pressed_row_combo()
                if vk is not None:
                    self.root.after(0, lambda v=vk: self._finish_row_capture(v))
                elif time.time() > self._capture_deadline:
                    self.root.after(0, self._cancel_row_capture)
                continue
            for row in list(self.rows):
                vk = ROW_HOTKEY_FROM_TEXT.get(getattr(row, "hotkey", None) or "")
                if vk is None:
                    continue
                ctrl = bool(user32.GetAsyncKeyState(VK_CONTROL) & 0x8000)
                is_down = bool(user32.GetAsyncKeyState(vk) & 0x8000) and ctrl
                was = was_down.get(id(row), True)
                was_down[id(row)] = is_down
                if is_down and not was and not recording and not program_holds(vk):
                    self.root.after(0, lambda r=row: self.toggle_row(r))

    def _hotkey_loop(self):
        """Старт/стоп по комбинации.

        Срабатывает по фронту «клавиша была отпущена → нажата» при нужных
        модификаторах. Бит 0x0001 («нажималась с прошлого опроса») НЕ
        используется: он копится и давал ложный старт — нажал F10 один,
        позже просто Ctrl, и программа стартовала.
        """
        was_down = True          # не срабатывать, если клавиша зажата при запуске
        inject_at_up = None      # номер своего нажатия на момент, когда клавиша
                                 # была замечена отпущенной
        rec = getattr(self, "recorder", None)
        stops_seen = getattr(rec, "stop_count", 0)
        while self.hotkey_running:
            if self.capturing_hotkey:
                was_down = True  # после захвата ждать отпускания
            else:
                key = self.hotkey_key
                is_down = bool(user32.GetAsyncKeyState(key) & 0x8000)
                stops_now = getattr(rec, "stop_count", 0)
                suppressed = is_down and not was_down and (
                    (rec is not None and rec.recording)       # идёт запись
                    or stops_now != stops_seen                # запись кончилась
                                                              # между опросами
                    or program_holds(key)                     # держит сама программа
                    or _LAST_INJECTED.get(key) != inject_at_up)  # программа жала её
                                                              # после последнего «отпущена»
                stops_seen = stops_now
                if not is_down:
                    inject_at_up = _LAST_INJECTED.get(key)
                if suppressed:
                    pass             # фронт «съеден»: ждём настоящего отпускания
                elif is_down and not was_down:
                    ctrl_ok = bool(user32.GetAsyncKeyState(VK_CONTROL) & 0x8000) == self.hotkey_ctrl
                    alt_ok = bool(user32.GetAsyncKeyState(VK_MENU) & 0x8000) == self.hotkey_alt
                    shift_ok = bool(user32.GetAsyncKeyState(VK_SHIFT) & 0x8000) == self.hotkey_shift
                    if ctrl_ok and alt_ok and shift_ok:
                        try:
                            self.root.after(0, self.toggle)
                        except Exception:
                            pass
                was_down = is_down
            time.sleep(0.03)

    def toggle(self):
        if self.running:
            self.stop()
        else:
            self.start()

    def start(self):
        # Уже работает (повторный «Старт» в трее) или идёт запись — ничего.
        # Иначе запустился бы второй набор потоков, который «Стоп» не остановит.
        if self.running or getattr(self, "_quitting", False):
            return              # идёт выход: поставленный в очередь «Старт» — нет
        rec = getattr(self, "recorder", None)
        if rec is not None and rec.recording:
            return

        # Строки-клавиши и строки-макросы (макрос без событий играть нечего —
        # иначе поток сразу кончится, а окно так и покажет «РАБОТАЕТ»)
        key_rows = [r for r in self.rows
                    if isinstance(r, KeyRow) and r.vk_code is not None]
        macro_jobs = []
        for row in self.rows:
            if isinstance(row, MacroRow):
                events = self._macro_events(row.macro_index)
                if events:
                    macro_jobs.append((row, events))

        if not key_rows and not macro_jobs:
            messagebox.showwarning(self.tr("err_no_keys_title"),
                                   self.tr("err_no_keys"))
            return

        # Лимиты, введённые в поля: только целые ≥ 0 («0.5» — не «бесконечно»)
        limits = {}
        for row in key_rows:
            limits[id(row)] = (row.get_presses()
                               if getattr(row, "cycle", True) else 1)
        for row, _ in macro_jobs:
            limits[id(row)] = (row.get_cycles()
                               if getattr(row, "cycle", True) else 1)
        if any(value is None for value in limits.values()):
            messagebox.showwarning(self.tr("err_no_keys_title"),
                                   self.tr("err_bad_limit"))
            return

        # Клавиши, которые остались зажатыми от прошлого запуска (Windows не
        # приняла отпускание), — отпустить ДО новых нажатий. Не отпускаются
        # или прошлый запуск ещё не закончился — не стартовать: иначе,
        # например, A ушла бы как Ctrl+A.
        with _HELD_LOCK:
            leftovers = bool(_HELD)
        if leftovers:
            retiring = [t for t in self._workers
                        if getattr(t, "is_alive", lambda: False)() is True]
            if retiring or not release_all_held():
                messagebox.showwarning(self.tr("err_no_keys_title"),
                                       self.tr("err_keys_stuck"))
                return

        # Переход в «работает» — под замком записи: F11 в этот же момент
        # либо уже начала запись (тогда старта нет), либо увидит running
        if rec is not None:
            with rec.lock:
                if rec.recording:
                    return
                self.running = True
        else:
            self.running = True
        # Номер запуска и сброс счётчика — под тем же замком, под которым
        # потоки сверяют номер и прибавляют нажатие
        with self.lock:
            self._run_id += 1
            run_id = self._run_id
            self.total_frames = 0

        human = bool(self.human_var.get())
        set_precise_timer(True)
        self.threads = []
        self.stop_events = []
        self._workers = [t for t in self._workers
                         if getattr(t, "is_alive", lambda: False)() is True]

        self.status_var.set(self.tr("running"))
        self.status_label.configure(style="DynamicOn.TLabel")
        self._update_counter()
        self._counter_timer_id = None
        self._schedule_counter_update()

        if self.tray is not None:
            self.tray.set_active(True)

        # ── Обычные клавиши: нажатие по интервалу
        for row in key_rows:
            stop_event = threading.Event()
            self.stop_events.append(stop_event)
            self._active_rows[id(row)] = stop_event

            # Лимит нажатий у клавиши (0 = бесконечно), проверен выше
            press_limit = limits[id(row)]

            thread = threading.Thread(
                target=self._press_loop,
                args=(row.vk_code, row.get_interval(), row.get_jitter(),
                      stop_event, human, press_limit, run_id),
                daemon=True)
            thread.start()
            self.threads.append(thread)
            self._workers.append(thread)

        # ── Макросы: воспроизведение целиком. События и лимит циклов берутся
        #    СЕЙЧАС, у каждой строки свои: удаление макроса или вторая строка
        #    того же макроса с другим лимитом на запущенное не влияют.
        self._macro_cycles = {}
        for row, events in macro_jobs:
            cycle_limit = limits[id(row)]
            self._macro_cycles[row.macro_index] = cycle_limit

            stop_event = threading.Event()
            self.stop_events.append(stop_event)
            self._active_rows[id(row)] = stop_event
            thread = threading.Thread(
                target=self._macro_loop,
                args=(row.macro_index, stop_event, human, events, cycle_limit, run_id),
                daemon=True)
            thread.start()
            self.threads.append(thread)
            self._workers.append(thread)

    def _macro_events(self, macro_index):
        """Копия событий макроса (правка в редакторе не меняет то, что играет)."""
        macros = self.settings.get("macros", [])
        if not isinstance(macros, list) or not (0 <= macro_index < len(macros)):
            return []
        macro = macros[macro_index]
        if not isinstance(macro, dict):
            return []
        events = macro.get("events")
        if not isinstance(events, list):
            return []
        return [dict(event) for event in events if isinstance(event, dict)]

    def _stop_run(self, run_id):
        """«Стоп» от потока: только если это всё ещё ЕГО запуск."""
        if self.running and run_id == self._run_id:
            self.stop()

    # ── Запуск/остановка ОДНОЙ строки по её комбинации (решение 12.12)
    def _row_done(self, row, run_id):
        """Строка закончила работу (лимит, ошибка): убрать её из запущенных."""
        if row is None or not self._active_rows:
            self._stop_run(run_id)
            return
        if run_id == self._run_id:
            self._stop_row(row)

    def toggle_row(self, row):
        """Комбинация строки: пошла — остановить, стоит — запустить.

        Переключатель в строке решает: выключен — одно срабатывание,
        включён — цикл (и лимит из поля «нажатий»/«циклов»).
        """
        if id(row) in self._active_rows:
            self._stop_row(row)
        else:
            self._start_row(row, once=not getattr(row, "cycle", True))

    def _start_row(self, row, once=False):
        if getattr(self, "_quitting", False) or self._capture_row is not None:
            return
        rec = getattr(self, "recorder", None)
        if rec is not None and getattr(rec, "recording", False):
            return
        key = id(row)
        if key in self._active_rows:
            return
        human = bool(self.human_var.get())
        if isinstance(row, MacroRow):
            events = self._macro_events(row.macro_index)
            if not events:
                return
            limit = 1 if once else row.get_cycles()
            if limit is None:
                self._combo_problem("err_bad_limit")
                return
            stop_event = threading.Event()
            thread = threading.Thread(
                target=self._macro_loop,
                args=(row.macro_index, stop_event, human, events, limit,
                      self._run_id, row),
                daemon=True)
        else:
            if row.vk_code is None:
                return
            limit = 1 if once else row.get_presses()
            if limit is None:
                self._combo_problem("err_bad_limit")
                return
            stop_event = threading.Event()
            thread = threading.Thread(
                target=self._press_loop,
                args=(row.vk_code, row.get_interval(), row.get_jitter(),
                      stop_event, human, limit, self._run_id, row),
                daemon=True)
        self._active_rows[key] = stop_event
        with self.lock:
            self._workers.append(thread)
        self.threads.append(thread)
        thread.start()
        self._set_running_ui()

    def _combo_problem(self, text_key):
        """Одно предупреждение на один тип проблемы, чтобы не сыпать окнами."""
        if text_key in self._error_said:
            return
        self._error_said.add(text_key)
        try:
            messagebox.showwarning(self.tr("err_no_keys_title"), self.tr(text_key))
        except Exception:
            pass

    def _stop_row(self, row):
        stop_event = self._active_rows.pop(id(row), None)
        if stop_event is not None:
            stop_event.set()
        if not self._active_rows and self.running:
            self._finish_running()

    def _set_running_ui(self):
        """Показать «работает» — один раз, сколько бы строк ни шло."""
        if not self.running:
            self.running = True
            self.threads = []
            self._workers = [t for t in self._workers
                             if getattr(t, "is_alive", lambda: False)() is True]
        set_precise_timer(True)
        self.status_var.set(self.tr("running"))
        self.status_label.configure(style="DynamicOn.TLabel")
        self._update_counter()
        self._counter_timer_id = None
        self._schedule_counter_update()
        if self.tray is not None:
            self.tray.set_active(True)

    def _finish_running(self):
        """Все строки встали — «остановлено», клавиши отпущены."""
        self.running = False
        self._active_rows.clear()
        if getattr(self, "_counter_timer_id", None) is not None:
            try:
                self.root.after_cancel(self._counter_timer_id)
            except Exception:
                pass
            self._counter_timer_id = None
        set_precise_timer(False)
        release_all_held()
        rec = getattr(self, "recorder", None)
        if rec is not None and (rec.recording or rec.armed):
            self._show_record_status()
        else:
            self.status_var.set(self._idle_status())
            self.status_label.configure(style="Dynamic.TLabel")
        self._update_counter()
        if self.tray is not None:
            self.tray.set_active(False)

    def _macro_loop(self, macro_index, stop_event, human=False, events=None,
                    cycle_limit=None, run_id=None, row=None):
        """Воспроизводит макрос целиком и повторяет."""
        if run_id is None:
            run_id = self._run_id
        if events is None:
            events = self._macro_events(macro_index)
        if cycle_limit is None:
            cycle_limit = self._macro_cycles.get(macro_index, 0)
        if not events:
            return

        total = sum(_as_ms(event.get("delay")) + _as_ms(event.get("hold"))
                    for event in events) / 1000.0
        # Пауза между повторами макроса: 10% его длины, от 0.5 до 2 сек
        repeat_delay = max(0.5, min(total * 0.1, 2.0))

        # ⚠️ 20 мс для Enter мало — приложение «съедает» нажатие.
        #    Минимум 50 мс для простых нажатий в макросе.
        hold_ms = 80 if human else 50

        def wait(seconds):
            return wait_or_stop(stop_event, seconds)

        def fence():
            # После «стоп» или выхода — больше ничего не нажимать
            return stop_event.is_set() or getattr(self, "_quitting", False)

        def count_press():
            with self.lock:
                if run_id == self._run_id:      # старый запуск счётчик не трогает
                    self.total_frames += 1

        held = {}
        cycles_done = 0
        try:
            while not stop_event.is_set():
                if not play_macro_once(events, wait, hold_ms, held, count_press,
                                       fence=fence):
                    if not fence():
                        # Не «стоп», а отказ Windows принять нажатие —
                        # остановить запуск, а не висеть с «РАБОТАЕТ»
                        self.root.after(0, lambda: self._row_done(row, run_id))
                    return

                # ── Счётчик циклов
                cycles_done += 1
                if cycle_limit > 0 and cycles_done >= cycle_limit:
                    # Достигли лимита — остановить всё (этот запуск)
                    release_held(held)
                    self.root.after(0, lambda: self._row_done(row, run_id))
                    return

                # Пауза перед следующим повтором
                if not wait(repeat_delay):
                    return
        except Exception:
            # Сбой нажатий — не молчать с «РАБОТАЕТ»: остановить запуск
            try:
                self.root.after(0, lambda: self._row_done(row, run_id))
            except Exception:
                pass
            return
        finally:
            # Остановили посреди макроса — отпустить зажатые клавиши
            release_held(held)

    def stop(self):
        self.running = False
        if getattr(self, "_counter_timer_id", None) is not None:
            try:
                self.root.after_cancel(self._counter_timer_id)
            except Exception:
                pass
            self._counter_timer_id = None
        for event in self.stop_events:
            event.set()
        for event in list(self._active_rows.values()):
            event.set()
        self._active_rows.clear()
        self.threads = []
        self.stop_events = []
        set_precise_timer(False)
        rec = getattr(self, "recorder", None)
        if rec is not None and rec.recording:
            return              # идёт запись: статус «ЗАПИСЬ» не трогаем
        if rec is not None and rec.armed:
            # Ждём F11 (кнопка «● Запись») — статус «жду F11», а не «остановлено»
            self._show_record_status()
            self._update_counter()
            return
        self.status_var.set(self._idle_status())
        self.status_label.configure(style="Dynamic.TLabel")
        self._update_counter()

        if self.tray is not None:
            self.tray.set_active(False)

    def _press_loop(self, vk_code, interval, jitter, stop_event, human=False,
                    press_limit=0, run_id=None, row=None):
        if run_id is None:
            run_id = self._run_id
        # ── Человечность: пауза перед первым нажатием (1–3 сек)
        if human:
            pause = random.uniform(1.0, 3.0)
            deadline = time.time() + pause
            while time.time() < deadline:
                if stop_event.is_set():
                    return
                time.sleep(0.05)

        presses_done = 0

        while not stop_event.is_set():
            # ── Лимит нажатий
            if press_limit > 0 and presses_done >= press_limit:
                self.root.after(0, lambda: self._row_done(row, run_id))
                return

            # ── Человечность: иногда пропустить нажатие (~2%, каждое 50-е)
            skip = human and random.random() < 0.02

            # ── Длительность нажатия (50–150 мс у живой руки)
            hold_ms = random.randint(50, 150) if human else 0

            if not skip:
                if stop_event.is_set() or getattr(self, "_quitting", False):
                    return
                try:
                    accepted = press_key(vk_code, hold_ms)
                except Exception:
                    accepted = False
                if not accepted:
                    # Windows не приняла нажатие — не считать и остановить запуск
                    self.root.after(0, lambda: self._row_done(row, run_id))
                    return
                presses_done += 1
                with self.lock:
                    if run_id == self._run_id:
                        self.total_frames += 1

            # ── Задержка до следующего нажатия
            delay = next_delay(interval, jitter)

            if human:
                # Резкий сбой ритма (~3%): стёрлось время / отвлёкся
                if random.random() < 0.03:
                    delay = delay * random.choice((0.3, 2.0))
                # Микро-дрожание (0–15 мс)
                delay += random.uniform(0.0, 0.015)
                delay = max(0.3, delay)

            deadline = time.time() + delay
            while time.time() < deadline:
                if stop_event.is_set():
                    return
                time.sleep(0.05)

    # ════════════════════════════════════════════════════════════
    #  ЗАПИСЬ МАКРОСА: F11 — начать, F12 — остановить
    # ════════════════════════════════════════════════════════════
    def _poll_recorder(self):
        """Забирает сигналы перехватчика (он работает в своём потоке)."""
        # Каждый сигнал разбирается отдельно: ошибка в одном не теряет
        # остальные (две записи подряд — обе дойдут до редактора)
        while True:
            try:
                message = self._rec_queue.get_nowait()
            except queue.Empty:
                break
            try:
                arm_id = None
                if message[0] == "start":
                    if len(message) > 1:
                        arm_id = message[1]
                    self._on_record_start(arm_id)
                elif message[0] == "stop":
                    if len(message) > 3:
                        arm_id = message[3]
                    self._on_record_stop(message[1], message[2], arm_id)
            except Exception:
                pass
        try:
            self.root.after(50, self._poll_recorder)
        except Exception:
            pass

    def _show_record_status(self):
        """Статус и значок трея — по факту: запись, ожидание F11,
        проигрывание или «остановлено»."""
        rec = self.recorder
        if rec is not None and rec.recording:
            text, style, title = "recording", "DynamicOn.TLabel", "tray_title_rec"
        elif rec is not None and rec.armed and not self.running:
            text, style, title = "rec_armed", "DynamicOn.TLabel", "tray_title_armed"
        else:
            text = None
        if text is not None:
            self.status_var.set(self.tr(text))
            self.status_label.configure(style=style)
            if self.tray is not None:
                self.tray.set_title(self.tr(title))
        elif self.running:
            self.status_var.set(self.tr("running"))
            self.status_label.configure(style="DynamicOn.TLabel")
            if self.tray is not None:
                self.tray.set_active(True)
        else:
            self.status_var.set(self._idle_status())
            self.status_label.configure(style="Dynamic.TLabel")
            if self.tray is not None:
                self.tray.set_active(False)
        editor = self.macro_editor
        if editor is not None:
            try:
                editor.show_record_state()
            except Exception:
                pass

    def toggle_recording(self, editor):
        """Кнопка «● Запись» в редакторе.

        Нет записи и ожидания — ждать F11 (её жмут уже в своей программе).
        Ждём — снять ожидание. Идёт запись — закончить её, как F12.
        """
        rec = self.recorder
        if rec is None or self.key_hook is None:
            messagebox.showwarning(self.tr("app_title"), self.tr("rec_unavailable_msg"))
            return
        if editor is not self.macro_editor:
            return                      # кнопка уже закрытого редактора
        with rec.lock:
            if rec.recording:
                rec.stop_now(time.perf_counter())
            elif rec.armed:
                rec.disarm()
            else:
                arm_id = rec.arm()
                if arm_id is not None:
                    ids = getattr(editor, "record_arm_ids", None)
                    if not isinstance(ids, set):
                        ids = editor.record_arm_ids = set()
                    ids.add(arm_id)
        self._show_record_status()

    def on_editor_closed(self, editor):
        """Редактор закрыли (крестик, «Отмена» или сохранили): ожидание F11
        снимается, идущая запись выбрасывается (решение владельца 11.12)."""
        current = self.macro_editor
        if editor is not None and current is not None and editor is not current:
            return                      # закрылся не текущий редактор
        if self.recorder is not None:
            self.recorder.cancel()
        try:
            self._show_record_status()
        except Exception:
            pass

    def _on_record_start(self, arm_id=None):
        self._show_record_status()

    def _on_record_stop(self, raw, stop_t, arm_id=None):
        events = recorder.split_pauses(
            recorder.build_events(raw, vk_to_name, stop_t))
        # Статус — по факту: могла уже начаться новая запись или проигрывание
        self._show_record_status()
        if not events or not HAS_MACRO_EDITOR:
            return

        # Запись — только в тот редактор, где нажимали «Запись». Его закрыли
        # (сигнал успел лечь в очередь) — запись выбрасывается: новый редактор
        # не открываем и в чужой не дописываем
        editor = self.macro_editor
        if editor is None:
            return
        ids = getattr(editor, "record_arm_ids", None)
        if arm_id is not None and not (isinstance(ids, set) and arm_id in ids):
            return

        # Окно могло быть в трее — редактор без него не покажется
        self.show_window()
        try:
            editor.append_events(events)
        except Exception:
            # Редактор с черновиком не бросаем и второй не открываем
            messagebox.showerror(self.tr("app_title"), self.tr("err_append"))

    def _schedule_counter_update(self):
        """Обновляет счётчик нажатий раз в 100 мс (в главном потоке)."""
        if not getattr(self, "running", False):
            return
        try:
            self._update_counter()
            self._counter_timer_id = self.root.after(
                100, self._schedule_counter_update)
        except Exception:
            pass

    def _update_counter(self):
        self.counter_var.set(str(self.total_frames))

    def on_close(self):
        """Закрытие окна — полностью выходим (в отличие от крестика)."""
        self.quit_app()


# ================================================================ Запуск
def main():
    if sys.version_info < (3, 6):
        sys.exit("Нужен Python 3.6+")

    # Только одна копия программы
    if not create_single_instance():
        return

    root = tk.Tk()

    # Иконка окна (Клавдий)
    try:
        if os.path.exists(ICON_FILE):
            root.iconbitmap(default=ICON_FILE)
    except Exception:
        pass

    try:
        if os.path.exists(ICON_FILE):
            root.iconbitmap(ICON_FILE)
    except Exception:
        pass

    app = AutoKeyApp(root)
    if not app.restore_rows():
        app.add_row()
    app._rows_loaded = True
    root.mainloop()


if __name__ == "__main__":
    main()
