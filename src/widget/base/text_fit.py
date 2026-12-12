"""Medição e ajuste de texto/layout compartilhados (lógica pura + Qt).

Padrão da auditoria de cabeçalhos: fonte diferente (família, tamanho ou
negrito) quebrava cabeçalhos que repartiam a largura por frações ou
pesos fixos e encolhiam cada célula com piso (ex.: 7px) até transbordar.
Aqui a necessidade de cada item é medida no texto real, na fonte real
escolhida; a largura é repartida proporcionalmente a essa necessidade
e, se a soma não couber, um único fator comum encolhe fonte, ícone e
respiro de todos os itens pelo mesmo tanto — nenhum item é elidido nem
sobrepõe o vizinho.

As funções de matemática não importam Qt (testáveis sem interface); as
de medição importam PySide6 dentro da função.
"""
from __future__ import annotations

import math
from typing import Sequence


def _finite(value: float, fallback: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return fallback
    return number if math.isfinite(number) else fallback


def proportional_widths(
    needs: Sequence[float],
    available: float,
    *,
    gap: float = 0.0,
) -> list[float]:
    """Divide ``available`` proporcionalmente à necessidade medida."""
    values = [max(1.0, _finite(need, 1.0)) for need in needs]
    if not values:
        return []
    usable = max(
        float(len(values)),
        _finite(available) - max(0.0, _finite(gap)) * (len(values) - 1),
    )
    total = sum(values)
    widths = [usable * value / total for value in values]
    widths[-1] += usable - sum(widths)
    return widths


def common_fit_factor(
    needs: Sequence[float],
    available: float,
    *,
    gap: float = 0.0,
) -> float:
    """Fator comum (<= 1) para a soma das necessidades caber."""
    values = [max(0.0, _finite(need)) for need in needs]
    if not values:
        return 1.0
    usable = _finite(available) - max(0.0, _finite(gap)) * (
        len(values) - 1
    )
    total = sum(values)
    if total <= 0.0:
        return 1.0
    if usable <= 0.0:
        return 0.0
    return min(1.0, usable / total)


def header_layout(
    needs: Sequence[float],
    available: float,
    *,
    gap: float = 0.0,
) -> tuple[list[float], float]:
    """Larguras proporcionais + fator comum de encolhimento.

    Mesmo contrato do cabeçalho global do Standings: necessidades
    medidas pelo chamador (texto + ícone + respiro na fonte real).
    """
    values = [max(1.0, _finite(need, 1.0)) for need in needs]
    if not values:
        return [], 1.0
    usable = max(
        float(len(values)),
        _finite(available) - max(0.0, _finite(gap)) * (len(values) - 1),
    )
    factor = common_fit_factor(values, usable)
    return proportional_widths(values, usable), factor


def fitted_pixel_size(
    base_size: float,
    measured_width: float,
    available_width: float,
    *,
    measured_height: float = 0.0,
    available_height: float = 0.0,
) -> int:
    """Maior tamanho inteiro <= base cujo texto medido cabe.

    Sem piso arbitrário: um piso de 7px fazia o texto transbordar da
    célula em painel estreito/fonte larga. Se nem 1px couber (largura
    extrema), devolve 1 e o recorte da célula é a última garantia.
    """
    base = max(1.0, _finite(base_size, 1.0))
    factor = 1.0
    width = _finite(measured_width)
    if width > 0.0:
        factor = min(factor, max(0.0, _finite(available_width)) / width)
    height = _finite(measured_height)
    if height > 0.0 and _finite(available_height) > 0.0:
        factor = min(factor, _finite(available_height) / height)
    if factor >= 1.0:
        return max(1, int(base))
    return max(1, int(base * factor))


def proportional_content_rect(
    width: float,
    height: float,
    design_width: float,
    design_height: float,
) -> tuple[float, float, float, float, float]:
    """Retângulo de conteúdo com escala uniforme, centrado.

    Widgets de linhas fixas (Lap Timer/Fuel Time) desenhavam fonte e
    linhas só pela altura e largura só repartindo células: esticar um
    eixo só deformava (texto pequeno em caixa alta/larga, respiros
    gigantes e, no Fuel, gap vertical calculado pela largura cortava
    linhas). Aqui um único fator ``min(w/design_w, h/design_h)``
    escala tudo junto, como o Standings; o excedente de um eixo vira
    margem simétrica, nunca deformação. Devolve (x, y, w, h, escala).
    """
    dw = max(1.0, _finite(design_width, 1.0))
    dh = max(1.0, _finite(design_height, 1.0))
    w = max(1.0, _finite(width, 1.0))
    h = max(1.0, _finite(height, 1.0))
    scale = min(w / dw, h / dh)
    content_w = dw * scale
    content_h = dh * scale
    return (
        (w - content_w) / 2.0,
        (h - content_h) / 2.0,
        content_w,
        content_h,
        scale,
    )


def proportional_resize_size(
    start_width: float,
    start_height: float,
    delta_x: float,
    delta_y: float,
    design_width: float,
    design_height: float,
    *,
    minimum_scale: float = 0.5,
    maximum_width: float = 0.0,
    maximum_height: float = 0.0,
) -> tuple[int, int]:
    """Tamanho ao arrastar a borda, mantendo a proporção do desenho.

    O eixo arrastado que mais muda a escala manda (esticar só na
    horizontal ou só na vertical cresce os dois eixos juntos, sem
    deformar); a escala parte da escala de conteúdo atual, então uma
    geometria salva deformada é corrigida para a proporção certa já
    no primeiro movimento, sem salto de escala.
    """
    dw = max(1.0, _finite(design_width, 1.0))
    dh = max(1.0, _finite(design_height, 1.0))
    start_scale = min(
        max(1.0, _finite(start_width, dw)) / dw,
        max(1.0, _finite(start_height, dh)) / dh,
    )
    move_x = _finite(delta_x) / dw
    move_y = _finite(delta_y) / dh
    move = move_x if abs(move_x) >= abs(move_y) else move_y
    scale = start_scale + move
    scale = max(max(0.05, _finite(minimum_scale, 0.5)), scale)
    if maximum_width > 0:
        scale = min(scale, _finite(maximum_width) / dw)
    if maximum_height > 0:
        scale = min(scale, _finite(maximum_height) / dh)
    scale = max(0.05, scale)
    return max(1, round(dw * scale)), max(1, round(dh * scale))


def resize_width_from_delta(
    start_width: float,
    start_height: float,
    delta_x: float,
    delta_y: float,
) -> float:
    """Largura ao arrastar widgets cuja altura segue o conteudo.

    O eixo que mais muda a escala (relativo ao tamanho inicial) manda:
    esticar so na vertical tambem cresce o widget inteiro, sem o salto
    de multiplicar pixels verticais pela razao largura/altura quando o
    arraste e predominantemente horizontal (e vice-versa).
    """
    sw = max(1.0, _finite(start_width, 1.0))
    sh = max(1.0, _finite(start_height, 1.0))
    move_x = _finite(delta_x) / sw
    move_y = _finite(delta_y) / sh
    move = move_x if abs(move_x) >= abs(move_y) else move_y
    return sw * (1.0 + move)


def row_height_for(
    available_height: float,
    row_count: int,
    gap: float = 0.0,
) -> float:
    """Altura de linha que sempre cabe (sem piso que corta a última)."""
    rows = max(1, int(row_count))
    usable = _finite(available_height) - max(0.0, _finite(gap)) * (
        rows - 1
    )
    return max(1.0, usable / rows)


def minimum_height_for_rows(
    row_count: int,
    *,
    title_height: float = 0.0,
    row_height: float = 18.0,
    gap: float = 0.0,
    margins: float = 0.0,
) -> int:
    """Altura mínima dinâmica: título + todas as linhas + respiros."""
    rows = max(0, int(row_count))
    total = (
        max(0.0, _finite(title_height))
        + rows * max(1.0, _finite(row_height, 18.0))
        + max(0.0, _finite(gap)) * max(0, rows - 1)
        + max(0.0, _finite(margins))
    )
    return max(1, math.ceil(total))


def clamp_geometry(
    x: float,
    y: float,
    width: float,
    height: float,
    screen_x,
    screen_y: float = 0.0,
    screen_width: float = 0.0,
    screen_height: float = 0.0,
    *,
    minimum_width: float = 1.0,
    minimum_height: float = 1.0,
) -> tuple[int, int, int, int]:
    """Geometria presa à área útil: tamanho e posição dentro da tela.

    Arrastar/redimensionar ou restaurar config de outro monitor não
    pode deixar o widget fora da tela (inacessível no modo edição).
    """
    # Aceita tambem um QRect/QRectF de tela como quinto argumento.
    if hasattr(screen_x, "width") and hasattr(screen_x, "height"):
        rect = screen_x
        screen_x, screen_y = rect.x(), rect.y()
        screen_width, screen_height = rect.width(), rect.height()
    screen_w = max(1.0, _finite(screen_width, 1.0))
    screen_h = max(1.0, _finite(screen_height, 1.0))
    w = min(screen_w, max(min(minimum_width, screen_w),
                          _finite(width, minimum_width)))
    h = min(screen_h, max(min(minimum_height, screen_h),
                          _finite(height, minimum_height)))
    left = _finite(screen_x)
    top = _finite(screen_y)
    clamped_x = min(max(_finite(x, left), left), left + screen_w - w)
    clamped_y = min(max(_finite(y, top), top), top + screen_h - h)
    return (
        round(clamped_x),
        round(clamped_y),
        max(1, round(w)),
        max(1, round(h)),
    )


def clamp_window_size(
    desired_width: float,
    desired_height: float,
    available_width: float,
    available_height: float,
    *,
    margin: float = 16.0,
) -> tuple[int, int]:
    """Tamanho de menu/editor limitado à área útil da tela."""
    avail_w = max(1.0, _finite(available_width, 1.0))
    avail_h = max(1.0, _finite(available_height, 1.0))
    room_w = max(1.0, avail_w - max(0.0, _finite(margin)))
    room_h = max(1.0, avail_h - max(0.0, _finite(margin)))
    return (
        max(1, round(min(_finite(desired_width, room_w), room_w))),
        max(1, round(min(_finite(desired_height, room_h), room_h))),
    )


def centered_position(
    width: float,
    height: float,
    available_x: float,
    available_y: float,
    available_width: float,
    available_height: float,
) -> tuple[int, int]:
    """Posição centralizada dentro da área útil."""
    x = _finite(available_x) + max(
        0.0, (_finite(available_width) - _finite(width)) / 2.0
    )
    y = _finite(available_y) + max(
        0.0, (_finite(available_height) - _finite(height)) / 2.0
    )
    return round(x), round(y)


# --------------------------------------------------------------- Qt

def measure_text_width(font, text: str) -> float:
    """Largura real do texto, incluindo o overhang (boundingRect).

    ``horizontalAdvance`` ignora o quanto glifos inclinados/largos
    vazam além do avanço; a margem de overhang evita o corte da
    primeira/última letra em fontes diferentes da padrão.
    """
    from PySide6.QtGui import QFontMetricsF

    metrics = QFontMetricsF(font)
    value = str(text or "")
    if not value:
        return 0.0
    advance = metrics.horizontalAdvance(value)
    bounds = metrics.boundingRect(value)
    overhang = max(0.0, -bounds.left()) + max(
        0.0, bounds.right() - advance
    )
    return max(advance, bounds.width()) + overhang


def measure_text_height(font) -> float:
    from PySide6.QtGui import QFontMetricsF

    return QFontMetricsF(font).height()


def fitted_font(font, text: str, available_width: float,
                available_height: float = 0.0):
    """Cópia da fonte encolhida (sem piso) até o texto caber."""
    from PySide6.QtGui import QFont

    result = QFont(font)
    base = result.pixelSize()
    if base <= 0:
        base = 12
        result.setPixelSize(base)
    size = fitted_pixel_size(
        base,
        measure_text_width(result, text),
        available_width,
        measured_height=measure_text_height(result),
        available_height=available_height,
    )
    result.setPixelSize(size)
    # Arredondamento/medição podem deixar 1px de excesso: desce até
    # caber de verdade na fonte real.
    while size > 1 and (
        measure_text_width(result, text) > max(1.0, available_width)
        or (
            available_height > 0
            and measure_text_height(result) > available_height
        )
    ):
        size -= 1
        result.setPixelSize(size)
    return result
