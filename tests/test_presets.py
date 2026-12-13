# -*- coding: utf-8 -*-
"""Пресеты строк и автосохранение (добавлено 12.12)."""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import auto_key as ak


def __default_tr(key):
    """Заменяет tr: подстановки %s должны быть, иначе форматирование падает."""
    texts = {"preset_confirm": "Удалить пресет «%s»?",
             "preset_overwrite": "Пресет «%s» уже есть. Заменить?"}
    return texts.get(key, key)


def make_app(settings, rows=None, tr=None):
    """Лёгкая замена AutoKeyApp: только то, что нужно методам пресетов."""
    fake = SimpleNamespace(
        settings=settings,
        rows=rows if rows is not None else [],
        running=False,
        preset_name="",
        theme="light",
        lang="ru",
        hotkey_key=0x79,
        hotkey_ctrl=True,
        hotkey_alt=False,
        hotkey_shift=False,
        tr=tr or __default_tr,
        _rows_to_settings=lambda: [{"vk": 65}],
        _rebuild_rows=lambda: None,
        _refresh_preset_box=lambda: None,
        _fit_window=lambda: None,
        _update_counter=lambda: None,
    )
    fake._presets = lambda: ak.AutoKeyApp._presets(fake)
    fake._remember_preset = lambda rows: ak.AutoKeyApp._remember_preset(fake, rows)
    return fake


class LoadPresetsTest(unittest.TestCase):
    def test_old_settings_become_one_preset(self):
        settings = {"keys": [{"vk": 65}]}
        app = make_app(settings)
        ak.AutoKeyApp.load_presets(app)
        self.assertEqual(list(settings["presets"]), ["preset_default"])
        self.assertEqual(settings["preset"], "preset_default")
        self.assertEqual(settings["keys"], [{"vk": 65}])

    def test_current_preset_restored(self):
        settings = {"presets": {"Игра": [{"vk": 65}], "Работа": [{"vk": 66}]},
                    "preset": "Работа"}
        app = make_app(settings)
        ak.AutoKeyApp.load_presets(app)
        self.assertEqual(app.preset_name, "Работа")
        self.assertEqual(settings["keys"], [{"vk": 66}])

    def test_broken_current_falls_back(self):
        settings = {"presets": {"A": [{"vk": 65}]}, "preset": "нет такого"}
        app = make_app(settings)
        ak.AutoKeyApp.load_presets(app)
        self.assertEqual(app.preset_name, "A")
        self.assertEqual(settings["keys"], [{"vk": 65}])

    def test_broken_preset_value_becomes_empty(self):
        settings = {"presets": {"A": "не список"}}
        app = make_app(settings)
        ak.AutoKeyApp.load_presets(app)
        self.assertEqual(settings["presets"]["A"], [])


class SwitchPresetTest(unittest.TestCase):
    def test_switch_saves_current_and_loads_new(self):
        settings = {"presets": {"A": [{"vk": 65}], "B": [{"vk": 66}]},
                    "preset": "A", "keys": [{"vk": 65}]}
        app = make_app(settings)
        app.preset_name = "A"
        rebuilt = []
        app._rebuild_rows = lambda: rebuilt.append(True)
        with patch.object(ak, "save_settings", return_value=True):
            ak.AutoKeyApp.switch_preset(app, "B")
        self.assertEqual(app.preset_name, "B")
        self.assertEqual(settings["presets"]["A"], [{"vk": 65}])   # старый записан
        self.assertEqual(settings["keys"], [{"vk": 66}])           # новый загружен
        self.assertTrue(rebuilt)

    def test_switch_refused_while_running(self):
        settings = {"presets": {"A": [{"vk": 65}], "B": [{"vk": 66}]},
                    "preset": "A"}
        app = make_app(settings)
        app.preset_name = "A"
        app.running = True
        with patch.object(ak.messagebox, "showwarning") as warn, \
             patch.object(ak, "save_settings", return_value=True):
            ak.AutoKeyApp.switch_preset(app, "B")
        warn.assert_called_once()
        self.assertEqual(app.preset_name, "A")

    def test_switch_refused_on_bad_limit(self):
        settings = {"presets": {"A": [], "B": [{"vk": 66}]}, "preset": "A"}
        app = make_app(settings)
        app.preset_name = "A"
        app._rows_to_settings = lambda: None
        with patch.object(ak.messagebox, "showerror") as err, \
             patch.object(ak, "save_settings", return_value=True):
            ak.AutoKeyApp.switch_preset(app, "B")
        err.assert_called_once()
        self.assertEqual(app.preset_name, "A")


