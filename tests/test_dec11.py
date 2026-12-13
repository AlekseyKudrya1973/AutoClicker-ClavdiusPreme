"""Тесты доработки 11.12.2026: запись по кнопке в редакторе, автозагрузка,
запуск свёрнутым. Заготовка окна — из test_astra_r1 (как во втором круге).

Запуск (из папки программы):
    python -m unittest discover -s tests -v
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import unittest
from unittest.mock import Mock, patch

import test_astra_r1 as r
import auto_key as ak
import macro_editor as me


class EditorRecording(unittest.TestCase):
    def setUp(self):
        self.f = r.AppReview()
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()
        self.a = self.f.app
        self.rec = self.a.recorder

    def raw(self, vk, down, t):
        """Нажатие без помощника edge (он сам жмёт «Запись»)."""
        return self.rec.on_key(vk, down, 0, False, t)

    def editor(self, events=None):
        self.a.macro_editor = ed = me.MacroEditor(self.a, events or [])
        return ed

    def test_button_arms_then_cancels(self):
        ed = self.editor()
        self.a.toggle_recording(ed)
        self.assertTrue(self.rec.armed)
        self.assertEqual(self.a.status_var.get(), self.a.tr("rec_armed"))
        self.a.toggle_recording(ed)                       # повторный щелчок
        self.assertFalse(self.rec.armed)
        self.assertEqual(self.a.status_var.get(), self.a._idle_status())
        self.assertFalse(self.raw(0x7A, True, 0))         # F11 — программам

    def test_full_cycle_appends_to_same_editor(self):
        ed = self.editor([{"vk": 7}])
        self.a.toggle_recording(ed)
        self.assertTrue(self.raw(0x7A, True, 0))
        self.raw(0x7A, False, 0)
        self.raw(65, True, 1)
        self.raw(65, False, 2)
        self.assertTrue(self.raw(0x7B, True, 3))
        self.a._poll_recorder()
        self.assertIs(self.a.macro_editor, ed)
        self.assertEqual([e.get("vk") for e in ed.events], [7, 65])
        self.assertFalse(self.rec.armed)
        self.assertFalse(self.rec.recording)

    def test_stop_button_during_recording(self):
        ed = self.editor()
        self.a.toggle_recording(ed)
        self.raw(0x7A, True, 0)
        self.raw(65, True, 1)
        self.raw(65, False, 2)
        self.a.toggle_recording(ed)                       # «■ Стоп»
        self.assertFalse(self.rec.recording)
        self.a._poll_recorder()
        self.assertEqual([e.get("vk") for e in ed.events], [65])

    def test_closing_editor_while_waiting_or_recording_resets(self):
        ed = self.editor()
        self.a.toggle_recording(ed)
        ed.close()
        self.assertFalse(self.rec.armed)
        self.assertIsNone(self.a.macro_editor)
        self.assertFalse(self.raw(0x7A, True, 0))         # F11 снова программам
        self.raw(0x7A, False, 0)

        ed = self.editor()
        self.a.toggle_recording(ed)
        self.raw(0x7A, True, 1)
        self.raw(65, True, 2)
        ed.close()
        self.assertFalse(self.rec.recording)
        self.assertFalse(self.raw(0x7B, True, 3))         # F12 — программам
        self.a._poll_recorder()
        self.assertIsNone(self.a.macro_editor)            # новый редактор не открылся

    def test_stop_queued_for_closed_editor_not_appended_to_new_one(self):
        old = self.editor()
        self.a.toggle_recording(old)
        self.raw(0x7A, True, 0)
        self.raw(65, True, 1)
        self.raw(65, False, 2)
        self.raw(0x7B, True, 3)                           # «stop» лёг в очередь
        old.close()
        new = self.editor([{"vk": 9}])
        self.a._poll_recorder()
        self.assertEqual([e.get("vk") for e in new.events], [9])

    def test_two_recordings_before_poll_both_reach_editor(self):
        ed = self.editor()
        for t, vk in ((0, 65), (10, 66)):
            self.a.toggle_recording(ed)
            self.raw(0x7A, True, t)
            self.raw(0x7A, False, t)
            self.raw(vk, True, t + 1)
            self.raw(vk, False, t + 2)
            self.raw(0x7B, True, t + 3)
            self.raw(0x7B, False, t + 3)
        self.a._poll_recorder()
        self.assertEqual([e.get("vk") for e in ed.events], [65, 66])

    def test_stop_without_editor_opens_nothing(self):
        self.rec.arm()
        self.raw(0x7A, True, 0)
        self.raw(65, True, 1)
        self.raw(0x7B, True, 2)
        self.a._poll_recorder()
        self.assertIsNone(self.a.macro_editor)

    def test_button_without_hook_warns(self):
        ed = self.editor()
        self.a.key_hook = None
        self.a.toggle_recording(ed)
        self.assertFalse(self.rec.armed)
        ak.messagebox.showwarning.assert_called()

    def test_quit_cancels_waiting(self):
        ed = self.editor()
        self.a.toggle_recording(ed)
        self.a.quit_app()
        self.assertFalse(self.rec.armed)

    def test_button_label_follows_state(self):
        ed = self.editor()
        ed.record_button = Mock()
        self.a.toggle_recording(ed)
        ed.record_button.configure.assert_called_with(text=self.a.tr("rec_button_wait"))
        self.raw(0x7A, True, 0)
        self.a._poll_recorder()
        ed.record_button.configure.assert_called_with(text=self.a.tr("rec_button_stop"))
        self.raw(0x7B, True, 1)
        self.a._poll_recorder()
        ed.record_button.configure.assert_called_with(text=self.a.tr("rec_button"))


class StartupOptions(unittest.TestCase):
    def test_start_minimized_hides_and_waits_for_tray(self):
        # Заготовка подменяет load_settings ответом {} — задаём свой ответ
        # и собираем второе окно на тех же подменах
        f = r.AppReview()
        self.addCleanup(f.doCleanups)
        f.setUp()
        f.disk.return_value = {"start_minimized": True}
        f.root.reset_mock()
        f.pending.clear()
        with patch.object(ak, "autostart_refresh", return_value=False):
            app = ak.AutoKeyApp(f.root)
        f.root.withdraw.assert_called()
        self.assertTrue(app.start_minimized)
        # Значка нет — ждём, а время вышло — окно на панель задач
        app.tray = None
        app._finish_start_minimized(deadline=0)
        f.root.deiconify.assert_called()
        f.root.iconify.assert_called()

    def test_start_minimized_stays_hidden_when_tray_visible(self):
        f = r.AppReview()
        self.addCleanup(f.doCleanups)
        f.setUp()
        app = f.app
        app.tray = Mock()
        app.tray.icon = Mock(visible=True)
        f.root.reset_mock()
        app._finish_start_minimized(deadline=0)
        f.root.iconify.assert_not_called()
        f.root.deiconify.assert_not_called()

    def test_default_not_minimized(self):
        f = r.AppReview()
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.assertFalse(f.app.start_minimized)
        f.root.withdraw.assert_not_called()

    def test_minimized_toggle_saved(self):
        f = r.AppReview()
        self.addCleanup(f.doCleanups)
        f.setUp()
        app = f.app
        app.start_min_var.set(True)
        with patch.object(ak, "save_settings", return_value=True) as save:
            app.on_start_minimized_toggle()
        self.assertTrue(save.call_args.args[0]["start_minimized"])

    def test_autostart_toggle_shows_registry_truth(self):
        f = r.AppReview()
        self.addCleanup(f.doCleanups)
        f.setUp()
        app = f.app
        app.autostart_var.set(True)
        with patch.object(ak, "autostart_set", return_value=False), \
             patch.object(ak, "autostart_get", return_value=None):
            app.on_autostart_toggle()
        self.assertFalse(app.autostart_var.get())
        ak.messagebox.showerror.assert_called()


if __name__ == "__main__":
    unittest.main()
