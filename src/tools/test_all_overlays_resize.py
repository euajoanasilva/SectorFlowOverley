"""Todos os overlays: esticar nao quebra.

Varredura pedida pela Joana apos Lap/Fuel: arrastar horizontal,
vertical e diagonal, encolher ate o minimo, fontes/itens variados.
Damage deformava o carro (eixos independentes), Radar esticava o
painel, Driver espalhava as secoes, Delta sem auto-ajuste cortava
embaixo e Battery/Tyres/Flags ignoravam o arraste vertical.
"""
from __future__ import annotations

import unittest
from pathlib import Path

from src.widget.base.text_fit import (
    proportional_content_rect,
    proportional_resize_size,
    resize_width_from_delta,
)

ROOT = Path(__file__).resolve().parents[2]

# Desenhos proporcionais: Damage, Radar, Driver, Lap, Fuel.
DESIGNS = [
    (140.0, 200.0), (240.0, 240.0), (1600.0, 650.0),
    (340.0, 272.0), (560.0, 200.0),
]
SIZES = [
    (77, 110), (110, 110), (192, 78), (800, 200), (200, 800),
    (1200, 300), (300, 1200), (1920, 1080), (2000, 120), (120, 2000),
]


class ProportionalDesignTests(unittest.TestCase):
    def test_content_never_deforms_any_size(self) -> None:
        for design_w, design_h in DESIGNS:
            for width, height in SIZES:
                x, y, w, h, scale = proportional_content_rect(
                    width, height, design_w, design_h)
                self.assertAlmostEqual(w / h, design_w / design_h, places=6)
                self.assertLessEqual(w, width + 1e-6)
                self.assertLessEqual(h, height + 1e-6)
                self.assertAlmostEqual(x, (width - w) / 2.0)
                self.assertAlmostEqual(y, (height - h) / 2.0)

    def test_drag_one_axis_grows_both(self) -> None:
        for design_w, design_h in DESIGNS:
            start_w, start_h = design_w, design_h
            for dx, dy in [(200, 0), (0, 200), (200, 200), (-50, 0),
                           (0, -50), (500, 10), (10, 500)]:
                w, h = proportional_resize_size(
                    start_w, start_h, dx, dy, design_w, design_h,
                    minimum_scale=0.1)
                self.assertAlmostEqual(
                    w / h, design_w / design_h, delta=0.02)

    def test_shrink_to_minimum_keeps_aspect(self) -> None:
        w, h = proportional_resize_size(
            140, 200, -10000, -10000, 140, 200, minimum_scale=0.55)
        self.assertEqual((w, h), (77, 110))
        w, h = proportional_resize_size(
            240, 240, -10000, 0, 240, 240, minimum_scale=110 / 240)
        self.assertEqual((w, h), (110, 110))


class WidthFromDeltaTests(unittest.TestCase):
    """Widgets cuja altura segue o conteudo (Battery/Tyres/etc)."""

    def test_vertical_drag_scales_whole_widget(self) -> None:
        # Flags 520x110: arrastar 55px para baixo = +50% de escala.
        self.assertAlmostEqual(
            resize_width_from_delta(520, 110, 0, 55), 780.0)
        self.assertAlmostEqual(
            resize_width_from_delta(520, 110, 0, -55), 260.0)

    def test_horizontal_drag_no_jump_from_ratio(self) -> None:
        # Arraste horizontal com leve deriva vertical nao salta.
        self.assertAlmostEqual(
            resize_width_from_delta(520, 110, 52, 2), 572.0)

    def test_diagonal_uses_dominant_relative_axis(self) -> None:
        self.assertAlmostEqual(
            resize_width_from_delta(400, 200, 40, 60), 520.0)
        self.assertAlmostEqual(
            resize_width_from_delta(400, 200, 120, 20), 520.0)


class SourceAuditTests(unittest.TestCase):
    """Cada widget redimensionavel usa o mecanismo proporcional."""

    def _source(self, relative: str) -> str:
        return (ROOT / relative).read_text(encoding="utf-8")

    def test_proportional_widgets(self) -> None:
        for relative in (
            "src/widget/damage/damage_widget.py",
            "src/widget/radar/radar_widget.py",
            "src/widget/driver_panel/driver_panel_widget.py",
            "src/widget/lap_timer/lap_timer_widget.py",
            "src/widget/fuel_time/fuel_time_widget.py",
        ):
            source = self._source(relative)
            self.assertIn("proportional_resize_size(", source, relative)
        for relative in (
            "src/widget/damage/damage_widget.py",
            "src/widget/radar/radar_widget.py",
            "src/widget/driver_panel/driver_panel_renderer.py",
        ):
            source = self._source(relative)
            self.assertIn("proportional_content_rect(", source, relative)

    def test_width_content_widgets(self) -> None:
        for relative in (
            "src/widget/battery/battery_widget.py",
            "src/widget/tyres/tyres_widget.py",
            "src/widget/weather/weather_widget.py",
            "src/widget/flags/flags_widget.py",
            "src/widget/delta/delta_widget.py",
        ):
            source = self._source(relative)
            self.assertIn("resize_width_from_delta(", source, relative)

    def test_delta_fits_height_without_cutting(self) -> None:
        layout = self._source("src/widget/delta/delta_layout.py")
        self.assertIn("bounds.height() < preferred", layout)
        self.assertIn("scale=width_scale", layout)
        renderer = self._source("src/widget/delta/delta_renderer.py")
        self.assertIn("scale = layout.scale", renderer)

    def test_no_independent_axis_resize_left(self) -> None:
        # Nenhum widget redimensiona largura+dx e altura+dy crus.
        for path in (ROOT / "src/widget").glob("*/*widget.py"):
            source = path.read_text(encoding="utf-8")
            self.assertNotIn(
                "self._resize_start_size.width()+delta.x()), "
                "max(self.minimumHeight()",
                source, str(path))


if __name__ == "__main__":
    unittest.main()
