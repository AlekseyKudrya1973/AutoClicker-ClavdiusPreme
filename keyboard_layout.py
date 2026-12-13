"""Clavdius preme — раскладка ПО СХЕМЕ ISO (рисунок Алекса).

Схема "Схема XSOIV расположения текстовых клавиш на модифицированной клавиатуре,
Фиг. 1" — стандарт ISO 88-клавишной клавиатуры.

Координаты сняты с рисунка (буква = 1u):
  БЛОК 1 (основной):
    Ряд 0 (F):    Esc(1.5) │ F1 F2 F3 F4 │ F5 F6 F7 F8 │ F9 F10 F11 F12
    Ряд 1:        ` 1 2 3 4 5 6 7 8 9 0 - = Backspace(2)
    Ряд 2:        Tab(1.5) Q W E R T Y U I O P [ ] \\  (Enter высокий начинается здесь)
    Ряд 3:        Caps(1.75) A S D F G H J K L ; '        └─ Enter(1.25 x 2u)
    Ряд 4:        LShift(2.25) Z X C V B N M , . / RShift(2.75)
    Ряд 5:        LCtrl(1.5) Win(1) LAlt(1.25) SPACE(6.25) RAlt(1.25) Win(1) Menu(1) RCtrl(1.5)

  БЛОК 2 (навигация, отдельный):
    Ряд 0:        PrtScr  Scroll  Pause   (высокие, на уровне F-ряда)
    Ряд 1:        Ins  Home  PgUp
    Ряд 2:        Del  End   PgDn
    Ряд 4:        ↑ (одна, над ←↓→)
    Ряд 5:        ← ↓ →

  БЛОК 3 (цифровой):
    Ряд 0:        NumLk  /  *  -  (высокие, на уровне F-ряда... но чуть ниже)
    Ряд 1:        7 8 9   + (плюс на 2 ряда)
    Ряд 2:        4 5 6
    Ряд 3:        1 2 3   Enter (на 2 ряда)
    Ряд 4:        0 (2u)  .
"""

# ═══════════════════════════════════════════════════════════════════════
#  ГЕОМЕТРИЯ
# ═══════════════════════════════════════════════════════════════════════
U = 50                  # 1 единица = 50 px

FROW_H = 0.85           # высота F-клавиш
KEY_H = 0.90            # высота обычной клавиши

# Y-координаты рядов (начала)
Y_F = 0.00              # F-ряд
Y_1 = 1.00              # цифры
Y_2 = 2.00              # QWERTY
Y_3 = 3.00              # ASDF
Y_4 = 4.00              # ZXCV
Y_5 = 5.00              # Ctrl/Space

# Блок 3 сдвинут вниз на 1.0 (низ выровнен с блоком 1)
Y3_F = Y_F + 1.00
Y3_1 = Y_1 + 1.00
Y3_2 = Y_2 + 1.00
Y3_3 = Y_3 + 1.00
Y3_4 = Y_4 + 1.00

# Стандартная клавиша 1u + зазор = 1.10
# (зазор 0.10 между клавишами)
W_GAP = 0.10
S = 1.10                # шаг по X для стандартной клавиши

# Начало блоков
B1_X = 0.00
B2_X = 17.00            # после блока 1 (16.70 + 0.30)
B3_X = 20.60            # после блока 2 (17.00 + 3.30 + 0.30)


def _key(label, vk, col, row, w=1.0, h=KEY_H):
    return (label, vk, col, row, w, h)


