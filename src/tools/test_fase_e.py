"""Fase E (final): bandeira padrao, menu fixo e celula da categoria.

Testes puros (sem Qt): a imagem padrao embutida e um PNG valido com
transparencia e sem deformacao de proporcao, o store cai para ela
quando o pais nao e identificado ou a bandeira nao baixou (standings,
relative e delta compartilham o mesmo store), o cabecalho e o rodape
do menu ficam fora da rolagem e o fundo da celula do nome da
categoria usa a cor padronizada da categoria (a mesma do mapa) com
texto legivel por contraste em todas as categorias.
"""
from __future__ import annotations

import hashlib
import importlib.util
import struct
import unittest
from pathlib import Path

from src.widget.base.classes import CLASS_DEFINITIONS, canonical_class
from src.widget.base.config_defaults import MAP_CLASS_COLOR_DEFAULTS
from src.widget.base.style import (
    category_cell_fill_bounds,
    category_cell_needs_shadow,
    category_cell_text_color,
    contrast_ratio,
)

ROOT = Path(__file__).resolve().parents[2]


def _load_default_flag_module():
    # O pacote standings importa Qt no __init__; o modulo da imagem e
    # puro e carrega pelo caminho, como nos outros testes puros.
    spec = importlib.util.spec_from_file_location(
        "default_flag_image_pure",
        ROOT / "src" / "widget" / "standings" / "default_flag_image.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _source(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


class DefaultFlagImageTests(unittest.TestCase):
    def test_embedded_png_is_full_image_black_background(self) -> None:
        # Pedido da Joana: imagem COMPLETA com fundo preto original,
        # sem recorte e sem transparencia, igual na volta rapida.
        data = _load_default_flag_module().default_flag_png_bytes()
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        width, height = struct.unpack(">II", data[16:24])
        self.assertEqual((width, height), (512, 384))
        # Proporcao original 1152x864 (4:3) preservada, sem deformar.
        self.assertAlmostEqual(width / height, 1152 / 864, places=2)
        # IHDR color type 2 = RGB, sem canal alfa/transparencia.
        self.assertEqual(data[25], 2)
        self.assertNotIn(b"tRNS", data)

    def test_fastest_lap_brand_cell_black_background(self) -> None:
        source = _source("src/widget/delta/delta_renderer.py")
        self.assertIn('painter.fillRect(logo_rect, QColor("#000000"))', source)

    def test_asset_file_matches_embedded_when_present(self) -> None:
        # O PNG canonico fica em images/flags/; o push_files so aceita
        # UTF-8, entao ele pode nao estar no repositorio ainda. Quando
        # esta em disco, tem de ser exatamente a copia embutida.
        asset = ROOT / "images" / "flags" / "default_country.png"
        if not asset.is_file():
            self.skipTest("PNG ainda nao commitado (binario no push_files)")
        embedded = _load_default_flag_module().default_flag_png_bytes()
        self.assertEqual(
            hashlib.sha256(asset.read_bytes()).hexdigest(),
            hashlib.sha256(embedded).hexdigest(),
        )

    def test_store_falls_back_to_default_flag(self) -> None:
        source = _source("src/widget/standings/standings_assets.py")
        # Pais nao identificado -> padrao, nao globo/emoji.
        self.assertIn("return self._default_pixmap(width, height, text_color)", source)
        # Download falhou -> padrao ate a proxima tentativa.
        self.assertIn("_failed_until.get(iso", source)
        # Arquivo em disco primeiro, copia embutida depois.
        self.assertIn("images/flags/default_country.png", source)
        self.assertIn("default_flag_png_bytes", source)
        # use_flag_images desligado preserva o emoji (config do usuario).
        self.assertIn(
            'config_bool(self.config.get("use_flag_images", True), True)',
            source,
        )
        # Sem deformar: escala mantendo a proporcao.
        self.assertIn("KeepAspectRatio", source)

    def test_all_country_flag_surfaces_share_the_store(self) -> None:
        # Standings desenha a celula da bandeira pelo store; Relative
        # herda do Standings; o anuncio de volta mais rapida do Delta
        # usa o mesmo CountryFlagStore. Driver/flags nao mostram
        # bandeira de pais.
        standings = _source("src/widget/standings/standings_widget.py")
        self.assertIn("self.flags.pixmap(", standings)
        relative = _source("src/widget/relative/relative_widget.py")
        self.assertIn("class RelativeWidget(StandingsWidget)", relative)
        delta = _source("src/widget/delta/delta_renderer.py")
        self.assertIn("self.flag_store.pixmap(", delta)
        # Delta centraliza sem esticar (antes deformava p/ o retangulo).
        self.assertNotIn("drawPixmap(flag_rect.toRect(), flag)", delta)
        self.assertIn("painter.drawPixmap(fitted, flag", delta)


class MenuFixedHeaderFooterTests(unittest.TestCase):
    def test_header_and_footer_outside_scroll(self) -> None:
        source = _source("src/ui/main_menu_window.py")
        self.assertEqual(source.count("QScrollArea()"), 1)
        self.assertNotIn(
            "page_layout.addWidget(self._build_header())", source
        )
        self.assertNotIn(
            "page_layout.addWidget(self._build_footer())", source
        )
        order = [
            source.index("root.addWidget(self._menu_header, 0)"),
            source.index("root.addWidget(page_scroll, 1)"),
            source.index("root.addWidget(self._menu_footer, 0)"),
        ]
        self.assertEqual(order, sorted(order))
        # So o miolo rola: grupos e abas dentro da pagina da rolagem.
        self.assertIn(
            "page_layout.addWidget(self._build_toolbar())", source
        )
        self.assertIn("page_layout.addWidget(self.content_tabs)", source)


class CategoryCellColorTests(unittest.TestCase):
    def test_every_category_color_matches_map_and_is_legible(self) -> None:
        for key, _name, _keywords, color in CLASS_DEFINITIONS:
            with self.subTest(category=key):
                # Cor padronizada: a mesma do mapa.
                self.assertEqual(
                    color.upper(),
                    MAP_CLASS_COLOR_DEFAULTS[key].upper(),
                )
                # canonical_class (fonte do category.color) concorda.
                self.assertEqual(
                    canonical_class(key, {})[2].upper(), color.upper()
                )
                # Letras sempre brancas (pedido da Joana: LMGT3 nao
                # cai para preto); cor clara ganha sombra discreta.
                text = category_cell_text_color(color, "#F4F6F8")
                self.assertEqual(text, "#FFFFFF", (key, color))
                self.assertEqual(
                    category_cell_needs_shadow(color),
                    contrast_ratio("#FFFFFF", color) < 4.5,
                    (key, color),
                )

    def test_lmgt3_white_text_with_shadow(self) -> None:
        self.assertEqual(
            category_cell_text_color("#058B12", "#F4F6F8"), "#FFFFFF"
        )
        self.assertTrue(category_cell_needs_shadow("#058B12"))
        # LMP2 ja era branco legivel, sem sombra.
        self.assertFalse(category_cell_needs_shadow("#1265A8"))

    def test_unknown_and_custom_colors_keep_white_text(self) -> None:
        _key, _name, color = canonical_class("UNKNOWN", {})
        self.assertEqual(
            category_cell_text_color(color, "#F4F6F8"), "#FFFFFF"
        )
        for custom in ("#FFD400", "#111111", "#EEEEEE", "#7CFC00"):
            self.assertEqual(
                category_cell_text_color(custom, "#F4F6F8"),
                "#FFFFFF",
                custom,
            )
        self.assertEqual(
            category_cell_text_color("invalida", "#F4F6F8"), "#FFFFFF"
        )
        self.assertFalse(category_cell_needs_shadow("invalida"))

    def test_category_color_fills_whole_cell(self) -> None:
        # 100% do fundo: altura total do cabecalho e largura ate a
        # celula seguinte, absorvendo o espacamento (sem faixa sem
        # cor embaixo nem margem ao redor).
        x, y, width, height = category_cell_fill_bounds(
            cell_left=10.0,
            cell_width=120.0,
            gap=6.0,
            header_top=20.0,
            header_height=42.0,
        )
        self.assertEqual((x, y, width, height), (10.0, 20.0, 126.0, 42.0))

    def test_only_category_cell_background_changes(self) -> None:
        source = _source("src/widget/standings/standings_widget.py")
        header = source[
            source.index("def _draw_category_header"):
            source.index("def _humanize_total_calc")
        ]
        # Fundo da celula da categoria na cor da categoria...
        self.assertIn("category_cell_text_color(", header)
        self.assertIn("category_cell_fill_bounds(", header)
        self.assertIn("category_cell_needs_shadow(", header)
        # ...e o resto do cabecalho intacto: fundo geral, separador,
        # contagem com icone e linha inferior na cor da categoria.
        self.assertIn("category_header_background", header)
        self.assertIn("header_separator", header)
        self.assertIn("piloto.png", header)
        self.assertIn(
            "painter.drawLine(rect.bottomLeft(), rect.bottomRight())",
            header,
        )


if __name__ == "__main__":
    unittest.main()
