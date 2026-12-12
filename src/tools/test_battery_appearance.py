"""Battery: fundo removível, contorno, setinha e editor organizado."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KEYS = {
    "background_enabled", "panel_background_enabled", "show_delta_arrow",
    "delta_arrow_position", "gauge_border_width", "gauge_corner_radius",
    "display_model", "show_section_titles",
    "gauge_show_motor_power", "gauge_show_regen_kw", "gauge_show_delta",
    "gauge_show_laps_remaining", "gauge_show_motor_temperature",
    "gauge_show_virtual_energy",
}
COLORS = {"delta_arrow_up", "delta_arrow_down", "gauge_empty",
          "gauge_border"}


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
        for group in ("Exibição", "Volta e comparação", "Energia",
                      "Motor e detalhes", "Dentro da bateria",
                      "Setinha da diferença", "Fundo e contorno",
                      "Cores da comparação e modos"):
            self.assertIn(group, editor)
        for lang in ("en", "de", "es", "fr", "it", "ko", "pl", "zh_CN"):
            locale = json.loads((ROOT / f"src/i18n/locales/{lang}.json")
                                .read_text(encoding="utf-8"))
            for label in ("Setinha da diferença", "Fundo e contorno",
                          "Posição da setinha:", "Energia",
                          "Motor e detalhes", "Títulos das seções:",
                          "Dentro da bateria",
                          "Motor dentro da bateria:",
                          "Parte vazia da bateria"):
                self.assertIn(label, locale, f"{lang} sem {label}")




class BatteryFullPanelTests(unittest.TestCase):
    def test_sections_tiers_and_full_respects_toggles(self) -> None:
        widget = (ROOT / "src/widget/battery/battery_widget.py").read_text(
            encoding="utf-8")
        editor = (ROOT / "src/widget/battery/battery_editor.py").read_text(
            encoding="utf-8")
        for marker in ('"LAP"', '"ENERGY"', '"MOTOR"',
                       'tier="primary"', 'tier="detail"',
                       "BatterySectionTitle", "_gauge_info_lines"):
            self.assertIn(marker, widget)
        # Modelo completo nao forca blocos no widget; o editor liga
        # os principais ao escolher e cada bloco desliga sozinho.
        self.assertNotIn('elif model == "full":', widget)
        self.assertIn("_set_model", editor)


if __name__ == "__main__":
    unittest.main()
