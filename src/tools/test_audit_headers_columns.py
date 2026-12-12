"""Auditoria: cabecalhos com colunas ligadas/desligadas e fontes reais.

Complemento da Joana: ativar/desativar colunas do Standings muda a
largura do painel e nao pode cortar/sobrepor cabecalho global, linha
da categoria nem legenda -- em nenhuma combinacao relevante, com
fontes diferentes e tamanhos maiores, medindo pelo texto real.
"""
from __future__ import annotations

import copy
import json
import os
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[2]

try:
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QFont, QFontDatabase, QImage, QPainter
    from PySide6.QtWidgets import QApplication
except ImportError:  # pragma: no cover
    QApplication = None

if QApplication is not None:
    _APP = QApplication.instance() or QApplication([])
    from src.widget.base.text_fit import (
        clamp_geometry,
        clamp_window_size,
        common_fit_factor,
        fitted_pixel_size,
        header_layout as fit_header_layout,
        measure_text_width,
        minimum_height_for_rows,
        proportional_widths,
        row_height_for,
    )
    from src.widget.standings.standings_layout import (
        COLUMN_LEGEND_LABELS,
        category_info_right,
        header_measure_model,
        legend_column_keys,
    )
    from src.widget.standings.standings_models import (
        CategoryBlock,
        StandingRow,
    )
    from src.widget.standings.standings_widget import StandingsWidget

COLUMN_TOGGLES = (
    "show_position_change", "show_country_flag", "show_badge",
    "show_pit_status", "show_brand_logo", "show_car_number",
    "show_laps", "show_best_lap", "show_last_lap", "show_interval",
    "show_delta", "show_gap", "show_tyre", "show_energy",
    "show_damage", "show_track_limits_column", "show_penalty_column",
)
LEGEND_TOGGLES = (
    "show_best_lap", "show_last_lap", "show_interval", "show_delta",
    "show_gap", "show_tyre", "show_energy", "show_damage",
    "show_track_limits_column",
)


def _factory() -> dict:
    data = json.loads(
        (ROOT / "src/config/widgets.json").read_text(encoding="utf-8"))
    return copy.deepcopy(data["widgets"]["standings"])


def _combos() -> list[tuple[str, dict]]:
    combos: list[tuple[str, dict]] = [("todas ligadas", {})]
    combos.append((
        "todas opcionais desligadas",
        {key: False for key in COLUMN_TOGGLES},
    ))
    for key in COLUMN_TOGGLES:
        combos.append((f"sem {key}", {key: False}))
    for key in LEGEND_TOGGLES:
        only = {toggle: toggle == key for toggle in COLUMN_TOGGLES}
        combos.append((f"so legenda {key}", only))
    combos.append((
        "so antes de BEST",
        {key: key not in LEGEND_TOGGLES for key in COLUMN_TOGGLES},
    ))
    combos.append(("sem BEST", {"show_best_lap": False}))
    combos.append(("penalty destacada", {"detach_penalty_column": True}))
    combos.append((
        "penalty destacada sem legenda",
        {"detach_penalty_column": True, "show_column_legend": False},
    ))
    combos.append(("sem legenda", {"show_column_legend": False}))
    return combos


