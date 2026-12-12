from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load(name: str, relative: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_layout = _load(
    "standings_layout_header", "src/widget/standings/standings_layout.py"
)
header_layout = _layout.header_layout


class StandingsHeaderLayoutTests(unittest.TestCase):
    # Necessidades medidas (texto + ícone + respiro) dos 7 itens do
    # print da Joana: Quali, 02:28, relógio do jogo, relógio do PC,
    # estado da pista, limites e split.
    NEEDS = [62.0, 96.0, 96.0, 96.0, 82.0, 118.0, 72.0]

    def test_widths_follow_measured_need_not_fixed_fractions(self) -> None:
        widths, factor = header_layout(self.NEEDS, 900.0)

        self.assertEqual(factor, 1.0)
        self.assertAlmostEqual(sum(widths), 900.0)
        # Relógios recebem mais que o tipo de sessão, ao contrário das
        # frações fixas que cortavam "11:15" para "11:...".
        self.assertGreater(widths[2], widths[0])
        self.assertGreater(widths[4], widths[0])
        for need, width in zip(self.NEEDS, widths):
            self.assertGreaterEqual(width, need)

    def test_narrow_panel_shrinks_everything_instead_of_eliding(self) -> None:
        # Desligar colunas estreita o painel: a soma medida não cabe e
        # o fator encolhe fonte/ícone/respiro de todos pelo mesmo
        # tanto, sem nenhum item cortado ou sobreposto.
        widths, factor = header_layout(self.NEEDS, 520.0)

        self.assertLess(factor, 1.0)
        self.assertAlmostEqual(sum(widths), 520.0)
        for need, width in zip(self.NEEDS, widths):
            self.assertGreaterEqual(width + 1.0, need * factor)

    def test_activating_an_item_repartitions_without_cutting(self) -> None:
        without_split, factor_without = header_layout(self.NEEDS[:-1], 560.0)
        with_split, factor_with = header_layout(self.NEEDS, 560.0)

        self.assertEqual(len(without_split), 6)
        self.assertEqual(len(with_split), 7)
        self.assertLess(factor_with, factor_without)
        for needs, widths, factor in (
            (self.NEEDS[:-1], without_split, factor_without),
            (self.NEEDS, with_split, factor_with),
        ):
            self.assertAlmostEqual(sum(widths), 560.0)
            for need, width in zip(needs, widths):
                self.assertGreaterEqual(width + 1.0, need * factor)

    def test_any_scale_keeps_proportions(self) -> None:
        for scale in (0.4, 0.75, 1.0, 1.5, 2.25):
            with self.subTest(scale=scale):
                needs = [need * scale for need in self.NEEDS]
                widths, factor = header_layout(needs, 640.0 * scale)
                self.assertAlmostEqual(sum(widths), 640.0 * scale)
                for need, width in zip(needs, widths):
                    self.assertGreaterEqual(width + 1.0, need * factor)

    def test_empty_and_extreme_widths(self) -> None:
        self.assertEqual(header_layout([], 640.0), ([], 1.0))
        widths, factor = header_layout(self.NEEDS, 320.0)
        self.assertAlmostEqual(sum(widths), 320.0)
        self.assertGreater(factor, 0.0)
        for need, width in zip(self.NEEDS, widths):
            self.assertGreaterEqual(width + 1.0, need * factor)


if __name__ == "__main__":
    unittest.main()
