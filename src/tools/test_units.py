"""Unidades personalizáveis: conversões exatas e onde aparecem."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from src.widget.base.units import (
    convert_length_m,
    convert_speed_kmh,
    convert_temperature_c,
    format_temperature_c,
    length_to_meters,
    normalize_length_unit,
    normalize_speed_unit,
    normalize_temperature_unit,
)

ROOT = Path(__file__).resolve().parents[2]


class ConversionTests(unittest.TestCase):
    def test_temperature_exact(self) -> None:
        self.assertEqual(convert_temperature_c(0.0, "K"), 273.15)
        self.assertEqual(convert_temperature_c(100.0, "F"), 212.0)
        self.assertEqual(convert_temperature_c(20.0, "C"), 20.0)
        self.assertAlmostEqual(convert_temperature_c(-40.0, "F"), -40.0)

    def test_temperature_format_suffixes(self) -> None:
        self.assertEqual(format_temperature_c(20.0, "C"), "20°C")
        self.assertEqual(format_temperature_c(20.0, "K"), "293K")
        self.assertEqual(format_temperature_c(20.0, "F"), "68°F")
        # Visual histórico sem letra só vale para Celsius.
        self.assertEqual(
            format_temperature_c(20.0, "C", bare_degree=True), "20°")
        self.assertEqual(
            format_temperature_c(20.0, "K", bare_degree=True), "293K")

    def test_speed_exact(self) -> None:
        self.assertAlmostEqual(convert_speed_kmh(160.9344, "mph"), 100.0)
        self.assertEqual(convert_speed_kmh(100.0, "km/h"), 100.0)

    def test_length_roundtrip(self) -> None:
        self.assertAlmostEqual(convert_length_m(0.0254, "in"), 1.0)
        self.assertAlmostEqual(
            length_to_meters(convert_length_m(15.0, "in"), "in"), 15.0)
        self.assertEqual(convert_length_m(15.0, "m"), 15.0)

    def test_invalid_falls_back(self) -> None:
        self.assertEqual(normalize_temperature_unit("x"), "C")
        self.assertEqual(normalize_speed_unit("x"), "km/h")
        self.assertEqual(normalize_length_unit("x"), "m")
        self.assertEqual(normalize_temperature_unit("k"), "K")


class WiringTests(unittest.TestCase):
    def test_editors_offer_kelvin_and_length(self) -> None:
        for rel in (
            "src/widget/tyres/tyres_editor.py",
            "src/widget/weather/weather_editor.py",
            "src/widget/delta/delta_editor.py",
            "src/widget/battery/battery_editor.py",
        ):
            self.assertIn('"K"', (ROOT / rel).read_text(), rel)
        for rel in (
            "src/widget/radar/radar_editor.py",
            "src/widget/map/map_editor.py",
        ):
            text = (ROOT / rel).read_text()
            self.assertIn('"length_unit"', text, rel)
            self.assertIn("length_to_meters", text, rel)

    def test_global_menu_and_manager(self) -> None:
        menu = (ROOT / "src/ui/main_menu_window.py").read_text()
        self.assertIn('"Unidades"', menu)
        self.assertIn("apply_units", menu)
        manager = (ROOT / "src/ui/overlay_manager.py").read_text()
        for widget_id in ("weather", "tires", "delta", "battery",
                          "driver_panel", "radar", "map"):
            self.assertIn(f'"{widget_id}"', manager)

    def test_defaults_carry_unit_keys(self) -> None:
        data = json.loads(
            (ROOT / "src/config/widgets.json").read_text())
        defaults = data["defaults"]
        for widget_id in ("delta", "battery", "weather", "tires"):
            self.assertIn("temperature_unit", defaults[widget_id])
        for widget_id in ("radar", "map"):
            self.assertIn("length_unit", defaults[widget_id])

    def test_new_labels_translated(self) -> None:
        for lang in ("de", "en", "es", "fr", "it", "ko", "pl", "zh_CN"):
            data = json.loads((ROOT / "src/i18n/locales"
                               / f"{lang}.json").read_text())
            for key in ("Velocidade:", "Comprimento:", "Polegadas",
                        "Unidade de temperatura:",
                        "Unidade de comprimento:"):
                self.assertIn(key, data, (lang, key))


if __name__ == "__main__":
    unittest.main()
