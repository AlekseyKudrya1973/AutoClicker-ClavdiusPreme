"""Тесты к доработке 11.12.2026 по ревью astra (круг 1, autokey-1112-r1).

Тесты, которые astra дала текстом, переведены в код без изменения смысла;
отличия помечены «# ПЕРЕНОС». Заготовка окна — test_astra_r1.AppReview.

Запуск (из папки программы):
    python -m unittest discover -s tests -v
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import threading
import time
import unittest
import winreg
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

import test_astra_r1 as r
import auto_key as ak
import macro_editor as me
import recorder

F11, F12 = 0x7A, 0x7B


class Base(unittest.TestCase):
    def setUp(self):
        self.f = r.AppReview()
        self.addCleanup(self.f.doCleanups)
        self.f.setUp()
        self.a = self.f.app
        self.rec = self.a.recorder

    def raw(self, vk, down, t):
        return self.rec.on_key(vk, down, 0, False, t)

    def editor(self, events=None):
        self.a.macro_editor = ed = me.MacroEditor(self.a, events or [])
        return ed

    def tray(self):
        tray = self.a.tray = ak.TrayIcon.__new__(ak.TrayIcon)
        tray.icon, tray.app = Mock(), self.a
        return tray


# ═══════════════════════════════════════════ находка 1: гонки кнопки и F11
class Races(Base):
    def test_cancel_click_racing_f11_finishes_idle(self):
        ed = self.editor()
        self.a.toggle_recording(ed)                       # ждём F11
        entered, gate = threading.Event(), threading.Event()
        real_disarm = self.rec.disarm

        def gated_disarm():
            entered.set()
            gate.wait(2)
            return real_disarm()

        self.rec.disarm = gated_disarm
        click = r.RealThread(target=self.a.toggle_recording, args=(ed,))
        click.start()
        self.assertTrue(entered.wait(2))                  # отмена выбрана
        hook = r.RealThread(target=lambda: self.raw(F11, True, 0))
        hook.start()
        hook.join(0.2)        # закончился или встал на замке записи
        gate.set()
        click.join(2)
        hook.join(2)
        self.assertFalse(click.is_alive() or hook.is_alive())
        self.assertFalse(self.rec.recording)
        self.assertFalse(self.rec.armed)

    def test_f11_cannot_consume_replacement_arm(self):
        self.rec.arm()
        entered, gate = threading.Event(), threading.Event()
        real_start = self.rec._start

        def gated_start():
            entered.set()
            gate.wait(2)
            return real_start()

        self.rec._start = gated_start
        hook = r.RealThread(target=lambda: self.raw(F11, True, 0))
        hook.start()
        self.assertTrue(entered.wait(2))                  # F11 уже забрана

        def replace():
            self.rec.cancel()
            self.rec.arm()

        other = r.RealThread(target=replace)
        other.start()
        other.join(0.2)       # закончилась или встала на замке записи
        gate.set()
        hook.join(2)
        other.join(2)
        self.assertFalse(hook.is_alive() or other.is_alive())
        # Новое ожидание по-прежнему ждёт своей F11
        self.assertTrue(self.rec.armed)
        self.assertFalse(self.rec.recording)


# ═══════════════════════════ находка 2: закрытие редактора и горячая клавиша
class CloseVsHotkey(Base):
    def test_recording_shortcut_held_through_editor_close(self):
        # по образцу test_astra_r2.Runtime.test_recording_shortcut_held_through_f12,
        # F12 заменена закрытием редактора
        self.a.hotkey_key, self.a.hotkey_ctrl = 65, False
        ed = self.editor()
        self.a.toggle_recording(ed)
        self.raw(F11, True, 0)
        state = [0]

        def advance(_):
            if not state[0]:
                self.rec.on_key(65, True, 30, False, 1)
                ed.close()
                state[0] = 0x8000
            else:
                self.a.hotkey_running = False

        dll = NS(GetAsyncKeyState=lambda k: state[0] if k == 65 else 0)
        with patch.object(ak, "user32", dll), patch.object(ak.time, "sleep", advance):
            self.a._hotkey_loop()
        self.assertNotIn((0, self.a.toggle), self.f.pending)
        self.assertTrue(self.a._rec_queue.empty() or all(
            m[0] != "stop" for m in list(self.a._rec_queue.queue)))
        self.raw(F11, False, 2)
        self.assertFalse(self.raw(F12, True, 3))          # свежая F12 — программам

    def test_cancel_of_armed_only_keeps_stop_count(self):
        before = self.rec.stop_count
        self.rec.arm()
        self.rec.cancel()
        self.assertEqual(self.rec.stop_count, before)


# ═══════════════════════ находка 3: неудачное сохранение галочки «свёрнутым»
class MinimizedSave(Base):
    def test_minimized_toggle_failed_commit_restores_previous_value(self):
        for saved in (None, True):
            with self.subTest(saved=saved):
                if saved is None:
                    self.a.settings.pop("start_minimized", None)
                    self.a.start_minimized = False
                else:
                    self.a.settings["start_minimized"] = True
                    self.a.start_minimized = True
                before = dict(self.a.settings)
                self.a.start_min_var.set(not self.a.start_minimized)
                ak.messagebox.showerror.reset_mock()
                with patch.object(ak, "save_settings", return_value=False):
                    self.a.on_start_minimized_toggle()
                self.assertEqual(self.a.start_min_var.get(), bool(saved))
                self.assertEqual(self.a.start_minimized, bool(saved))
                self.assertEqual(self.a.settings, before)
                self.assertEqual(ak.messagebox.showerror.call_count, 1)
                # Повтор с удачным сохранением — новое значение
                self.a.start_min_var.set(not bool(saved))
                with patch.object(ak, "save_settings", return_value=True):
                    self.a.on_start_minimized_toggle()
                self.assertEqual(self.a.start_minimized, not bool(saved))
                self.assertEqual(self.a.settings["start_minimized"], not bool(saved))


# ═══════════════════════ находка 4: путь в автозагрузке не удалось обновить
class FakeRegistry:
    """Ключ Run в памяти; запоминает, куда и как писали."""

    def __init__(self, test, deny_write=False):
        self.store, self.opened, self.kinds = {}, [], []
        self.deny_write = deny_write
        reg = self

        class Key:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        def open_key(*args):
            reg.opened.append(("open",) + args)
            return Key()

        def create_key(*args):
            reg.opened.append(("create",) + args)
            return Key()

        def query(key, name):
            if name not in reg.store:
                raise FileNotFoundError(name)
            return reg.store[name]

        def set_value(key, name, reserved, kind, value):
            if reg.deny_write:
                raise PermissionError(5, "Access is denied")
            reg.kinds.append(kind)
            reg.store[name] = (value, kind)

        def delete(key, name):
            if reg.deny_write:
                raise PermissionError(5, "Access is denied")
            if name not in reg.store:
                raise FileNotFoundError(name)
            del reg.store[name]

        for name, fn in (("OpenKey", open_key), ("CreateKeyEx", create_key),
                         ("QueryValueEx", query), ("SetValueEx", set_value),
                         ("DeleteValue", delete)):
            p = patch.object(winreg, name, fn)
            p.start()
            test.addCleanup(p.stop)


class AutostartRepair(unittest.TestCase):
    def test_refresh_denied_keeps_stale_entry_and_reports_failure(self):
        reg = FakeRegistry(self, deny_write=True)
        old = '"D:\\old\\ClavdiusPreme.exe"'
        reg.store["ClavdiusPreme"] = (old, winreg.REG_SZ)
        self.assertIsNone(ak.autostart_refresh())
        self.assertEqual(reg.store["ClavdiusPreme"], (old, winreg.REG_SZ))
        # Окно: галочка стоит (запись есть), предупреждение показано
        f = r.AppReview()
        self.addCleanup(f.doCleanups)
        f.setUp()
        ak.messagebox.showwarning.reset_mock()
        with patch.object(ak, "autostart_refresh", return_value=None):
            app = ak.AutoKeyApp(f.root)
        self.assertTrue(app.autostart_var.get())
        texts = [c.args[1] for c in ak.messagebox.showwarning.call_args_list]
        self.assertIn(app.tr("err_autostart_moved"), texts)

    def test_refresh_same_path_writes_nothing(self):
        reg = FakeRegistry(self)
        reg.store["ClavdiusPreme"] = (ak.autostart_command(), winreg.REG_SZ)
        self.assertTrue(ak.autostart_refresh())
        self.assertEqual(reg.kinds, [])

    def test_registry_contract_and_source_argv(self):
        reg = FakeRegistry(self)
        self.assertTrue(ak.autostart_set(True))
        kind, = reg.kinds
        self.assertEqual(kind, winreg.REG_SZ)
        _, hive, sub, *_ = reg.opened[0]
        self.assertEqual(hive, winreg.HKEY_CURRENT_USER)
        self.assertEqual(sub, r"Software\Microsoft\Windows\CurrentVersion\Run")
        self.assertIn("ClavdiusPreme", reg.store)
        # Пустая строка и не-строковый тип — «выключено»
        for value, vkind in (("  ", winreg.REG_SZ), (b"x", winreg.REG_BINARY)):
            reg.store["ClavdiusPreme"] = (value, vkind)
            self.assertIsNone(ak.autostart_get())
        # Командная строка: независимые ожидания, пробелы и кириллица
        exe = "C:\\Мои программы\\ClavdiusPreme.exe"
        with patch.object(ak.sys, "frozen", True, create=True), \
             patch.object(ak.sys, "executable", exe):
            self.assertEqual(ak.autostart_command(), '"%s"' % exe)
        py = "C:\\Мой Python\\python.exe"
        script = os.path.abspath(ak.__file__)
        with patch.object(ak.sys, "executable", py), \
             patch.object(ak.os.path, "exists", return_value=True):
            self.assertEqual(ak.autostart_command(),
                             '"C:\\Мой Python\\pythonw.exe" "%s"' % script)
        with patch.object(ak.sys, "executable", py), \
             patch.object(ak.os.path, "exists", return_value=False):
            self.assertEqual(ak.autostart_command(), '"%s" "%s"' % (py, script))


# ═══════════════════ находка 5: статус после конца проигрывания при ожидании
class ArmedDuringPlayback(Base):
    def test_armed_status_survives_playback_start_and_stop(self):
        tray = self.tray()
        self.f.key_row()
        ed = self.editor()
        self.a.toggle_recording(ed)
        self.a.start()
        self.assertTrue(self.a.running)
        self.assertTrue(self.raw(F11, True, 0))           # забрана
        self.raw(F11, False, 0)
        self.assertTrue(self.rec.armed)
        self.assertFalse(self.rec.recording)
        self.a.stop()
        self.assertEqual(self.a.status_var.get(), self.a.tr("rec_armed"))
        self.assertEqual(tray.icon.title, self.a.tr("tray_title_armed"))
        self.assertTrue(self.raw(F11, True, 1))
        self.assertTrue(self.rec.recording)

    # круг 2 astra: во время проигрывания статус «РАБОТАЕТ» при любом порядке
    def test_running_status_survives_arm_and_language_change(self):
        self.f.key_row()
        for order in ("start_then_arm", "arm_then_start"):
            with self.subTest(order=order):
                self.rec.cancel()
                self.a.stop()
                tray = self.tray()
                ed = self.editor()
                ed.record_button = Mock()
                if order == "start_then_arm":
                    self.a.start()
                    self.a.toggle_recording(ed)
                else:
                    self.a.toggle_recording(ed)
                    self.a.start()
                self.assertTrue(self.a.running and self.rec.armed)
                self.assertEqual(self.a.status_var.get(), self.a.tr("running"))
                self.assertEqual(tray.icon.title, self.a.tr("tray_title_work"))
                # Смена языка не перебивает «РАБОТАЕТ»
                for lang in ("en", "ru"):
                    # ПЕРЕНОС: заготовка не строит окно (нет lang_var) —
                    # как on_language_change: язык, затем _apply_language
                    self.a.lang = lang
                    self.a._apply_language()
                    self.assertEqual(self.a.status_var.get(), self.a.tr("running"))
                    self.assertEqual(tray.icon.title, self.a.tr("tray_title_work"))
                # Кнопка редактора по-прежнему предлагает снять ожидание
                ed.record_button.configure.assert_called_with(
                    text=self.a.tr("rec_button_wait"))
                self.a.stop()
                self.assertEqual(self.a.status_var.get(), self.a.tr("rec_armed"))
                self.assertEqual(tray.icon.title, self.a.tr("tray_title_armed"))
                self.assertTrue(self.raw(F11, True, 1))
                self.assertTrue(self.rec.recording)
                self.raw(F11, False, 1)
                self.raw(F12, True, 2)
                self.raw(F12, False, 2)


# ═══════════════════════════════════ недостающие тесты из таблицы astra
class Gaps(Base):
    def test_latched_f11_survives_stop_and_cancel_without_rearming(self):
        for finish in ("f12", "close"):
            with self.subTest(finish=finish):
                ed = self.editor()
                self.a.toggle_recording(ed)
                self.assertTrue(self.raw(F11, True, 0))
                if finish == "f12":
                    self.raw(F12, True, 1)
                    self.raw(F12, False, 1)
                else:
                    ed.close()
                self.assertTrue(self.raw(F11, True, 2))   # автоповтор — наш
                self.assertTrue(self.raw(F11, False, 3))  # отпускание — наше
                self.assertFalse(self.raw(F11, True, 4))  # новое — программам
                self.assertFalse(self.raw(F11, False, 5))
        self.assertFalse(self.raw(F11, False, 6))         # чужое отпускание

    def test_rearmed_replacement_rejects_old_stop(self):
        old = self.editor()
        self.a.toggle_recording(old)
        for vk, down, t in ((F11, True, 0), (F11, False, 0), (65, True, 1),
                            (65, False, 2), (F12, True, 3), (F12, False, 3)):
            self.raw(vk, down, t)
        old.close()
        new = self.editor([{"vk": 9}])
        self.a.toggle_recording(new)
        for vk, down, t in ((F11, True, 10), (F11, False, 10), (66, True, 11),
                            (66, False, 12), (F12, True, 13), (F12, False, 13)):
            self.raw(vk, down, t)
        self.a._poll_recorder()
        self.assertEqual([e.get("vk") for e in new.events], [9, 66])

    def test_editor_record_delegate_reaches_app(self):
        ed = self.editor()
        ed.toggle_recording()                             # команда кнопки редактора
        self.assertTrue(self.rec.armed)
        self.assertIn(self.rec.arm_id, ed.record_arm_ids)

    def test_start_minimized_runs_scheduled_deadline_from_init(self):
        f = self.f
        f.disk.return_value = {"start_minimized": True}
        clock = [10.0]
        f.pending.clear()
        with patch.object(ak.time, "monotonic", lambda: clock[0]):
            app = ak.AutoKeyApp(f.root)
            f.root.withdraw.assert_called()
            tray_icon = Mock(visible=False)
            app.tray = NS(icon=tray_icon)
            # ПЕРЕНОС: _setup_tray в заготовке подменён — первый вызов из
            # __init__ ушёл без значка; дальше — по расписанию after
            retries = [(ms, cb) for ms, cb in f.pending
                       if getattr(cb, "func", None) == app._finish_start_minimized]
            self.assertEqual([ms for ms, _ in retries], [100])
            f.root.iconify.reset_mock()
            clock[0] = 11.0
            f.pending.clear()
            retries[0][1]()                               # повтор: срок прежний
            again = [cb for ms, cb in f.pending
                     if getattr(cb, "func", None) == app._finish_start_minimized]
            self.assertEqual(len(again), 1)
            self.assertEqual(again[0].args, retries[0][1].args)
            f.root.iconify.assert_not_called()
            # Значок появился во время ожидания — окно так и остаётся скрытым
            tray_icon.visible = True
            f.pending.clear()
            again[0]()
            self.assertEqual(f.pending, [])
            f.root.iconify.assert_not_called()
            # Значка так и нет до срока — окно на панель задач
            tray_icon.visible = False
            clock[0] = 13.5
            again[0]()
            f.root.deiconify.assert_called()
            f.root.iconify.assert_called()


if __name__ == "__main__":
    unittest.main()
