"""Clavdius preme — глобальный перехватчик клавиатуры (WH_KEYBOARD_LL).

Видит каждое нажатие и отпускание в любой программе. Нужен для записи
макроса по F11/F12.

Правила, без которых перехватчик ломает систему:
  * обработчик отвечает мгновенно — Windows молча снимает перехватчик,
    который думает дольше ~1 сек; поэтому handler только кладёт событие;
  * нажатия, которые программа делает сама (SendInput), помечены Windows
    флагом «вставлено программно» — их не трогаем вовсе;
  * у ctypes-функций заданы типы аргументов: без них на 64-битной Windows
    lParam обрезается и программа падает.
"""

import ctypes
import threading
import time
from ctypes import wintypes

WH_KEYBOARD_LL = 13
HC_ACTION = 0
WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104
WM_QUIT = 0x0012
LLKHF_EXTENDED = 0x01
LLKHF_INJECTED = 0x10

LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


# Свои экземпляры DLL: argtypes на ctypes.windll.user32 поменяли бы
# поведение вызовов в остальной программе.
_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

_user32.SetWindowsHookExW.argtypes = (ctypes.c_int, HOOKPROC,
                                      wintypes.HINSTANCE, wintypes.DWORD)
_user32.SetWindowsHookExW.restype = wintypes.HHOOK
_user32.CallNextHookEx.argtypes = (wintypes.HHOOK, ctypes.c_int,
                                   wintypes.WPARAM, wintypes.LPARAM)
_user32.CallNextHookEx.restype = LRESULT
_user32.UnhookWindowsHookEx.argtypes = (wintypes.HHOOK,)
_user32.UnhookWindowsHookEx.restype = wintypes.BOOL
_user32.GetMessageW.argtypes = (ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                                wintypes.UINT, wintypes.UINT)
_user32.GetMessageW.restype = wintypes.BOOL
_user32.PostThreadMessageW.argtypes = (wintypes.DWORD, wintypes.UINT,
                                       wintypes.WPARAM, wintypes.LPARAM)
_user32.PostThreadMessageW.restype = wintypes.BOOL
_kernel32.GetModuleHandleW.argtypes = (wintypes.LPCWSTR,)
_kernel32.GetModuleHandleW.restype = wintypes.HMODULE
_kernel32.GetCurrentThreadId.restype = wintypes.DWORD


class KeyboardHook:
    """handler(vk, is_down, scan, ext, t) → True, чтобы забрать клавишу.

    t — time.perf_counter() в момент события (точность до долей мс;
    своё время Windows в событии идёт шагами ~15 мс).
    """

    def __init__(self, handler):
        self.handler = handler
        self._proc = HOOKPROC(self._callback)   # держим ссылку — иначе GC
        self._thread = None
        self._thread_id = None
        self._ready = threading.Event()
        self._abandoned = False      # start() не дождался — перехватчик не нужен
        self.ok = False

    def start(self, timeout=2.0):
        """Запускает перехватчик в своём потоке. True — установлен.

        Не успел за timeout — перехватчик считается брошенным: если он всё же
        встанет позже, сразу снимется и ничего не перехватит (иначе он забирал
        бы F11, а остановить его было бы некому)."""
        self._thread = threading.Thread(target=self._run, name="keyhook",
                                        daemon=True)
        self._thread.start()
        if not self._ready.wait(timeout) or not self.ok:
            self._abandoned = True
            self.stop()
            return False
        return True

    def stop(self):
        """Остановить. Сразу делает перехватчик «прозрачным» (ничего не
        забирает), даже если сообщение о выходе потоку не дошло."""
        self._abandoned = True
        thread_id = self._thread_id
        if thread_id:
            _user32.PostThreadMessageW(thread_id, WM_QUIT, 0, 0)

    def _run(self):
        self._thread_id = _kernel32.GetCurrentThreadId()
        hook = None
        try:
            hook = _user32.SetWindowsHookExW(
                WH_KEYBOARD_LL, self._proc, _kernel32.GetModuleHandleW(None), 0)
            if not hook or self._abandoned:
                return
            self.ok = True
            self._ready.set()
            msg = wintypes.MSG()
            # Перехватчик вызывается внутри GetMessageW этого потока;
            # 0 — WM_QUIT, -1 — ошибка: в обоих случаях выходим
            while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if self._abandoned:
                    break
        finally:
            if hook:                     # снять при любом выходе, даже по ошибке
                _user32.UnhookWindowsHookEx(hook)
            self.ok = False
            self._thread_id = None       # поток кончился — id больше не наш
            self._ready.set()

    def _callback(self, n_code, w_param, l_param):
        if n_code == HC_ACTION and not self._abandoned:
            try:
                info = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if not (info.flags & LLKHF_INJECTED):
                    is_down = w_param in (WM_KEYDOWN, WM_SYSKEYDOWN)
                    if self.handler(int(info.vkCode), is_down, int(info.scanCode),
                                    bool(info.flags & LLKHF_EXTENDED),
                                    time.perf_counter()):
                        return 1
            except Exception:
                pass
        return _user32.CallNextHookEx(None, n_code, w_param, l_param)
