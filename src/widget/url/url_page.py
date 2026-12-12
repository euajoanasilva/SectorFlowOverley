# SectorFlow is an open-source overlay application for racing simulation.
# Copyright (C) 2022-2026 SectorFlow developers
#
# This file is part of SectorFlow.
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.

"""Página índice do compartilhamento URL/OBS (pura, sem Qt).

A página usa os mesmos tokens do tema dos widgets (Alto contraste por
padrão): fundo, painel, borda, texto e destaque da base visual. A
página de cada widget continua transparente para o OBS — só o índice,
que a pessoa abre no celular/PC, ganha a linguagem do tema.
"""

from __future__ import annotations

import html
from typing import Any, Iterable, Mapping

from src.widget.base.style import resolve_tokens


def index_html(
    widget_ids: Iterable[str],
    config: Mapping[str, Any] | None = None,
    texts: Mapping[str, str] | None = None,
    labels: Mapping[str, str] | None = None,
) -> str:
    # Textos já traduzidos pelo chamador (esta página é pura, sem Qt);
    # sem eles, vale o português-fonte.
    texts = texts or {}
    # Tema global injetado pelo OverlayManager na instancia; sem
    # ele a pagina nascia sempre Alto contraste.
    cfg = config if isinstance(config, Mapping) else {}
    tokens = resolve_tokens(
        cfg, theme_id=cfg.get("_global_theme") or cfg.get("theme"))
    names = labels or {}
    # Mesma ordem alfabetica do editor, pelo nome exibido.
    from src.widget.url.network_share import sorted_widget_ids

    rows = "".join(
        f'<li><a href="/widget/{html.escape(key, quote=True)}">'
        f'{html.escape(names.get(key, key.replace("_", " ").title()))}</a></li>'
        for key in sorted_widget_ids(widget_ids, dict(names))
    )
    if not rows:
        empty = html.escape(
            texts.get("empty", "Nenhum widget foi publicado ainda.")
        )
        rows = f'<li class="hint">{empty}</li>'
    radius = int(round(tokens.border_radius))
    return (
        '<!doctype html><html lang="pt-BR"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>SectorFlow · '
        + html.escape(texts.get("sharing", "Compartilhamento"))
        + '</title>'
        f'<style>body{{font:16px "{tokens.font_family}",Arial,sans-serif;'
        f'background:{tokens.background};color:{tokens.text};'
        'max-width:720px;margin:0 auto;padding:24px;box-sizing:border-box}'
        f'h1{{font-size:28px;letter-spacing:1px;margin:0 0 4px}}'
        f'h2{{font-size:15px;letter-spacing:2px;text-transform:uppercase;'
        f'color:{tokens.accent};margin:24px 0 12px}}'
        'ul{list-style:none;margin:0;padding:0;display:grid;gap:10px}'
        f'li a{{display:block;background:{tokens.panel};'
        f'border:1px solid {tokens.border};border-radius:{radius}px;'
        f'color:{tokens.text};font-size:18px;font-weight:700;'
        'padding:14px 16px;text-decoration:none}'
        f'li a:hover,li a:focus{{border:2px solid {tokens.accent};'
        'padding:13px 15px}'
        f'.hint{{color:{tokens.muted};line-height:1.5}}</style>'
        '<h1>SectorFlow</h1><h2>'
        + html.escape(texts.get("shared", "Widgets compartilhados"))
        + '</h2><p class="hint">'
        + html.escape(
            texts.get(
                "hint",
                "Abra um dos links abaixo neste dispositivo ou use-o "
                "como fonte de navegador no OBS.",
            )
        )
        + '</p><ul>' + rows + '</ul></html>'
    )