# ═══════════════════════════════════════════════════════════════════════
#  БЛОК 1 — основной
# ═══════════════════════════════════════════════════════════════════════
BLOCK1 = [
    # ── Ряд 0 (F-ряд)
    _key("Esc", 0x1B, 0.00, Y_F, 1.5, FROW_H),
    _key("F1", 0x70, 2.00, Y_F, 1.0, FROW_H),
    _key("F2", 0x71, 3.10, Y_F, 1.0, FROW_H),
    _key("F3", 0x72, 4.20, Y_F, 1.0, FROW_H),
    _key("F4", 0x73, 5.30, Y_F, 1.0, FROW_H),
    _key("F5", 0x74, 7.20, Y_F, 1.0, FROW_H),
    _key("F6", 0x75, 8.30, Y_F, 1.0, FROW_H),
    _key("F7", 0x76, 9.40, Y_F, 1.0, FROW_H),
    _key("F8", 0x77, 10.50, Y_F, 1.0, FROW_H),
    _key("F9", 0x78, 12.40, Y_F, 1.0, FROW_H),
    _key("F10", 0x79, 13.50, Y_F, 1.0, FROW_H),
    _key("F11", 0x7A, 14.60, Y_F, 1.0, FROW_H),
    _key("F12", 0x7B, 15.70, Y_F, 1.0, FROW_H),

    # ── Ряд 1 (цифры)
    _key("`", 0xC0, 0 * S, Y_1), _key("1", 0x31, 1 * S, Y_1),
    _key("2", 0x32, 2 * S, Y_1), _key("3", 0x33, 3 * S, Y_1),
    _key("4", 0x34, 4 * S, Y_1), _key("5", 0x35, 5 * S, Y_1),
    _key("6", 0x36, 6 * S, Y_1), _key("7", 0x37, 7 * S, Y_1),
    _key("8", 0x38, 8 * S, Y_1), _key("9", 0x39, 9 * S, Y_1),
    _key("0", 0x30, 10 * S, Y_1), _key("-", 0xBD, 11 * S, Y_1),
    _key("=", 0xBB, 12 * S, Y_1),
    _key("Backspace", 0x08, 13 * S, Y_1, 2.0, KEY_H),

    # ── Ряд 2 (QWERTY)
    _key("Tab", 0x09, 0.00, Y_2, 1.5, KEY_H),
    _key("Q", 0x51, 1.60, Y_2), _key("W", 0x57, 1.60 + S, Y_2),
    _key("E", 0x45, 1.60 + 2 * S, Y_2), _key("R", 0x52, 1.60 + 3 * S, Y_2),
    _key("T", 0x54, 1.60 + 4 * S, Y_2), _key("Y", 0x59, 1.60 + 5 * S, Y_2),
    _key("U", 0x55, 1.60 + 6 * S, Y_2), _key("I", 0x49, 1.60 + 7 * S, Y_2),
    _key("O", 0x4F, 1.60 + 8 * S, Y_2), _key("P", 0x50, 1.60 + 9 * S, Y_2),
    _key("[", 0xDB, 1.60 + 10 * S, Y_2), _key("]", 0xDD, 1.60 + 11 * S, Y_2),
    _key("\\", 0xDC, 1.60 + 12 * S, Y_2, 1.5, KEY_H),

    # ── Ряд 3 (ASDF) — Enter высокий, начинается в этом ряду
    _key("Caps", 0x14, 0.00, Y_3, 1.75, KEY_H),
    _key("A", 0x41, 1.85, Y_3), _key("S", 0x53, 1.85 + S, Y_3),
    _key("D", 0x44, 1.85 + 2 * S, Y_3), _key("F", 0x46, 1.85 + 3 * S, Y_3),
    _key("G", 0x47, 1.85 + 4 * S, Y_3), _key("H", 0x48, 1.85 + 5 * S, Y_3),
    _key("J", 0x4A, 1.85 + 6 * S, Y_3), _key("K", 0x4B, 1.85 + 7 * S, Y_3),
    _key("L", 0x4C, 1.85 + 8 * S, Y_3), _key(";", 0xBA, 1.85 + 9 * S, Y_3),
    _key("'", 0xDE, 1.85 + 10 * S, Y_3),
    # Enter: ширина 1.25u, высота 2 ряда
    _key("Enter", 0x0D, 14.30, Y_3, 2.00, KEY_H),

    # ── Ряд 4 (ZXCV)
    _key("LShift", 0xA0, 0.00, Y_4, 2.25, KEY_H),
    _key("Z", 0x5A, 2.35, Y_4), _key("X", 0x58, 2.35 + S, Y_4),
    _key("C", 0x43, 2.35 + 2 * S, Y_4), _key("V", 0x56, 2.35 + 3 * S, Y_4),
    _key("B", 0x42, 2.35 + 4 * S, Y_4), _key("N", 0x4E, 2.35 + 5 * S, Y_4),
    _key("M", 0x4D, 2.35 + 6 * S, Y_4), _key(",", 0xBC, 2.35 + 7 * S, Y_4),
    _key(".", 0xBE, 2.35 + 8 * S, Y_4), _key("/", 0xBF, 2.35 + 9 * S, Y_4),
    _key("RShift", 0xA1, 13.35, Y_4, 2.95, KEY_H),

    # ── Ряд 5 (Ctrl Win Alt Space)
    _key("Ctrl", 0xA2, 0.00, Y_5, 1.5, KEY_H),
    _key("Win", 0x5B, 1.60, Y_5), _key("Alt", 0xA4, 1.60 + S, Y_5, 1.25, KEY_H),
    _key("SPACE", 0x20, 1.60 + S + 1.35, Y_5, 6.25, KEY_H),
    _key("Alt", 0xA5, 1.60 + S + 1.35 + 6.35, Y_5, 1.25, KEY_H),
    _key("Win", 0x5C, 1.60 + S + 1.35 + 6.35 + 1.35, Y_5),
    _key("Menu", 0x5D, 1.60 + S + 1.35 + 6.35 + 1.35 + S, Y_5),
    _key("RCtrl", 0xA3, 1.60 + S + 1.35 + 6.35 + 1.35 + 2 * S, Y_5, 1.5, KEY_H),
]

