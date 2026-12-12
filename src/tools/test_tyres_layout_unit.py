from __future__ import annotations

import json
import os
import re
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

from src.widget.base.style import apply_tabular_numbers
from src.widget.base.text_fit import measure_text_width
from src.widget.tyres.tyres_widget import (
    TyresWidget,
    tyres_brake_design_width,
    tyres_brake_inner_width,
    tyres_brake_temperature_models,
    tyres_font_sizes,
    tyres_main_frame_style,
    tyres_panel_margin,
    tyres_wear_font_size,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]


class TyresLayoutUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    @staticmethod
    def _default_config() -> dict:
        return json.loads(
            (PROJECT_ROOT / "src/config/tyres_defaults.json").read_text(
                encoding="utf-8"
            )
        )

    def test_default_background_is_tighter(self) -> None:
        config = self._default_config()
        self.assertEqual(config["panel_margin"], 4.0)
        self.assertEqual(tyres_panel_margin(config, 1.0), 4)
        self.assertEqual(tyres_panel_margin(config, 0.55), 2)

    def test_background_can_be_disabled(self) -> None:
        style = tyres_main_frame_style(
            {"show_background": False},
            "#111111",
            8,
            1,
            "#FFFFFF",
        )
        self.assertEqual(style, "background: transparent; border: none;")

    def test_enabled_background_keeps_color_and_border(self) -> None:
        style = tyres_main_frame_style(
            {"show_background": True},
            "#111111",
            8,
            1,
            "#FFFFFF",
        )
        self.assertIn("background-color: #111111", style)
        self.assertIn("border: 1px solid #FFFFFF", style)

    def test_wear_percentage_is_larger_than_previous_ratio(self) -> None:
        config = {"wear_font_scale": 0.95}
        current = tyres_wear_font_size(config, 20, 1.0)
        previous = round(20 * 0.78)
        self.assertEqual(current, 19)
        self.assertGreater(current, previous)
        # Acompanha a escala responsiva (antes ignorava: fonte fixa
        # ao redimensionar cortava em painel estreito).
        self.assertLess(
            tyres_wear_font_size(config, 20, 0.55),
            current,
        )
        self.assertGreater(
            tyres_wear_font_size(config, 20, 2.2),
            current,
        )

    @staticmethod
    def _measured_brake_width(
        font_name: str,
        size: int,
        text: str,
    ) -> float:
        font = QFont(font_name)
        font.setWeight(QFont.Weight(900))
        font.setPixelSize(max(1, size))
        return measure_text_width(apply_tabular_numbers(font), text)

    def test_brake_models_cover_unit_sign_and_four_digits(self) -> None:
        # Regressão do print: medir só "8888" cortava "284°" na
        # caixinha verde; unidade/sinal/quarto dígito são mais largos.
        self.assertEqual(
            tyres_brake_temperature_models({"temperature_unit": "C"}),
            ("-888°", "8888°"),
        )
        self.assertEqual(
            tyres_brake_temperature_models({"temperature_unit": "k"}),
            ("-888K", "8888K"),
        )
        self.assertEqual(
            tyres_brake_temperature_models({"temperature_unit": "F"}),
            ("-888°F", "8888°F"),
        )
        self.assertEqual(
            tyres_brake_temperature_models({"temperature_unit": "x"}),
            ("-888°", "8888°"),
        )

    def test_brake_inner_width_subtracts_padding_and_border(self) -> None:
        self.assertEqual(tyres_brake_inner_width(48, 1.0), 42)
        self.assertEqual(tyres_brake_inner_width(48, 0.35), 44)
        self.assertEqual(tyres_brake_inner_width(48, 2.2), 38)

    def test_brake_design_width_covers_measured_text(self) -> None:
        families = [self._default_config()["font_name"]]
        for family in ("DejaVu Sans", "Liberation Sans", "Arial"):
            if family in QFontDatabase.families():
                families.append(family)
        for unit in ("C", "K", "F"):
            for font_name in families:
                for font_size in (8, 14, 36):
                    with self.subTest(
                        unit=unit, font=font_name, size=font_size
                    ):
                        config = self._default_config()
                        config.update(
                            temperature_unit=unit,
                            font_name=font_name,
                            font_size=font_size,
                        )
                        size = tyres_font_sizes(config, 1.0)["brake"]
                        need = max(
                            self._measured_brake_width(
                                font_name, size, model
                            )
                            for model in tyres_brake_temperature_models(
                                config
                            )
                        )
                        design = tyres_brake_design_width(config)
                        self.assertGreaterEqual(
                            design, config["brake_base_width"]
                        )
                        self.assertGreaterEqual(
                            tyres_brake_inner_width(design, 1.0),
                            need,
                        )

    def test_brake_temperature_fits_when_resizing(self) -> None:
        for width in (230, 390, 700):
            for unit in ("C", "K", "F"):
                for font_size in (14, 36):
                    with self.subTest(
                        width=width, unit=unit, size=font_size
                    ):
                        config = self._default_config()
                        config.update(
                            temperature_unit=unit,
                            font_size=font_size,
                            internal_scale=2.2,
                            show_brake_pressure=True,
                        )
                        widget = TyresWidget("tires", config)
                        widget.resize(width, 600)
                        widget.show()
                        self.app.processEvents()
                        widget._apply_responsive_metrics()
                        self.app.processEvents()

                        match = re.search(
                            r"QLabel#BrakeTempLabel \{[^}]*"
                            r"font-size: (\d+)px",
                            widget.styleSheet(),
                        )
                        self.assertIsNotNone(match)
                        brake_size = int(match.group(1))
                        for group in widget.wheel_groups:
                            self.assertFalse(
                                group.tyre_frame.geometry().intersects(
                                    group.brake_frame.geometry()
                                )
                            )
                            for model in tyres_brake_temperature_models(
                                config
                            ):
                                group.brake_temp_label.setText(model)
                                self.app.processEvents()
                                need = self._measured_brake_width(
                                    config["font_name"],
                                    brake_size,
                                    model,
                                )
                                self.assertLessEqual(
                                    need,
                                    group.brake_temp_label.width() + 0.5,
                                )
                        widget.close()
                        widget.deleteLater()
                        self.app.processEvents()

    def test_widget_applies_compact_margin_and_transparent_background(self) -> None:
        config = self._default_config()
        config["show_background"] = False
        widget = TyresWidget("tires", config)
        widget.resize(390, 400)
        widget._apply_responsive_metrics()

        margins = widget.main_layout.contentsMargins()
        self.assertEqual(
            (margins.left(), margins.top(), margins.right(), margins.bottom()),
            (4, 4, 4, 4),
        )
        self.assertIn(
            "background: transparent; border: none;",
            widget.styleSheet(),
        )
        widget.deleteLater()

    def test_resizing_keeps_wheels_separate_and_wear_centered(self) -> None:
        for width in (230, 292, 390, 600):
            with self.subTest(width=width):
                config = self._default_config()
                config["internal_scale"] = 2.2
                widget = TyresWidget("tires", config)
                widget.resize(width, 500)
                widget.show()
                self.app.processEvents()
                widget._apply_responsive_metrics()
                self.app.processEvents()

                for group in widget.wheel_groups:
                    self.assertFalse(
                        group.tyre_frame.geometry().intersects(
                            group.brake_frame.geometry()
                        )
                    )
                    tire_center = group.tyre_frame.mapTo(
                        group,
                        QPoint(group.tyre_frame.width() // 2, 0),
                    ).x()
                    wear_center = group.wear_label.mapTo(
                        group,
                        QPoint(group.wear_label.width() // 2, 0),
                    ).x()
                    self.assertEqual(tire_center, wear_center)
                    tire_bottom = group.tyre_frame.mapTo(
                        group,
                        QPoint(0, group.tyre_frame.height()),
                    ).y()
                    wear_top = group.wear_label.mapTo(
                        group,
                        QPoint(0, 0),
                    ).y()
                    self.assertGreaterEqual(wear_top, tire_bottom)

                widget.close()


if __name__ == "__main__":
    unittest.main()
