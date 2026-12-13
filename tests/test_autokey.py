"""Тесты Clavdius preme: запись F11/F12, проигрывание, настройки, исправленные ошибки.

Запуск (из папки программы):
    python -m unittest discover -s tests -v
"""

import json
import os
import random
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import auto_key            # noqa: E402
import recorder            # noqa: E402


# ════════════════════════════════════════════════════════════ запись
class BuildEventsTest(unittest.TestCase):
    def test_overlap_kept_inner_tap_merged(self):
        raw = [(0x57, True, 0x11, False, 10.000),     # W ↓
               (0x20, True, 0x39, False, 10.250),     # Space ↓ (W ещё держим)
               (0x20, False, 0x39, False, 10.300),    # Space ↑
               (0x57, False, 0x11, False, 12.000)]    # W ↑
        events = recorder.build_events(raw, lambda vk: {0x57: "W", 0x20: "Space"}[vk])
        self.assertEqual([e.get("action", "tap") for e in events], ["down", "tap", "up"])
        self.assertEqual([e["delay"] for e in events], [0, 250, 1700])
        self.assertEqual(events[1]["hold"], 50)
        self.assertEqual(events[1]["name"], "Space")
        self.assertEqual(events[0]["name"], "W ↓")
        self.assertEqual(events[2]["name"], "W ↑")
        self.assertEqual(events[1]["scan"], 0x39)

    def test_simple_taps_merged(self):
        raw = [(0x41, True, 0x1E, False, 1.0), (0x41, False, 0x1E, False, 1.08),
               (0x42, True, 0x30, False, 1.20), (0x42, False, 0x30, False, 1.25)]
        events = recorder.build_events(raw)
        self.assertEqual(len(events), 2)
        self.assertEqual([(e["delay"], e["hold"]) for e in events], [(0, 80), (120, 50)])
        self.assertNotIn("action", events[0])

    def test_autorepeat_dropped(self):
        raw = [(0x41, True, 0x1E, False, 1.0),
               (0x41, True, 0x1E, False, 1.5),
               (0x41, True, 0x1E, False, 1.53),
               (0x41, False, 0x1E, False, 2.0)]
        events = recorder.build_events(raw)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["hold"], 1000)

    def test_up_without_down_dropped(self):
        raw = [(0x41, False, 0x1E, False, 1.0),
               (0x42, True, 0x30, False, 2.0),
               (0x42, False, 0x30, False, 2.1)]
        events = recorder.build_events(raw)
        self.assertEqual([e["vk"] for e in events], [0x42])
        self.assertEqual(events[0]["delay"], 0)

    def test_held_keys_released_at_f12_time(self):
        raw = [(0x57, True, 0x11, False, 1.0)]
        events = recorder.build_events(raw, stop_t=3.5)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["hold"], 2500)       # держали до F12

    def test_held_keys_without_stop_time(self):
        raw = [(0x57, True, 0x11, False, 1.0), (0x41, True, 0x1E, False, 1.2)]
        events = recorder.build_events(raw)
        # W↓ A↓ W↑ A↑ — соседних пар одной клавиши нет, склеивать нечего
        self.assertEqual([e.get("action", "tap") for e in events],
                         ["down", "down", "up", "up"])
        self.assertEqual([e["delay"] for e in events], [0, 200, 0, 0])

    def test_delay_capped_at_10_minutes(self):
        raw = [(0x41, True, 0x1E, False, 0.0),
               (0x41, False, 0x1E, False, 3600.0),
               (0x42, True, 0x30, False, 7200.0),
               (0x42, False, 0x30, False, 7200.1)]
        events = recorder.build_events(raw)
        self.assertEqual(events[0]["hold"], 600000)
        self.assertEqual(events[1]["delay"], 600000)

    def test_numpad_enter_kept_apart(self):
        raw = [(0x0D, True, 0x1C, True, 1.0), (0x0D, False, 0x1C, True, 1.1)]
        events = recorder.build_events(raw)
        self.assertTrue(events[0]["ext"])
        self.assertEqual(events[0]["name"], "Num Enter")

    def test_merge_only_same_key(self):
        events = [{"vk": 1, "action": "down", "delay": 0, "ext": False, "name": "a ↓"},
                  {"vk": 2, "action": "up", "delay": 5, "ext": False, "name": "b ↑"}]
        self.assertEqual(recorder.merge_taps(events), events)


