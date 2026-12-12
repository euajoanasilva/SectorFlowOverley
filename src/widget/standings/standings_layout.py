# SectorFlow is an open-source overlay application for racing simulation.
# Copyright (C) 2022-2026 SectorFlow developers
#
# This file is part of SectorFlow.
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.

"""Lógica pura de largura das colunas do Standings/Relative (sem Qt).

Semântica das larguras (editor -> desenho):

- Coluna com largura manual gravada pelo editor (``fixed=True``) tem
  largura real de célula igual ao valor configurado, multiplicado pela
  escala do widget. Ela nunca absorve sobra nem vira espaçamento: quem
  acompanha o texto/altura da linha são as colunas automáticas, e a
  largura do painel é a soma das colunas (ver ``preferred_panel_width``).
- Com largura de sobra (painel arrastado mais largo que a soma), o
  excedente vai para o nome do piloto somente se ele não for manual;
  com nome manual, as colunas automáticas dividem a sobra
  proporcionalmente e as manuais ficam exatas.
- Faltando largura (tela menor que a soma ou painel arrastado mais
  estreito), as colunas encolhem por prioridade: primeiro o nome do
  piloto (que trunca com reticências no desenho), depois as colunas de
  imagem (bandeira, badge, marca, pneu). Colunas numéricas (posição,
  tempos, gaps, energia...) nunca ficam abaixo da largura medida do
  conteúdo — número cortado é pior que nome truncado.
- Se nem os mínimos couberem (painel extremamente compacto), todas as
  colunas e a fonte encolhem proporcionalmente pelo mesmo fator
  (``layout_factor``), sem recorte independente de nenhuma célula.

A largura do painel é calculada pelo conteúdo das colunas visíveis
(soma das preferidas; mínimo = soma dos mínimos), não um número fixo
nem uma fração da tela independente das colunas.
"""

from __future__ import annotations

import math
from typing import Mapping, Sequence

# (chave, largura preferida, largura mínima[, manual]) na escala 1.0.
# ``manual`` (4º item, opcional) marca a largura gravada pelo editor:
# célula desenhada com exatamente esse valor vezes a escala.
ColumnSpec = tuple[str, float, float, bool]

# Ordem de encolhimento: menor número cede espaço primeiro. Colunas fora
# da tabela são numéricas e só encolhem no modo proporcional (fator).
def column_alignment(key: str) -> str:
    """Alinhamento horizontal da celula/cabecalho de uma coluna.

    Regra do standings: o nome do piloto fica justificado a esquerda da
    celula dele; todo o resto (gap, tempos, voltas, combustivel/energia,
    dano, penalidades, status, posicao, numero...) fica centralizado no
    meio da respectiva celula, inclusive os tracos de "sem dado"
    ("--", "--:--.---"). Vale para as linhas e para os cabecalhos.
    """
    return "left" if str(key) == "driver" else "center"


LEGEND_START_COLUMN = "best"
# Coluna STS (penalty/info) existe e e desenhada, mas nunca recebe
# legenda: Joana pediu remover so a legenda dela, nao a coluna.
NO_LEGEND_COLUMNS = frozenset({"penalty"})

COLUMN_LEGEND_LABELS: dict[str, str] = {
    "position": "P",
    "change": "+/-",
    "flag": "PAÍS",
    "badge": "BADGE",
    "driver": "PILOTO",
    "pit": "PIT",
    "brand": "MAR",
    "number": "#",
    "laps": "VLT",
    "best": "BEST",
    "last": "LAST",
    "interval": "INT",
    "delta": "DELTA",
    "gap": "GAP",
    "tyre": "TYR",
    "energy": "VE/FUEL",
    "damage": "DMG",
    "track_limits": "PEN",
}


def legend_column_keys(
    visible_keys: Sequence[str],
    base_columns: Sequence[tuple[str, float]],
    *,
    category_line: bool = True,
) -> tuple[str, ...]:
    """Colunas que recebem legenda, na ordem desenhada.

    Na linha da categoria do Standings a legenda comeca em BEST e
    segue ate o fim: posicao, +/-, piloto, pit, marca, numero e
    voltas ficam sem legenda nessa linha, ocupadas pelo nome da
    categoria, pela quantidade de carros e pelas voltas previstas.
    A coluna STS/penalty continua existindo e desenhada, mas nunca
    recebe legenda (nem STS nem INFO), na linha da categoria ou na
    legenda avulsa do Relative.
    """
    visible = [str(key) for key in visible_keys if str(key) not in NO_LEGEND_COLUMNS]
    if not category_line:
        return tuple(visible)
    order = [str(key) for key, _width in base_columns]
    try:
        start = order.index(LEGEND_START_COLUMN)
    except ValueError:
        return ()
    allowed = set(order[start:]) - NO_LEGEND_COLUMNS
    return tuple(key for key in visible if key in allowed)


