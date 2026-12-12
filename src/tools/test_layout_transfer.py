"""Layout padrão para novos usuários: exportar, importar e primeira abertura."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.ui.layout_transfer import (  # noqa: E402
    DEFAULT_LAYOUT_FILENAMES,
    apply_layout_to_factory,
    build_layout_export,
    find_default_layout_file,
    load_default_layout,
    merge_widgets,
    parse_layout_export,
)


def _config() -> dict:
    return {
        "theme": "broadcast",
        "units": {"temperature": "F", "speed": "mph", "length": "in"},
        "theme_baseline": {"standings": {"colors": {"background": "#111"}}},
        "widgets": {
            "standings": {
                "enabled": True,
                "position": {"x": 0.01, "y": 0.02},
                "size": {"width": 0.30, "height": 0.50},
                "monitor": 1,
                "colors": {"background": "#123456"},
                "api_key": "segredo",
            },
            "url": {
                "enabled": True,
                "bind_host": "192.168.1.87",
                "port": 8776,
                "privacy_image_path": "C:\\Users\\Joana\\foto.png",
                "hide_setup_in_garage": True,
            },
            "map": {"enabled": False, "cache_directory": "data/track_maps"},
        },
    }


def _factory() -> dict:
    return {
        "version": 22,
        "theme": "alto_contraste",
        "widgets": {
            "standings": {"enabled": True, "position": {"x": 0.5, "y": 0.5}},
            "delta": {"enabled": True},
            "url": {"enabled": False, "bind_host": "0.0.0.0"},
        },
        "defaults": {
            "standings": {"enabled": True, "position": {"x": 0.5, "y": 0.5}},
        },
        "profiles": {
            "standard": {"name": "Padrão", "mode": "standard", "widgets": {}},
            "engineer": {"name": "Engenheiro", "mode": "engineer", "widgets": {}},
        },
        "active_profile": "standard",
    }


class ExportTests(unittest.TestCase):
    def test_export_carries_position_size_background_theme_units(self) -> None:
        export = build_layout_export(_config(), "Meu layout")
        standings = export["widgets"]["standings"]
        self.assertEqual(standings["position"], {"x": 0.01, "y": 0.02})
        self.assertEqual(standings["size"], {"width": 0.30, "height": 0.50})
        self.assertEqual(standings["colors"]["background"], "#123456")
        self.assertEqual(export["theme"], "broadcast")
        self.assertEqual(export["units"]["temperature"], "F")
        self.assertEqual(export["name"], "Meu layout")

    def test_export_drops_local_and_sensitive_and_disables_network(self) -> None:
        export = build_layout_export(_config())
        self.assertNotIn("api_key", export["widgets"]["standings"])
        url = export["widgets"]["url"]
        self.assertFalse(url["enabled"])
        self.assertEqual(url["bind_host"], "0.0.0.0")
        self.assertEqual(url["privacy_image_path"], "")
        self.assertTrue(url["hide_setup_in_garage"])
        # Caminho relativo do programa continua valendo no PC novo.
        self.assertEqual(
            export["widgets"]["map"]["cache_directory"], "data/track_maps"
        )

    def test_export_without_widgets_raises(self) -> None:
        with self.assertRaises(ValueError):
            build_layout_export({"widgets": {}})


class ImportParseTests(unittest.TestCase):
    def test_parse_round_trip(self) -> None:
        layout = parse_layout_export(build_layout_export(_config(), "Joana"))
        self.assertEqual(layout["name"], "Joana")
        self.assertEqual(layout["widgets"]["standings"]["monitor"], 1)
        self.assertFalse(layout["widgets"]["url"]["enabled"])

    def test_parse_accepts_saved_config_root(self) -> None:
        layout = parse_layout_export(_config())
        self.assertIn("standings", layout["widgets"])

    def test_parse_rejects_garbage(self) -> None:
        for bad in (None, [], {}, {"widgets": {}}, {"widgets": {"x": 1}}):
            with self.assertRaises(ValueError):
                parse_layout_export(bad)


class FirstRunSeedTests(unittest.TestCase):
    def test_apply_layout_to_factory(self) -> None:
        factory = _factory()
        layout = parse_layout_export(build_layout_export(_config(), "Joana"))
        config = apply_layout_to_factory(factory, layout)
        standings = config["widgets"]["standings"]
        self.assertEqual(standings["position"], {"x": 0.01, "y": 0.02})
        # Widget que o layout não tinha nasce da fábrica.
        self.assertTrue(config["widgets"]["delta"]["enabled"])
        # Defaults continuam os de fábrica (restaurar padrão).
        self.assertEqual(
            config["defaults"]["standings"]["position"], {"x": 0.5, "y": 0.5}
        )
        for profile_id in ("standard", "engineer"):
            self.assertEqual(
                config["profiles"][profile_id]["widgets"]["standings"]
                ["position"],
                {"x": 0.01, "y": 0.02},
            )
        self.assertEqual(config["active_profile"], "standard")
        self.assertEqual(config["theme"], "broadcast")
        self.assertEqual(config["units"]["speed"], "mph")
        # A fábrica original não é alterada.
        self.assertEqual(factory["widgets"]["standings"]["position"]["x"], 0.5)

    def test_merge_widgets_fills_missing_from_base(self) -> None:
        merged = merge_widgets(
            {"a": {"x": 1, "y": 2}, "b": {"z": 3}},
            {"a": {"x": 9}},
        )
        self.assertEqual(merged, {"a": {"x": 9, "y": 2}, "b": {"z": 3}})

    def test_find_and_load_default_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self.assertIsNone(find_default_layout_file([base]))
            self.assertIsNone(load_default_layout([base]))
            (base / DEFAULT_LAYOUT_FILENAMES[0]).write_text(
                json.dumps(build_layout_export(_config(), "Joana")),
                encoding="utf-8",
            )
            self.assertIsNotNone(find_default_layout_file([base]))
            layout = load_default_layout([base])
            self.assertEqual(layout["name"], "Joana")

    def test_invalid_default_file_is_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "default_profile.json").write_text(
                "isto não é json", encoding="utf-8"
            )
            self.assertIsNone(load_default_layout([base]))


class WiringTests(unittest.TestCase):
    """Menu, gerenciador e primeira abertura ligados ao módulo."""

    def _read(self, relative: str) -> str:
        return (ROOT / relative).read_text(encoding="utf-8")

    def test_menu_has_export_import_buttons(self) -> None:
        menu = self._read("src/ui/main_menu_window.py")
        self.assertIn("Exportar padrão", menu)
        self.assertIn("Importar padrão", menu)
        self.assertIn("export_layout()", menu)
        self.assertIn("import_layout(data)", menu)
        # Importar mostra o perfil novo sem apagar o anterior.
        self.assertIn("switch_profile(profile_id)", menu)

    def test_manager_import_creates_new_profile(self) -> None:
        manager = self._read("src/ui/overlay_manager.py")
        self.assertIn("def export_layout", manager)
        self.assertIn("def import_layout", manager)
        self.assertIn("profiles[profile_id] = profile", manager)

    def test_first_run_seeds_from_default_file(self) -> None:
        runner = self._read("src/tools/run_sector_flow_lmu.py")
        self.assertIn("load_default_layout", runner)
        self.assertIn("apply_layout_to_factory", runner)
        # Config existente nunca é tocada: só semeia se não existir.
        self.assertIn("if not destination.exists():", runner)

    def test_new_strings_translated_in_all_languages(self) -> None:
        for lang in ("en", "es", "fr", "de", "it", "ko", "pl", "zh_CN"):
            catalog = json.loads(
                self._read(f"src/i18n/locales/{lang}.json")
            )
            for source in (
                "Exportar padrão",
                "Importar padrão",
                "Exportar padrão para novos usuários",
                "Erro ao importar padrão",
            ):
                self.assertIn(source, catalog, f"{lang}: {source}")
                self.assertTrue(catalog[source].strip())


if __name__ == "__main__":
    unittest.main()
