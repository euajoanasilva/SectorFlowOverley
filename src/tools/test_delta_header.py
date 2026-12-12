"""Testes puros do cabecalho do Delta em blocos (sem QtGui)."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Carrega delta_models direto do arquivo: o __init__ do pacote importa o
# editor (QtGui), indisponivel no Linux de testes puros.
import importlib.util
import sys

_spec = importlib.util.spec_from_file_location(
    "delta_models", ROOT / "src/widget/delta/delta_models.py"
)
_models = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = _models
_spec.loader.exec_module(_models)
DeltaViewData = _models.DeltaViewData
header_font_sizes = _models.header_font_sizes
format_day_time = _models.format_day_time
format_temperature_c = _models.format_temperature_c
session_type_abbreviation = _models.session_type_abbreviation
session_type_font_size = _models.session_type_font_size
session_flag_color = _models.session_flag_color
session_flag_state = _models.session_flag_state
themed_header_section_styles = _models.themed_header_section_styles
fastest_strip_segments = _models.fastest_strip_segments

sys.path.insert(0, str(ROOT))
# O __init__ do pacote flags importa o editor (QtGui); a logica de
# identificacao e pura, entao carrega sem passar pelo __init__.
import types as _types  # noqa: E402

_flags_pkg = _types.ModuleType("src.widget.flags")
_flags_pkg.__path__ = [str(ROOT / "src/widget/flags")]
sys.modules.setdefault("src.widget.flags", _flags_pkg)
from src.telemetry.models import DriverData, SessionData  # noqa: E402
from src.widget.flags.flags_logic import FlagsLogic  # noqa: E402


class HeaderFormatTests(unittest.TestCase):
    def test_temperature(self) -> None:
        self.assertEqual(format_temperature_c(20.0), "20°")
        self.assertEqual(format_temperature_c(26.4), "26°")
        self.assertEqual(format_temperature_c(-3.0), "-3°")
        self.assertEqual(format_temperature_c(None), "--°")
        self.assertEqual(format_temperature_c(0.0), "--°")

    def test_day_time(self) -> None:
        self.assertEqual(format_day_time(12 * 3600 + 4 * 60), "12:04")
        self.assertEqual(format_day_time(86400 + 3600), "01:00")
        self.assertEqual(format_day_time(None), "--:--")
        self.assertEqual(format_day_time(0.0), "--:--")

    def test_view_data_defaults_have_no_invented_values(self) -> None:
        data = DeltaViewData()
        self.assertIsNone(data.air_temp_c)
        self.assertIsNone(data.track_temp_c)
        self.assertIsNone(data.time_of_day_s)


class HeaderDefaultsTests(unittest.TestCase):
    def test_new_blocks_enabled_in_shipped_defaults(self) -> None:
        defaults = json.loads(
            (ROOT / "src/config/delta_v2_defaults.json").read_text(
                encoding="utf-8"
            )
        )
        for key in ("air_temp", "track_temp", "day_time"):
            self.assertTrue(defaults["elements"][key]["enabled"], key)
        labels = defaults["header_labels"]
        self.assertEqual(labels["air_temp"], "AIR")
        self.assertEqual(labels["track_temp"], "TRACK")
        self.assertEqual(labels["day_time"], "DAY TIME")
        # TRACK e a temperatura; o estado da pista nao repete o rotulo.
        self.assertNotEqual(labels["track_state"], labels["track_temp"])
        # Elementos existentes preservados.
        for key in ("session_time", "session_type", "track_state",
                    "split", "penalties"):
            self.assertIn(key, defaults["elements"])


class HeaderTypographyTests(unittest.TestCase):
    def test_values_larger_than_labels(self) -> None:
        label, value = header_font_sizes({})
        self.assertEqual((label, value), (10.0, 21.0))
        self.assertGreater(value, label)

    def test_old_config_value_never_smaller_than_label(self) -> None:
        label, value = header_font_sizes(
            {"header_label_size": 14, "header_value_size": 12}
        )
        self.assertGreaterEqual(value, label * 1.5)

    def test_session_type_has_no_title_or_number(self) -> None:
        # Pedido da Joana: sem titulo SESSION e so o tipo de sessao,
        # sem numero (PRACTICE, QUALIFYING, RACE).
        widget = (ROOT / "src/widget/delta/delta_widget.py").read_text(
            encoding="utf-8"
        )
        self.assertIn('1: "Practice"', widget)
        self.assertIn('5: "Qualifying"', widget)
        self.assertIn('10: "Race"', widget)
        self.assertNotIn("Practice 1", widget)
        renderer = (
            ROOT / "src/widget/delta/delta_renderer.py"
        ).read_text(encoding="utf-8")
        self.assertIn('"session_type", ""', renderer)
        self.assertNotIn('label_for("session_type", "SESSION")', renderer)

    def test_session_type_max_five_letters(self) -> None:
        # Pedido da Joana: no maximo 5 letras, sem numero.
        self.assertEqual(session_type_abbreviation("Practice"), "PRACT")
        self.assertEqual(session_type_abbreviation("Practice 1"), "PRACT")
        self.assertEqual(session_type_abbreviation("Qualifying"), "QUALI")
        self.assertEqual(session_type_abbreviation("Race"), "RACE")
        self.assertEqual(session_type_abbreviation("Warmup"), "WARMU")
        self.assertEqual(session_type_abbreviation("Test Day"), "TEST")
        self.assertEqual(session_type_abbreviation(""), "--")
        for name in ("Practice", "Qualifying", "Race", "Warmup",
                     "Something Else 2"):
            self.assertLessEqual(len(session_type_abbreviation(name)), 5)

    def test_session_type_font_larger_than_other_values(self) -> None:
        # Pedido da Joana: aumentar ainda mais a letra, maior
        # destaque como no print de referencia (RACE).
        self.assertGreaterEqual(session_type_font_size(21.0), 21.0 * 1.7)
        renderer = (
            ROOT / "src/widget/delta/delta_renderer.py"
        ).read_text(encoding="utf-8")
        self.assertIn("session_type_abbreviation(data.session_name)",
                      renderer)
        self.assertIn("session_type_font_size(value_size)", renderer)


class SessionFlagColorTests(unittest.TestCase):
    """Cor do bloco de sessao reflete a bandeira (regra da Joana)."""

    @staticmethod
    def _session(**overrides: object) -> SessionData:
        values: dict[str, object] = {
            "connected": True,
            "session": 10,
            "game_phase": 5,
            "track_length_m": 5000.0,
            "sector_flags": (0, 0, 0),
            "drivers": [
                DriverData(
                    slot_id=1, driver_name="Player",
                    vehicle_class="LMGT3", position=4, is_player=True,
                    speed_kmh=180.0, lap_distance_m=1000.0,
                ),
                DriverData(
                    slot_id=2, driver_name="Running Car",
                    vehicle_class="LMGT3", position=3,
                    speed_kmh=160.0, lap_distance_m=1200.0,
                ),
            ],
        }
        values.update(overrides)
        return SessionData(**values)

    def _state(self, session: SessionData) -> str:
        snapshot = FlagsLogic({}).update(session)
        return session_flag_state(
            bool(snapshot.yellow.active), bool(snapshot.blue.active)
        )

    def test_no_flag_is_green(self) -> None:
        self.assertEqual(self._state(self._session()), "green")
        self.assertEqual(session_flag_color("green"), "#00AA00")

    def test_yellow_active_is_yellow(self) -> None:
        # FCY oficial (fase 6), mesma identificacao do Flags.
        self.assertEqual(
            self._state(self._session(game_phase=6)), "yellow"
        )
        self.assertEqual(session_flag_color("yellow"), "#FFEA00")

    def test_official_blue_for_player_is_blue(self) -> None:
        session = self._session()
        session.drivers[0].flag = 6  # sinal oficial do jogo p/ ela
        self.assertEqual(self._state(session), "blue")
        self.assertEqual(session_flag_color("blue"), "#1E88E5")

    def test_no_invented_blue_without_official_signal(self) -> None:
        # Carro rapido atras, sem sinal oficial: nada de azul.
        session = self._session()
        session.drivers[1].speed_kmh = 290.0
        session.drivers[1].lap_distance_m = 900.0
        self.assertEqual(self._state(session), "green")

    def test_yellow_wins_over_blue(self) -> None:
        self.assertEqual(session_flag_state(True, True), "yellow")
        self.assertEqual(session_flag_state(False, True), "blue")
        self.assertEqual(session_flag_state(False, False), "green")
        self.assertEqual(session_flag_color("desconhecido"), "#00AA00")

    def test_widget_uses_flags_identification(self) -> None:
        widget = (ROOT / "src/widget/delta/delta_widget.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("FlagsLogic({})", widget)
        self.assertIn("snapshot.yellow.active", widget)
        self.assertIn("snapshot.blue.active", widget)


class HeaderThemeTests(unittest.TestCase):
    """Cabecalho segue o tema, como standings/relative."""

    def test_header_colors_mapped_to_theme_tokens(self) -> None:
        theme = (ROOT / "src/ui/theme.py").read_text(encoding="utf-8")
        for key in (
            '"header_background": "background"',
            '"header_cell_background": "panel"',
            '"header_separator": "border"',
            '"header_label": "muted"',
            '"header_value": "text"',
            '"header_accent": "accent"',
        ):
            self.assertIn(key, theme)

    def test_factory_styles_follow_theme_custom_is_kept(self) -> None:
        factory = {
            "header": {"background": "#080B10", "border": "#2A3540"},
            "header_cells": {"background": "#10151D", "border": "#2A3540"},
        }
        # Config antiga com os valores de fabrica: segue o tema.
        styles = themed_header_section_styles(
            {"section_styles": {
                "header": dict(factory["header"]),
                "header_cells": dict(factory["header_cells"]),
            }},
            {},
            background="#0B1020", panel="#16213A", border="#3A4A6A",
            factory_defaults=factory,
        )
        self.assertEqual(styles["header"]["background"], "#0B1020")
        self.assertEqual(styles["header"]["border"], "#3A4A6A")
        self.assertEqual(styles["header_cells"]["background"], "#16213A")
        # Personalizacao do editor (diferente da fabrica) fica.
        styles = themed_header_section_styles(
            {"section_styles": {
                "header": {"background": "#123456", "border": "#2A3540"},
            }},
            {"header_background": "#0B1020"},
            background="#0B1020", panel="#16213A", border="#3A4A6A",
            factory_defaults=factory,
        )
        self.assertEqual(styles["header"]["background"], "#123456")
        self.assertEqual(styles["header"]["border"], "#3A4A6A")

    def test_factory_section_colors_do_not_beat_theme(self) -> None:
        renderer = (
            ROOT / "src/widget/delta/delta_renderer.py"
        ).read_text(encoding="utf-8")
        self.assertIn("_themed_header_config", renderer)
        self.assertIn("tokens.background", renderer)
        self.assertIn("tokens.panel", renderer)
        self.assertIn("tokens.border", renderer)
        # Celula normal sem cor fixa de fabrica no desenho.
        self.assertNotIn(
            'DELTA_COLOR_DEFAULTS["header_cell_background"]', renderer
        )
        # Bloco de sessao na cor da bandeira, texto legivel sobre ela.
        self.assertIn("session_flag_color(data.flag_state)", renderer)
        self.assertIn("readable_text_color(flag_accent.name(), tokens)",
                      renderer)


class FastestPositionLayoutTests(unittest.TestCase):
    """Faixa: marca, nome, posicao/categoria, bandeira, tempo.

    Nome, posicao/categoria e tempo na MESMA fonte (tamanho normal
    do nome/tempo); apertando, o layout cede sem encolher a fonte
    da posicao/categoria.
    """

    def test_segments_in_order_without_overlap(self) -> None:
        segments = fastest_strip_segments(
            inner_width=1000.0, gap=10.0, logo_width=90.0,
            name_width=220.0, position_width=150.0,
            flag_width=48.0, time_width=170.0,
        )
        order = ("logo", "name", "position", "flag", "time")
        for prev, key in zip(order, order[1:]):
            self.assertLessEqual(
                segments[prev][0] + segments[prev][1],
                segments[key][0],
            )
        self.assertLessEqual(
            segments["time"][0] + segments["time"][1], 1000.0
        )
        # Larguras medidas na fonte comum nao encolhem sobrando espaco.
        self.assertEqual(segments["position"][1], 150.0)
        self.assertEqual(segments["time"][1], 170.0)

    def test_tight_layout_shrinks_logo_flag_and_name_not_position(self) -> None:
        segments = fastest_strip_segments(
            inner_width=560.0, gap=10.0, logo_width=90.0,
            name_width=260.0, position_width=150.0,
            flag_width=48.0, time_width=170.0,
        )
        # Posicao/categoria e tempo intactos (mesma fonte); quem
        # cedeu foi marca/bandeira/espacos e a largura do nome.
        self.assertEqual(segments["position"][1], 150.0)
        self.assertEqual(segments["time"][1], 170.0)
        self.assertLess(segments["logo"][1], 90.0)
        self.assertLess(segments["name"][1], 260.0)
        order = ("logo", "name", "position", "flag", "time")
        for prev, key in zip(order, order[1:]):
            self.assertLessEqual(
                segments[prev][0] + segments[prev][1],
                segments[key][0] + 0.001,
            )
        self.assertLessEqual(
            segments["time"][0] + segments["time"][1], 560.001
        )

    def test_same_font_for_name_position_and_time(self) -> None:
        renderer = (
            ROOT / "src/widget/delta/delta_renderer.py"
        ).read_text(encoding="utf-8")
        self.assertIn("f\"P{class_position} {class_name}\"", renderer)
        # Uma fonte comum, no tamanho normal do nome/tempo, usada
        # nos tres textos; nada de fonte menor para a posicao. O
        # ultimo degrau encolhe essa fonte comum pelo mesmo fator
        # (fastest_strip_font_factor), nunca so a da posicao.
        self.assertIn("common_size = inner.height() * 0.52", renderer)
        self.assertIn("fastest_strip_font_factor(", renderer)
        self.assertIn(
            "common_font = self._font(config, common_size, True)",
            renderer,
        )
        self.assertGreaterEqual(renderer.count("painter.setFont(common_font)"), 3)
        fastest = renderer[renderer.index("def _draw_fastest_lap("):]
        fastest = fastest[:fastest.index("def _draw_sectors(")]
        self.assertNotIn("inner.height() * 0.34", fastest)
        self.assertIn("elidedText", fastest)


if __name__ == "__main__":
    unittest.main()
