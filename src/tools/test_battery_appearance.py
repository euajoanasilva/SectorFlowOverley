"""Battery: fundo removível, contorno, setinha e editor organizado."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KEYS = {
    "background_enabled", "panel_background_enabled", "show_delta_arrow",
    "delta_arrow_position", "gauge_border_width", "gauge_corner_radius",
    "display_model",
}
COLORS = {"delta_arrow_up", "delta_arrow_down"}


class BatteryAppearanceTests(unittest.TestCase):
    def test_controls_have_readers_and_defaults(self) -> None:
        editor = (ROOT / "src/widget/battery/battery_editor.py").read_text(
            encoding="utf-8")
        widget = (ROOT / "src/widget/battery/battery_widget.py").read_text(
            encoding="utf-8")
        for key in KEYS | COLORS:
            self.assertIn(f'"{key}"', editor, f"editor sem {key}")
            self.assertIn(f'"{key}"', widget, f"widget sem leitor {key}")
        defaults = json.loads((ROOT / "src/config/battery_defaults.json")
                              .read_text(encoding="utf-8"))
        for key in KEYS:
            self.assertIn(key, defaults)
        for color in COLORS:
            self.assertIn(color, defaults["colors"])

    def test_background_off_is_transparent(self) -> None:
        widget = (ROOT / "src/widget/battery/battery_widget.py").read_text(
            encoding="utf-8")
        self.assertIn('background = "transparent"', widget)
        self.assertIn('panel = "transparent"', widget)

    def test_editor_groups_and_labels_translated(self) -> None:
        editor = (ROOT / "src/widget/battery/battery_editor.py").read_text(
            encoding="utf-8")
        for group in ("Exibição", "Volta e comparação", "Energia e motor",
                      "Setinha da diferença", "Fundo e contorno",
                      "Cores da comparação e modos"):
            self.assertIn(group, editor)
        for lang in ("en", "de", "es", "fr", "it", "ko", "pl", "zh_CN"):
            locale = json.loads((ROOT / f"src/i18n/locales/{lang}.json")
                                .read_text(encoding="utf-8"))
            for label in ("Setinha da diferença", "Fundo e contorno",
                          "Posição da setinha:"):
                self.assertIn(label, locale, f"{lang} sem {label}")


if __name__ == "__main__":
    unittest.main()