_EMPTY_BADGE_VALUES = frozenset({"", "none", "null", "undefined", "-"})


def badge_column_enabled(
    editor_enabled: bool, badge_values: Sequence[object]
) -> bool:
    """Coluna de badge so existe com badge de verdade na sessao.

    As badges vem do REST local/identidade online para ``row.badge``;
    sessao sem acesso a esse dado deixa todas vazias. Nesse caso a
    coluna desativa sozinha (sem coluna vazia ocupando largura) e
    volta quando alguma badge aparecer. Editor desligado vence
    sempre, mesmo com badges na sessao.
    """
    if not editor_enabled:
        return False
    return any(
        str(value or "").strip().casefold() not in _EMPTY_BADGE_VALUES
        for value in badge_values
    )


def category_info_right(
    cells: Sequence[tuple[str, float, float]],
    legend_keys: Sequence[str],
    rect_left: float,
    rect_right: float,
) -> float:
    """Borda direita da area categoria/contagem/voltas na linha.

    ``cells`` e ``(chave, x, largura)`` das colunas ja alocadas. A
    informacao da categoria ocupa tudo antes da primeira coluna com
    legenda (BEST, ou a proxima visivel), para as legendas cairem
    exatamente sobre as suas colunas. Sem legenda, ocupa a linha toda.
    """
    wanted = set(legend_keys)
    for key, x, _width in cells:
        if str(key) in wanted:
            return max(float(rect_left), min(float(rect_right), float(x)))
    return float(rect_right)


SHRINK_PRIORITY: dict[str, int] = {
    "driver": 0,
    "brand": 1,
    "badge": 1,
    "flag": 1,
    "tyre": 1,
}


def _clean_specs(specs: Sequence[Sequence]) -> list[ColumnSpec]:
    cleaned: list[ColumnSpec] = []
    for spec in specs:
        key, preferred, minimum = spec[0], spec[1], spec[2]
        fixed = bool(spec[3]) if len(spec) > 3 else False
        preferred = max(1.0, float(preferred))
        minimum = max(1.0, min(preferred, float(minimum)))
        cleaned.append((str(key), preferred, minimum, fixed))
    return cleaned


def column_specs(
    base_columns: Sequence[tuple[str, float]],
    configured_widths: Mapping[str, float] | None,
    measured_widths: Mapping[str, float],
    *,
    flexible_columns: Sequence[str],
    flexible_minimums: Mapping[str, float],
    enabled: Mapping[str, bool] | None = None,
    exclude: Sequence[str] = (),
) -> list[ColumnSpec]:
    """Specs das colunas visíveis a partir da config do editor.

    Coluna flexível com valor em ``column_widths`` é manual: a largura
    preferida é o valor gravado (px na escala 1.0 do widget) e ela é
    marcada ``fixed`` para o desenho respeitar esse valor exato.
    Coluna flexível sem valor usa o padrão da base (não manual).
    Coluna automática (numérica) usa a largura medida do texto e da
    altura da linha, ignorando qualquer valor gravado para ela.
    Valores já salvos em configs antigas valem como px da coluna.
    """
    configured = configured_widths or {}
    flexible = set(flexible_columns)
    excluded = set(exclude)
    specs: list[ColumnSpec] = []
    for key, default_width in base_columns:
        if key in excluded:
            continue
        if enabled is not None and not enabled.get(key, True):
            continue
        if key in flexible:
            manual = key in configured
            try:
                preferred = float(configured.get(key, default_width))
            except (TypeError, ValueError):
                preferred = float(default_width)
                manual = False
            preferred = max(24.0, preferred)
            minimum = min(
                preferred, float(flexible_minimums.get(key, 24.0))
            )
            specs.append((key, preferred, minimum, manual))
        else:
            preferred = max(
                24.0,
                float(measured_widths.get(key, default_width)),
            )
            specs.append((key, preferred, preferred, False))
    return specs


