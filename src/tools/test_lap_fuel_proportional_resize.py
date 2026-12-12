"""Lap Timer/Fuel Time: esticar nao quebra (proporcional).

Bug da Joana: os dois quebravam ao arrastar a borda. Fonte/linhas
eram calculadas so pela altura e a largura so repartia celulas (no
Fuel o gap vertical vinha da largura e cortava linhas ao esticar na
horizontal). Agora escala uniforme do conteudo + arraste mantendo a
proporcao do desenho, como o Standings.
"""
from __future__ import annotations

import unittest
from pathlib import Path

from src.widget.base.text_fit import (
    proportional_content_rect,
    proportional_resize_size,
    row_height_for,
)

ROOT = Path(__file__).resolve().parents[2]

# Desenhos: Lap 340 x (52+44*linhas); Fuel 560 x (44+26*linhas).
LAP_DESIGNS = [(340.0, 52.0 + 44.0 * rows) for rows in range(1, 8)]
FUEL_DESIGNS = [(560.0, 44.0 + 26.0 * rows) for rows in (5, 6)]
SIZES = [
    (170, 100), (245, 150), (300, 145), (346, 292), (576, 205),
    (800, 200), (200, 800), (1200, 300), (300, 1200), (1920, 1080),
    (100, 100), (2000, 120), (120, 2000),
]


class ContentRectTests(unittest.TestCase):
    def test_aspect_preserved_and_centered_any_size(self) -> None:
        for design_w, design_h in LAP_DESIGNS + FUEL_DESIGNS:
            for width, height in SIZES:
                x, y, w, h, scale = proportional_content_rect(
                    width, height, design_w, design_h)
                self.assertAlmostEqual(w / h, design_w / design_h, places=6)
                self.assertAlmostEqual(w, design_w * scale)
                self.assertAlmostEqual(h, design_h * scale)
                self.assertLessEqual(w, width + 1e-6)
                self.assertLessEqual(h, height + 1e-6)
                self.assertAlmostEqual(x, (width - w) / 2)
                self.assertAlmostEqual(y, (height - h) / 2)

    def test_stretching_one_axis_does_not_deform(self) -> None:
        # So largura ou so altura: escala e a do eixo limitante e o
        # excedente vira margem, fonte/linhas nao esticam.
        base = proportional_content_rect(346, 277, 340, 272)
        wide = proportional_content_rect(1200, 277, 340, 272)
        tall = proportional_content_rect(346, 1200, 340, 272)
        self.assertAlmostEqual(wide[4], base[4], places=2)
        self.assertAlmostEqual(tall[4], base[4], places=2)
        both = proportional_content_rect(692, 554, 340, 272)
        self.assertAlmostEqual(both[4], base[4] * 2, places=2)


class ResizeDragTests(unittest.TestCase):
    def test_drag_each_axis_grows_both_proportionally(self) -> None:
        for design_w, design_h in LAP_DESIGNS + FUEL_DESIGNS:
            start_w, start_h = design_w, design_h
            for dx, dy in [(200, 0), (0, 200), (200, 160), (-100, 0),
                           (0, -80), (600, 10), (10, 600)]:
                w, h = proportional_resize_size(
                    start_w, start_h, dx, dy, design_w, design_h)
                self.assertAlmostEqual(
                    w / h, design_w / design_h, delta=0.02)
                if dx > 0 or dy > 0:
                    self.assertGreater(w, start_w)
                    self.assertGreater(h, start_h)

    def test_minimum_and_screen_clamps_keep_proportion(self) -> None:
        w, h = proportional_resize_size(
            340, 272, -10000, -10000, 340, 272)
        self.assertEqual((w, h), (170, 136))
        w, h = proportional_resize_size(
            560, 200, 10000, 10000, 560, 200,
            maximum_width=1920, maximum_height=1080)
        self.assertLessEqual(w, 1920)
        self.assertLessEqual(h, 1080)
        self.assertAlmostEqual(w / h, 560 / 200, delta=0.02)

    def test_deformed_saved_geometry_corrected_without_scale_jump(self):
        # Caixa salva esticada so na largura: primeiro movimento volta
        # a proporcao do desenho na mesma escala de conteudo.
        w, h = proportional_resize_size(1200, 272, 34, 0, 340, 272)
        self.assertAlmostEqual(w / h, 340 / 272, delta=0.02)
        self.assertLess(w, 500)


class RowsFitTests(unittest.TestCase):
    def test_rows_and_gaps_fit_content_height(self) -> None:
        # Replica title/gap/row_height dos dois widgets em varias
        # escalas e espacamentos: soma nunca passa da area.
        for rows in range(1, 8):
            for scale in (0.5, 0.75, 1.0, 1.5, 2.25, 3.5):
                design_h = 52.0 + 44.0 * rows
                area_h = design_h * scale - 24 * scale
                title_h = max(20, int(area_h * 0.13))
                for gap_scale in (0.25, 1.0, 3.0):
                    gap = max(2.0 * scale, area_h * 0.009) * gap_scale
                    row_h = row_height_for(
                        area_h - title_h - gap, rows, gap)
                    total = title_h + gap + rows * row_h \
                        + gap * max(0, rows - 1)
                    self.assertLessEqual(total, area_h + 1.0)
        for rows in (5, 6):
            for scale in (0.5, 1.0, 2.0, 3.5):
                design_h = 44.0 + 26.0 * rows
                area_h = design_h * scale - 24 * scale
                title_h = max(22, int(area_h * 0.16))
                for gap_scale in (0.25, 1.0, 3.0):
                    gap = max(3.0 * scale, area_h * 0.014) * gap_scale
                    row_h = row_height_for(
                        area_h - title_h - gap, rows, gap)
                    total = title_h + gap + rows * row_h \
                        + gap * max(0, rows - 1)
                    self.assertLessEqual(total, area_h + 1.0)


class SourceAuditTests(unittest.TestCase):
    def test_both_widgets_use_uniform_scale_and_proportional_drag(self):
        lap = (ROOT / "src/widget/lap_timer/lap_timer_widget.py") \
            .read_text(encoding="utf-8")
        fuel = (ROOT / "src/widget/fuel_time/fuel_time_widget.py") \
            .read_text(encoding="utf-8")
        for source in (lap, fuel):
            self.assertIn("proportional_content_rect(", source)
            self.assertIn("proportional_resize_size(", source)
            self.assertIn("_design_size", source)
            # Arraste antigo independente por eixo nao volta.
            self.assertNotIn("_start_size.width() + delta.x()", source)
            self.assertNotIn("_start_size.width()+d.x()", source)
        # Gap vertical do Fuel nunca mais calculado pela largura.
        self.assertNotIn("area.width() * 0.008", fuel)
        self.assertIn("area.height() * 0.014", fuel)


if __name__ == "__main__":
    unittest.main()
