"""Regra da Joana: toda função/opção lida pelo widget é editável no
menu de editar dele.

Auditoria reversa (complementa test_group2/3_editor_audit, que cobrem
editor -> leitor): toda chave de configuração que o widget lê e que
existe nos padrões de fábrica precisa aparecer no editor do widget
(incluindo editor herdado e controles compartilhados), salvo exceções
justificadas abaixo:

- geometria/janela: position/size/scale/monitor/enabled/always_on_top/
  click_through/snap_to_edges (modo de edição e menu principal);
- rede/cache/simulação: URLs, hosts, portas, timeouts, diretórios;
- legado: chaves antigas que só derivam o valor inicial do controle
  novo (fontes separadas do Tyres, fallback de cor do Driver);
- mortas: chaves de fábrica sem nenhum leitor (não ganham controle;
  se um dia ganharem leitor, este teste cobra o controle).
"""
from __future__ import annotations

import ast
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FACTORY = json.loads(
    (ROOT / "src/config/widgets.json").read_text(encoding="utf-8")
)["defaults"]

DIRS = {
    "delta": "delta", "flags": "flags", "weather": "weather",
    "tires": "tyres", "battery": "battery", "map": "map",
    "standings": "standings", "damage": "damage",
    "fuel_time": "fuel_time", "url": "url", "relative": "relative",
    "radar": "radar", "driver_panel": "driver_panel",
    "lap_timer": "lap_timer",
}
# Editores herdados/compartilhados que também contam como controle.
EXTRA_EDITORS = {
    "relative": ["standings/standings_editor.py"],
    "standings": ["base/default_flag_controls.py"],
    "delta": ["base/default_flag_controls.py"],
}
INTERNAL = {
    "position", "size", "scale", "monitor", "enabled",
    "always_on_top", "click_through", "snap_to_edges",
    "width", "height", "x", "y",
    "cache_directory", "flag_cache_directory", "simulation_file",
    "flag_provider_url", "flag_download_timeout_seconds",
    "flag_retry_seconds", "local_api_host", "local_api_port",
    "online_event_type", "online_timeout_seconds", "raceos_base_url",
    "fuel_capacity_defaults_l",
    # Legado: derivam o inicial das fontes separadas do Tyres.
    "font_name", "font_size", "wear_font_scale",
    # Legado: fallback de rpm_blue/rpm_yellow no Driver.
    "rpm_low", "rpm_shift",
}
SNAKE = re.compile(r"^[a-z][a-z0-9_]*$")


def _literals(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }


def _flatten(data, prefix=""):
    keys = set()
    if isinstance(data, dict):
        for key, value in data.items():
            keys.add(prefix + key)
            keys |= _flatten(value, prefix + key + ".")
    return keys


class EditorControlsCoverWidgetKeysTests(unittest.TestCase):
    def test_every_read_key_has_editor_control(self) -> None:
        for widget_id, folder in DIRS.items():
            files = list((ROOT / "src/widget" / folder).glob("*.py"))
            editor_literals: set[str] = set()
            for path in files:
                if "editor" in path.name:
                    editor_literals |= _literals(path)
            for relative in EXTRA_EDITORS.get(widget_id, []):
                editor_literals |= _literals(ROOT / "src/widget" / relative)
            read: set[str] = set()
            for path in files:
                if "editor" in path.name:
                    continue
                tree = ast.parse(path.read_text(encoding="utf-8"))
                for node in ast.walk(tree):
                    if (
                        isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "get"
                        and node.args
                        and isinstance(node.args[0], ast.Constant)
                        and isinstance(node.args[0].value, str)
                    ):
                        read.add(node.args[0].value)
            factory = _flatten(FACTORY.get(widget_id, {}))
            known = {k.split(".")[0] for k in factory} | {
                k.split(".")[-1] for k in factory
            }
            candidates = {
                k for k in read if SNAKE.match(k) and k in known
            }
            missing = sorted(
                k for k in candidates
                if k not in editor_literals and k not in INTERNAL
            )
            self.assertEqual(
                missing, [],
                f"{widget_id}: chaves lidas sem controle no editor: "
                f"{missing}",
            )

    def test_tyres_fonts_are_separate_and_visible(self) -> None:
        source = (
            ROOT / "src/widget/tyres/tyres_editor.py"
        ).read_text(encoding="utf-8")
        # Aba própria das fontes separadas, sem controle antigo
        # integrado confundindo pneu e freio.
        self.assertIn('("Fontes", (self._build_fonts,))', source)
        self.assertNotIn('"Fonte base:"', source)
        self.assertNotIn('"Fonte do desgaste:"', source)
        for label in (
            "Temperatura do pneu:", "Temperatura do freio:",
        ):
            self.assertIn(label, source)


if __name__ == "__main__":
    unittest.main()
