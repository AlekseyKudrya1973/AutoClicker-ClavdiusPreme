"""Clavdius preme — редактор макросов, редакция 4.

Задание Алекса:
  1. Центровка плохая — окно по центру РАБОЧЕЙ области (без панели задач).
  2. F11/F12 — не серые, а тускло-оранжевые (ED: #8a5500).
  3. Редактор событий слишком большой — колонка узкая, клавиатура главная.
  4. Клавиатура — точные пропорции как на фото: буквы квадратные,
     Backspace 2x, Enter 1.5x, Tab 1.5x, Caps 1.8x, Shift 2.3x, SPACE 6x.
"""

import tkinter as tk
from tkinter import ttk

MAX_DELAY_MS = 600000   # 10 минут — предел паузы у события


def _copy_event(event):
    copy = dict(event)
    if isinstance(copy.get("mods"), list):
        copy["mods"] = list(copy["mods"])
    return copy


def _ms(value):
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0

# ================================================================ Раскладка
# Точная сетка: каждая клавиша — (col, row, width, height) в единицах.
from keyboard_layout import (
    all_keys as kb_all_keys,
    keyboard_pixel_size,
)

UNIT_MAX = 50           # крупнее не надо — так клавиатура выглядела всегда
UNIT_MIN = 24           # мельче подписи не читаются


def monitor_work_rect(window):
    """Рабочая область (без панели задач) ТОГО монитора, где окно window:
    (left, top, right, bottom). На втором мониторе координаты могут быть
    отрицательными. None — не удалось узнать."""
    try:
        import ctypes

        class RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                        ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", RECT),
                        ("rcWork", RECT), ("dwFlags", ctypes.c_ulong)]

        user32 = ctypes.windll.user32
        hwnd = int(window.wm_frame(), 16)
        monitor = user32.MonitorFromWindow(hwnd, 2)   # MONITOR_DEFAULTTONEAREST
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            return None
        work = info.rcWork
        if work.right <= work.left or work.bottom <= work.top:
            return None
        return work.left, work.top, work.right, work.bottom
    except Exception:
        return None


def work_area_size(window):
    """Ширина и высота рабочей области монитора, где стоит окно window
    (без панели задач). Не узнали — основной монитор, затем весь экран."""
    rect = monitor_work_rect(window)
    if rect is not None:
        return rect[2] - rect[0], rect[3] - rect[1]
    try:
        import ctypes
        from ctypes import wintypes
        area = wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(area), 0):
            return area.right - area.left, area.bottom - area.top   # SPI_GETWORKAREA
    except Exception:
        pass
    return window.winfo_screenwidth(), window.winfo_screenheight()


def key_font_size(unit):
    """Шрифт подписей клавиш под размер клавиши."""
    if unit >= 40:
        return 8
    if unit >= 32:
        return 7
    return 6

# Модификаторы нельзя отдельными событиями
MODIFIER_KEYS = {0xA2, 0xA3, 0xA0, 0xA1, 0xA4, 0xA5, 0x5B, 0x5C}

# F11/F12 показываем, но недоступны: это «начать / остановить запись»
DISABLED_VKS = {0x7A, 0x7B}

# Русские буквы для двойной подписи
RU_LETTERS = {
    "Q": "Й", "W": "Ц", "E": "У", "R": "К", "T": "Е", "Y": "Н", "U": "Г",
    "I": "Ш", "O": "Щ", "P": "З", "[": "Х", "]": "Ъ", ";": "Ж",
    "A": "Ф", "S": "Ы", "D": "В", "F": "А", "G": "П", "H": "Р", "J": "О",
    "K": "Л", "L": "Д", "'": "Э",
    "Z": "Я", "X": "Ч", "C": "С", "V": "М", "B": "И", "N": "Т", "M": "Ь",
    ",": "Б", ".": "Ю", "/": ".", "`": "Ё",
}

