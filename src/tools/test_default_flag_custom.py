"""Bandeira padrao personalizavel: programa, imagem propria ou globo.

Pedido da Joana: a bandeira rosa/preta que aparece sem pais pode
ser trocada por outra imagem do usuario ou desativada, ficando o
globinho terrestre no lugar, no Standings, no Relative e no
anuncio de volta mais rapida do Delta.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from src.widget.base.config_defaults import (
    DELTA_DEFAULTS,
    RELATIVE_DEFAULTS,
    STANDINGS_DEFAULTS,
    default_flag_mode,
)

ROOT = Path(__file__).resolve().parents[2]
LABELS = (
    "Bandeira padrão (sem país):",
    "Padrão do programa",
    "Imagem própria",
    "Globinho terrestre",
    "Imagem da bandeira padrão:",
    "Sem imagem escolhida: usa a padrão do programa",
    "Escolher imagem da bandeira padrão",
)


def _source(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


class DefaultFlagModeTests(unittest.TestCase):
    def test_modes(self) -> None:
        self.assertEqual(default_flag_mode({}), "program")
        self.assertEqual(
            default_flag_mode({"default_flag_mode": "globe"}), "globe"
        )
        self.assertEqual(
            default_flag_mode({"default_flag_mode": "custom"}), "custom"
        )
        self.assertEqual(
            default_flag_mode({"default_flag_mode": "lixo"}), "program"
        )
        self.assertEqual(default_flag_mode(None), "program")

    def test_legacy_custom_image_still_wins(self) -> None:
        # Config antiga sem o modo, mas com outra imagem apontada:
        # continua usando a imagem dela.
        self.assertEqual(
            default_flag_mode(
                {"default_flag_image": "C:\\Users\\x\\minha.png"}
            ),
            "custom",
        )
        self.assertEqual(
            default_flag_mode(
                {
                    "default_flag_image":
                        "images/flags/default_country.png"
                }
            ),
            "program",
        )
        # Modo explicito vence o caminho guardado.
        self.assertEqual(
            default_flag_mode(
                {
                    "default_flag_mode": "program",
                    "default_flag_image": "C:\\Users\\x\\minha.png",
                }
            ),
            "program",
        )

    def test_store_honors_mode(self) -> None:
        source = _source("src/widget/standings/standings_assets.py")
        self.assertIn('default_flag_mode(self.config) == "globe"', source)
        self.assertIn("_globe_pixmap", source)
        # Globinho vetorial na cor do texto, sem emoji azul fixo.
        self.assertNotIn("Segoe UI Emoji", source)
        self.assertIn("drawEllipse", source)
        self.assertIn("text_color", source)
        standings = _source("src/widget/standings/standings_widget.py")
        self.assertIn('text_color=colors.get("text"', standings)
        delta = _source("src/widget/delta/delta_renderer.py")
        self.assertIn("text_color=on_strip", delta)
        # Trocar modo/imagem limpa o cache da padrao.
        self.assertIn("default_flag_mode(self.config),", source)

    def test_editors_offer_the_choice(self) -> None:
        helper = _source("src/widget/base/default_flag_controls.py")
        for mode in ('"program"', '"custom"', '"globe"'):
            self.assertIn(mode, helper)
        self.assertIn('"default_flag_mode"', helper)
        self.assertIn('"default_flag_image"', helper)
        self.assertIn("getOpenFileName", helper)
        for editor in (
            "src/widget/standings/standings_editor.py",
            "src/widget/relative/relative_editor.py",
            "src/widget/delta/delta_editor.py",
        ):
            self.assertIn("add_default_flag_rows", _source(editor), editor)
        # Delta: o anuncio le a config do proprio widget.
        renderer = _source("src/widget/delta/delta_renderer.py")
        self.assertIn("self.flag_store.update_config", renderer)
        self.assertIn('"default_flag_mode": config.get', renderer)

    def test_defaults_synced(self) -> None:
        for table in (STANDINGS_DEFAULTS, RELATIVE_DEFAULTS, DELTA_DEFAULTS):
            self.assertEqual(table["default_flag_mode"], "program")
            self.assertEqual(table["default_flag_image"], "")
        for name in (
            "standings_defaults.json",
            "relative_defaults.json",
            "delta_v2_defaults.json",
        ):
            data = json.loads(
                (ROOT / "src" / "config" / name).read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(data["default_flag_mode"], "program", name)
            self.assertEqual(data["default_flag_image"], "", name)

    def test_labels_translated(self) -> None:
        for lang in ("en", "de", "es", "fr", "it", "ko", "pl", "zh_CN"):
            catalog = json.loads(
                (
                    ROOT / "src" / "i18n" / "locales" / f"{lang}.json"
                ).read_text(encoding="utf-8")
            )
            for label in LABELS:
                self.assertIn(label, catalog, f"{lang}: {label}")
                self.assertTrue(catalog[label].strip(), f"{lang}: {label}")


if __name__ == "__main__":
    unittest.main()
