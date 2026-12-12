"""Temperatura do freio: mBrakeTemp chega em Kelvin.

Prova no print da Joana (2026-12-12): HUD do jogo 88.2/87.4 C nos
dianteiros e 71.3/73.1 C nos traseiros, overlay mostrando
361/361/344/344, ou seja, o valor bruto em Kelvin como se fosse
Celsius. A conversao acontece na leitura, sem trocar a fonte; as
faixas de cor e as unidades C/K/F seguem pelo Celsius real.
"""
from __future__ import annotations

import unittest

from src.telemetry.lmu_adapter import brake_temp_celsius
from src.widget.base.units import format_temperature_c
from src.widget.tyres.tyres_logic import TyresLogic


class BrakeTempKelvinTests(unittest.TestCase):
    def test_print_values_match_game_hud(self) -> None:
        # Bruto que o overlay mostrava -> Celsius do HUD do jogo.
        self.assertAlmostEqual(brake_temp_celsius(361.35), 88.2)
        self.assertAlmostEqual(brake_temp_celsius(360.55), 87.4)
        self.assertAlmostEqual(brake_temp_celsius(344.45), 71.3)
        self.assertAlmostEqual(brake_temp_celsius(346.25), 73.1)

    def test_no_data_stays_zero(self) -> None:
        self.assertEqual(brake_temp_celsius(0.0), 0.0)
        self.assertEqual(brake_temp_celsius(None), 0.0)
        self.assertEqual(brake_temp_celsius("x"), 0.0)

    def test_units_roundtrip_from_kelvin(self) -> None:
        temp_c = brake_temp_celsius(361.35)
        self.assertEqual(
            format_temperature_c(temp_c, "C", bare_degree=True), "88°")
        self.assertEqual(format_temperature_c(temp_c, "K"), "361K")
        self.assertEqual(format_temperature_c(temp_c, "F"), "191°F")

    def test_color_bands_use_real_celsius(self) -> None:
        logic = TyresLogic({})
        # 88 C do print e frio; antes, 361 caia na faixa ideal verde.
        self.assertEqual(
            logic.brake_color(brake_temp_celsius(361.35)),
            logic.brake_color(88.2),
        )
        self.assertNotEqual(
            logic.brake_color(brake_temp_celsius(361.35)),
            logic.brake_color(361.35),
        )
        # Freio quente de verdade: 773.15 K = 500 C, faixa quente.
        self.assertEqual(
            logic.brake_color(brake_temp_celsius(773.15)),
            logic.brake_color(500.0),
        )


if __name__ == "__main__":
    unittest.main()
