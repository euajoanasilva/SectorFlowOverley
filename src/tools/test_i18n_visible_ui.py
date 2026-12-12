from __future__ import annotations

import json
import os
import re
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import (  # noqa: E402
    QAbstractButton,
    QApplication,
    QComboBox,
    QGroupBox,
    QLabel,
    QMainWindow,
    QTabWidget,
    QWidget,
)

from src.i18n import tr  # noqa: E402
from src.i18n.translator import LANGUAGES, _load_catalog, _source_text  # noqa: E402
from src.ui.main_menu_window import MainMenuWindow  # noqa: E402
from src.widget.battery.battery_editor import BatteryEditor  # noqa: E402
from src.widget.damage.damage_editor import DamageEditor  # noqa: E402
from src.widget.delta.delta_editor import DeltaEditor  # noqa: E402
from src.widget.driver_panel.driver_panel_editor import DriverPanelEditor  # noqa: E402
from src.widget.flags.flags_editor import FlagsEditor  # noqa: E402
from src.widget.fuel_time.fuel_time_editor import FuelTimeEditor  # noqa: E402
from src.widget.lap_timer.lap_timer_editor import LapTimerEditor  # noqa: E402
from src.widget.map.map_editor import MapEditor  # noqa: E402
from src.widget.radar.radar_editor import RadarEditor  # noqa: E402
from src.widget.relative.relative_editor import RelativeEditor  # noqa: E402
from src.widget.standings.standings_editor import StandingsEditor  # noqa: E402
from src.widget.tyres.tyres_editor import TyresEditor  # noqa: E402
from src.widget.url.url_editor import UrlEditor  # noqa: E402
from src.widget.weather.weather_editor import WeatherEditor  # noqa: E402


PROJECT_ROOT = Path(__file__).resolve().parents[2]
TECHNICAL_TEXT = re.compile(
    r"^(#[0-9A-Fa-f]{6,8}|[0-9]+ (s|FPS)|[XY]:|km/h|mph|PSI|GT|RPM|C|F|gte)$"
)
# Nomes próprios/técnicos que ficam iguais em qualquer idioma.
IDENTICAL_ALLOWED = {
    "--- kPa", "--°C", "CAR --°", "OPT --°", "kPa", "kpa", "psi",
    "Bahnschrift Condensed", "SectorFlow Overley", "all_classes",
    "player_class", "inner_center", "lmu_weighted", "auto", "optimal",
    "state_of_charge", "surface_average", "surface_center",
    "rgba(10,15,23,238)", "rgba(15,15,15,240)",
    "Lap Timer:", "Telemetry:", "Tyres:", "X:", "Y:",
    "GT", "GTE:", "Hypercar:", "Innovative (IC):", "LMGT3:", "LMGT4:", "LMP2:",
    "hyper,hypercar,lmh,lmdh", "lmgt3,gt3", "lmp2", "lmp3",
    "LMP2 ELMS (P2E):", "LMP3:", "PSI", "RPM", "Split", "km/h", "mph",
}
TECHNICAL_LABELS = {"Lap Timer:", "Sector Flow Overlay - Lap Timer"}
DYNAMIC_TRANSLATION_KEYS = {
    "Atrás:",
    "Frente:",
    "VENTO",
    "DIANTEIRO {front}  |  TRASEIRO {rear}",
    "Escolher cor",
    "Escolher imagem",
    "Escolher pasta de logos",
    "Imagem do volante",
    "Imagens (*.png *.jpg *.jpeg *.bmp *.webp)",
    "Imagens (*.png *.jpg *.jpeg *.webp)",
    "Editor ainda não criado",
    "Erro ao controlar widget",
    "Erro ao criar perfil",
    "Erro ao excluir perfil",
    "Erro ao renomear perfil",
    "Excluir perfil",
    "Renomear perfil",
    "O editor de '{widget_id}' ainda não foi implementado.",
}


class VisibleUiTranslationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.config = json.loads(
            (PROJECT_ROOT / "src/config/widgets.json").read_text(encoding="utf-8")
        )

    def _visible_editor_texts(self) -> set[str]:
        editors = {
            "driver_panel": DriverPanelEditor,
            "delta": DeltaEditor,
            "flags": FlagsEditor,
            "tires": TyresEditor,
            "weather": WeatherEditor,
            "battery": BatteryEditor,
            "damage": DamageEditor,
            "relative": RelativeEditor,
            "map": MapEditor,
            "standings": StandingsEditor,
            "fuel_time": FuelTimeEditor,
            "lap_timer": LapTimerEditor,
            "url": UrlEditor,
            "radar": RadarEditor,
        }
        texts: set[str] = set(DYNAMIC_TRANSLATION_KEYS)

        def add(value: str) -> None:
            text = str(value or "").strip()
            if text and any(character.isalpha() for character in text):
                texts.add(text)

        for widget_id, editor_type in editors.items():
            editor = editor_type(
                self.config["widgets"].get(widget_id, {}),
                None,
            )
            add(editor.windowTitle())
            from PySide6.QtWidgets import QLineEdit

            for line_edit in editor.findChildren(QLineEdit):
                add(line_edit.placeholderText())
            for obj in [editor, *editor.findChildren(QWidget)]:
                add(obj.toolTip())
                if isinstance(obj, QLabel):
                    add(obj.text())
                if isinstance(obj, QAbstractButton):
                    add(obj.text())
                if isinstance(obj, QGroupBox):
                    add(obj.title())
                if isinstance(obj, QComboBox) and obj.count() <= 80:
                    # Acima disso é seletor de fonte (nomes próprios).
                    for index in range(obj.count()):
                        add(obj.itemText(index))
                if isinstance(obj, QTabWidget):
                    for index in range(obj.count()):
                        add(obj.tabText(index))
            editor.close()
            editor.deleteLater()

        return {
            _source_text(text)
            for text in texts
            if not TECHNICAL_TEXT.fullmatch(text)
            and text not in TECHNICAL_LABELS
            and text not in IDENTICAL_ALLOWED
        }

    def test_every_visible_editor_text_has_all_translations(self) -> None:
        required = self._visible_editor_texts()
        failures: list[str] = []
        for language in LANGUAGES:
            if language == "pt_BR":
                continue
            missing = sorted(required.difference(_load_catalog(language)))
            if missing:
                failures.append(f"{language}: {', '.join(missing)}")
        self.assertFalse(failures, "\n".join(failures))

    def test_release_notes_keep_all_translation_keys(self) -> None:
        config = MainMenuWindow._load_header_config()
        self.assertTrue(config["version"])
        fields = (
            "update_note_key",
            "update_note_addendum_key",
            "update_note_fix_key",
        )
        for language in LANGUAGES:
            if language == "pt_BR":
                continue
            catalog = _load_catalog(language)
            for field in fields:
                key = config[field]
                if not key:
                    continue
                self.assertIn(key, catalog, f"{language}: {key}")
                self.assertNotEqual(catalog[key], key)
                self.assertNotIn("0.0.7", catalog[key])
            # A nota exibida (texto-fonte) também precisa de tradução.
            note = config["update_note"]
            self.assertIn(note, catalog, f"{language}: update_note")
            self.assertNotEqual(catalog[note], note)

    def test_connection_status_and_community_links_are_translated(self) -> None:
        required = {
            "LMU: Ativo",
            "LMU: Desconectado",
            "Atualizações",
            "Abrir servidor do Discord",
            "Ver atualizações do SectorFlow",
        }
        failures: list[str] = []
        for language in LANGUAGES:
            if language == "pt_BR":
                continue
            catalog = _load_catalog(language)
            missing = sorted(key for key in required if key not in catalog)
            if missing:
                failures.append(f"{language}: {', '.join(missing)}")
        self.assertFalse(failures, "\n".join(failures))

    def test_footer_shows_connection_state_and_clickable_link_targets(self) -> None:
        window = MainMenuWindow.__new__(MainMenuWindow)
        QMainWindow.__init__(window)
        footer = window._build_footer()

        window.set_lmu_status(True, "— Track — 240 km/h")
        self.assertEqual(window.connection_label.text(), tr("LMU: Ativo"))
        self.assertTrue(window.connection_label.property("connected"))
        self.assertNotIn("240", window.connection_label.text())
        self.assertEqual(
            window.discord_button.toolTip(),
            tr("Abrir servidor do Discord"),
        )
        self.assertEqual(
            window.releases_button.toolTip(),
            tr("Ver atualizações do SectorFlow"),
        )
        self.assertEqual(window.releases_button.text(), tr("Atualizações"))
        self.assertEqual(window.DISCORD_URL, "https://discord.gg/A6ekfH7GBr")
        self.assertEqual(
            window.RELEASES_URL,
            "https://github.com/RomarioSantos-Oficial/SectorFlowOverley/releases",
        )
        footer_widgets = [
            footer.layout().itemAt(index).widget()
            for index in range(footer.layout().count())
            if footer.layout().itemAt(index).widget() is not None
        ]
        self.assertEqual(
            footer_widgets[:3],
            [window.connection_label, window.discord_button, window.releases_button],
        )
        self.assertEqual(footer_widgets[-1].text(), tr("F11 alterna o modo de edição"))

        window.set_lmu_status(False, "telemetria indisponível")
        self.assertEqual(window.connection_label.text(), tr("LMU: Desconectado"))
        self.assertFalse(window.connection_label.property("connected"))
        footer.deleteLater()
        window.deleteLater()


    def test_all_catalogs_have_the_same_keys(self) -> None:
        catalogs = {
            language: _load_catalog(language)
            for language in LANGUAGES
            if language != "pt_BR"
        }
        union = set().union(*(set(catalog) for catalog in catalogs.values()))
        for language, catalog in catalogs.items():
            self.assertEqual(
                sorted(union.difference(catalog)),
                [],
                f"{language} sem chaves",
            )

    def test_no_untranslated_copy_in_chinese_or_korean(self) -> None:
        # Nesses idiomas, valor igual à chave portuguesa é cópia sem
        # tradução, exceto termos técnicos/nomes próprios.
        for language in ("zh_CN", "ko"):
            catalog = _load_catalog(language)
            copies = sorted(
                key
                for key, value in catalog.items()
                if key == value and key not in IDENTICAL_ALLOWED
            )
            self.assertEqual(copies, [], language)

    def test_main_menu_visible_texts_have_all_translations(self) -> None:
        from unittest.mock import MagicMock

        from PySide6.QtGui import QAction
        from PySide6.QtWidgets import QLineEdit

        window = MainMenuWindow(MagicMock(), MagicMock())
        texts: set[str] = set()

        def add(value: str) -> None:
            text = str(value or "").strip()
            if text and any(character.isalpha() for character in text):
                texts.add(_source_text(text))

        add(window.windowTitle())
        for obj in [window, *window.findChildren(QWidget)]:
            add(obj.toolTip())
            if isinstance(obj, QLabel):
                add(obj.text())
            if isinstance(obj, QAbstractButton):
                add(obj.text())
            if isinstance(obj, QGroupBox):
                add(obj.title())
            if isinstance(obj, QLineEdit):
                add(obj.placeholderText())
            if isinstance(obj, QComboBox) and obj.count() <= 80:
                if obj.property("_sf_i18n_skip"):
                    continue
                for index in range(obj.count()):
                    add(obj.itemText(index))
            if isinstance(obj, QTabWidget):
                for index in range(obj.count()):
                    add(obj.tabText(index))
        for action in window.findChildren(QAction):
            add(action.text())
        window.close()
        window.deleteLater()

        required = {
            text
            for text in texts
            if not TECHNICAL_TEXT.fullmatch(text)
            and text not in TECHNICAL_LABELS
            and not text.startswith("Versão ")
            and text not in {"Discord", "Broadcast", "Streamer", "SectorFlow Dark", "FPS:", "Preset:", "Lap Timer"}
        }
        failures = []
        for language in LANGUAGES:
            if language == "pt_BR":
                continue
            missing = sorted(required.difference(_load_catalog(language)))
            if missing:
                failures.append(f"{language}: {', '.join(missing)}")
        self.assertFalse(failures, "\n".join(failures))

    def test_language_switch_retranslates_open_editor_and_dynamic_text(self) -> None:
        from PySide6.QtWidgets import QComboBox as _Combo

        from src.i18n.translator import RuntimeTranslator, set_app_language

        editor = WeatherEditor(self.config["widgets"].get("weather", {}), None)
        translator = RuntimeTranslator()
        try:
            set_app_language("en")
            translator.translate_tree(editor)
            labels_en = {
                obj.text() for obj in editor.findChildren(QLabel) if obj.text()
            }
            self.assertIn("Weather backdrop:", labels_en)
            set_app_language("de")
            translator.translate_tree(editor)
            labels_de = {
                obj.text() for obj in editor.findChildren(QLabel) if obj.text()
            }
            self.assertIn("Wetter-Hintergrundbild:", labels_de)
            self.assertNotIn("Pano de fundo do clima:", labels_de)

            # Texto dinâmico trocado pelo código não volta à fonte antiga.
            label = QLabel("LMU: Desconectado")
            translator.translate_tree(label)
            self.assertEqual(label.text(), tr("LMU: Desconectado"))
            label.setText(tr("LMU: Ativo"))
            translator.translate_tree(label)
            self.assertEqual(label.text(), tr("LMU: Ativo"))

            # Combo marcado como skip (perfil/idioma) não é traduzido.
            combo = _Combo()
            combo.setProperty("_sf_i18n_skip", True)
            combo.addItem("Idioma:")
            translator.translate_tree(combo)
            self.assertEqual(combo.itemText(0), "Idioma:")
        finally:
            set_app_language("pt_BR")
            editor.close()
            editor.deleteLater()


if __name__ == "__main__":
    unittest.main()
