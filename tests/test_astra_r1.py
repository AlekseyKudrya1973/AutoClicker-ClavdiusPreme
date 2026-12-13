"""Тесты от astra (ревью --final, круг 1, 30.11.2026) — вставлены без изменения
смысла. Отдельным файлом, чтобы было видно, что их писал не автор правки.

Три правки ожиданий — из-за решений владельца, принятых ПОСЛЕ этого круга
(astra их не видела): склейка «зажал + отпустил» в одно нажатие (вариант В) и
список событий таблицей (вариант А). Каждая помечена «# ПРАВКА (решение В/А)».

Запуск (из папки программы):
    python -m unittest discover -s tests -v
"""

import json
import os
import sys
import tempfile
import threading
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import test_autokey as _base   # noqa: E402

FakeVar = _base.FakeVar
FakeKeys = _base.FakeKeys
RowsSaveRestoreTest = _base.RowsSaveRestoreTest
HotkeyEdgeTest = _base.HotkeyEdgeTest

import ctypes
import functools
import gc
import io
import runpy
import time
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock, patch

import auto_key
import recorder
import keyhook
import macro_editor

NS = types.SimpleNamespace
App = auto_key.AutoKeyApp
Editor = macro_editor.MacroEditor
RealThread = threading.Thread
read_settings = auto_key.load_settings
render_editor = Editor._refresh_events