def allocate_column_widths(
    specs: Sequence[ColumnSpec],
    usable_width: float,
) -> tuple[list[float], float]:
    """Larguras finais das colunas e fator proporcional da fonte.

    ``specs`` e ``usable_width`` já estão na mesma escala (o widget
    multiplica as larguras pela escala interna antes de chamar).
    Retorna ``(larguras, fator)``: fator 1.0 quando os mínimos couberam
    (fonte no tamanho configurado); abaixo de 1.0, a fonte deve ser
    multiplicada pelo fator para acompanhar as colunas.
    """
    columns = _clean_specs(specs)
    if not columns:
        return [], 1.0
    usable = max(1.0, float(usable_width))
    preferred_total = sum(preferred for _k, preferred, _m, _f in columns)
    minimum_total = sum(minimum for _k, _p, minimum, _f in columns)

    if usable >= preferred_total:
        widths = [preferred for _k, preferred, _m, _f in columns]
        extra = usable - preferred_total
        if extra > 0.0:
            driver_index = next(
                (i for i, (key, _p, _m, _f) in enumerate(columns)
                 if key == "driver"),
                None,
            )
            if driver_index is not None and not columns[driver_index][3]:
                # Nome automático: a sobra alonga o nome (comportamento
                # histórico quando nenhuma largura manual foi gravada).
                widths[driver_index] += extra
            else:
                # Nome manual é exato e nunca absorve sobra (era o bug:
                # alterar a largura só mudava o espaço ao redor do
                # nome). A sobra vai para as colunas automáticas,
                # proporcional ao que cada uma pede; as manuais ficam
                # com o valor configurado e a soma fecha no painel.
                automatic = [
                    i for i, (_k, _p, _m, fixed) in enumerate(columns)
                    if not fixed
                ]
                if automatic:
                    total = sum(widths[i] for i in automatic)
                    for index in automatic:
                        widths[index] += extra * widths[index] / total
                else:
                    widths[driver_index if driver_index is not None
                           else len(columns) - 1] += extra
        return widths, 1.0

    if usable < minimum_total:
        factor = usable / minimum_total
        return [minimum * factor for _k, _p, minimum, _f in columns], factor

    widths = [preferred for _k, preferred, _m, _f in columns]
    shrink_needed = preferred_total - usable
    # Cede por prioridade: nome inteiro até o mínimo antes de tocar nas
    # imagens; numéricas (sem prioridade) nunca cedem neste ramo. Isto
    # só acontece com painel mais estreito que a soma das colunas
    # (tela menor ou arraste); no layout normal o painel acompanha a
    # soma e toda largura manual é desenhada exata.
    tiers = sorted({SHRINK_PRIORITY[key] for key, _p, _m, _f in columns
                    if key in SHRINK_PRIORITY})
    for tier in tiers:
        if shrink_needed <= 0.0:
            break
        indexes = [
            i for i, (key, _p, _m, _f) in enumerate(columns)
            if SHRINK_PRIORITY.get(key) == tier
        ]
        capacities = [widths[i] - columns[i][2] for i in indexes]
        capacity_total = sum(capacities)
        if capacity_total <= 0.0:
            continue
        taken = min(shrink_needed, capacity_total)
        for index, capacity in zip(indexes, capacities):
            widths[index] -= taken * capacity / capacity_total
        shrink_needed -= taken
    if shrink_needed > 0.0:
        # Sem capacidade nas colunas flexíveis (configuração incomum):
        # cai no proporcional para nunca estourar a largura disponível.
        factor = usable / sum(widths)
        return [width * factor for width in widths], factor
    return widths, 1.0


def minimum_content_width(specs: Sequence[ColumnSpec]) -> float:
    """Soma dos mínimos: menor largura sem cortar nenhum dado."""
    return sum(minimum for _k, _p, minimum, _f in _clean_specs(specs))


def preferred_content_width(specs: Sequence[ColumnSpec]) -> float:
    """Soma das larguras preferidas (layout completo, nome inteiro)."""
    return sum(preferred for _k, preferred, _m, _f in _clean_specs(specs))


def preferred_panel_width(
    specs: Sequence[ColumnSpec],
    *,
    scale: float = 1.0,
    margin: float = 0.0,
    reserve: float = 0.0,
) -> int:
    """Largura do painel que desenha cada coluna na largura pedida.

    É a soma das colunas (manuais exatas + automáticas medidas) na
    escala do widget, mais margens dos dois lados, a reserva externa
    de avisos e a borda. O painel acompanha esta largura em qualquer
    resolução/escala; fração de tela salva não pode comprimi-la, senão
    a largura manual volta a virar só espaçamento.
    """
    factor = max(0.05, float(scale)) if math.isfinite(float(scale)) else 1.0
    content = preferred_content_width(specs) * factor
    total = content + 2.0 * max(0.0, float(margin)) + max(0.0, float(reserve)) + 2.0
    return round(total)


def minimum_panel_width(
    specs: Sequence[ColumnSpec],
    *,
    scale: float = 1.0,
    margin: float = 0.0,
    reserve: float = 0.0,
    floor: float = 320.0,
) -> int:
    """Largura mínima do painel calculada pelo conteúdo visível.

    ``margin`` é a margem de um lado (já escalada); ``reserve`` é a
    coluna externa de avisos (popup de penalidade), quando presente.
    """
    factor = max(0.05, float(scale)) if math.isfinite(float(scale)) else 1.0
    content = minimum_content_width(specs) * factor
    total = content + 2.0 * max(0.0, float(margin)) + max(0.0, float(reserve)) + 2.0
    return max(int(floor), round(total))