# ═══════════════════════════════════════════════════════════════════════
#  БЛОК 2 — навигация (отдельный)
# ═══════════════════════════════════════════════════════════════════════
BLOCK2 = [
    # Ряд 0: PrtScr Scroll Pause
    _key("PrtScr", 0x2C, 0.00, Y_F, 1.0, FROW_H),
    _key("Scroll", 0x91, S, Y_F, 1.0, FROW_H),
    _key("Pause", 0x13, 2 * S, Y_F, 1.0, FROW_H),

    # Ряд 1: Ins Home PgUp
    _key("Ins", 0x2D, 0.00, Y_1), _key("Home", 0x24, S, Y_1),
    _key("PgUp", 0x21, 2 * S, Y_1),

    # Ряд 2: Del End PgDn
    _key("Del", 0x2E, 0.00, Y_2), _key("End", 0x23, S, Y_2),
    _key("PgDn", 0x22, 2 * S, Y_2),

    # Ряд 4: ↑ (одна, над стрелками)
    _key("↑", 0x26, S, Y_4),

    # Ряд 5: ← ↓ →
    _key("←", 0x25, 0.00, Y_5), _key("↓", 0x28, S, Y_5),
    _key("→", 0x27, 2 * S, Y_5),
]

# ═══════════════════════════════════════════════════════════════════════
#  БЛОК 3 — цифровой
# ═══════════════════════════════════════════════════════════════════════
BLOCK3 = [
    # Ряд 0: NumLk / * -
    _key("NumLk", 0x90, 0.00, Y3_F, 1.0, FROW_H),
    _key("/", 0x6F, S, Y3_F, 1.0, FROW_H),
    _key("*", 0x6A, 2 * S, Y3_F, 1.0, FROW_H),
    _key("-", 0x6D, 3 * S, Y3_F, 1.0, FROW_H),

    # Ряд 1: 7 8 9 + (плюс на 2 ряда)
    _key("7", 0x67, 0.00, Y3_1), _key("8", 0x68, S, Y3_1),
    _key("9", 0x69, 2 * S, Y3_1),
    _key("+", 0x6B, 3 * S, Y3_1, 1.0, KEY_H * 2 + 0.10),

    # Ряд 2: 4 5 6
    _key("4", 0x64, 0.00, Y3_2), _key("5", 0x65, S, Y3_2),
    _key("6", 0x66, 2 * S, Y3_2),

    # Ряд 3: 1 2 3 + Enter (на 2 ряда)
    _key("1", 0x61, 0.00, Y3_3), _key("2", 0x62, S, Y3_3),
    _key("3", 0x63, 2 * S, Y3_3),
    _key("Enter", 0x0D, 3 * S, Y3_3, 1.0, KEY_H * 2 + 0.10),

    # Ряд 4: 0 (2u) .
    _key("0", 0x60, 0.00, Y3_4, 2.0, KEY_H),
    _key(".", 0x6E, 2 * S, Y3_4),
]

# ═══════════════════════════════════════════════════════════════════════
#  ОБЩИЕ РАЗМЕРЫ
# ═══════════════════════════════════════════════════════════════════════
TOTAL_COLS = B3_X + max(col + w for label, vk, col, row, w, h in BLOCK3)
TOTAL_ROWS = Y_5 + KEY_H + 0.10


def keyboard_pixel_size(unit=U):
    return (int(TOTAL_COLS * unit), int(TOTAL_ROWS * unit))


def all_keys():
    result = []
    for label, vk, col, row, w, h in BLOCK1:
        result.append(("B1", label, vk, col, row, w, h))
    for label, vk, col, row, w, h in BLOCK2:
        result.append(("B2", label, vk, B2_X + col, row, w, h))
    for label, vk, col, row, w, h in BLOCK3:
        result.append(("B3", label, vk, B3_X + col, row, w, h))
    return result


# ================================================================ Словарь: подпись -> VK
def _build_name_to_vk():
    result = {}
    for label, vk, col, row, w, h in BLOCK1:
        if label and vk is not None:
            result[label] = vk
    for label, vk, col, row, w, h in BLOCK2:
        if label and vk is not None:
            result[label] = vk
    for label, vk, col, row, w, h in BLOCK3:
        if label and vk is not None:
            result[label] = vk
    # Русские подписи
    for eng, rus in RU_LETTERS_PAIRS.items():
        result[rus] = result.get(eng)
    return result


RU_LETTERS_PAIRS = {}
NAME_TO_VK = _build_name_to_vk()