class RecorderStateTest(unittest.TestCase):
    def setUp(self):
        self.signals = []
        self.allowed = True
        self.state = recorder.RecorderState(can_start=lambda: self.allowed,
                                            notify=self.signals.append)

    def test_f11_starts_f12_stops_and_both_swallowed(self):
        self.state.arm()     # ПРАВКА (решение 11.12): сначала кнопка «● Запись»
        self.assertTrue(self.state.on_key(0x7A, True, 0x57, False, 0))
        self.assertTrue(self.state.recording)
        self.assertFalse(self.state.on_key(0x41, True, 0x1E, False, 1))
        self.assertFalse(self.state.on_key(0x41, False, 0x1E, False, 2))
        self.assertTrue(self.state.on_key(0x7B, True, 0x58, False, 3))
        self.assertFalse(self.state.recording)
        self.assertEqual([s[0] for s in self.signals], ["start", "stop"])
        raw, stop_t = self.signals[1][1], self.signals[1][2]
        self.assertEqual([r[0] for r in raw], [0x41, 0x41])
        self.assertEqual(stop_t, 3)
        self.assertEqual(self.state.take(), [])     # запись отцеплена при F12

    def test_f12_outside_recording_passes_through(self):
        self.assertFalse(self.state.on_key(0x7B, True, 0x58, False, 0))
        self.assertEqual(self.signals, [])

    def test_f11_while_running_swallowed_but_no_start(self):
        self.allowed = False
        self.state.arm()     # ПРАВКА (решение 11.12): сначала кнопка «● Запись»
        self.assertTrue(self.state.on_key(0x7A, True, 0x57, False, 0))
        self.assertFalse(self.state.recording)
        self.assertEqual(self.signals, [])
        self.assertTrue(self.state.armed)            # ожидание F11 остаётся

    def test_keys_outside_recording_not_kept(self):
        self.state.on_key(0x41, True, 0x1E, False, 0)
        self.assertEqual(self.state.take(), [])

    # ── решение 11.12: F11/F12 — только после кнопки «● Запись»
    def test_f11_without_button_goes_to_programs(self):
        self.assertFalse(self.state.on_key(0x7A, True, 0x57, False, 0))
        self.assertFalse(self.state.on_key(0x7A, True, 0x57, False, 1))   # автоповтор
        self.assertFalse(self.state.on_key(0x7A, False, 0x57, False, 2))
        self.assertFalse(self.state.recording)
        self.assertEqual(self.signals, [])

    def test_arm_is_used_once(self):
        arm_id = self.state.arm()
        self.state.on_key(0x7A, True, 0x57, False, 0)
        self.state.on_key(0x7A, False, 0x57, False, 0)
        self.state.on_key(0x7B, True, 0x58, False, 1)
        self.state.on_key(0x7B, False, 0x58, False, 1)
        self.assertEqual(self.signals[0], ("start", arm_id))
        self.assertEqual(self.signals[1][3], arm_id)
        # Ожидание израсходовано: следующая F11 — снова программам
        self.assertFalse(self.state.armed)
        self.assertFalse(self.state.on_key(0x7A, True, 0x57, False, 2))
        self.assertFalse(self.state.recording)

    def test_f11_held_before_button_stays_with_program(self):
        self.assertFalse(self.state.on_key(0x7A, True, 0x57, False, 0))
        self.state.arm()
        self.assertFalse(self.state.on_key(0x7A, True, 0x57, False, 1))   # автоповтор
        self.assertFalse(self.state.on_key(0x7A, False, 0x57, False, 2))
        self.assertFalse(self.state.recording)
        self.assertTrue(self.state.on_key(0x7A, True, 0x57, False, 3))    # новое нажатие
        self.assertTrue(self.state.recording)

    def test_disarm_and_cancel(self):
        self.state.arm()
        self.assertTrue(self.state.disarm())
        self.assertFalse(self.state.on_key(0x7A, True, 0x57, False, 0))
        self.state.on_key(0x7A, False, 0x57, False, 0)
        # Отмена во время записи: записанное выброшено, сигнала «stop» нет,
        # F12 после этого уходит программам
        self.state.arm()
        self.state.on_key(0x7A, True, 0x57, False, 1)
        self.state.on_key(0x41, True, 0x1E, False, 2)
        self.assertTrue(self.state.cancel())
        self.assertFalse(self.state.recording)
        self.assertEqual(self.state.take(), [])
        self.assertFalse(self.state.on_key(0x7B, True, 0x58, False, 3))
        self.assertEqual([s[0] for s in self.signals], ["start"])

    def test_stop_button_works_like_f12(self):
        self.state.arm()
        self.state.on_key(0x7A, True, 0x57, False, 0)
        self.state.on_key(0x41, True, 0x1E, False, 1)
        self.state.stop_now(4)
        self.assertFalse(self.state.recording)
        self.assertEqual(self.signals[-1][0], "stop")
        self.assertEqual(self.signals[-1][2], 4)
        self.assertEqual([r[0] for r in self.signals[-1][1]], [0x41])

    def test_arm_refused_while_recording(self):
        self.state.arm()
        self.state.on_key(0x7A, True, 0x57, False, 0)
        self.assertIsNone(self.state.arm())
        self.assertFalse(self.state.armed)