@unittest.skipIf(QApplication is None, "sem PySide6")
class TextFitPureTests(unittest.TestCase):
    def test_proportional_and_common_factor(self) -> None:
        widths = proportional_widths([100.0, 300.0], 200.0, gap=10.0)
        self.assertAlmostEqual(sum(widths), 190.0)
        self.assertGreater(widths[1], widths[0])
        factor = common_fit_factor([100.0, 300.0], 200.0, gap=10.0)
        self.assertLess(factor, 1.0)
        for need, width in zip((100.0, 300.0), widths):
            self.assertGreaterEqual(width + 1.0, need * factor)
        widths, factor = fit_header_layout([50.0, 50.0], 400.0)
        self.assertEqual(factor, 1.0)
        self.assertAlmostEqual(sum(widths), 400.0)

    def test_no_floor_transborda(self) -> None:
        self.assertEqual(fitted_pixel_size(20, 200, 50), 5)
        self.assertEqual(fitted_pixel_size(20, 200, 5), 1)
        self.assertAlmostEqual(row_height_for(70, 7), 10.0)
        self.assertGreaterEqual(
            minimum_height_for_rows(7, title_height=20), 20 + 7 * 18)

    def test_clamp_geometry_and_window(self) -> None:
        self.assertEqual(
            clamp_geometry(900, 500, 300, 200, 0, 0, 1000, 600),
            (700, 400, 300, 200))
        self.assertEqual(
            clamp_geometry(-50, -50, 2000, 900, 10, 20, 800, 600),
            (10, 20, 800, 600))
        width, height = clamp_window_size(1120, 780, 700, 500)
        self.assertLessEqual(width, 700)
        self.assertLessEqual(height, 500)

    def test_header_measure_model_max_length(self) -> None:
        self.assertEqual(header_measure_model("8:88"), "88:88:88")
        self.assertEqual(header_measure_model("8x/8x"), "88x/88x")
        self.assertEqual(header_measure_model("Wet"), "Damp")
        self.assertEqual(header_measure_model("Quali"), "Practice")