def center_window_in_work_area(window, width, height, rect=None):
    """Центрирует окно в рабочей области (без панели задач Windows).
    rect — готовая рабочая область (left, top, right, bottom); не задана —
    берётся монитор самого окна."""
    try:
        window.update_idletasks()
        if rect is None:
            rect = monitor_work_rect(window)
        if rect is None:
            raise OSError("рабочая область монитора не известна")
        work_left, work_top, work_right, work_bottom = rect
        # Окно больше области — прижать к её левому/верхнему краю
        x = work_left + max(0, (work_right - work_left - width) // 2)
        y = work_top + max(0, (work_bottom - work_top - height) // 2)
        # Без обрезки до 0: монитор слева от основного имеет x < 0
        window.geometry("%dx%d+%d+%d" % (width, height, x, y))
    except Exception:
        try:
            screen_width = window.winfo_screenwidth()
            screen_height = window.winfo_screenheight()
            x = (screen_width - width) // 2
            y = (screen_height - height) // 2
            window.geometry("%dx%d+%d+%d" % (width, height, max(x, 0), max(y, 0)))
        except Exception:
            window.geometry("%dx%d" % (width, height))


class MacroEditor:
    """Окно редактора макросов."""

    # Размеры колонки событий
    EVENTS_COL_WIDTH = 390   # таблица событий ≈ 368 px + полоса прокрутки
    TARGET_WIDTH = 1360      # шире не делаем, даже на большом экране (Алекс, 12.12)

    @staticmethod
    def _compute_unit(work_width, work_height):
        """Подбирает размер единицы клавиши (px) под рабочую область экрана.

        Клавиатура — TOTAL_COLS × TOTAL_ROWS единиц (≈ 24.9 × 6.0), справа
        колонка событий EVENTS_COL_WIDTH, плюс отступы и разделитель ~60 px.
        По высоте — ещё нижняя панель и заголовок окна ~150 px.
        На большом экране — 50 px, как было всегда; на маленьком — мельче,
        раскладка та же. Ширина окна ограничена TARGET_WIDTH: клавиатура
        поджимается, чтобы окно влезало на ноутбуке и не расползалось.
        """
        from keyboard_layout import TOTAL_COLS, TOTAL_ROWS

        width_budget = min(work_width * 0.95, MacroEditor.TARGET_WIDTH)
        max_width = width_budget - MacroEditor.EVENTS_COL_WIDTH - 60
        max_height = work_height * 0.90 - 150

        unit = int(min(max_width / TOTAL_COLS, max_height / TOTAL_ROWS))
        return max(UNIT_MIN, min(unit, UNIT_MAX))

    KEY_UNIT = UNIT_MAX    # будет задан в __init__

    def __init__(self, app, initial_events=None, editing_index=None):
        self.app = app
        # Свои копии событий: правка в редакторе не трогает сохранённый
        # макрос, пока не нажали OK (Отмена — действительно отмена)
        self.events = [_copy_event(e) for e in (initial_events or [])
                       if isinstance(e, dict)]
        self.editing_index = editing_index
        self._drag_ghost = None
        self._drag_payload = None
        self._edit = None
        self._pending_modifiers = []     # [(vk, label)] — Ctrl/Shift/Alt/Win перед клавишей
        self.record_arm_ids = set()      # номера своих нажатий «Запись»
        self.record_button = None

        self.window = tk.Toplevel(app.root)
        self.window.title(app.tr("macro_editor_title"))

        # ── Авто-масштаб под экран (рабочая область, без панели задач)
        # Монитор — тот, где главное окно (редактор откроется рядом с ним)
        # Одна и та же область — и для размера, и для центровки (иначе новое
        # окно Windows могло поставить на другой монитор, чем считали размер)
        owner = getattr(app, "root", self.window)
        self._work_rect = monitor_work_rect(owner)
        if self._work_rect is not None:
            left, top, right, bottom = self._work_rect
            work_width, work_height = right - left, bottom - top
        else:
            work_width, work_height = work_area_size(owner)
        self.KEY_UNIT = self._compute_unit(work_width, work_height)

        self.window.transient(app.root)

        self._build_ui()
        self._refresh_events()
        self._update_key_colors()

        # ── Окно ровно по содержимому
        self.window.update_idletasks()
        width = self.window.winfo_reqwidth()
        height = self.window.winfo_reqheight()
        center_window_in_work_area(self.window, width, height, self._work_rect)
        self.window.resizable(True, True)

        self.window.protocol("WM_DELETE_WINDOW", self.close)

    def tr(self, key):
        return self.app.tr(key)

    # ════════════════════════════════════════════════════════════
    def _build_ui(self):
        palette = self.app.palette
        bg = palette["bg"]

        # ════════════════════════════════════════════════════════
        # РАЗДЕЛЯЕМАЯ ОБЛАСТЬ: клавиатура | события
        # ════════════════════════════════════════════════════════
        paned = tk.PanedWindow(self.window, orient="horizontal",
                               sashwidth=8, sashrelief="raised",
                               bg=bg, bd=0, showhandle=False)
        paned.pack(fill="both", expand=True, padx=10, pady=(8, 2))
        self._paned = paned

        # ── ЛЕВАЯ: клавиатура
        left = tk.Frame(paned, bg=bg)
        paned.add(left, minsize=500, stretch="always")

        self.keyboard_frame = tk.Frame(left, bg=bg)
        self.keyboard_frame.pack(anchor="nw")

        kb_width, kb_height = keyboard_pixel_size(self.KEY_UNIT)
        self.keyboard_canvas = tk.Canvas(
            self.keyboard_frame, width=kb_width, height=kb_height,
            bg=bg, highlightthickness=0)
        self.keyboard_canvas.pack(anchor="nw")

        self.key_buttons = {}
        for block, label, vk_code, col, row, w, h in kb_all_keys():
            self._make_key_on_canvas(label, vk_code, col, row, w, h)

        # ── ПРАВАЯ: события (тянется за разделитель)
        right = tk.Frame(paned, bg=bg)
        paned.add(right, minsize=280, stretch="always")

        self._build_events_list(right)
        self._build_bottom_panel()

    def _make_key_on_canvas(self, label, vk_code, col, row, width, height):
        """Клавиша на Canvas через place() — точные координаты."""
        palette = self.app.palette
        disabled = vk_code in DISABLED_VKS
        unit = self.KEY_UNIT

        display = self._key_label(label)

        if disabled:
            btn_fg = palette.get("static_off", "#8a5500")
        else:
            btn_fg = palette.get("btn_fg", "#ff9d00")

        btn_bg = palette.get("btn_bg", "#1f1f1f")

        # Кнопка создаётся ВНУТРИ canvas и ставится через place
        button = tk.Button(
            self.keyboard_canvas, text=display,
            font=("Segoe UI", key_font_size(unit), "bold"),
            bg=btn_bg, fg=btn_fg,
            activebackground=palette.get("btn_hover", "#3a2600"),
            activeforeground=btn_fg,
            relief="flat", borderwidth=0, takefocus=0,
            padx=0, pady=0,
            disabledforeground=btn_fg)

        x = int(round(col * unit))
        y = int(round(row * unit))
        w = int(round(width * unit))
        h = int(round(height * unit))

        button.place(x=x, y=y, width=w, height=h)

        # Клик обрабатывается через _drag_end (ButtonRelease-1),
        # чтобы не было двойного добавления (command + drag).
        if not disabled:
            self._bind_drag(button, vk_code, label)
        else:
            button.configure(state="disabled")

        self.key_buttons.setdefault(vk_code, []).append(button)

    def _key_label(self, english):
        if self.app.lang != "ru":
            return english
        if english in RU_LETTERS:
            return "%s\n%s" % (english, RU_LETTERS[english])
        return english

    # ────────────────────────────────────────────────────────────
    # Колонки таблицы событий: (имя, ширина px, по центру?)
    COLUMNS = (("n", 36, True), ("key", 85, False), ("delay", 100, True),
               ("jitter", 55, True), ("hold", 92, True))
    ROW_HEIGHT = 22

    # Поля, которые правятся двойным щелчком: предел и шаг стрелок
    EDITABLE = {"delay": (MAX_DELAY_MS, 10), "jitter": (10000, 5),
                "hold": (MAX_DELAY_MS, 10)}
    DEFAULT_HOLD_MS = 50     # столько держит клавишу проигрыватель без «hold»

    def _build_events_list(self, parent):
        """Список событий — таблица (ttk.Treeview): тысячи строк без тормозов.

        Раньше каждая строка была десятком отдельных полей и кнопок, и
        любая правка перерисовывала их все: 600 событий — 4 с на открытие
        и 8 с на удаление строки.
        """
        palette = self.app.palette
        bg = palette["bg"]
        row_bg = palette.get("row_bg", "#101010")
        fg = palette.get("dynamic", "#ffffff")
        accent = palette.get("static", "#ff9d00")

        style = ttk.Style(self.window)
        style.configure("Macro.Treeview", background=row_bg, fieldbackground=row_bg,
                        foreground=fg, rowheight=self.ROW_HEIGHT,
                        font=("Segoe UI", 10), borderwidth=0)
        style.map("Macro.Treeview",
                  background=[("selected", palette.get("key_active_bg", accent))],
                  foreground=[("selected", palette.get("key_active_fg", "#ffffff"))])
        style.configure("Macro.Treeview.Heading", background=bg, foreground=accent,
                        font=("Segoe UI", 9, "bold"), relief="flat")
        style.map("Macro.Treeview.Heading", background=[("active", bg)])

        wrapper = tk.Frame(parent, bg=bg, highlightthickness=1,
                           highlightbackground=palette.get("border", "#ff9d00"))
        wrapper.pack(fill="both", expand=True)

        kb_w_local, kb_h_local = keyboard_pixel_size(self.KEY_UNIT)
        rows_visible = max(6, (kb_h_local - 60) // self.ROW_HEIGHT)

        names = [name for name, _, _ in self.COLUMNS]
        self.tree = ttk.Treeview(wrapper, columns=names, show="headings",
                                 style="Macro.Treeview", height=rows_visible,
                                 selectmode="extended")
        titles = {"n": "#", "key": self.tr("macro_key"),
                  "delay": self.tr("macro_delay_ms"), "jitter": "± " + self.tr("macro_ms_short"),
                  "hold": self.tr("macro_hold_ms")}
        for name, width, center in self.COLUMNS:
            self.tree.heading(name, text=titles[name])
            self.tree.column(name, width=width, minwidth=30,
                             anchor="center" if center else "w",
                             stretch=(name == "key"))

        scrollbar = ttk.Scrollbar(wrapper, orient="vertical", command=self._on_scroll)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self.tree.bind("<Double-1>", self._on_double_click)
        self.tree.bind("<Return>", self._on_return)
        self.tree.bind("<Delete>", lambda e: self.delete_selected())
        self.tree.bind("<MouseWheel>", lambda e: self._finish_edit(), add="+")

        # Кнопки под списком — работают по выделенным строкам
        buttons = tk.Frame(parent, bg=bg)
        buttons.pack(fill="x", pady=(4, 0))
        for text, command in (("⬆", lambda: self.move_selected(-1)),
                              ("⬇", lambda: self.move_selected(1)),
                              ("✕", self.delete_selected)):
            ttk.Button(buttons, text=text, width=3, command=command,
                       takefocus=0).pack(side="left", padx=(0, 4))

        self._edit = None    # открытое поле правки ячейки

    def _build_bottom_panel(self):
        ttk.Separator(self.window, orient="horizontal").pack(
            fill="x", padx=10, pady=(6, 4))

        bottom = ttk.Frame(self.window)
        bottom.pack(fill="x", padx=10, pady=(0, 6))

        # Кнопки чуть мельче, если клавиатура поджата под узкий экран
        size = 8 if self.KEY_UNIT < 42 else 9
        style = ttk.Style(self.window)
        style.configure("MacroBottom.TButton", font=("Segoe UI", size),
                        padding=(7, 2))

        # Слева — запись и пауза; справа — Отмена и OK
        self.record_button = ttk.Button(
            bottom, text=self.tr("rec_button"), command=self.toggle_recording,
            style="MacroBottom.TButton")
        self.record_button.pack(side="left")
        ttk.Button(bottom, text=self.tr("macro_add_row"),
                   command=self.add_empty_row,
                   style="MacroBottom.TButton").pack(side="left", padx=(6, 0))

        ttk.Button(bottom, text=self.tr("macro_ok"), command=self.ok,
                   style="MacroBottom.TButton").pack(side="right")
        ttk.Button(bottom, text=self.tr("macro_cancel"), command=self.close,
                   style="MacroBottom.TButton").pack(side="right", padx=(0, 6))
        self.show_record_state()

        # Подсказка переносится по ширине клавиатуры — иначе длинная строка
        # растягивает окно шире экрана
        kb_width, _ = keyboard_pixel_size(self.KEY_UNIT)
        ttk.Label(self.window,
                  text="%s %s" % (self.tr("macro_hint"), self.tr("macro_list_hint")),
                  style="Static.TLabel", wraplength=max(400, kb_width),
                  justify="left").pack(fill="x", padx=10, pady=(0, 4))

    # ════════════════════════════════════════════════════════════
    #  DRAG & DROP
    # ════════════════════════════════════════════════════════════
    def _bind_drag(self, button, vk_code, label):
        button.bind("<ButtonPress-1>",
                    lambda e, v=vk_code, n=label: self._drag_begin(e, v, n))
        button.bind("<B1-Motion>", self._drag_move)
        button.bind("<ButtonRelease-1>", self._drag_end)

    def _drag_begin(self, event, vk_code, label):
        self._drag_payload = {"vk": vk_code, "name": label, "active": False}
        self._drag_origin = (event.x_root, event.y_root)

    def _drag_move(self, event):
        payload = self._drag_payload
        if not payload:
            return
        start_x, start_y = self._drag_origin
        if not payload["active"]:
            if abs(event.x_root - start_x) < 6 and abs(event.y_root - start_y) < 6:
                return
            payload["active"] = True
            self._show_ghost(payload["name"])
        self._move_ghost(event.x_root, event.y_root)

    def _drag_end(self, event):
        payload = self._drag_payload
        self._drag_payload = None
        self._hide_ghost()
        if not payload:
            return

        if not payload["active"]:
            self._handle_key_click(payload["vk"], payload["name"])
            return

        if self._is_over_canvas(event.x_root, event.y_root):
            self._handle_key_click(payload["vk"], payload["name"])

    def _update_key_colors(self):
        """Красит клавиши: если клавиша есть в событиях — другим цветом."""
        palette = self.app.palette

        # VK-коды, которые сейчас в событиях
        active = set()
        for event in self.events:
            if event.get("vk") is not None:
                active.add(event["vk"])

        btn_bg = palette.get("btn_bg", "#1f1f1f")
        btn_fg = palette.get("btn_fg", "#ff9d00")

        # «Нажатая» клавиша — яркий акцентный цвет темы + контрастный текст
        active_bg = palette.get("key_active_bg", palette.get("accent", "#ff9d00"))
        active_fg = palette.get("key_active_fg", "#ffffff")

        for vk_code, buttons in self.key_buttons.items():
            if vk_code in DISABLED_VKS:
                continue
            is_active = vk_code in active
            for button in buttons:
                try:
                    if str(button.cget("state")) == "disabled":
                        continue
                    if is_active:
                        button.configure(bg=active_bg, fg=active_fg,
                                          activebackground=active_bg)
                    else:
                        button.configure(bg=btn_bg, fg=btn_fg,
                                          activebackground=palette.get("btn_hover", "#3a2600"))
                except Exception:
                    pass

    def _handle_key_click(self, vk_code, label):
        if vk_code in MODIFIER_KEYS:
            # Копим модификаторы: Ctrl, Shift, затем S → Ctrl+Shift+S
            if all(vk != vk_code for vk, _ in self._pending_modifiers):
                self._pending_modifiers.append((vk_code, label))
            self._flash_key(vk_code)
            return

        pending = self._pending_modifiers
        self._pending_modifiers = []

        if pending:
            name = "+".join([mod_label for _, mod_label in pending] + [label])
            # Модификаторы ЗАПИСЫВАЮТСЯ в событие — проигрыватель их зажмёт
            self.add_key_event(vk_code, name,
                               mods=[mod_vk for mod_vk, _ in pending])
        else:
            self.add_key_event(vk_code, label)

        self._flash_key(vk_code)

    def _flash_key(self, vk_code):
        """Коротко подсвечивает кнопку клавиши (300 мс)."""
        buttons = self.key_buttons.get(vk_code, [])
        if not buttons:
            return

        palette = self.app.palette
        accent_bg = palette.get("btn_hover", "#3a2600")
        normal_bg = palette.get("btn_bg", "#1f1f1f")
        accent_fg = palette.get("dynamic", "#ffffff")
        normal_fg = palette.get("btn_fg", "#ff9d00")

        for button in buttons:
            try:
                if str(button.cget("state")) == "disabled":
                    continue
                button.configure(bg=accent_bg, fg=accent_fg,
                                  activebackground=accent_bg)
            except Exception:
                pass

        def restore():
            for button in buttons:
                try:
                    if str(button.cget("state")) == "disabled":
                        continue
                    button.configure(bg=normal_bg, fg=normal_fg,
                                      activebackground=accent_bg)
                except Exception:
                    pass

        try:
            self.window.after(300, restore)
        except Exception:
            pass

    def _show_ghost(self, text):
        self._hide_ghost()
        ghost = tk.Toplevel(self.window)
        ghost.wm_overrideredirect(True)
        ghost.configure(bg=self.app.palette.get("border", "#ff9d00"))
        tk.Label(ghost, text=text.replace("\n", "/"),
                 font=("Segoe UI", 9, "bold"),
                 bg=self.app.palette.get("btn_bg", "#1f1f1f"),
                 fg=self.app.palette.get("btn_fg", "#ff9d00"),
                 padx=8, pady=3).pack(padx=1, pady=1)
        ghost.wm_attributes("-topmost", True)
        ghost.wm_attributes("-alpha", 0.9)
        self._drag_ghost = ghost

    def _move_ghost(self, x_root, y_root):
        if self._drag_ghost is not None:
            try:
                self._drag_ghost.wm_geometry("+%d+%d" % (x_root + 12, y_root + 12))
            except Exception:
                pass

    def _hide_ghost(self):
        if self._drag_ghost is not None:
            try:
                self._drag_ghost.destroy()
            except Exception:
                pass
            self._drag_ghost = None

    def _is_over_canvas(self, x_root, y_root):
        try:
            widget = self.window.winfo_containing(x_root, y_root)
        except Exception:
            return False
        while widget is not None:
            if widget is self.tree:
                return True
            if widget is self.window:
                return False
            try:
                widget = widget.master
            except Exception:
                return False
        return False

    # ════════════════════════════════════════════════════════════
    def add_key_event(self, vk_code, name, delay=100, jitter=0, mods=None):
        event = {"vk": vk_code, "name": name, "delay": delay, "jitter": jitter}
        if mods:
            event["mods"] = list(mods)
        self.events.append(event)
        self._refresh_events()
        self._update_key_colors()
        self._scroll_to_bottom()

    def _apply_value(self, index, field, var):
        """Записать число из поля в событие (0 … предел поля)."""
        try:
            value = int(var.get())
        except (TypeError, ValueError):
            return
        limit = self.EDITABLE.get(field, (MAX_DELAY_MS, 1))[0]
        if 0 <= index < len(self.events):
            self.events[index][field] = min(max(0, value), limit)

    def toggle_recording(self):
        """Кнопка «● Запись»: решает главное окно (там перехватчик)."""
        handler = getattr(self.app, "toggle_recording", None)
        if handler is not None:
            handler(self)

    def show_record_state(self):
        """Надпись кнопки записи — по состоянию: ждём F11, пишем, ничего."""
        button = self.record_button
        if button is None:
            return
        rec = getattr(self.app, "recorder", None)
        if rec is not None and rec.recording:
            key = "rec_button_stop"
        elif rec is not None and rec.armed:
            key = "rec_button_wait"
        else:
            key = "rec_button"
        try:
            button.configure(text=self.tr(key))
        except Exception:
            pass

    def append_events(self, events):
        """Дописать записанные (F11/F12) события в конец и показать окно."""
        self.events.extend(_copy_event(event) for event in events)
        self._refresh_events()
        self._update_key_colors()
        self._scroll_to_bottom()
        try:
            self.window.deiconify()
            self.window.lift()
            self.window.focus_force()
        except Exception:
            pass

    def _scroll_to_bottom(self):
        """Прокрутить список событий вниз — чтобы был виден последний."""
        try:
            self.tree.yview_moveto(1.0)
        except Exception:
            pass

    def add_empty_row(self):
        self.add_key_event(None, self.tr("macro_pause"), 500, 0)

    def _selected_indices(self):
        result = []
        for item in self.tree.selection():
            try:
                result.append(int(item))
            except ValueError:
                pass
        return sorted(i for i in result if 0 <= i < len(self.events))

    def delete_selected(self):
        """Удалить все выделенные строки."""
        indices = self._selected_indices()
        if not indices:
            return
        for index in reversed(indices):
            del self.events[index]
        nxt = min(indices[0], len(self.events) - 1)
        self._refresh_events(select=[nxt] if nxt >= 0 else None)
        self._update_key_colors()

    def move_selected(self, direction):
        """Сдвинуть выделенные строки на одну вверх (-1) или вниз (+1)."""
        indices = self._selected_indices()
        if not indices:
            return
        if direction < 0 and indices[0] == 0:
            return
        if direction > 0 and indices[-1] == len(self.events) - 1:
            return
        order = indices if direction < 0 else list(reversed(indices))
        for index in order:
            other = index + direction
            self.events[index], self.events[other] = self.events[other], self.events[index]
        self._refresh_events(select=[i + direction for i in indices])

    # ── Таблица событий ───────────────────────────────────────────
    @staticmethod
    def _has_hold(event):
        """Удержание есть у нажатия клавиши (не у паузы и не у ↓ / ↑)."""
        return (isinstance(event.get("vk"), int)
                and event.get("action", "tap") == "tap")

    def _cell_value(self, event, field):
        if field == "hold":
            if not self._has_hold(event):
                return ""
            return event["hold"] if "hold" in event else "—"
        return event.get(field, 0)

    def _row_values(self, index, event):
        name = event.get("name", "?")
        if event.get("vk") is None:          # пауза — подпись на языке программы
            name = self.tr("macro_pause")
        return (index + 1, name,
                self._cell_value(event, "delay"), self._cell_value(event, "jitter"),
                self._cell_value(event, "hold"))

    def _refresh_events(self, select=None):
        """Перестроить таблицу (быстро даже на тысячах строк)."""
        self._finish_edit()
        tree = self.tree
        top = tree.yview()[0] if tree.get_children() else 0.0
        tree.delete(*tree.get_children())
        for index, event in enumerate(self.events):
            tree.insert("", "end", iid=str(index), values=self._row_values(index, event))
        tree.yview_moveto(top)
        if select:
            items = [str(i) for i in select if 0 <= i < len(self.events)]
            if items:
                tree.selection_set(items)
                tree.focus(items[0])
                tree.see(items[0])
        self._update_title()

    def _update_title(self):
        total = sum(_ms(event.get("delay")) + _ms(event.get("hold"))
                    for event in self.events)
        self.window.title("%s — %d %s, %d %s" % (
            self.tr("macro_editor_title"), len(self.events),
            self.tr("macro_events_word"), total, self.tr("macro_ms_short")))

    def _on_scroll(self, *args):
        self._finish_edit()
        self.tree.yview(*args)

    # ── Правка ячейки: значение применяется СРАЗУ при каждом изменении ──
    def _on_double_click(self, event):
        if self.tree.identify_region(event.x, event.y) != "cell":
            return
        item = self.tree.identify_row(event.y)
        column = self.tree.identify_column(event.x)        # «#3»
        try:
            field = self.COLUMNS[int(column[1:]) - 1][0]
            index = int(item)
        except (ValueError, IndexError):
            return
        self.start_edit(index, field)
        return "break"

    def _on_return(self, _event=None):
        focus = self.tree.focus()
        if focus:
            self.start_edit(int(focus), "delay")
        return "break"

    def start_edit(self, index, field):
        """Открыть поле правки поверх ячейки (задержка, ±, удержание)."""
        self._finish_edit()
        if field not in self.EDITABLE or not (0 <= index < len(self.events)):
            return
        event = self.events[index]
        if field == "hold" and not self._has_hold(event):
            return
        item = str(index)
        self.tree.see(item)
        self.tree.update_idletasks()
        bbox = self.tree.bbox(item, field)
        if not bbox:
            return
        x, y, width, height = bbox
        limit, step = self.EDITABLE[field]
        original = event.get(field, self.DEFAULT_HOLD_MS if field == "hold" else 0)
        had_field = field in event

        var = tk.StringVar(value=str(original))
        spin = ttk.Spinbox(self.tree, from_=0, to=limit, increment=step,
                           textvariable=var, justify="center")
        spin.place(x=x, y=y, width=width, height=height)

        def apply(*_):
            try:
                value = int(var.get())
            except ValueError:
                return                       # пусто / не число — ждём ввода
            value = min(max(0, value), limit)
            event[field] = value
            self.tree.set(item, field, value)
            self._update_title()

        def revert(_e=None):
            if had_field:
                event[field] = original
            else:
                event.pop(field, None)
            self.tree.set(item, field, self._cell_value(event, field))
            self._update_title()
            self._finish_edit()
            return "break"

        trace_id = var.trace_add("write", apply)
        spin.bind("<Return>", lambda e: self._finish_edit(keep_focus=True) or "break")
        spin.bind("<KP_Enter>", lambda e: self._finish_edit(keep_focus=True) or "break")
        spin.bind("<Escape>", revert)
        spin.bind("<FocusOut>", lambda e: self._finish_edit())
        spin.focus_set()
        spin.selection_range(0, "end")
        self._edit = spin
        # Что снять при закрытии поля: слежение за переменной (иначе оно
        # держит в памяти закрытый редактор) и подгонку поля под ячейку
        self._edit_cleanup = (var, trace_id)
        self._edit_place = (item, field)
        self._edit_sync_id = self.window.after_idle(self._sync_edit)

    def _sync_edit(self):
        """Поле правки держится на своей ячейке (ширину колонки могли
        поменять, пока поле открыто)."""
        spin = self._edit
        if spin is None:
            return
        item, field = self._edit_place
        try:
            bbox = self.tree.bbox(item, field)
        except Exception:
            bbox = None
        if not bbox:
            self._finish_edit()
            return
        x, y, width, height = bbox
        try:
            spin.place_configure(x=x, y=y, width=width, height=height)
            self._edit_sync_id = self.window.after(100, self._sync_edit)
        except Exception:
            self._finish_edit()

    def _finish_edit(self, keep_focus=False):
        spin = getattr(self, "_edit", None)
        self._edit = None
        sync_id = getattr(self, "_edit_sync_id", None)
        self._edit_sync_id = None
        if sync_id is not None:
            try:
                self.window.after_cancel(sync_id)
            except Exception:
                pass
        cleanup = getattr(self, "_edit_cleanup", None)
        self._edit_cleanup = None
        if cleanup is not None:
            var, trace_id = cleanup
            try:
                var.trace_remove("write", trace_id)
            except Exception:
                pass
        if spin is not None:
            try:
                spin.destroy()
            except Exception:
                pass
            if keep_focus:
                try:
                    self.tree.focus_set()
                except Exception:
                    pass

    def delete_row(self, index):
        """Удалить строку по индексу."""
        if 0 <= index < len(self.events):
            del self.events[index]
            self._refresh_events()
            self._update_key_colors()

    def move_row(self, index, direction):
        """Переместить строку вверх/вниз."""
        new_index = index + direction
        if 0 <= index < len(self.events) and 0 <= new_index < len(self.events):
            self.events[index], self.events[new_index] = (
                self.events[new_index], self.events[index])
            self._refresh_events(select=[new_index])

    def ok(self):
        """Сохранить макрос — спросить имя и отдать в главное окно."""
        self._finish_edit()
        if not self.events:
            self.close()
            return

        name = self._ask_macro_name()
        if name is None:
            return

        try:
            saved = self.app.on_macro_accepted(list(self.events), name,
                                               editing_index=self.editing_index)
        except Exception:
            saved = False
        # Не сохранилось на диск — окно с макросом не закрываем
        if saved is not False:
            self.close()

    def _ask_macro_name(self):
        """Окно ввода имени макроса. Возвращает строку или None."""
        import tkinter as tk
        from tkinter import ttk

        dialog = tk.Toplevel(self.window)
        dialog.title(self.app.tr("macro_save_title"))
        dialog.transient(self.window)
        dialog.grab_set()

        # Позиция по центру окна редактора
        self.window.update_idletasks()
        x = self.window.winfo_rootx() + self.window.winfo_width() // 2 - 180
        y = self.window.winfo_rooty() + self.window.winfo_height() // 2 - 60
        dialog.geometry("360x120+%d+%d" % (x, y))
        dialog.resizable(False, False)

        ttk.Label(dialog, text=self.app.tr("macro_save_prompt")).pack(pady=(14, 6))

        # Если редактируем существующий — подставить его имя
        default_name = None
        if self.editing_index is not None:
            macros = self.app.settings.get("macros", [])
            if isinstance(macros, list) and 0 <= self.editing_index < len(macros):
                default_name = macros[self.editing_index].get("name")

        if not default_name:
            default_name = "%s %d" % (self.app.tr("macro_default_name"),
                                       len(self.app.settings.get("macros", [])) + 1)
        name_var = tk.StringVar(value=default_name)
        entry = ttk.Entry(dialog, textvariable=name_var, width=34)
        entry.pack(pady=(0, 8))
        entry.focus_set()
        entry.select_range(0, "end")

        result = {"name": None}

        def confirm(_event=None):
            text = name_var.get().strip()
            if text:
                result["name"] = text
            dialog.destroy()

        def cancel(_event=None):
            dialog.destroy()

        button_row = ttk.Frame(dialog)
        button_row.pack()
        ttk.Button(button_row, text=self.app.tr("macro_ok"),
                   command=confirm).pack(side="left", padx=4)
        ttk.Button(button_row, text=self.app.tr("macro_cancel"),
                   command=cancel).pack(side="left")

        entry.bind("<Return>", confirm)
        entry.bind("<Escape>", cancel)

        self.window.wait_window(dialog)
        return result["name"]

    def close(self):
        # Открытое поле правки — закрыть по-честному (снять слежение за
        # переменной и подгонку), иначе они держат закрытый редактор в памяти
        self._finish_edit()
        try:
            self.window.destroy()
        except Exception:
            pass
        try:
            self.app.macro_editor = None
        except Exception:
            pass
        # Ожидание F11 и идущая запись сбрасываются вместе с редактором
        # (решение владельца 11.12)
        try:
            closed = getattr(self.app, "on_editor_closed", None)
            if closed is not None:
                closed(self)
        except Exception:
            pass