# ════════════════════════════════════════════════════════════ автозагрузка
class AutostartTest(unittest.TestCase):
    """Реестр подменён словарём — настоящий ключ Run не трогаем."""

    def setUp(self):
        import winreg
        self.store = {}
        store = self.store

        class Key:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        def query(key, name):
            if name not in store:
                raise FileNotFoundError(name)
            return store[name], winreg.REG_SZ

        def set_value(key, name, reserved, kind, value):
            store[name] = value

        def delete(key, name):
            if name not in store:
                raise FileNotFoundError(name)
            del store[name]

        self.patches = [
            patch.object(winreg, "OpenKey", lambda *a: Key()),
            patch.object(winreg, "CreateKeyEx", lambda *a: Key()),
            patch.object(winreg, "QueryValueEx", query),
            patch.object(winreg, "SetValueEx", set_value),
            patch.object(winreg, "DeleteValue", delete),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def test_on_off(self):
        self.assertIsNone(auto_key.autostart_get())
        self.assertTrue(auto_key.autostart_set(True))
        self.assertEqual(auto_key.autostart_get(), auto_key.autostart_command())
        self.assertTrue(auto_key.autostart_set(False))
        self.assertIsNone(auto_key.autostart_get())
        self.assertTrue(auto_key.autostart_set(False))     # повторное «выкл» — не ошибка

    def test_refresh_rewrites_moved_path_only_when_on(self):
        self.assertFalse(auto_key.autostart_refresh())
        self.assertEqual(self.store, {})                    # выключено — не включаем
        self.store[auto_key.RUN_VALUE] = '"D:\\old\\ClavdiusPreme.exe"'
        self.assertTrue(auto_key.autostart_refresh())
        self.assertEqual(self.store[auto_key.RUN_VALUE], auto_key.autostart_command())

    def test_command_frozen_and_source(self):
        with patch.object(auto_key.sys, "frozen", True, create=True), \
             patch.object(auto_key.sys, "executable", r"C:\Apps\ClavdiusPreme.exe"):
            self.assertEqual(auto_key.autostart_command(),
                             '"C:\\Apps\\ClavdiusPreme.exe"')
        command = auto_key.autostart_command()
        self.assertTrue(command.endswith('auto_key.py"'))


# ════════════════════════════════════════════════════════════ проигрывание
class FakeKeys:
    def __init__(self):
        self.log = []

    def down(self, vk, scan=None, ext=None):
        self.log.append(("down", vk))

    def up(self, vk, scan=None, ext=None):
        self.log.append(("up", vk))


class PlayMacroTest(unittest.TestCase):
    def test_combo_presses_modifier(self):
        keys = FakeKeys()
        events = [{"vk": 0x41, "name": "Ctrl+A", "delay": 0, "jitter": 0,
                   "mods": [0xA2]}]
        ok = auto_key.play_macro_once(events, lambda s: True, 50, {},
                                      down=keys.down, up=keys.up)
        self.assertTrue(ok)
        self.assertEqual(keys.log, [("down", 0xA2), ("down", 0x41),
                                    ("up", 0x41), ("up", 0xA2)])

    def test_down_up_events(self):
        keys = FakeKeys()
        held = {}
        events = [{"vk": 0x57, "delay": 0, "action": "down", "scan": 0x11, "ext": False},
                  {"vk": 0x57, "delay": 0, "action": "up", "scan": 0x11, "ext": False}]
        auto_key.play_macro_once(events, lambda s: True, 50, held,
                                 down=keys.down, up=keys.up)
        self.assertEqual(keys.log, [("down", 0x57), ("up", 0x57)])
        self.assertEqual(held, {})

    def test_stop_midway_leaves_held_for_release(self):
        keys = FakeKeys()
        held = {}
        calls = {"n": 0}

        def wait(seconds):
            calls["n"] += 1
            return calls["n"] < 2           # второе ожидание — «стоп»

        events = [{"vk": 0x57, "delay": 0, "action": "down", "scan": 0x11, "ext": False},
                  {"vk": 0x57, "delay": 5000, "action": "up", "scan": 0x11, "ext": False}]
        ok = auto_key.play_macro_once(events, wait, 50, held,
                                      down=keys.down, up=keys.up)
        self.assertFalse(ok)
        self.assertEqual(len(held), 1)
        auto_key.release_held(held, up=keys.up)
        self.assertEqual(keys.log, [("down", 0x57), ("up", 0x57)])
        self.assertEqual(held, {})

    def test_tap_stopped_during_hold_still_releases(self):
        keys = FakeKeys()
        calls = {"n": 0}

        def wait(seconds):
            calls["n"] += 1
            return calls["n"] < 2           # стоп во время удержания

        events = [{"vk": 0x41, "delay": 0, "mods": [0xA0]}]
        ok = auto_key.play_macro_once(events, wait, 50, {},
                                      down=keys.down, up=keys.up)
        self.assertFalse(ok)
        self.assertEqual(keys.log[-2:], [("up", 0x41), ("up", 0xA0)])

    def test_recorded_hold_used(self):
        waits = []

        def wait(seconds):
            waits.append(seconds)
            return True

        keys = FakeKeys()
        events = [{"vk": 0x41, "delay": 0, "hold": 300},
                  {"vk": 0x42, "delay": 0}]
        auto_key.play_macro_once(events, wait, 50, {}, down=keys.down, up=keys.up)
        # пауза 0, удержание 0.3 (из записи), пауза 0, удержание 0.05 (общее)
        self.assertEqual(waits, [0.0, 0.3, 0.0, 0.05])

    def test_jitter_used(self):
        rng = random.Random(1)
        seen = {auto_key.macro_event_delay({"delay": 1000, "jitter": 200}, rng)
                for _ in range(200)}
        self.assertGreater(len(seen), 50)
        self.assertTrue(all(0.8 <= s <= 1.2 for s in seen))

    def test_delay_never_negative(self):
        rng = random.Random(2)
        for _ in range(200):
            self.assertGreaterEqual(
                auto_key.macro_event_delay({"delay": 10, "jitter": 500}, rng), 0)


# ════════════════════════════════════════════════════════════ клавиши
class ExtendedKeysTest(unittest.TestCase):
    def test_numpad_dot_not_extended(self):
        scan, flags = auto_key.key_flags(0x6E)
        self.assertEqual(scan, 0x53)
        self.assertFalse(flags & auto_key.KEYEVENTF_EXTENDEDKEY)

    def test_numpad_star_not_extended(self):
        _, flags = auto_key.key_flags(0x6A)
        self.assertFalse(flags & auto_key.KEYEVENTF_EXTENDEDKEY)

    def test_numpad_slash_extended(self):
        _, flags = auto_key.key_flags(0x6F)
        self.assertTrue(flags & auto_key.KEYEVENTF_EXTENDEDKEY)

    def test_printscreen_scan(self):
        scan, flags = auto_key.key_flags(0x2C)
        self.assertEqual(scan, 0x37)
        self.assertTrue(flags & auto_key.KEYEVENTF_EXTENDEDKEY)

    def test_recorded_scan_and_ext_win(self):
        scan, flags = auto_key.key_flags(0x0D, scan=0x1C, ext=True)
        self.assertEqual(scan, 0x1C)
        self.assertTrue(flags & auto_key.KEYEVENTF_EXTENDEDKEY)


# ════════════════════════════════════════════════════════════ настройки
class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = (auto_key.SETTINGS_DIR, auto_key.SETTINGS_PATH)
        auto_key.SETTINGS_DIR = self.tmp.name
        auto_key.SETTINGS_PATH = os.path.join(self.tmp.name, "settings.json")

    def tearDown(self):
        auto_key.SETTINGS_DIR, auto_key.SETTINGS_PATH = self.old
        self.tmp.cleanup()

    def test_auto_theme_survives(self):
        auto_key.save_settings({"theme": "auto"})
        self.assertEqual(auto_key.load_settings()["theme"], "auto")

    def test_broken_file_is_kept_aside(self):
        with open(auto_key.SETTINGS_PATH, "w", encoding="utf-8") as handle:
            handle.write('{"macros": [ {"name": "важный"')      # обрыв записи
        self.assertEqual(auto_key.load_settings(), {"theme": "light"})
        kept = [n for n in os.listdir(self.tmp.name) if ".broken-" in n]
        self.assertEqual(len(kept), 1)
        self.assertFalse(os.path.exists(auto_key.SETTINGS_PATH))

    def test_save_is_atomic_and_valid(self):
        self.assertTrue(auto_key.save_settings({"macros": [{"name": "М"}]}))
        with open(auto_key.SETTINGS_PATH, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["macros"][0]["name"], "М")
        self.assertFalse(os.path.exists(auto_key.SETTINGS_PATH + ".tmp"))


# ════════════════════════════════════════════════════════════ приложение
class FakeVar:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class StartGuardTest(unittest.TestCase):
    def test_second_start_does_nothing(self):
        fake = types.SimpleNamespace(running=True)
        # Без защиты start() полез бы в human_var и упал бы AttributeError
        auto_key.AutoKeyApp.start(fake)

    def test_start_blocked_while_recording(self):
        fake = types.SimpleNamespace(
            running=False, recorder=types.SimpleNamespace(recording=True))
        auto_key.AutoKeyApp.start(fake)


class HotkeyEdgeTest(unittest.TestCase):
    """Старый код срабатывал от бита 0x0001; новый — только по фронту."""

    def run_loop(self, states):
        """states — список словарей {vk: state} на каждый опрос."""
        toggles = []
        step = {"i": 0}
        fake = types.SimpleNamespace(
            hotkey_running=True, capturing_hotkey=False,
            hotkey_key=0x79, hotkey_ctrl=True, hotkey_alt=False, hotkey_shift=False,
            toggle=lambda: None,
            root=types.SimpleNamespace(after=lambda ms, fn: toggles.append(1)))

        def get_state(vk):
            return states[step["i"]].get(vk, 0)

        def fake_sleep(_):
            step["i"] += 1
            if step["i"] >= len(states):
                fake.hotkey_running = False

        old_user32, old_sleep = auto_key.user32, auto_key.time.sleep
        auto_key.user32 = types.SimpleNamespace(GetAsyncKeyState=get_state)
        auto_key.time.sleep = fake_sleep
        try:
            auto_key.AutoKeyApp._hotkey_loop(fake)
        finally:
            auto_key.user32, auto_key.time.sleep = old_user32, old_sleep
        return len(toggles)

    def test_stale_bit_does_not_toggle(self):
        # F10 нажимали раньше (бит 0x0001), сейчас F10 отпущена, держим Ctrl
        states = [{}, {0x79: 0x0001, 0x11: 0x8000}, {0x79: 0x0001, 0x11: 0x8000}]
        self.assertEqual(self.run_loop(states), 0)

    def test_real_press_toggles_once(self):
        states = [{}, {0x11: 0x8000},
                  {0x11: 0x8000, 0x79: 0x8000},
                  {0x11: 0x8000, 0x79: 0x8000},     # держим — не повторять
                  {0x11: 0x8000}]
        self.assertEqual(self.run_loop(states), 1)

    def test_without_ctrl_no_toggle(self):
        states = [{}, {0x79: 0x8000}, {}]
        self.assertEqual(self.run_loop(states), 0)


class RowsSaveRestoreTest(unittest.TestCase):
    def make_key_row(self, vk, interval, jitter, presses):
        row = auto_key.KeyRow.__new__(auto_key.KeyRow)
        row.vk_code = vk
        row.interval_var = FakeVar(str(interval))
        row.jitter_var = FakeVar(str(jitter))
        row.presses_var = FakeVar(str(presses))
        return row

    def make_macro_row(self, index, cycles):
        row = auto_key.MacroRow.__new__(auto_key.MacroRow)
        row.macro_index = index
        row.cycles_var = FakeVar(str(cycles))
        return row

    def test_rows_to_settings_includes_macros(self):
        fake = types.SimpleNamespace(rows=[
            self.make_key_row(0x45, 30, 2, 7),
            self.make_macro_row(1, 5),
            self.make_key_row(None, 5, 0, 0),      # пустая — не сохраняем
        ])
        data = auto_key.AutoKeyApp._rows_to_settings(fake)
        self.assertEqual(data, [
            {"vk": 0x45, "interval": 30, "jitter": 2, "presses": 7},
            {"type": "macro", "macro": 1, "cycles": 5},
        ])

    def test_restore_rows(self):
        added = []
        fake = types.SimpleNamespace(
            settings={"macros": [{"name": "a"}, {"name": "b"}],
                      "keys": [{"vk": 0x45, "interval": 30, "jitter": 2, "presses": 7},
                               {"type": "macro", "macro": 1, "cycles": 5},
                               {"type": "macro", "macro": 9},       # нет такого
                               {"vk": None}]},
            rows=[])

        def add_row(vk, interval, jitter):
            row = self.make_key_row(vk, interval, jitter, 0)
            fake.rows.append(row)
            added.append(("key", vk, interval, jitter))

        def add_macro_row(index):
            fake.rows.append(self.make_macro_row(index, 0))
            added.append(("macro", index))

        fake.add_row = add_row
        fake.add_macro_row = add_macro_row
        count = auto_key.AutoKeyApp.restore_rows(fake)
        self.assertEqual(count, 2)
        self.assertEqual(added, [("key", 0x45, 30, 2), ("macro", 1)])
        self.assertEqual(fake.rows[0].presses_var.get(), "7")
        self.assertEqual(fake.rows[1].cycles_var.get(), "5")

    def test_load_hotkey(self):
        fake = types.SimpleNamespace(
            settings={"hotkey": {"vk": 0x77, "ctrl": False, "alt": True, "shift": False}},
            hotkey_key=0x79, hotkey_ctrl=True, hotkey_alt=False, hotkey_shift=False)
        auto_key.AutoKeyApp._load_hotkey(fake)
        self.assertEqual((fake.hotkey_key, fake.hotkey_ctrl, fake.hotkey_alt),
                         (0x77, False, True))


class DeleteMacroTest(unittest.TestCase):
    def test_saved_rows_and_open_editor_shift(self):
        tmp = tempfile.TemporaryDirectory()
        old = (auto_key.SETTINGS_DIR, auto_key.SETTINGS_PATH)
        auto_key.SETTINGS_DIR = tmp.name
        auto_key.SETTINGS_PATH = os.path.join(tmp.name, "settings.json")
        try:
            editor = types.SimpleNamespace(editing_index=2)
            fake = types.SimpleNamespace(
                settings={"macros": [{"name": "a"}, {"name": "b"}, {"name": "c"}],
                          "keys": [{"type": "macro", "macro": 0},
                                   {"type": "macro", "macro": 2},
                                   {"vk": 0x45}]},
                rows=[], macro_editor=editor,
                _ask_delete_macro=lambda name: True,
                _rebuild_add_menu=lambda: None, _update_counter=lambda: None)
            auto_key.AutoKeyApp.delete_macro(fake, 0)
            self.assertEqual([m["name"] for m in fake.settings["macros"]], ["b", "c"])
            self.assertEqual(fake.settings["keys"],
                             [{"type": "macro", "macro": 1}, {"vk": 0x45}])
            self.assertEqual(editor.editing_index, 1)      # «c» теперь №1
        finally:
            auto_key.SETTINGS_DIR, auto_key.SETTINGS_PATH = old
            tmp.cleanup()


class SingleInstanceTest(unittest.TestCase):
    def test_own_mutex_name(self):
        self.assertNotIn("Clock", auto_key.MUTEX_NAME)


if __name__ == "__main__":
    unittest.main()