class PresetDeleteTest(unittest.TestCase):
    def test_last_preset_not_deleted(self):
        settings = {"presets": {"A": []}, "preset": "A"}
        app = make_app(settings)
        app.preset_name = "A"
        with patch.object(ak.messagebox, "showinfo") as info, \
             patch.object(ak.messagebox, "askyesno") as ask:
            ak.AutoKeyApp.preset_delete(app)
        info.assert_called_once()
        ask.assert_not_called()
        self.assertIn("A", settings["presets"])

    def test_delete_switches_to_remaining(self):
        settings = {"presets": {"A": [{"vk": 65}], "B": [{"vk": 66}]},
                    "preset": "A"}
        app = make_app(settings)
        app.preset_name = "A"
        with patch.object(ak.messagebox, "askyesno", return_value=True), \
             patch.object(ak, "save_settings", return_value=True):
            ak.AutoKeyApp.preset_delete(app)
        self.assertNotIn("A", settings["presets"])
        self.assertEqual(app.preset_name, "B")
        self.assertEqual(settings["keys"], [{"vk": 66}])


class AutosaveTest(unittest.TestCase):
    def test_autosave_writes_rows_and_preset(self):
        settings = {"presets": {"A": []}, "preset": "A", "keys": []}
        app = make_app(settings)
        app.preset_name = "A"
        app._rows_loaded = True
        with patch.object(ak, "save_settings", return_value=True) as save:
            ok = ak.AutoKeyApp._autosave_rows(app)
        self.assertTrue(ok)
        save.assert_called_once()
        self.assertEqual(settings["keys"], [{"vk": 65}])
        self.assertEqual(settings["presets"]["A"], [{"vk": 65}])

    def test_autosave_skipped_before_rows_loaded(self):
        settings = {"presets": {"A": []}, "preset": "A", "keys": [{"vk": 65}]}
        app = make_app(settings)
        app.preset_name = "A"
        app._rows_loaded = False
        with patch.object(ak, "save_settings", return_value=True) as save:
            ok = ak.AutoKeyApp._autosave_rows(app)
        self.assertFalse(ok)
        save.assert_not_called()

    def test_autosave_skipped_on_bad_limit(self):
        settings = {"presets": {"A": []}, "preset": "A"}
        app = make_app(settings)
        app.preset_name = "A"
        app._rows_loaded = True
        app._rows_to_settings = lambda: None
        with patch.object(ak, "save_settings", return_value=True) as save:
            ok = ak.AutoKeyApp._autosave_rows(app)
        self.assertFalse(ok)
        save.assert_not_called()

    def test_save_all_remembers_preset(self):
        settings = {"presets": {"A": []}, "preset": "A", "keys": []}
        app = make_app(settings)
        app.preset_name = "A"
        app.theme = "dark"
        app.lang = "ru"
        app.save_all_button = SimpleNamespace(
            cget=lambda _k: "Сохранить", configure=lambda **k: None)
        app.root = SimpleNamespace(after=lambda *a: None)
        with patch.object(ak, "save_settings", return_value=True):
            ok = ak.AutoKeyApp.save_all(app)
        self.assertTrue(ok)
        self.assertEqual(settings["presets"]["A"], [{"vk": 65}])


if __name__ == "__main__":
    unittest.main(verbosity=2)