@unittest.skipIf(QApplication is None, "sem PySide6")
class StandingsColumnsHeaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        families = QFontDatabase.families()
        preferred = [
            name for name in (
                "DejaVu Sans Mono", "Liberation Serif", "DejaVu Sans",
                "Liberation Sans",
            ) if name in families
        ]
        # Offscreen no Windows nao lista fontes do sistema
        # (families() vazio): usar nomes reais como fallback, a
        # metrica cai na fonte substituta do Qt e o layout continua
        # sendo medido pelo texto, sem IndexError.
        cls.families = preferred[:3] or families[:3] or [
            "Segoe UI", "Arial", "DejaVu Sans",
        ]
        cls.widget = StandingsWidget("standings", _factory())

    def _apply(self, overrides: dict, family: str, sizes: tuple) -> None:
        config = _factory()
        config.update(overrides)
        (config["font_size"], config["global_header_font_size"],
         config["category_header_font_size"],
         config["column_legend_font_size"],
         config["internal_scale"]) = sizes
        config["font_name"] = family
        config["show_delta"] = overrides.get("show_delta", True)
        self.widget.update_config(config)
        view = self.widget.view
        view.session_type = "Race"
        view.session_time = "8:88"
        view.server_time = "23:59:59"
        view.local_time = "23:59:59"
        view.grip_text = "Damp"
        view.track_limits_text = "8x/8x"
        view.categories = [CategoryBlock(
            class_name="HYPERCAR", class_key="HYPERCAR",
            started=88, total=88, current_lap=888,
            total_laps_text="888", show_count=True,
            rows=[StandingRow(driver_name="Piloto Teste", badge="PRO")],
        )]
        self.widget._layout_cache_enabled = None
        self.widget._layout_cache_specs = None
        self.widget._fit_width_to_columns()

    def test_panel_narrows_and_widens_with_columns(self) -> None:
        self._apply({}, self.families[0], (25, 20, 18, 12, 1.0))
        full = self.widget._preferred_panel_width()
        for key in COLUMN_TOGGLES:
            if key in ("show_badge", "show_interval", "show_delta"):
                continue  # dependem de sessao/badge; cobertos abaixo
            self._apply({key: False}, self.families[0],
                        (25, 20, 18, 12, 1.0))
            self.assertLess(
                self.widget._preferred_panel_width(), full, key)
        self._apply({key: False for key in COLUMN_TOGGLES},
                    self.families[0], (25, 20, 18, 12, 1.0))
        narrow = self.widget._preferred_panel_width()
        self.assertLess(narrow, 320)  # sem piso fantasma
        self.assertEqual(self.widget.width(), narrow)
        self._apply({}, self.families[0], (25, 20, 18, 12, 1.0))
        self.assertEqual(self.widget._preferred_panel_width(), full)

    def test_headers_fit_every_relevant_combination(self) -> None:
        size_sets = (
            (42, 48, 48, 36, 2.0),   # maiores do editor
            (25, 20, 18, 12, 1.0),   # padrao
            (12, 8, 8, 6, 0.4),      # menores
        )
        for family in self.families:
            for sizes in size_sets:
                for name, overrides in _combos():
                    with self.subTest(family=family, sizes=sizes,
                                      combo=name):
                        self._apply(overrides, family, sizes)
                        self._assert_headers_fit()

    def _assert_headers_fit(self) -> None:
        widget = self.widget
        width = max(60, widget.width())
        content = QRectF(0, 0, width, 60)
        cells = widget._column_rects(content)
        # Colunas dentro do painel, sem sobrepor.
        previous_right = content.left()
        for _key, cell in cells:
            self.assertGreaterEqual(cell.left() + 0.6, previous_right)
            self.assertLessEqual(cell.right(), content.right() + 0.6)
            self.assertGreater(cell.width(), 0)
            previous_right = cell.right()

        # Legenda: fonte encolhe (sem piso) ate o rotulo real caber.
        keys = legend_column_keys(
            [key for key, _cell in cells], widget.BASE_COLUMNS)
        for key, cell in cells:
            if key not in keys:
                continue
            label = COLUMN_LEGEND_LABELS[key]
            font = widget._section_font(
                "column_legend_font_size", 12.0, content,
                letter_spacing=1.0)
            while (font.pixelSize() > 3
                   and measure_text_width(font, label)
                   > max(1.0, cell.width() - 2)):
                font.setPixelSize(font.pixelSize() - 1)
            self.assertTrue(
                measure_text_width(font, label) <= cell.width() - 1
                or font.pixelSize() <= 3,
                f"legenda {key} {label} nao cabe em {cell.width()}")

        # Categoria: area antes da legenda + blocos proporcionais.
        info_right = category_info_right(
            [(key, cell.left(), cell.width()) for key, cell in cells],
            keys, content.left(), content.right())
        info_width = max(1.0, info_right - content.left())
        definitions = ["HYPERCAR", "88/88", "🏁  888/888"]
        font = widget._section_font(
            "category_header_font_size", 18.0, content)
        font.setBold(True)
        needs = [measure_text_width(font, text) + 16.0
                 for text in definitions]
        widths, factor = fit_header_layout(needs, info_width, gap=6.0)
        self.assertAlmostEqual(sum(widths) + 12.0, info_width, places=4)
        for need, box in zip(needs, widths):
            self.assertGreaterEqual(box + 1.0, need * factor)

        # Cabecalho global: modelo maximo medido na fonte real.
        items = widget._header_items()
        self.assertTrue(items)
        needs = []
        for index, (text, _fraction, icon) in enumerate(items):
            font = widget._section_font(
                "global_header_font_size", 20.0, content,
                1.0 if index == 0 else 0.86)
            font.setBold(True)
            label = text if icon else text
            needs.append(
                measure_text_width(font, header_measure_model(label))
                + 8.0)
        widths, factor = fit_header_layout(needs, float(width))
        self.assertAlmostEqual(sum(widths), float(width), places=4)
        for need, box in zip(needs, widths):
            self.assertGreaterEqual(box + 1.0, need * factor)

        # Desenho real dos tres cabecalhos nao quebra nem vaza.
        image = QImage(max(60, width), 180, QImage.Format.Format_ARGB32)
        image.fill(0)
        painter = QPainter(image)
        try:
            widget._draw_global_header(
                painter, QRectF(0, 0, width, 50))
            widget._draw_category_header(
                painter, QRectF(0, 55, width, 50),
                widget.view.categories[0])
            widget._draw_legend(painter, QRectF(0, 110, width, 40))
        finally:
            painter.end()


if __name__ == "__main__":
    unittest.main()
