"""Тесты от astra (ревью --final, круг 2, 30.11.2026) — вставлены без изменения
смысла. Правки помечены «# ПРАВКА».

Запуск (из папки программы):
    python -m unittest discover -s tests -v
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import ctypes
import gc
import json
import os
import tempfile
import threading
import unittest
import weakref
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import test_astra_r1 as r
import auto_key as ak
import keyhook
import macro_editor as me
import recorder

real_setup_tray = ak.AutoKeyApp._setup_tray


class Runtime(unittest.TestCase):
    def setUp(self):
        # Reuse the boundary fixtures without rediscovering their TestCase classes.
        self.f = r.AppReview()
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()
        self.a = self.f.app
        ak.user32.MapVirtualKeyW.return_value = 17
        self.f.enter(patch.object(ak, "_HELD", {}))
        self.f.enter(patch.object(ak, "_LAST_INJECTED", {}))

    def macro(self, events, cycles=1, stop=None):
        self.a._macro_loop(0, stop or threading.Event(), False, events,
                           cycles, self.a._run_id)

    def test_refused_input_stops_before_next_key(self):
        # auto_key:425,432,446,449,2651. Zero on each edge, then native recovery.
        cases = [({"vk": 87, "action": "down"}, 1),
                 ({"vk": 65}, 1), ({"vk": 65}, 2),
                 ({"vk": 65, "mods": [162]}, 1)]
        for first, failed_call in cases:
            with self.subTest(first=first, failed_call=failed_call):
                self.a.running = True
                self.f.pending.clear()
                packets = []

                def send(n, ptr, size):
                    ki = ctypes.cast(ptr, ctypes.POINTER(ak.INPUT)).contents.union.ki
                    packets.append((ki.wVk, bool(ki.dwFlags & 2)))
                    return int(len(packets) != failed_call)

                dll = NS(MapVirtualKeyW=lambda *args: 0, SendInput=send)
                with patch.object(ak, "user32", dll), \
                     patch.object(ak, "wait_or_stop", return_value=True):
                    self.macro([first, {"vk": 66}])
                    self.f.dispatch_zero()
                self.assertNotIn((66, False), packets)
                if "mods" in first:
                    self.assertNotIn((65, False), packets)
                self.assertFalse(self.a.running)

    def test_plain_row_respects_macro_hold(self):
        # auto_key:264,267,2728. A plain W pulse occurs inside a macro W hold.
        with patch.object(ak, "key_down", return_value=True) as down, \
             patch.object(ak, "key_up", return_value=True) as up:
            ak.hold_key(87, 17, False)
            self.a._press_loop(87, 0, 0, threading.Event(), False, 1)
            self.assertEqual((down.call_count, up.call_count), (1, 0))
            ak.unhold_key(87, 17, False)
            self.assertEqual(up.call_count, 1)

    def test_plain_row_refusal_is_not_counted(self):
        # auto_key:264,2728. The interval boundary ends the test after one attempt.
        self.a.running = True
        stop = threading.Event()
        with patch.object(ak, "key_down", return_value=False), \
             patch.object(ak, "key_up", return_value=True), \
             patch.object(ak, "next_delay", side_effect=lambda *a: stop.set() or 0):
            self.a._press_loop(87, 1, 0, stop)
            self.f.dispatch_zero()
        self.assertEqual(self.a.total_frames, 0)
        self.assertFalse(self.a.running)

    def test_editor_can_leave_two_downs_or_an_inner_tap(self):
        # auto_key:305,425,451,456. Worker exit must release its last W.
        for inner in ("down", "tap"):
            with self.subTest(inner=inner), patch.object(ak, "_HELD", {}), \
                 patch.object(ak, "key_down", return_value=True), \
                 patch.object(ak, "key_up", return_value=True) as up:
                w = {"vk": 87, "scan": 17, "ext": False}
                self.macro([dict(w, action="down"), dict(w, action=inner)])
                self.assertEqual(up.call_count, 1)
                self.assertFalse(ak._HELD)

    # ПРАВКА: известное ограничение, сознательно не чинится (решение Opus,
    # вынесено владельцу): учёт зажатых клавиш опознаёт клавишу по (код,
    # расширенная) без скан-кода. Добавить скан-код в ключ — сломается учёт
    # модификаторов: Ctrl из записи (скан 29) и Ctrl из комбинации (скан не
    # задан) стали бы разными клавишами. Случай — две записи одной клавиши в
    # разных раскладках одновременно.
    @unittest.expectedFailure
    def test_registry_preserves_two_physical_scans(self):
        # auto_key:282,305,322. Same VK from two layouts, distinct physical keys.
        sent = []

        def send(n, ptr, size):
            ki = ctypes.cast(ptr, ctypes.POINTER(ak.INPUT)).contents.union.ki
            sent.append((ki.wScan, bool(ki.dwFlags & 2)))
            return 1

        with patch.object(ak, "user32", NS(SendInput=send)):
            for fn in (ak.hold_key, ak.unhold_key):
                for scan in (0x10, 0x1e):
                    fn(65, scan, False)
        self.assertEqual(sent, [(16, False), (30, False), (16, True), (30, True)])

    def test_unmatched_up_and_rejected_cleanup(self):
        # auto_key:430,475,481. Another row's orphan up must have no effect.
        with patch.object(ak, "key_down", return_value=True), \
             patch.object(ak, "key_up", side_effect=[False, True]) as up:
            ak.hold_key(87, 17, False)
            self.macro([{"vk": 87, "scan": 17, "ext": False, "action": "up"}])
            up.assert_not_called()
            mine = {(87, 17, False): True}
            ak.release_held(mine)
            self.assertTrue(mine)
            ak.release_held(mine)
            self.assertFalse(mine)
            self.assertFalse(ak._HELD)

    def test_fresh_run_does_not_inherit_a_failed_release(self):
        # auto_key:319,2652,2674. Up fails twice, then Windows accepts input.
        self.a.running = True
        packets = []

        def send(n, ptr, size):
            ki = ctypes.cast(ptr, ctypes.POINTER(ak.INPUT)).contents.union.ki
            packets.append(bool(ki.dwFlags & 2))
            return int(len(packets) not in (2, 3))

        with patch.object(ak, "user32", NS(SendInput=send)), \
             patch.object(ak, "wait_or_stop", return_value=True):
            self.macro([{"vk": 87, "scan": 17, "hold": 0}])
            self.f.dispatch_zero()
            self.a.stop()
            self.a.settings["macros"] = [{"events": [{"vk": 87, "scan": 17}]}]
            self.a.rows = [self.f.rows.make_macro_row(0, 1)]
            for job in self.f.capture_jobs():
                job["target"](*job["args"])
            self.f.dispatch_zero()
        self.assertFalse(ak._HELD)
        self.assertEqual(packets[-2:], [False, True])

    def test_old_tap_cannot_increment_new_counter(self):
        # auto_key:465,2546,2645. Restart between old key-down and its cleanup.
        self.f.key_row()
        self.a.start()
        old = self.a.stop_events[0]

        def wait(ev, seconds):
            if seconds:
                self.a.stop()
                self.a.start()
                return False
            return True

        with patch.object(ak, "wait_or_stop", wait), \
             patch.object(ak, "key_down", return_value=True), \
             patch.object(ak, "key_up", return_value=True):
            self.macro([{"vk": 65, "hold": 12}], stop=old)
        self.assertTrue(self.a.running)
        self.assertEqual(self.a.total_frames, 0)

    def test_old_plain_limit_callback(self):
        # auto_key:2575,2717. Deliver the first key row's completion in run two.
        self.f.key_row()
        self.a.human_var.set(False)
        first, = self.f.capture_jobs()
        with patch.object(ak, "key_down", return_value=True), \
             patch.object(ak, "key_up", return_value=True), \
             patch.object(ak, "next_delay", return_value=0):
            first["target"](*first["args"])
        callbacks = [cb for ms, cb in self.f.pending if ms == 0]
        self.assertTrue(callbacks)
        self.a.stop()
        self.a.start()
        for cb in callbacks:
            cb()
        self.assertTrue(self.a.running)

    def test_quit_waits_for_retired_worker_and_sweeps_at_deadline(self):
        # auto_key:2579,2686,2197,2199,2205. Stop has cleared current threads.
        self.f.key_row()
        worker = Mock()
        worker.is_alive.return_value = True
        self.f.threads.return_value = worker
        self.a.start()
        self.a.stop()
        now, order = [10.0], []
        with patch.object(ak.time, "monotonic", lambda: now[0]), \
             patch.object(ak, "key_down", return_value=True), \
             patch.object(ak, "key_up", side_effect=lambda *k: order.append("up")):
            ak.hold_key(87, 17, False)
            self.f.root.destroy.side_effect = lambda: order.append("destroy")
            self.f.pending.clear()
            self.a.quit_app()
            self.assertEqual(order, [])
            (ms, callback), = self.f.pending
            self.assertGreater(ms, 0)
            now[0] = 11.0
            callback()
        self.assertEqual(order, ["up", "destroy"])

    def test_quit_rejects_a_queued_start(self):
        # auto_key:2179,2201,2516. A queued tray Start runs during Quit.
        self.f.key_row()
        self.a._workers = [NS(is_alive=lambda: True)]
        self.a.quit_app()
        self.a.start()
        self.assertFalse(self.a.running)
        self.assertEqual(self.a.threads, [])

    def test_quit_fences_worker_past_last_wait(self):
        # auto_key:414,425,2205. Deschedule immediately after a successful wait.
        self.a.running = True
        stop = threading.Event()
        self.a.stop_events = [stop]
        self.a._workers = [NS(is_alive=lambda: True)]
        now = [10.0]

        def delayed_return(ev, seconds):
            accepted = not ev.is_set()
            self.a.quit_app()
            now[0] += 1
            self.a._finish_quit()
            return accepted

        with patch.object(ak.time, "monotonic", lambda: now[0]), \
             patch.object(ak, "wait_or_stop", delayed_return), \
             patch.object(ak, "key_up", return_value=True), \
             patch.object(ak, "key_down", return_value=True) as down:
            self.macro([{"vk": 87, "action": "down"}], stop=stop)
        self.f.root.destroy.assert_called_once()
        down.assert_not_called()

    def test_failed_sweep_can_retry(self):
        # auto_key:333,336. First fallback up rejected, next attempt accepted.
        with patch.object(ak, "key_down", return_value=True), \
             patch.object(ak, "key_up", side_effect=[False, True]) as up:
            ak.hold_key(87, 17, False)
            ak.release_all_held()
            ak.release_all_held()
        self.assertEqual(up.call_count, 2)
        self.assertFalse(ak._HELD)

    def test_physical_shortcut_after_program_tap(self):
        # auto_key:245,295,2493. Idle sample separates synthetic and physical A.
        self.a.hotkey_key, self.a.hotkey_ctrl = 65, False
        state = iter((0, 0, 0x8000))
        dll = NS(SendInput=lambda *a: 1,
                 GetAsyncKeyState=lambda vk: next(state) if vk == 65 else 0)
        polls = []

        def advance(_):
            polls.append(1)
            if len(polls) == 1:
                ak.hold_key(65, 30, False)
                ak.unhold_key(65, 30, False)
            elif len(polls) == 2:
                self.f.edge(65, True, 1, 30)
            else:
                self.a.hotkey_running = False

        with patch.object(ak, "user32", dll), patch.object(ak.time, "sleep", advance), \
             patch.object(ak.time, "monotonic", return_value=10):
            self.a._hotkey_loop()
        self.assertIn((0, self.a.toggle), self.f.pending)

    def test_recording_shortcut_held_through_f12(self):
        # auto_key:2489,2492. Real shortcut starts before F12, is sampled after.
        self.a.hotkey_key, self.a.hotkey_ctrl = 65, False
        self.f.edge(0x7a, True, 0)
        state = [0]

        def advance(_):
            if not state[0]:
                self.f.edge(65, True, 1, 30)
                self.f.edge(0x7b, True, 2)
                state[0] = 0x8000
            else:
                self.a.hotkey_running = False

        dll = NS(GetAsyncKeyState=lambda k: state[0] if k == 65 else 0)
        with patch.object(ak, "user32", dll), patch.object(ak.time, "sleep", advance):
            self.a._hotkey_loop()
        self.assertNotIn((0, self.a.toggle), self.f.pending)

    def test_capture_takes_only_ctrl_f_keys(self):
        # 12.12: строке назначаются только Ctrl+F1…Ctrl+F10 (F11/F12 заняты записью)
        row = NS(hotkey=None, hotkey_btn=Mock())
        self.a.rows = [row]
        self.a._capture_row = row
        self.a._capture_was_down = False
        get = lambda vk: 0x8000 if vk in (0x11, 0x7a, 0x7b) else 0     # Ctrl+F11/F12
        with patch.object(ak, "user32", NS(GetAsyncKeyState=get)):
            self.assertIsNone(self.a._pressed_row_combo())
        self.a._capture_was_down = False
        get = lambda vk: 0x8000 if vk in (0x11, 0x73) else 0           # Ctrl+F4
        with patch.object(ak, "user32", NS(GetAsyncKeyState=get)):
            self.assertEqual(self.a._pressed_row_combo(), 0x73)
        with patch.object(ak, "save_settings", return_value=True):
            self.a._rows_to_settings = lambda: None
            self.a._finish_row_capture(0x73)
        self.assertEqual(row.hotkey, "Ctrl+F4")

    def test_save_failure_then_retry_or_cancel(self):
        # auto_key:2029,2036,2042. Failed OK must not publish an extra macro.
        for cancel in (False, True):
            with self.subTest(cancel=cancel):
                self.a.settings["macros"] = []
                ed = self.a.macro_editor = me.MacroEditor(self.a, [{"vk": 65}])
                ed._ask_macro_name = lambda: "М"
                with patch.object(ak, "save_settings", side_effect=[False, True]):
                    ed.ok()
                    self.assertIs(self.a.macro_editor, ed)
                    if cancel:
                        ed.close()
                    else:
                        ed.ok()
                self.assertEqual([m["name"] for m in self.a.settings["macros"]],
                                 [] if cancel else ["М"])

    def test_damaged_limits_do_not_arm_rows(self):
        # auto_key:2078,2089,2094. Bad finite limits must never become unlimited.
        for field in ("cycles", "presses"):
            for raw in ("-1", "0.5", "1e309"):
                with self.subTest(field=field, raw=raw):
                    self.a.rows = []
                    item = ({"type": "macro", "macro": 0} if field == "cycles"
                            else {"vk": 65})
                    item[field] = json.loads(raw)
                    self.a.settings = {"keys": [item], "macros": [{"name": "М"}]}
                    self.a.add_macro_row = lambda i: self.a.rows.append(
                        self.f.rows.make_macro_row(i, 0))
                    self.a.add_row = lambda v, i, j: self.a.rows.append(
                        self.f.rows.make_key_row(v, i, j, 0))
                    self.a.restore_rows()
                    self.assertFalse(self.a.rows)

    def test_invalid_or_empty_macro_alone_cannot_leave_running(self):
        # auto_key:1536,2591,2611,2628. Sole row has no playable event list.
        for bad in ([], 12):
            with self.subTest(events=bad):
                self.a.stop()
                self.a.settings["macros"] = [{"name": "М", "events": bad}]
                self.a.rows = [self.f.rows.make_macro_row(0, 1)]
                for job in self.f.capture_jobs():
                    job["target"](*job["args"])
                self.f.dispatch_zero()
                self.assertFalse(self.a.running)

    def test_failed_tray_start_keeps_window_reachable(self):
        # auto_key:1116,1119,2166. Detached startup and thread creation fail.
        tray = ak.TrayIcon.__new__(ak.TrayIcon)
        tray.icon = Mock()
        tray.icon.run_detached.side_effect = RuntimeError("no tray")
        self.f.threads.side_effect = RuntimeError("cannot start fallback")
        with patch.object(ak, "TrayIcon", return_value=tray):
            real_setup_tray(self.a)
        self.a.hide_to_tray()
        self.f.root.iconify.assert_called_once()
        self.f.root.withdraw.assert_not_called()

    def test_hold_contributes_to_repeat_gap(self):
        # auto_key:2631. A 10 s recorded hold contributes a 1 s repeat gap.
        waits = []

        def wait(stop, seconds):
            waits.append(seconds)
            return len(waits) < 3

        with patch.object(ak, "wait_or_stop", wait), \
             patch.object(ak, "key_down", return_value=True), \
             patch.object(ak, "key_up", return_value=True):
            self.macro([{"vk": 65, "hold": 10000}], cycles=0)
        self.assertEqual(waits, [0, 10, 1])

    def test_lock_prevents_start_until_f11_decides(self):
        # auto_key:2535; recorder:74. F11 has read running but not set recording.
        entered, gate = threading.Event(), threading.Event()
        self.f.key_row()

        def can_record():
            allowed = not self.a.running
            entered.set()
            gate.wait(2)
            return allowed

        self.a.recorder.can_start = can_record
        hook = r.RealThread(target=lambda: self.f.edge(0x7a, True, 0))
        hook.start()
        try:
            self.assertTrue(entered.wait(1))
            release = r.RealThread(target=lambda: (gate.wait(0.08), gate.set()))
            release.start()
            self.a.start()
            release.join(1)
        finally:
            gate.set()
            hook.join(2)
        self.assertTrue(self.a.recorder.recording)
        self.assertFalse(self.a.running)

    def test_poll_continues_after_one_delivery_error(self):
        # auto_key:2764,2769. Malformed notification followed by a valid session.
        self.a._rec_queue.put(("stop",))
        self.f.session(65, 0)
        self.a._poll_recorder()
        self.assertEqual([e["vk"] for e in self.a.macro_editor.events], [65])

    def test_draft_owns_appended_modifiers(self):
        # macro_editor:20,152,568. Both constructor and append must own their lists.
        source = {"vk": 65, "mods": [162]}
        ed = me.MacroEditor(self.a, [source])
        ed.append_events([source])
        for item in ed.events:
            item["mods"].append(160)
        self.assertEqual(source["mods"], [162])
        self.assertEqual([e["mods"] for e in ed.events], [[162, 160], [162, 160]])

    def test_monitor_units_and_constructor_wiring(self):
        # macro_editor:140,144,164,249. Verify both caps and both limiting axes.
        # ПРАВКА (12.12): ширина окна ограничена 1360 px — на 1920 клавиша 36, не 50
        for area, expected in [((1920, 1080), 36), ((1366, 768), 34),
                               ((800, 600), 24), ((1920, 360), 29)]:
            with self.subTest(area=area), patch.object(me, "work_area_size",
                                                       return_value=area):
                ed = me.MacroEditor(self.a)
                self.assertEqual(ed.KEY_UNIT, expected)
                with patch.object(me.tk, "Button") as button:
                    ed.keyboard_canvas = Mock()
                    ed.key_buttons = {}
                    ed._make_key_on_canvas("F11", 0x7a, 2, 1, 2, 1)
                    button.return_value.place.assert_called_once_with(
                        x=2 * expected, y=expected, width=2 * expected, height=expected)


class Boundaries(unittest.TestCase):
    def test_f12_pass_through_lasts_until_up(self):
        # recorder:51,61,65. A forwarded F12 remains forwarded through its up.
        state = recorder.RecorderState()

        def edge(vk, down):
            return state.on_key(vk, down, 0, False, 0)

        self.assertFalse(edge(0x7b, True))
        state.arm()     # ПРАВКА (решение 11.12): F11 пишет только после кнопки «● Запись»
        self.assertTrue(edge(0x7a, True))
        self.assertFalse(edge(0x7b, True))
        self.assertFalse(edge(0x7b, False))
        self.assertTrue(state.recording)
        self.assertTrue(edge(0x7b, True))
        self.assertFalse(state.recording)

    def test_overlap_main_and_keypad_enter_on_wire(self):
        # recorder:147,184,195; auto_key:282. Crossing lifetimes with the same VK.
        raw = [(13, True, 28, False, 0), (13, True, 28, True, 1),
               (13, False, 28, False, 2), (13, False, 28, True, 3)]
        events = recorder.build_events(raw)
        self.assertEqual([e.get("action") for e in events],
                         ["down", "down", "up", "up"])
        sent = []

        def send(n, ptr, size):
            ki = ctypes.cast(ptr, ctypes.POINTER(ak.INPUT)).contents.union.ki
            sent.append((ki.wScan, ki.dwFlags))
            return 1

        with patch.object(ak, "_HELD", {}), patch.object(ak, "_LAST_INJECTED", {}), \
             patch.object(ak, "user32", NS(SendInput=send)):
            ak.play_macro_once(events, lambda seconds: True, 50, {})
        self.assertEqual(sent, [(28, 8), (28, 9), (28, 10), (28, 11)])

    def test_shutdown_post_failure_disables_capture(self):
        # keyhook:97,100,126. A callback can still arrive after a rejected post.
        handler = Mock(return_value=True)
        hook = keyhook.KeyboardHook(handler)
        hook._thread_id = 42
        packet = keyhook.KBDLLHOOKSTRUCT(vkCode=0x7a)
        dll = Mock()
        dll.PostThreadMessageW.return_value = 0
        dll.CallNextHookEx.return_value = 0
        with patch.object(keyhook, "_user32", dll):
            hook.stop()
            result = hook._proc(0, 0x100, ctypes.addressof(packet))
        self.assertEqual(result, 0)
        handler.assert_not_called()

    def test_hook_exception_still_unhooks(self):
        # keyhook:104,116,119. Exceptional exit still owns an installed handle.
        hook = keyhook.KeyboardHook(lambda *a: False)
        dll = Mock()
        dll.SetWindowsHookExW.return_value = 123
        dll.GetMessageW.side_effect = OSError("message loop failed")
        kernel = NS(GetCurrentThreadId=lambda: 42, GetModuleHandleW=lambda _: 1)
        with patch.object(keyhook, "_user32", dll), \
             patch.object(keyhook, "_kernel32", kernel):
            try:
                hook._run()
            except OSError:
                pass
        dll.UnhookWindowsHookEx.assert_called_once_with(123)
        self.assertIsNone(hook._thread_id)

    def test_quarantine_failure_preserves_original(self):
        # auto_key:697,721,746. Rename denied once, subsequent write possible.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "settings.json")
            original = '{"macros":[{"name":"важный"}'.encode()
            path.write_bytes(original)
            with patch.multiple(ak, SETTINGS_DIR=directory, SETTINGS_PATH=str(path),
                                _SAVE_BLOCKED=False):
                # ПРАВКА: карантин теперь через os.rename (на Windows он не
                # перезаписывает чужой .broken-файл); смысл тот же — отказ
                # переименования.
                with patch.object(os, "rename", side_effect=PermissionError("busy")):
                    defaults = ak.load_settings()
                ak.save_settings(dict(defaults, theme="dark"))
            self.assertEqual(path.read_bytes(), original)

    def test_denied_stat_after_denied_read(self):
        # auto_key:746. A false existence probe must not unlock the default data.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "settings.json")
            old = '{"macros":[{"name":"М"}]}'
            path.write_text(old, encoding="utf-8")
            with patch.multiple(ak, SETTINGS_DIR=directory, SETTINGS_PATH=str(path),
                                _SAVE_BLOCKED=False):
                with patch("builtins.open", side_effect=PermissionError), \
                     patch.object(ak.time, "sleep"):
                    data = ak.load_settings()
                exists = os.path.exists
                with patch.object(os.path, "exists", side_effect=lambda p:
                                  False if p == str(path) else exists(p)):
                    ak.save_settings(data)
            self.assertEqual(path.read_text(encoding="utf-8"), old)

    def test_backup_name_collision_preserves_both(self):
        # auto_key:693,697. Another writer claims a name after the availability check.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "settings.json")
            path.write_text("{second", encoding="utf-8")
            first = Path(str(path) + ".broken-fixed")
            first.write_text("{first", encoding="utf-8")
            racing = Path(str(first) + "-2")
            exists = os.path.exists
            injected = []

            def check(p):
                answer = exists(p)
                if Path(p) == racing and not answer and not injected:
                    racing.write_text("{concurrent", encoding="utf-8")
                    injected.append(True)
                return answer

            with patch.object(ak, "SETTINGS_PATH", str(path)), \
                 patch.object(ak.time, "strftime", return_value="fixed"), \
                 patch.object(os.path, "exists", check):
                ak._keep_broken_settings()
            contents = [p.read_text(encoding="utf-8")
                        for p in Path(directory).glob("*.broken-*")]
            expected = ["{first", "{second"]
            if injected:
                expected.append("{concurrent")
            self.assertCountEqual(contents, expected)

    def test_secondary_work_area(self):
        # macro_editor:47,98,164. Primary 2560x1400, target monitor 1280x700.
        from ctypes import wintypes as w

        class Info(ctypes.Structure):
            _fields_ = [("size", w.DWORD), ("screen", w.RECT),
                        ("work", w.RECT), ("flags", w.DWORD)]

        def spi(action, size, ptr, flags):
            ctypes.cast(ptr, ctypes.POINTER(w.RECT))[0] = w.RECT(0, 0, 2560, 1400)
            return 1

        def info(monitor, ptr):
            target = ctypes.cast(ptr, ctypes.POINTER(Info)).contents
            target.work = w.RECT(2560, 0, 3840, 700)
            return 1

        dll = Mock()
        dll.SystemParametersInfoW.side_effect = spi
        dll.MonitorFromWindow.return_value = 2
        dll.GetMonitorInfoW.side_effect = info
        window = Mock()
        window.wm_frame.return_value = "0x123"
        window.winfo_id.return_value = 0x123
        with patch.object(ctypes.windll, "user32", dll):
            self.assertEqual(me.work_area_size(window), (1280, 700))

    def test_left_monitor_center_is_not_clamped_to_primary(self):
        # macro_editor:103,110. Center an 800x500 window on [-1280,0) x [0,700).
        # Capture the absolute-position geometry form used by this Tk helper.
        window = Mock()
        window.wm_frame.return_value = "0x123"
        dll = Mock()
        dll.MonitorFromWindow.return_value = 2

        def info(monitor, ptr):
            rect = ptr._obj.rcWork
            rect.left, rect.top, rect.right, rect.bottom = -1280, 0, 0, 700
            return 1

        dll.GetMonitorInfoW.side_effect = info
        with patch.object(ctypes.windll, "user32", dll):
            me.center_window_in_work_area(window, 800, 500)
        window.geometry.assert_called_with("800x500+-1040+100")


class Table(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        app = NS(root=self.root, palette={"bg": "#eeeeee"}, lang="en",
                 tr=lambda k: ak.i18n.get("en", k), macro_editor=None)
        self.ed = me.MacroEditor(app, [
            {"vk": 65 + i, "name": str(i), "delay": i} for i in range(40)])
        self.root.update()

    def buttons(self, parent):
        for child in parent.winfo_children():
            if isinstance(child, me.ttk.Button):
                yield child
            yield from self.buttons(child)

    def test_selection_buttons_preserve_order(self):
        # macro_editor:315,340,603,618,655. Invoke buttons on disjoint selections.
        ed = self.ed
        buttons = {b.cget("text"): b for b in self.buttons(ed.window)}
        ed.tree.selection_set("1", "3")
        buttons["⬇"].invoke()
        self.assertEqual([v["name"] for v in ed.events[:5]], list("02143"))
        self.assertEqual(set(ed.tree.selection()), {"2", "4"})
        buttons["⬆"].invoke()
        self.assertEqual([v["name"] for v in ed.events[:5]], list("01234"))
        buttons["✕"].invoke()
        self.assertEqual([v["name"] for v in ed.events[:3]], list("024"))
        self.assertEqual(ed.tree.selection(), ("1",))

    def test_live_edit_escape_refresh_and_scroll(self):
        # macro_editor:678,645,668,720,729,735. No Enter in this test.
        ed = self.ed
        for field, typed, expected in [("delay", "700000", 600000),
                                       ("jitter", "-2", 0), ("hold", "321", 321)]:
            with self.subTest(field=field):
                x, y, w, h = ed.tree.bbox("0", field)
                ed._on_double_click(NS(x=x + w // 2, y=y + h // 2))
                spin = ed._edit
                spin.focus_force()
                self.root.update()
                self.root.setvar(str(spin.cget("textvariable")), typed)
                self.assertEqual(ed.events[0][field], expected)
                self.assertEqual(str(ed.tree.set("0", field)), str(expected))
                spin.event_generate("<Escape>")
                self.root.update()
                self.assertEqual(ed.events[0], {"name": "0", "vk": 65, "delay": 0})
                self.assertIsNone(ed._edit)

        ed.start_edit(1, "delay")
        self.root.setvar(str(ed._edit.cget("textvariable")), "89")
        ed._on_scroll("moveto", "1")
        self.assertIsNone(ed._edit)
        self.assertEqual(ed.events[1]["delay"], 89)

        ed.start_edit(1, "delay")
        ed.tree.selection_set("1")
        ed.delete_selected()
        self.assertIsNone(ed._edit)
        self.assertEqual(ed.events[1]["delay"], 2)

        ed.start_edit(0, "delay")
        ed.append_events([{"vk": 32, "hold": 5}])
        self.assertIsNone(ed._edit)
        self.assertEqual(str(ed.tree.set("39", "hold")), "5")

    def test_closed_editor_can_be_collected(self):
        # macro_editor:715,735,749,854. Keep the main Tcl interpreter alive.
        ed = self.ed
        ed.start_edit(1, "delay")
        ed._finish_edit()
        ref = weakref.ref(ed)
        ed.close()
        self.ed = None
        del ed
        self.root.update()
        gc.collect()
        self.assertIsNone(ref())

    def test_overlay_stays_on_its_cell_after_resize(self):
        # macro_editor:325,713. Change a column's width during an active edit.
        ed = self.ed
        ed.start_edit(1, "hold")
        old = ed.tree.bbox("1", "hold")
        ed.tree.column("hold", width=old[2] + 20)
        self.root.update()
        bbox = ed.tree.bbox("1", "hold")
        self.assertNotEqual(bbox, old)
        if ed._edit is not None:
            spin = ed._edit
            self.assertEqual((spin.winfo_x(), spin.winfo_y(), spin.winfo_width(),
                              spin.winfo_height()), bbox)


if __name__ == "__main__":
    unittest.main()
