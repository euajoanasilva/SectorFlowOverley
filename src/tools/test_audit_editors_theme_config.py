"""Auditoria: editores salva-mas-nao-aplica, tema/perfil e migracao."""
from __future__ import annotations

import copy
import json
import os
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[2]

try:
    from PySide6.QtWidgets import QApplication, QComboBox, QWidget
except ImportError:  # pragma: no cover
    QApplication = None

if QApplication is not None:
    _APP = QApplication.instance() or QApplication([])

from src.ui.config_migration import migrate_saved_config
from src.ui.theme import apply_theme_to_widgets, get_theme


def _factory() -> dict:
    return json.loads(
        (ROOT / "src/config/widgets.json").read_text(encoding="utf-8"))


class ThemePresetTests(unittest.TestCase):
    def test_manual_survives_two_presets(self) -> None:
        factory = _factory()
        widgets = {"standings": copy.deepcopy(
            factory["widgets"]["standings"])}
        baselines = {"standings": copy.deepcopy(
            factory["defaults"]["standings"])}
        widgets["standings"]["colors"]["background"] = "#123456"
        widgets["standings"]["font_name"] = "Fonte Manual"
        for theme_id in ("broadcast", "minimalista", "broadcast"):
            widgets, baselines = apply_theme_to_widgets(
                widgets, get_theme(theme_id),
                baselines=baselines, explicit=False)
            self.assertEqual(
                widgets["standings"]["colors"]["background"], "#123456",
                theme_id)
            self.assertEqual(
                widgets["standings"]["font_name"], "Fonte Manual",
                theme_id)
            # Baseline nao absorve a chave preservada.
            self.assertNotEqual(
                baselines["standings"]["colors"].get("background"),
                "#123456")

    def test_factory_generic_follows_theme(self) -> None:
        factory = _factory()
        widgets = {"standings": copy.deepcopy(
            factory["widgets"]["standings"])}
        baselines = {"standings": copy.deepcopy(
            factory["defaults"]["standings"])}
        themed, _ = apply_theme_to_widgets(
            widgets, get_theme("broadcast"),
            baselines=baselines, explicit=False)
        self.assertEqual(
            themed["standings"]["colors"]["background"], "#0A101C")


class MigrationTests(unittest.TestCase):
    def test_type_and_range_return_to_factory_valid_kept(self) -> None:
        factory = _factory()
        data = copy.deepcopy(factory)
        data["defaults_migration_version"] = 3
        standings = data["widgets"]["standings"]
        standings["opacity"] = "muito"
        standings["font_size"] = 99999
        standings["enabled"] = "sim"
        standings["colors"] = ["#fff"]
        standings["row_height"] = 44.0  # personalizacao valida
        self.assertTrue(migrate_saved_config(data, factory))
        fixed = data["widgets"]["standings"]
        self.assertEqual(
            fixed["opacity"], factory["widgets"]["standings"]["opacity"])
        self.assertEqual(
            fixed["font_size"],
            factory["widgets"]["standings"]["font_size"])
        self.assertIsInstance(fixed["enabled"], bool)
        self.assertIsInstance(fixed["colors"], dict)
        self.assertEqual(fixed["row_height"], 44.0)
        # Idempotente.
        self.assertFalse(migrate_saved_config(data, factory))

    def test_blue_window_migrates_once_and_user_choice_respected(
            self) -> None:
        factory = _factory()
        data = copy.deepcopy(factory)
        data["defaults_migration_version"] = 2
        data["widgets"]["flags"]["blue_lookahead_seconds"] = 10.0
        data["widgets"]["flags"].pop("blue_lookahead_user_set", None)
        migrate_saved_config(data, factory)
        self.assertEqual(
            data["widgets"]["flags"]["blue_lookahead_seconds"], 3.0)
        # Escolha posterior de 10s com marcador nao e apagada.
        data["widgets"]["flags"]["blue_lookahead_seconds"] = 10.0
        data["widgets"]["flags"]["blue_lookahead_user_set"] = True
        migrate_saved_config(data, factory)
        self.assertEqual(
            data["widgets"]["flags"]["blue_lookahead_seconds"], 10.0)