class AppReview(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.enter = stack.enter_context
        self.root = Mock()
        self.pending = []
        # ПРАВКА (ревью astra 11.12): after(ms, cb, *args) — как у Tk; без
        # аргументов в очереди лежит сам cb (тесты сравнивают его по ==)
        self.root.after.side_effect = lambda ms, cb, *args: self.pending.append(
            (ms, functools.partial(cb, *args) if args else cb))
        # ПРАВКА (ревью astra 11.12): настоящий ключ Run не трогаем никогда
        self.enter(patch.object(auto_key, "autostart_refresh", return_value=False))
        self.enter(patch.object(auto_key.tk, "Tk", return_value=self.root))
        for name in ("StringVar", "BooleanVar"):
            self.enter(patch.object(auto_key.tk, name, side_effect=FakeVar))
        self.enter(patch.object(auto_key, "user32", Mock()))
        self.enter(patch.object(auto_key, "apply_theme", return_value={}))
        self.enter(patch.object(App, "_setup_tray"))
        self.enter(patch.object(App, "_fit_window"))
        self.enter(patch.object(keyhook.KeyboardHook, "start", return_value=True))
        self.threads = self.enter(patch.object(threading, "Thread"))
        self.disk = self.enter(patch.object(auto_key, "load_settings", return_value={}))
        for name in ("showwarning", "showerror"):
            self.enter(patch.object(auto_key.messagebox, name))
        self.mm = Mock()
        self.mm.timeBeginPeriod.return_value = self.mm.timeEndPeriod.return_value = 0
        self.enter(patch.object(ctypes.windll, "winmm", self.mm))
        self.enter(patch.object(auto_key, "_timer_period_on", False))

        def ui(app):
            app.status_var = FakeVar("")
            app.counter_var = FakeVar("")
            app.status_label = Mock()
            app.save_all_button = Mock()
            app.save_all_button.cget.return_value = "Save"
            app.rows_frame = Mock()
            app.add_menu = Mock()

        self.enter(patch.object(App, "_build_ui", ui))
        for name in ("_build_ui", "_refresh_events", "_update_key_colors",
                     "_scroll_to_bottom", "_flash_key"):
            self.enter(patch.object(Editor, name))
        window = Mock()
        window.winfo_screenwidth.return_value = 1920
        window.winfo_screenheight.return_value = 1080
        self.enter(patch.object(auto_key.tk, "Toplevel", return_value=window))
        self.enter(patch.object(macro_editor, "center_window_in_work_area"))
        self.app = App(self.root)
        self.rows = RowsSaveRestoreTest()

    def edge(self, vk, down, t, scan=0, ext=False):
        # ПРАВКА (решение 11.12): F11 начинает запись только после кнопки
        # «● Запись» в открытом редакторе. Перед нажатием F11 помощник жмёт
        # её, как человек; смысл проверок про F11/F12 и записанное — прежний.
        # ПРАВКА (ревью astra 11.12): только перед НОВЫМ нажатием F11 — автоповтор
        # уже забранной или отданной программе F11 кнопку не нажимает
        rec = self.app.recorder
        if (vk == 0x7A and down and not rec.recording and not rec.armed
                and vk not in rec._latched and vk not in rec._forwarded):
            if self.app.macro_editor is None:
                self.app.macro_editor = Editor(self.app, [])
            self.app.toggle_recording(self.app.macro_editor)
        return self.app.recorder.on_key(vk, down, scan, ext, t)

    def session(self, vk, t):
        self.edge(0x7A, True, t)
        self.edge(0x7A, False, t)
        self.edge(vk, True, t + 1, 30)
        self.edge(vk, False, t + 2, 30)
        self.edge(0x7B, True, t + 3)
        self.edge(0x7B, False, t + 3)

    def key_row(self):
        row = self.rows.make_key_row(65, 5, 0, 1)
        self.app.rows = [row]
        return row

    def capture_jobs(self):
        jobs = []
        self.threads.side_effect = lambda **kw: jobs.append(kw) or Mock()
        self.app.start()
        return jobs

    def dispatch_zero(self):
        for ms, callback in list(self.pending):
            if ms == 0:
                callback()

    def test_two_sessions_before_tk(self):
        # recorder:43,64; auto_key:2494,2515,2528. Both sessions reach one editor.
        self.session(65, 0)
        self.session(66, 4)
        self.app._poll_recorder()
        # ПРАВКА (решение В): «зажал+отпустил» одной клавиши склеивается в одно
        # нажатие; было [65, 65, 66, 66]. Смысл тот же: обе записи в редакторе.
        # ПРАВКА (12.12): паузы стали отдельными строками (vk None)
        self.assertEqual([e["vk"] for e in self.app.macro_editor.events
                          if e["vk"] is not None],
                         [65, 66])

    def test_f12_time_for_held_keys(self):
        # recorder:51,120. The tail belongs to the first synthetic up only.
        self.edge(0x7A, True, 0)
        self.edge(87, True, 1, 17)
        self.edge(68, True, 2, 32)
        self.edge(0x7B, True, 5)
        self.app._poll_recorder()
        events = self.app.macro_editor.events
        # ПРАВКА (12.12): паузы — отдельными строками, у нажатий задержка 0
        keys = [e for e in events if e["vk"] is not None]
        pauses = [e for e in events if e["vk"] is None]
        self.assertEqual([e["delay"] for e in keys], [0, 0, 0, 0])
        self.assertEqual([e["delay"] for e in pauses], [1000, 3000])
        self.assertCountEqual([e["vk"] for e in keys[2:]], [68, 87])

    def test_control_key_pairs(self):
        # recorder:35,48. Repeats and ups follow the owner of the original down.
        self.assertTrue(self.edge(0x7A, True, 0))
        self.assertTrue(self.edge(0x7B, True, 1))
        self.assertTrue(self.edge(0x7B, True, 2))
        self.assertTrue(self.edge(0x7B, False, 3))
        self.assertTrue(self.edge(0x7A, True, 4))
        self.assertFalse(self.app.recorder.recording)
        self.assertTrue(self.edge(0x7A, False, 5))
        self.assertFalse(self.edge(0x7B, True, 6))
        self.assertFalse(self.edge(0x7B, False, 7))

    def test_start_interleaving(self):
        # auto_key:1397,2296,2311. F11 arrives inside Start's preparation.
        self.key_row()
        hook = RealThread(target=lambda: self.edge(0x7A, True, 0))

        def get_human():
            hook.start()
            hook.join(0.1)
            return False

        self.app.human_var.get = get_human
        self.app.start()
        hook.join(1)
        self.assertFalse(hook.is_alive())
        self.assertNotEqual(self.app.running, self.app.recorder.recording)

    def test_deferred_hotkey(self):
        # auto_key:2277. A shortcut pressed during recording is delivered after F12.
        self.key_row()
        self.edge(0x7A, True, 0)
        frames = iter([{}, {0x79: 0x8000, 0x11: 0x8000}])
        state = next(frames)

        def advance(_):
            nonlocal state
            state = next(frames, None)
            if state is None:
                self.app.hotkey_running = False

        with patch.object(auto_key, "user32", NS(GetAsyncKeyState=lambda k: state.get(k, 0))), \
             patch.object(auto_key.time, "sleep", advance):
            self.app._hotkey_loop()
        self.edge(0x7B, True, 1)
        self.dispatch_zero()
        self.assertFalse(self.app.running)

    def test_recorder_status(self):
        # auto_key:2429,2517. Tray Stop and a delayed F12 must show the live mode.
        a = self.app
        self.key_row()
        self.edge(0x7A, True, 0)
        a._poll_recorder()
        a.stop()
        with self.subTest("tray stop during recording"):
            self.assertTrue(a.recorder.recording)
            self.assertEqual(a.status_var.get(), a.tr("recording"))
        self.edge(65, True, 1, 30)
        self.edge(0x7B, True, 2)
        a.start()
        a._poll_recorder()
        with self.subTest("delayed F12"):
            self.assertEqual(a.status_var.get(), a.tr("running" if a.running else "stopped"))

    def test_poll_wiring_and_append(self):
        # auto_key:1399,1412,2494,2504,2512,2528; macro_editor:488.
        # Drive the registered handler and scheduled callbacks, preserving the draft.
        a = self.app
        a.macro_editor = ed = Editor(a, [{"vk": 7}])
        tray = a.tray = auto_key.TrayIcon.__new__(auto_key.TrayIcon)
        tray.icon, tray.app = Mock(), a
        a.toggle_recording(ed)      # ПРАВКА (решение 11.12): кнопка «● Запись»
        for vk, down, t in [(0x7A, True, 0), (0x7A, False, 0), (0xA3, True, 1)]:
            a.key_hook.handler(vk, down, 29, True, t)
        callback, = [cb for _, cb in self.pending if cb == a._poll_recorder]
        self.pending.clear()
        callback()
        self.assertEqual(tray.icon.title, a.tr("tray_title_rec"))
        self.assertEqual(a.status_var.get(), a.tr("recording"))
        callback, = [cb for _, cb in self.pending if cb == a._poll_recorder]
        self.edge(0xA3, False, 2, 29, True)
        self.edge(0x7B, True, 3)
        callback()
        self.assertIs(a.macro_editor, ed)
        # ПРАВКА (решение В): RCtrl↓ + RCtrl↑ подряд → одно нажатие «RCtrl»
        self.assertEqual([e.get("name") for e in ed.events], [None, "RCtrl"])
        self.assertEqual(ed.events[1].get("hold"), 1000)
        self.assertEqual(tray.icon.title, a.tr("tray_title_idle"))

    def test_old_completion_cannot_stop_new_run(self):
        # auto_key:2404,2426. Deliver run one's completion during run two.
        a = self.app
        self.key_row()
        a.start()
        a.settings["macros"] = [{"events": [{"vk": None}]}]
        a._macro_cycles = {0: 1}
        a._macro_loop(0, a.stop_events[0])
        old = [cb for ms, cb in self.pending if ms == 0]
        a.stop()
        a.start()
        for callback in old:
            callback()
        self.assertTrue(a.running)
        self.assertFalse(a.stop_events[0].is_set())

    def test_quit_waits_for_keyup(self):
        # auto_key:1980,1990,2414. Observe actual release at root destruction.
        a = self.app
        stop, pressed, released = (threading.Event() for _ in range(3))
        a.settings["macros"] = [{"events": [
            {"vk": 87, "action": "down"}, {"vk": None, "delay": 5000}]}]

        def wait(ev, seconds):
            if seconds:
                ev.wait(2)
                time.sleep(0.03)
            return not ev.is_set()

        at_destroy = []
        self.root.destroy.side_effect = lambda: at_destroy.append(released.is_set())
        with patch.object(auto_key, "wait_or_stop", wait), \
             patch.object(auto_key, "key_down", lambda *k: pressed.set()), \
             patch.object(auto_key, "key_up", lambda *k: released.set()), \
             patch.object(a.key_hook, "stop"):
            worker = RealThread(target=a._macro_loop, args=(0, stop))
            a.running, a.threads, a.stop_events = True, [worker], [stop]
            worker.start()
            try:
                self.assertTrue(pressed.wait(1))
                a.quit_app()
            finally:
                stop.set()
                worker.join(2)
            for _, cb in list(self.pending):
                if not at_destroy:
                    cb()
        self.assertEqual(at_destroy, [True])
        self.assertTrue(released.is_set())

    def test_worker_failure(self):
        # auto_key:2410. The sole macro worker fails; drain its UI notifications.
        a = self.app
        a.settings["macros"] = [{"events": [{"vk": 65, "action": "down"}]}]
        a.rows = [self.rows.make_macro_row(0, 1)]
        job, = self.capture_jobs()
        with patch.object(auto_key, "key_down", side_effect=OSError("input failed")):
            job["target"](*job["args"])
        for _, cb in list(self.pending):
            cb()
        self.assertFalse(a.running)

    def test_editor_combo(self):
        # macro_editor:119,378,383,389,480. Deduplicate, accumulate, then reset.
        ed = Editor(self.app)
        for vk, name in [(162, "Ctrl"), (162, "Ctrl"), (160, "LShift"),
                         (83, "S"), (65, "A")]:
            ed._handle_key_click(vk, name)
        self.assertEqual(ed.events[0]["mods"], [162, 160])
        self.assertEqual(ed.events[0]["name"], "Ctrl+LShift+S")
        self.assertFalse(ed.events[1].get("mods"))

    def test_legacy_combo(self):
        # before/macro_editor:412,501; auto_key:329. Read the old on-disk shape.
        data = {"macros": [{"name": "М", "events": [
            {"vk": 65, "name": "Ctrl+A", "delay": 0, "jitter": 0}]}]}
        self.disk.side_effect = read_settings
        with patch("builtins.open", return_value=io.StringIO(json.dumps(data))):
            app = App(self.root)
        app._macro_cycles = {0: 1}
        keys = FakeKeys()
        with patch.object(auto_key, "key_down", keys.down), \
             patch.object(auto_key, "key_up", keys.up), \
             patch.object(auto_key, "wait_or_stop", return_value=True):
            app._macro_loop(0, threading.Event())
        self.assertEqual(keys.log, [("down", 162), ("down", 65), ("up", 65), ("up", 162)])

    def test_modifier_ownership(self):
        # auto_key:326,333,343,2391. B must see Ctrl in both overlap scenarios.
        a = self.app
        ctrl = {"vk": 162, "scan": 29, "ext": False}
        pair = [dict(ctrl, action="down"), dict(ctrl, action="up")]
        for two_rows in (False, True):
            with self.subTest(two_rows=two_rows):
                active, observed = set(), []
                middle = [] if two_rows else [{"vk": 65, "mods": [162]}]
                outer = [pair[0]] + middle + [{"vk": 66, "delay": 123}, pair[1]]
                a.settings["macros"] = [{"events": outer}, {"events": pair}]
                a._macro_cycles = {0: 1, 1: 1}

                def wait(stop, seconds):
                    if two_rows and seconds == 0.123:
                        a._macro_loop(1, threading.Event())
                    return True

                def down(vk, *args):
                    if vk == 66:
                        observed.append(162 in active)
                    active.add(vk)

                with patch.object(auto_key, "wait_or_stop", wait), \
                     patch.object(auto_key, "key_down", down), \
                     patch.object(auto_key, "key_up", lambda vk, *args: active.discard(vk)):
                    a._macro_loop(0, threading.Event())
                self.assertEqual(observed, [True])
                self.assertFalse(active)

    def test_jitter_boundary(self):
        # auto_key:285,289,310; macro_editor:679. Test the wait actually requested.
        ed = Editor(self.app, [{"vk": None}])
        ed._apply_value(0, "delay", FakeVar("600001"))
        self.assertEqual(ed.events[0]["delay"], 600000)
        for ms, expected in [(1000, 1.2), (600000, 600.0)]:
            with self.subTest(ms=ms), patch.object(auto_key.random, "randint", return_value=200):
                seen = []
                auto_key.play_macro_once([{"vk": None, "delay": ms, "jitter": 200}],
                                         lambda s: seen.append(s) or True, 0, {})
                self.assertEqual(seen, [expected])

    def test_worker_snapshot_and_finally(self):
        # auto_key:2371,2385,2395,2414. Edit source mid-run, then interrupt a wait.
        a = self.app
        events = [{"vk": 13, "action": "down", "scan": 28, "ext": True, "jitter": 10},
                  {"vk": None, "delay": 2000}]
        a.settings["macros"] = [{"events": events}]
        a._macro_cycles = {0: 0}
        calls, sent = [], []

        def wait(stop, seconds):
            calls.append(seconds)
            if len(calls) == 1:
                events[1]["delay"] = 9000
            return len(calls) == 1

        with patch.object(auto_key, "wait_or_stop", wait), \
             patch.object(auto_key.random, "randint", return_value=10), \
             patch.object(auto_key, "key_down", lambda *x: sent.append(("d", x))), \
             patch.object(auto_key, "key_up", lambda *x: sent.append(("u", x))):
            a._macro_loop(0, threading.Event())
        self.assertEqual(calls, [0.01, 2.0])
        self.assertEqual(sent, [("d", (13, 28, True)), ("u", (13, 28, True))])
        self.assertEqual(a.total_frames, 1)

    def test_cancel_isolation(self):
        # macro_editor:114,679; auto_key:2064. Cancel must discard the delay edit.
        a = self.app
        a.settings["macros"] = [{"name": "М", "events": [{"vk": 65, "delay": 100}]}]
        a.edit_macro(0)
        a.macro_editor._apply_value(0, "delay", FakeVar("900"))
        a.macro_editor.close()
        self.assertEqual(a.settings["macros"][0]["events"][0]["delay"], 100)

    def test_append_failure_keeps_draft(self):
        # auto_key:2528,2531. Failed delivery cannot replace the existing editor.
        a = self.app
        a.macro_editor = ed = Editor(a, [{"vk": 67}])
        ed.append_events = Mock(side_effect=auto_key.tk.TclError("widget busy"))
        self.session(65, 0)
        a._poll_recorder()
        self.assertIs(a.macro_editor, ed)
        self.assertEqual(ed.events[0]["vk"], 67)

    def test_timer_lifecycle(self):
        # auto_key:371,374,1981,2312,2428. Two successful runs, one rejected request.
        self.key_row()
        self.app.start()
        self.app.start()
        self.app.stop()
        self.app.start()
        self.app.quit_app()
        for fn in (self.mm.timeBeginPeriod, self.mm.timeEndPeriod):
            self.assertEqual([c.args for c in fn.call_args_list], [(1,), (1,)])
        self.mm.reset_mock()
        self.mm.timeBeginPeriod.return_value = 97
        auto_key.set_precise_timer(True)
        self.assertFalse(auto_key._timer_period_on)
        auto_key.set_precise_timer(False)
        self.mm.timeEndPeriod.assert_not_called()

    def test_row_save_and_main_restore(self):
        # auto_key:1334,1389,1919,2581. Save via 💾, run main(), restore mixed rows.
        a = self.app
        row = self.key_row()
        a.rows.append(self.rows.make_macro_row(0, 3))
        a.settings["macros"] = [{"name": "М", "events": []}]
        a.hotkey_key, a.hotkey_shift = 118, True
        row.app, row.save_btn, row.after = a, Mock(), Mock()
        writes = []
        with patch.object(auto_key, "save_settings",
                          side_effect=lambda d: writes.append(json.loads(json.dumps(d))) or True):
            row.save_row()
        self.assertEqual(len(writes), 1)
        self.disk.return_value = writes[0]
        built = []

        def key(app, vk_code=None, interval=None, jitter=0):
            built.append(app)
            app.rows.append(self.rows.make_key_row(vk_code, interval, jitter, 0))

        def macro(app, index):
            app.rows.append(self.rows.make_macro_row(index, 0))

        with patch.object(App, "add_row", key), patch.object(App, "add_macro_row", macro), \
             patch.object(auto_key, "create_single_instance", return_value=True):
            auto_key.main()
        restored, = built
        self.assertEqual((restored.hotkey_key, restored.hotkey_shift), (118, True))
        self.assertEqual((restored.rows[0].vk_code, restored.rows[0].get_presses()), (65, 1))
        self.assertEqual((restored.rows[1].macro_index, restored.rows[1].get_cycles()), (0, 3))

    def test_failed_save(self):
        # auto_key:1339,1854,1928; macro_editor:702. Reject writes at the disk boundary.
        a = self.app
        row = self.key_row()
        row.app, row.save_btn, row.after = a, Mock(), Mock()
        ed = a.macro_editor = Editor(a, [{"vk": 65}])
        ed._ask_macro_name = lambda: "М"
        with patch.object(auto_key, "save_settings", return_value=False):
            row.save_row()
            ed.ok()
        for btn in (row.save_btn, a.save_all_button):
            with self.subTest(button=btn):
                self.assertFalse(any("✅" in str(c) for c in btn.configure.call_args_list))
        self.assertIs(a.macro_editor, ed)

    def test_delete_edited_macro_then_accept(self):
        # auto_key:2117,2126,2135,1849. Delete both live copies; OK creates a new macro.
        a = self.app
        a.settings["macros"] = [{"name": "A"}, {"name": "B"}]
        first, dup, second = [self.rows.make_macro_row(i, 1) for i in (0, 0, 1)]
        for row in (first, dup, second):
            row.destroy, row.name_label = Mock(), Mock()
        a.rows = [first, dup, second]
        ed = a.macro_editor = Editor(a, [{"vk": 65}], editing_index=0)
        a._ask_delete_macro = lambda name: True
        with patch.object(auto_key, "save_settings", return_value=True):
            a.delete_macro(0)
            self.assertIsNone(ed.editing_index)
            a.on_macro_accepted(ed.events, "Новый", ed.editing_index)
            a.on_macro_accepted([{"vk": 66}], "Б", 0)
        self.assertEqual(a.rows, [second])
        self.assertEqual(second.macro_index, 0)
        self.assertEqual([m["name"] for m in a.settings["macros"]], ["Б", "Новый"])
        second.name_label.configure.assert_called_with(text="▶ Б")

    def test_bad_macro_entry(self):
        # auto_key:2011,2025. An invalid sibling must not make the valid macro inaccessible.
        self.disk.return_value = {"macros": [None, {"name": "М", "events": []}],
                                  "keys": [{"type": "macro", "macro": 1, "cycles": 3}]}
        app = App(self.root)
        with patch.object(auto_key, "MacroRow", return_value=Mock()):
            self.assertEqual(app.restore_rows(), 1)
        self.assertIn("М", [c.kwargs.get("label") for c in app.add_menu.add_command.call_args_list])

    def test_bad_limit(self):
        # auto_key:1890,1898. A malformed finite limit cannot arm unlimited playback.
        a = self.app
        a.settings = {"macros": [{"name": "М"}], "keys": [
            {"vk": 65, "presses": "bad"}, {"type": "macro", "macro": 0, "cycles": None}]}
        a.add_row = lambda v, i, j: a.rows.append(self.rows.make_key_row(v, i, j, 0))
        a.add_macro_row = lambda i: a.rows.append(self.rows.make_macro_row(i, 0))
        a.restore_rows()
        for row in a.rows:
            n = row.get_cycles() if isinstance(row, auto_key.MacroRow) else row.get_presses()
            self.assertGreater(n, 0)

    def test_duplicate_limits(self):
        # auto_key:2349,2357,2400. Row one gets one cycle despite row two requesting four.
        a = self.app
        a.settings["macros"] = [{"events": [{"vk": 65}]}]
        a.rows = [self.rows.make_macro_row(0, n) for n in (1, 4)]
        first, second = self.capture_jobs()
        with patch.object(auto_key, "key_down") as down, patch.object(auto_key, "key_up"), \
             patch.object(auto_key, "wait_or_stop", side_effect=lambda *x: down.call_count < 6):
            first["target"](*first["args"])
        self.assertEqual(down.call_count, 1)

    def test_delete_before_dispatch(self):
        # auto_key:2357,2364. Queue B, delete A, then run B's worker.
        a = self.app
        a.settings["macros"] = [{"name": chr(k), "events": [{"vk": k}]} for k in (65, 66, 67)]
        a.rows = [self.rows.make_macro_row(1, 1)]
        job, = self.capture_jobs()
        a._ask_delete_macro = lambda name: True
        with patch.object(auto_key, "save_settings", return_value=True):
            a.delete_macro(0)
        keys = FakeKeys()
        with patch.object(auto_key, "key_down", keys.down), patch.object(auto_key, "key_up", keys.up), \
             patch.object(auto_key, "wait_or_stop", side_effect=lambda *x: len(keys.log) < 4):
            job["target"](*job["args"])
        self.assertEqual(keys.log, [("down", 66), ("up", 66)])

    def test_injected_shortcut(self):
        # auto_key:2272,2279. Sample the emulator's own A across two shortcut polls.
        a = self.app
        a.running, a.hotkey_ctrl, a.hotkey_key = True, False, 65
        keys, held = set(), {}

        def send(n, p, size):
            ki = ctypes.cast(p, ctypes.POINTER(auto_key.INPUT)).contents.union.ki
            up = bool(ki.dwFlags & 2)
            pkt = keyhook.KBDLLHOOKSTRUCT(vkCode=65, scanCode=30, flags=0x10 | (0x80 if up else 0))
            a.key_hook._proc(0, 0x101 if up else 0x100, ctypes.addressof(pkt))
            (keys.discard if up else keys.add)(65)
            return 1

        def next_poll(_):
            if keys:
                auto_key.release_held(held)
                a.hotkey_running = False
            else:
                auto_key.play_macro_once([{"vk": 65, "scan": 30, "action": "down"}],
                                         lambda s: True, 50, held)

        dll = NS(GetAsyncKeyState=lambda k: 0x8000 if k in keys else 0, SendInput=send)
        with patch.object(auto_key, "user32", dll), patch.object(auto_key.time, "sleep", next_poll), \
             patch.object(keyhook, "_user32", NS(CallNextHookEx=lambda *x: 0)):
            a._hotkey_loop()
        self.dispatch_zero()
        self.assertTrue(a.running)

    def test_reserved_saved_hotkey(self):
        # auto_key:1911; recorder:46. Restore an old F11 binding to a usable shortcut.
        self.disk.return_value = {"hotkey": {"vk": 0x7A, "ctrl": True}}
        self.assertNotEqual(App(self.root).hotkey_key, 0x7A)

    def test_hotkey_initial_hold(self):
        # auto_key:2267,2282. Require release, then detect each fresh down.
        both = {0x79: 0x8000, 0x11: 0x8000}
        loop = HotkeyEdgeTest().run_loop
        self.assertEqual(loop([both, both]), 0)
        self.assertEqual(loop([both, {}, both, {}, both]), 2)

    def test_hook_failure_visible(self):
        # auto_key:1400. Rejected installation needs an observable failure indication.
        with patch.object(keyhook.KeyboardHook, "start", return_value=False):
            a = App(self.root)
        self.assertTrue(auto_key.messagebox.showwarning.called or
                        auto_key.messagebox.showerror.called or
                        a.status_var.get() not in ("", a.tr("stopped")))

    def test_no_tray(self):
        # auto_key:870,1967. With no tray backend, closing cannot silently hide the app.
        with patch.object(auto_key, "HAS_TRAY", False):
            self.app.tray = auto_key.TrayIcon(self.app)
            self.app.hide_to_tray()
        self.root.withdraw.assert_not_called()

    def test_editor_range_and_english_title(self):
        # macro_editor:553,558,620. Missing display name, upper limit, localized title.
        ed = Editor(self.app, [{"vk": 65, "delay": 600000}])
        self.app.lang, self.app.palette = "en", {}
        # ПРАВКА (решение А): список — таблица; полей-счётчиков в каждой строке
        # больше нет. Предел поля правки — EDITABLE, отрисовка — tree.insert.
        ed.tree = Mock()
        ed.tree.get_children.return_value = []
        ed.tree.yview.return_value = (0.0, 1.0)
        render_editor(ed)
        self.assertEqual(Editor.EDITABLE["delay"][0], 600000)
        values = ed.tree.insert.call_args.kwargs["values"]
        self.assertEqual(values[2], 600000)
        title = ed.window.title.call_args.args[0]
        self.assertIn("600000 ms", title)
        self.assertIn("events", title)


class NativeReview(unittest.TestCase):
    def test_spec_inputs(self):
        # ClavdiusPreme.spec:12,43. Every declared source and icon must exist.
        folder = Path(auto_key.__file__).resolve().parent
        analysis = Mock(return_value=NS(pure=[], scripts=[], binaries=[], datas=[]))
        exe = Mock()
        runpy.run_path(str(folder / "ClavdiusPreme.spec"), init_globals={
            "SPECPATH": str(folder), "Analysis": analysis, "PYZ": Mock(), "EXE": exe})
        args, kw = analysis.call_args
        paths = list(args[0]) + [src for src, dest in kw["datas"]]
        icons = exe.call_args.kwargs.get("icon", [])
        if isinstance(icons, str):
            icons = [icons]
        for path in paths + list(icons or []):
            with self.subTest(path=path):
                self.assertTrue(Path(path).is_file(), path)

    def test_input_packets(self):
        # auto_key:98,215,234. Inspect Vk, scan, E0, SCANCODE and KEYUP at SendInput.
        sent = []

        def send(n, p, size):
            event = ctypes.cast(p, ctypes.POINTER(auto_key.INPUT)).contents
            ki = event.union.ki
            sent.append((n, size, event.type, ki.wVk, ki.wScan, ki.dwFlags))
            return 1

        dll = NS(MapVirtualKeyW=lambda vk, mode: 0x20, SendInput=send)
        with patch.object(auto_key, "user32", dll):
            for vk, ext in [(0x6B, 0), (0x6D, 0), (0xA3, 1), (0xA5, 1),
                            (0x90, 1), (0x2F, 0)]:
                with self.subTest(vk=vk):
                    auto_key.key_up(vk)
                    self.assertEqual(sent[-1], (1, ctypes.sizeof(auto_key.INPUT), 1,
                                                0, 0x20, 8 | 2 | ext))
            auto_key.key_down(13, scan=28, ext=True)
            self.assertEqual(sent[-1][3:], (0, 28, 9))
            auto_key.key_down(0xAD, scan=0, ext=False)
            self.assertEqual(sent[-1][3:], (0xAD, 0, 0))

    def test_failed_native_up(self):
        # auto_key:236,327. Down succeeds, first up fails, cleanup retries.
        dll = NS(SendInput=Mock(side_effect=[1, 0, 1]))
        events = [{"vk": 87, "scan": 17, "ext": False, "action": a}
                  for a in ("down", "up")]
        held = {}
        with patch.object(auto_key, "user32", dll):
            try:
                ok = auto_key.play_macro_once(events, lambda s: True, 50, held)
            except OSError:
                ok = False
            self.assertFalse(ok)
            self.assertTrue(held)
            auto_key.release_held(held)
        self.assertFalse(held)
        self.assertEqual(dll.SendInput.call_count, 3)

    def test_release_failure(self):
        # auto_key:357,359. Try every release and retain exactly the failed one.
        a, b = (65, 30, False), (66, 48, False)
        held = {a: True, b: True}

        def up(*key):
            if key == a:
                raise OSError("busy")

        try:
            auto_key.release_held(held, up=up)
        except OSError:
            pass
        self.assertEqual(set(held), {a})

    def test_hook_abi_and_filter(self):
        # keyhook:28,47,75,114,119,122. Exercise the actual ctypes trampoline.
        width = ctypes.sizeof(ctypes.c_void_p)
        self.assertEqual(ctypes.sizeof(keyhook.KBDLLHOOKSTRUCT), 24 if width == 8 else 20)
        self.assertEqual(ctypes.sizeof(auto_key.INPUT), 40 if width == 8 else 28)
        self.assertEqual(ctypes.sizeof(keyhook._user32.SetWindowsHookExW.restype), width)
        self.assertEqual(ctypes.sizeof(keyhook._user32.CallNextHookEx.argtypes[3]), width)
        self.assertEqual(ctypes.sizeof(keyhook._user32.CallNextHookEx.restype), width)
        ret = (1 << 35) + 9 if width == 8 else 9
        nxt, handler = Mock(return_value=ret), Mock(return_value=True)
        h = keyhook.KeyboardHook(handler)
        gc.collect()
        pkt = keyhook.KBDLLHOOKSTRUCT(vkCode=13, scanCode=28, flags=1)
        addr = ctypes.addressof(pkt)
        with patch.object(keyhook, "_user32", NS(CallNextHookEx=nxt)):
            self.assertEqual(h._proc(0, 0x104, addr), 1)
            self.assertEqual(handler.call_args.args[:4], (13, True, 28, True))
            handler.return_value = False
            self.assertEqual(h._proc(0, 0x105, addr), ret)
            self.assertEqual(handler.call_args.args[:4], (13, False, 28, True))
            pkt.flags = 0x11
            self.assertEqual(h._proc(0, 0x100, addr), ret)
            self.assertEqual(h._proc(-1, 0x100, 0), ret)
        self.assertEqual(handler.call_count, 2)
        nxt.assert_called_with(None, -1, 0x100, 0)

    def test_late_hook_install(self):
        # keyhook:86,97. Installation succeeds only after start() reports failure.
        gate, handler = threading.Event(), Mock(return_value=True)
        h = keyhook.KeyboardHook(handler)
        pkt = keyhook.KBDLLHOOKSTRUCT(vkCode=0x7A, scanCode=87)
        dll = Mock()
        dll.SetWindowsHookExW.side_effect = lambda *x: (gate.wait(1), 99)[1]
        dll.CallNextHookEx.return_value = 0

        def message(*args):
            h._proc(0, 0x100, ctypes.addressof(pkt))
            return 0

        dll.GetMessageW.side_effect = message
        kernel = NS(GetCurrentThreadId=lambda: 123, GetModuleHandleW=lambda _: 5)
        with patch.object(keyhook, "_user32", dll), patch.object(keyhook, "_kernel32", kernel):
            try:
                self.assertFalse(h.start(timeout=0.001))
            finally:
                gate.set()
                h._thread.join(2)
        self.assertFalse(h._thread.is_alive())
        handler.assert_not_called()

    def test_finished_hook(self):
        # keyhook:90,104,107. GetMessageW error unhooks once and invalidates the ID.
        h = keyhook.KeyboardHook(lambda *a: False)
        dll = Mock()
        dll.SetWindowsHookExW.return_value = 99
        dll.GetMessageW.return_value = -1
        kernel = NS(GetCurrentThreadId=lambda: 123, GetModuleHandleW=lambda _: 5)
        with patch.object(keyhook, "_user32", dll), patch.object(keyhook, "_kernel32", kernel):
            h._run()
            h.stop()
        dll.UnhookWindowsHookEx.assert_called_once_with(99)
        self.assertFalse(h.ok)
        dll.PostThreadMessageW.assert_not_called()

    def test_mutex(self):
        # auto_key:124,153,159. Check the name used, existing instance, and NULL.
        kernel = Mock()
        kernel.CreateMutexW.return_value = 123
        kernel.GetLastError.return_value = 0
        with patch.object(auto_key, "kernel32", kernel), \
             patch.object(auto_key, "user32", NS(FindWindowW=lambda *x: 0)), \
             patch.object(auto_key, "_mutex_handle", None):
            self.assertTrue(auto_key.create_single_instance())
            self.assertEqual(kernel.CreateMutexW.call_args.args[-1],
                             r"Local\ClavdiusPremeInstance")
            kernel.GetLastError.return_value = 183
            self.assertFalse(auto_key.create_single_instance())
            kernel.CreateMutexW.return_value = 0
            kernel.GetLastError.return_value = 5
            try:
                started = auto_key.create_single_instance()
            except OSError:
                started = False
            self.assertFalse(started)

    def test_wait_or_stop(self):
        # auto_key:266,268,273. No wall-clock wait; interrupt a ten-minute deadline.
        stop = threading.Event()
        now = [0.0]

        def sleep(seconds):
            now[0] += seconds
            stop.set()

        with patch.object(auto_key.time, "perf_counter", lambda: now[0]), \
             patch.object(auto_key.time, "sleep", sleep):
            self.assertTrue(auto_key.wait_or_stop(stop, 0))
            self.assertFalse(auto_key.wait_or_stop(stop, 600))
            self.assertLessEqual(now[0], 0.02)
            self.assertFalse(auto_key.wait_or_stop(stop, 0))


class DiskReview(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "settings.json")
        p = patch.multiple(auto_key, SETTINGS_DIR=self.tmp.name, SETTINGS_PATH=self.path)
        p.start()
        self.addCleanup(p.stop)

    def test_failed_commit_preserves_previous_file(self):
        # auto_key:600,603,604. Partial serialization, fsync failure, replace failure.
        old = '{"macros":[{"name":"важный"}]}'
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(old)

        def torn(data, stream, **kw):
            stream.write('{"macros":[')
            raise OSError("full")

        for obj, name, error in [(json, "dump", torn), (os, "fsync", OSError("sync")),
                                 (os, "replace", OSError("busy"))]:
            with self.subTest(name=name), patch.object(obj, name, side_effect=error):
                self.assertFalse(auto_key.save_settings({"macros": []}))
                with open(self.path, encoding="utf-8") as f:
                    self.assertEqual(f.read(), old)

    def test_distinct_backups(self):
        # auto_key:568. Two different corrupt files arrive in the same second.
        with patch.object(auto_key.time, "strftime", return_value="fixed"):
            for raw in ("{first", "{second"):
                with open(self.path, "w", encoding="utf-8") as f:
                    f.write(raw)
                auto_key.load_settings()
        contents = []
        for name in os.listdir(self.tmp.name):
            if ".broken-" in name:
                with open(os.path.join(self.tmp.name, name), encoding="utf-8") as f:
                    contents.append(f.read())
        self.assertCountEqual(contents, ["{first", "{second"])

    def test_read_failure_preserves_macros(self):
        # auto_key:584,604. Deny one read; access returns before a theme save.
        self.assertTrue(auto_key.save_settings({"macros": [{"name": "М"}]}))
        with patch("builtins.open", side_effect=PermissionError("sharing violation")):
            try:
                data = auto_key.load_settings()
            except OSError:
                return  # Explicitly refusing to initialize from unreadable data is safe.
        data["theme"] = "dark"
        auto_key.save_settings(data)
        self.assertEqual(auto_key.load_settings().get("macros"), [{"name": "М"}])

    def test_overlapping_writers(self):
        # auto_key:597. Writer B opens its temp after A flushes a long prefix.
        first, second = {"macros": ["A" * 4096]}, {"macros": ["Б"]}
        dump = json.dump
        ready, done = threading.Event(), threading.Event()
        results = []

        def slow(data, stream, **kw):
            if data is first:
                text = json.dumps(data, **kw)
                stream.write(text[:-2])
                stream.flush()
                ready.set()
                done.wait(0.3)
                stream.write(text[-2:])
            else:
                dump(data, stream, **kw)

        def other():
            if ready.wait(1):
                results.append(auto_key.save_settings(second))
            done.set()

        with patch.object(json, "dump", slow):
            worker = RealThread(target=other)
            worker.start()
            results.append(auto_key.save_settings(first))
            worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertIn(True, results)
        with open(self.path, encoding="utf-8") as f:
            self.assertIn(json.load(f), [first, second])


if __name__ == "__main__":
    unittest.main()
