"""Fuel Time/Lap Timer: aparência ajustável nos editores.

Prova que cada controle novo grava uma chave lida pelo widget e que os
padrões de fábrica trazem as chaves novas sincronizadas.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

FUEL_KEYS = {
    "font_name", "title_font_scale", "status_font_scale",
    "label_font_scale", "value_font_scale", "title_bold", "status_bold",
    "label_bold", "value_bold", "background_enabled", "row_backgrounds",
    "border_radius", "row_gap_scale", "accent_width_scale", "opacity",
}
LAP_KEYS = {
    "font_name", "title_font_scale", "label_font_scale",
    "value_font_scale", "position_font_scale", "title_bold",
    "position_bold", "label_bold", "value_bold", "background_enabled",
    "row_backgrounds", "border_radius", "row_gap_scale", "opacity",
}
FUEL_COLORS = {
    "background", "panel", "panel_border", "border", "accent", "title",
    "status", "muted", "text", "good", "warning", "edit_border",
}
LAP_COLORS = {
    "background", "panel", "panel_border", "current_background", "border",
    "accent", "current_accent", "title", "muted", "text", "current",
    "best", "predicted", "theoretical", "invalid", "edit_border",
}


class FuelLapAppearanceTests(unittest.TestCase):
    def _check(self, editor, widget, keys, colors, defaults_file):
        editor_src = (ROOT / editor).read_text(encoding="utf-8")
        widget_src = (ROOT / widget).read_text(encoding="utf-8") + (ROOT / "src/widget/base/style.py").read_text(encoding="utf-8")
        for key in keys:
            self.assertIn(f'"{key}"', editor_src, f"editor sem {key}")
            self.assertIn(f'"{key}"', widget_src, f"widget sem leitor {key}")
        for color in colors:
            self.assertIn(f'"{color}"', editor_src, f"editor sem cor {color}")
            self.assertIn(f'"{color}"', widget_src, f"widget sem cor {color}")
        self.assertIn("style_color_button(button, value)", editor_src)
        defaults = json.loads(
            (ROOT / "src/config" / defaults_file).read_text(encoding="utf-8")
        )
        for key in keys:
            self.assertIn(key, defaults, f"padrão sem {key}")
        self.assertEqual(set(defaults["colors"]), colors)

    def test_fuel_time_appearance(self) -> None:
        self._check(
            "src/widget/fuel_time/fuel_time_editor.py",
            "src/widget/fuel_time/fuel_time_widget.py",
            FUEL_KEYS, FUEL_COLORS, "fuel_time_defaults.json",
        )

    def test_lap_timer_appearance(self) -> None:
        self._check(
            "src/widget/lap_timer/lap_timer_editor.py",
            "src/widget/lap_timer/lap_timer_widget.py",
            LAP_KEYS, LAP_COLORS, "lap_timer_defaults.json",
        )

    def test_new_labels_translated(self) -> None:
        supplement = json.loads(
            (ROOT / "src/i18n/locales/ui_supplement.json").read_text(
                encoding="utf-8"
            )
        )
        labels = (
            "Tamanho do status:", "Título em negrito:", "Cor do status:",
            "Cor do destaque:", "Tamanho da posição:", "Raio da borda:",
        )
        for language, catalog in supplement.items():
            for label in labels:
                self.assertIn(label, catalog, f"{language} sem {label}")


if __name__ == "__main__":
    unittest.main()