@unittest.skipIf(QApplication is None, "sem PySide6")
class EditorTests(unittest.TestCase):
    def test_font_combo_shows_saved_font_outside_list(self) -> None:
        from src.widget.base.editor_layout import prepare_font_combo

        combo = QComboBox()
        combo.addItems(["DejaVu Sans", "Liberation Sans"])
        prepare_font_combo(combo, "Fonte Que Nao Existe 123")
        self.assertTrue(combo.isEditable())
        self.assertEqual(
            combo.currentText(), "Fonte Que Nao Existe 123")

    def test_fit_window_to_screen_clamps_and_centers(self) -> None:
        from src.widget.base.editor_layout import fit_window_to_screen

        widget = QWidget()
        widget.setMinimumSize(2000, 1500)
        fit_window_to_screen(widget, 3000, 2000)
        available = widget.screen().availableGeometry()
        self.assertLessEqual(widget.width(), available.width())
        self.assertLessEqual(widget.height(), available.height())
        self.assertGreaterEqual(widget.x(), available.x())
        self.assertGreaterEqual(widget.y(), available.y())
        self.assertLessEqual(
            widget.x() + widget.width(), available.right() + 1)
        self.assertLessEqual(
            widget.y() + widget.height(), available.bottom() + 1)

    def test_delta_general_colors_disabled_outside_group(self) -> None:
        from src.widget.delta.delta_editor import DeltaEditor

        config = copy.deepcopy(_factory()["widgets"]["delta"])
        config["background_mode"] = "sections"
        editor = DeltaEditor(config)
        self.assertFalse(editor._color_buttons["background"].isEnabled())
        self.assertFalse(editor._color_buttons["border"].isEnabled())
        config["background_mode"] = "group"
        editor = DeltaEditor(config)
        self.assertTrue(editor._color_buttons["background"].isEnabled())
        self.assertTrue(editor._color_buttons["border"].isEnabled())

    def test_url_status_reflects_listening_and_error(self) -> None:
        from src.widget.url.url_editor import UrlEditor

        config = copy.deepcopy(_factory()["widgets"]["url"])
        config["enabled"] = True
        editor = UrlEditor(
            config, status_provider=lambda: {"server_listening": True})
        editor._refresh_status()
        self.assertIn("SERVIDOR LIGADO", editor.status_label.text())
        editor = UrlEditor(
            config,
            status_provider=lambda: {
                "server_listening": False, "last_error": "porta ocupada"})
        editor._refresh_status()
        self.assertIn("NÃO SUBIU", editor.status_label.text())
        self.assertIn("porta ocupada", editor.status_label.text())
        config["enabled"] = False
        editor = UrlEditor(
            config, status_provider=lambda: {"server_listening": False})
        editor._refresh_status()
        self.assertIn("DESLIGADO", editor.status_label.text())

    def test_opacity_floors_are_labelled_and_ranged(self) -> None:
        driver = (ROOT / "src/widget/driver_panel/"
                  "driver_panel_editor.py").read_text(encoding="utf-8")
        self.assertIn("background_opacity.setRange(0.88, 1.00)", driver)
        self.assertIn("mín. 88%", driver)
        map_editor = (ROOT / "src/widget/map/map_editor.py").read_text(
            encoding="utf-8")
        self.assertIn("0.72,", map_editor)
        self.assertIn("mín. 72%", map_editor)
        standings = (ROOT / "src/widget/standings/"
                     "standings_editor.py").read_text(encoding="utf-8")
        # Linhas: so rotulo (decisao da Joana), faixa intacta.
        self.assertIn("cabeçalho mín. 92%", standings)
        self.assertIn("borda mín. 35%", standings)

    def test_url_page_follows_global_theme(self) -> None:
        from src.widget.url.url_page import index_html

        html = index_html(
            ["standings"], {"_global_theme": "broadcast"})
        self.assertIn("#0A101C", html)


if __name__ == "__main__":
    unittest.main()