def resize_scale(
    target_width: float,
    reference_width: float,
    *,
    internal_scale: float = 1.0,
    minimum_scale: float = 0.22,
    maximum_scale: float = 2.25,
) -> tuple[float, float]:
    """Fator de arraste e escala efetiva do conteúdo.

    Arrastar o widget para ``target_width`` escala tudo junto (fonte,
    altura das linhas, colunas, ícones): a referência é a largura do
    painel na escala interna configurada (soma das colunas), e o
    fator é ``target_width / reference_width``. A escala efetiva é
    ``internal_scale * fator`` limitada a
    ``[minimum_scale, maximum_scale]``; nos limites o conteúdo para
    de acompanhar e o layout absorve a diferença (sobra nas
    automáticas, nome truncando antes dos números no déficit), sem
    cortar dados. Largura manual do editor é px na escala de
    referência: desenhada como ``valor * escala_efetiva``.
    """
    internal = max(0.05, float(internal_scale)) \
        if math.isfinite(float(internal_scale)) else 1.0
    minimum = max(0.05, float(minimum_scale))
    maximum = max(minimum, float(maximum_scale))
    reference = float(reference_width)
    target = float(target_width)
    if not (math.isfinite(reference) and reference > 0.0
            and math.isfinite(target) and target > 0.0):
        factor = 1.0
    else:
        factor = target / reference
    effective = max(minimum, min(maximum, internal * factor))
    # Fator devolvido já limitado, para o chamador guardar um estado
    # coerente com a escala realmente desenhada.
    return effective / internal, effective


def scaled_dimension(value: float, effective_scale: float) -> float:
    """Dimensão de referência (fonte/linha/coluna) na escala efetiva."""
    return float(value) * max(0.05, float(effective_scale))


def proportional_widths(
    needs: Sequence[float],
    available: float,
    *,
    gap: float = 0.0,
) -> list[float]:
    """Divide ``available`` proporcionalmente à largura que cada bloco pede.

    Usado no cabeçalho de classe (classe/contagem/volta): blocos iguais
    cortavam o nome da classe em painel estreito e desperdiçavam espaço
    nos demais. Proporcional à necessidade, nenhum bloco sobrepõe o
    vizinho e a fonte uniforme é reduzida pelo chamador até caber.
    """
    values = [max(1.0, float(need)) for need in needs]
    if not values:
        return []
    usable = max(float(len(values)), float(available) - gap * (len(values) - 1))
    total = sum(values)
    widths = [usable * value / total for value in values]
    # Ajuste de arredondamento: a soma fecha exatamente no disponível.
    widths[-1] += usable - sum(widths)
    return widths


def header_layout(
    needs: Sequence[float],
    available: float,
) -> tuple[list[float], float]:
    """Larguras das células do cabeçalho global e fator da fonte/ícone.

    As necessidades são medidas pelo chamador (texto + ícone + respiro
    na fonte configurada). A largura é dividida proporcionalmente a
    essa necessidade — nunca por frações fixas, que davam espaço
    demais ao tipo de sessão e de menos aos relógios/estado da pista
    quando colunas eram desligadas (painel mais estreito) ou um item
    do cabeçalho era ativado. Se a soma medida não couber, o fator
    devolvido encolhe fonte, ícone e respiro de todos os itens pelo
    mesmo tanto, então nenhum item é elidido nem sobrepõe o vizinho
    em qualquer combinação de colunas/opções e escala.
    """
    values = [max(1.0, float(need)) for need in needs]
    if not values:
        return [], 1.0
    usable = max(float(len(values)), float(available))
    total = sum(values)
    factor = min(1.0, usable / total) if total > 0.0 else 1.0
    return proportional_widths(values, usable), factor


import re as _re

_TIME_LIKE = _re.compile(r"^\d{1,2}:\d{2}(:\d{2})?$")
_LIMITS_LIKE = _re.compile(r"^\d+\s*x\s*/\s*\d+\s*x$", _re.IGNORECASE)


def header_measure_model(label: str) -> str:
    """Modelo estável de medição do cabeçalho, no comprimento máximo.

    Medir só o texto atual fazia a célula nascer estreita e cortar
    quando o valor crescia: relógio de sessão ``8:88`` virando
    ``88:88:88`` numa corrida longa, limites ``8x/8x`` virando
    ``88x/88x``. O modelo reserva o maior comprimento que aquele
    item pode atingir, com dígitos trocados por 8 (o mais largo na
    maioria das fontes) para os blocos não oscilarem a cada segundo.
    """
    text = str(label or "").strip()
    if text in {"Dry", "Damp", "Wet"}:
        return "Damp"
    if text in {"Quali", "Race", "Practice", "Session"}:
        return "Practice"
    if _LIMITS_LIKE.match(text):
        return "88x/88x"
    if _TIME_LIKE.match(text):
        return "88:88:88"
    return _re.sub(r"\d", "8", text)
