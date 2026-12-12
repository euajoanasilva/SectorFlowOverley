"""Fontes separadas do Tyres: cada texto com família/tamanho próprios.

Regressão do pedido da Joana: aumentar todas as fontes de uma vez
deixava o freio pequeno e os outros textos diferentes. Agora
temperatura do pneu, temperatura do freio, desgaste, pressão e os
demais textos ajustam sozinhos no editor, sem quebrar ao esticar
nem com valores de 3-4 dígitos em C/K/F.
"""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication

from src.widget.tyres.tyres_widget import (
    TYRES_FONT_ELEMENTS,
    TyresWidget,
    tyres_brake_design_width,
    tyres_brake_inner_width,
    tyres_brake_temperature_models,
    tyres_font_name,
    tyres_font_sizes,
    tyres_tyre_design_width,
    tyres_tyre_temperature_models,
    _tyres_measured_width,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]

LABELS = (
    "Fontes e tamanhos separados",
    "Em cada linha: fonte à esquerda e tamanho em px à "
    "direita. Temperatura do pneu e desgaste ajustam "
    "separados.",
    "Temperatura do pneu:",
    "Temperatura do freio:",
    "Desgaste (porcentagem):",
    "Pressão:",
    "Superfície L/C/R:",
    "Posição da roda:",
    "Detalhes (carcaça/ótima/extra):",
    "Pressão do freio:",
    "Composto:",
    "Avisos e status:",
)


def _defaults() -> dict:
    return json.loads(
        (PROJECT_ROOT / "src/config/tyres_defaults.json").read_text(
            encoding="utf-8"
        )
    )


class SeparateFontSizeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_legacy_config_keeps_same_sizes(self) -> None:
        sizes = tyres_font_sizes(
            {"font_size": 14, "wear_font_scale": 1.265}, 1.0
        )
        self.assertEqual(sizes["tyre_temp"], 18)
        self.assertEqual(sizes["brake_temp"], 10)
        self.assertEqual(sizes["wear"], 18)
        self.assertEqual(sizes["pressure"], 8)
        self.assertEqual(sizes["surface"], 8)
        self.assertEqual(sizes["compound"], 18)
        # Perfil antigo com wear_font_scale menor continua menor.
        profile = tyres_font_sizes(
            {"font_size": 14, "wear_font_scale": 0.95}, 1.0
        )
        self.assertEqual(profile["wear"], 13)
        self.assertEqual(profile["brake_temp"], 10)

    def test_each_element_adjusts_alone(self) -> None:
        base = tyres_font_sizes({}, 1.0)
        for element in TYRES_FONT_ELEMENTS:
            sizes = tyres_font_sizes({f"{element}_font_size": 30}, 1.0)
            self.assertEqual(sizes[element], 30, element)
            for other in TYRES_FONT_ELEMENTS:
                if other != element:
                    self.assertEqual(
                        sizes[other], base[other], (element, other)
                    )
        # Escala do painel multiplica o tamanho próprio.
        self.assertEqual(
            tyres_font_sizes({"brake_temp_font_size": 20}, 1.5)[
                "brake_temp"
            ],
            30,
        )

    def test_wear_control_does_not_move_tyre_temperature(self) -> None:
        # Regressão do print da Joana: "Fonte do desgaste" 0,850
        # mudava a temperatura do pneu e não o desgaste, porque a
        # temperatura derivava do tamanho do desgaste. Com os
        # controles próprios, cada um mexe só no seu elemento,
        # inclusive partindo da configuração antiga com escala.
        legacy = {"font_size": 35, "wear_font_scale": 0.850}
        before = tyres_font_sizes(legacy, 1.0)
        wear_changed = tyres_font_sizes(
            {**legacy, "wear_font_size": 30}, 1.0
        )
        self.assertEqual(wear_changed["wear"], 30)
        self.assertEqual(
            wear_changed["tyre_temp"], before["tyre_temp"]
        )
        tyre_changed = tyres_font_sizes(
            {**legacy, "tyre_temp_font_size": 30}, 1.0
        )
        self.assertEqual(tyre_changed["tyre_temp"], 30)
        self.assertEqual(tyre_changed["wear"], before["wear"])

    def test_font_family_fallback_and_own(self) -> None:
        config = {"font_name": "Arial", "brake_temp_font_name": "Verdana"}
        self.assertEqual(tyres_font_name(config, "brake_temp"), "Verdana")
        self.assertEqual(tyres_font_name(config, "tyre_temp"), "Arial")
        self.assertEqual(tyres_font_name({}, "wear"), "Segoe UI")

    def test_defaults_carry_separate_keys(self) -> None:
        defaults = _defaults()
        derived = tyres_font_sizes(
            {"font_size": 14, "wear_font_scale": 1.265}, 1.0
        )
        for element in TYRES_FONT_ELEMENTS:
            self.assertEqual(
                defaults[f"{element}_font_size"], derived[element], element
            )
            self.assertEqual(
                defaults[f"{element}_font_name"], "Segoe UI", element
            )
        widgets = json.loads(
            (PROJECT_ROOT / "src/config/widgets.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(defaults, widgets["defaults"]["tires"])

    def test_brake_box_widens_with_own_font(self) -> None:
        for unit in ("C", "K", "F"):
            small = tyres_brake_design_width(
                {"temperature_unit": unit, "brake_temp_font_size": 10}
            )
            big_config = {
                "temperature_unit": unit,
                "brake_temp_font_size": 28,
            }
            big = tyres_brake_design_width(big_config)
            self.assertGreater(big, small, unit)
            inner = tyres_brake_inner_width(big, 1.0)
            for model in tyres_brake_temperature_models(big_config):
                need = _tyres_measured_width(
                    tyres_font_name(big_config, "brake_temp"),
                    28,
                    model,
                    900,
                )
                self.assertLessEqual(need, inner, (unit, model))

    def test_tyre_box_widens_with_tyre_and_wear_font(self) -> None:
        # Regressão: largura fixa espremia a fonte de volta e
        # aumentar temperatura do pneu/desgaste no editor não
        # mudava nada na tela.
        for unit in ("C", "K", "F"):
            small = tyres_tyre_design_width(
                {"temperature_unit": unit}
            )
            for key in ("tyre_temp_font_size", "wear_font_size"):
                config = {"temperature_unit": unit, key: 34}
                big = tyres_tyre_design_width(config)
                self.assertGreater(big, small, (unit, key))
                element = key.removesuffix("_font_size")
                models = (
                    tyres_tyre_temperature_models(config)
                    if element == "tyre_temp" else ("100%",)
                )
                for model in models:
                    need = _tyres_measured_width(
                        tyres_font_name(config, element),
                        34, model, 900,
                    )
                    self.assertLessEqual(need + 10.0, big, (unit, key))

    def test_editor_has_separate_controls(self) -> None:
        source = (
            PROJECT_ROOT / "src/widget/tyres/tyres_editor.py"
        ).read_text(encoding="utf-8")
        for label in LABELS:
            if label.startswith("Em cada linha"):
                # Dica montada por concatenação no editor.
                self.assertIn("Em cada linha: fonte à esquerda", source)
                continue
            self.assertIn(label, source)
        # Aba Fontes logo após Geral, para ser achada.
        self.assertLess(
            source.index('("Fontes",'),
            source.index('("Temperaturas",'),
        )
        self.assertIn('f"{current}_font_name"', source)
        self.assertIn('f"{current}_font_size"', source)
        # O controle único antigo saiu do editor.
        self.assertNotIn('"wear_font_scale",', source)
        self.assertNotIn('"Fonte base:"', source)

    def test_labels_translated(self) -> None:
        supplement = json.loads(
            (
                PROJECT_ROOT / "src/i18n/locales/ui_supplement.json"
            ).read_text(encoding="utf-8")
        )
        for language, catalog in supplement.items():
            for label in LABELS:
                self.assertIn(label, catalog, (language, label))

    def test_widget_stylesheet_uses_separate_fonts(self) -> None:
        families = QFontDatabase.families()
        if len(families) < 2:
            self.skipTest("sem famílias de fonte no ambiente")
        config = _defaults()
        config.update(
            {
                "tyre_temp_font_name": families[0],
                "tyre_temp_font_size": 22,
                "brake_temp_font_name": families[1],
                "brake_temp_font_size": 26,
                "wear_font_size": 12,
                "pressure_font_size": 16,
            }
        )
        widget = TyresWidget("tires", config)
        try:
            for width in (300, 520, 900):
                widget.resize(width, 420)
                widget._apply_responsive_metrics()
                sheet = widget.styleSheet()
                self.assertIn(f'font-family: "{families[1]}"', sheet)
                # Freio maior que o pneu, como a Joana pediu poder.
                self.assertIn("QLabel#BrakeTempLabel", sheet)
        finally:
            widget.close()


if __name__ == "__main__":
    unittest.main()
