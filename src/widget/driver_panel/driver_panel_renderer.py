from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
from typing import Any, Sequence

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen
from src.i18n import tr
from .graph_logic import (
    abs_highlight_enabled,
    active_segment_indexes,
    graph_plot_rect,
    highlight_line_width,
    stable_line_width,
    tc_highlight_enabled,
)
from src.widget.base.style import (
    apply_tabular_numbers,
    resolve_tokens,
    contrast_ratio,
    draw_text_legible,
    legible_panel_opacity,
    opaque_enough,
)
from src.widget.base.config_defaults import config_bool
from src.widget.base.text_fit import (
    measure_text_height,
    measure_text_width,
    proportional_content_rect,
)
from src.widget.base.units import convert_speed_kmh


@dataclass(slots=True)
class DriverPanelViewData:
    speed_kmh: float = 0.0
    rpm: float = 0.0
    max_rpm: float = 9000.0
    gear: int = 0
    throttle: float = 0.0
    brake: float = 0.0
    clutch: float = 0.0
    steering: float = 0.0
    max_rpm_seen: float = 0.0
    max_throttle_seen: float = 0.0
    max_brake_seen: float = 0.0
    max_clutch_seen: float = 0.0
    throttle_abrupt: bool = False
    brake_abrupt: bool = False
    gear_flash: bool = False
    rpm_flash_phase: bool = False


# Apply the new +75% to the already enlarged (+25%) readout:
# 1.25 * 1.75 = 2.1875 times the raw telemetry RPM.
RPM_READOUT_MULTIPLIER = 2.1875


def format_rpm_readout(rpm: float) -> str:
    """Format the display-only RPM readout with the requested 25% increase."""
    try:
        value = float(rpm)
    except (TypeError, ValueError, OverflowError):
        value = 0.0
    if not math.isfinite(value):
        value = 0.0
    displayed_rpm = max(0.0, value) * RPM_READOUT_MULTIPLIER
    return f"{displayed_rpm:,.0f} RPM".replace(",", ".")


RPM_INDICATOR_HEIGHT_MULTIPLIER = 0.70
RPM_READOUT_FONT_MULTIPLIER = 1.30
STEERING_RING_THICKNESS_MULTIPLIER = 1.60


def scaled_rpm_indicator_height(height: float) -> float:
    """Apply the display-only 30% height reduction to RPM indicators."""
    try:
        value = float(height)
    except (TypeError, ValueError, OverflowError):
        value = 0.0
    if not math.isfinite(value):
        value = 0.0
    return max(0.0, value) * RPM_INDICATOR_HEIGHT_MULTIPLIER


def steering_ring_line_width(configured_width: float, scale: float) -> float:
    """Increase the steering wheel ring thickness by 60%."""
    try:
        width = float(configured_width)
        factor = float(scale)
    except (TypeError, ValueError, OverflowError):
        width, factor = 1.0, 1.0
    if not math.isfinite(width):
        width = 1.0
    if not math.isfinite(factor):
        factor = 1.0
    current_width = max(1.0, width * max(0.0, factor))
    return current_width * STEERING_RING_THICKNESS_MULTIPLIER


class DriverPanelRenderer:
    """Desenha o painel sem modificar ou filtrar os dados da telemetria."""

    def draw(
        self, painter: QPainter, bounds: QRectF, data: DriverPanelViewData,
        throttle_history: Sequence[float], brake_history: Sequence[float],
        clutch_history: Sequence[float], rpm_history: Sequence[float],
        steering_history: Sequence[float], speed_history: Sequence[float],
        config: dict[str, Any], edit_mode: bool = False,
        reference_throttle_history: Sequence[float] = (),
        reference_brake_history: Sequence[float] = (),
        tc_history: Sequence[bool] = (),
        abs_history: Sequence[bool] = (),
    ) -> None:
        del rpm_history, steering_history, speed_history
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        color_cfg = config.get("colors", {})
        outer_bg = QColor(color_cfg.get("background", "#10151D"))
        outer_bg.setAlphaF(legible_panel_opacity(config.get("background_opacity", 1.0)))
        outer_border = QColor(color_cfg.get("border", "#424B56"))
        text = QColor(color_cfg.get("text", "#FFFFFF"))
        muted = QColor(color_cfg.get("muted", "#AAB2BD"))
        colors = {
            "rpm_low": QColor(color_cfg.get("rpm_low", "#258DFF")),
            "rpm_shift": QColor(color_cfg.get("rpm_shift", "#FFC400")),
            "rpm_high": QColor(color_cfg.get("rpm_high", "#FF2438")),
            "rpm_green": QColor(color_cfg.get("rpm_green", "#2BD158")),
            "rpm_blue": QColor(color_cfg.get("rpm_blue", "#258DFF")),
            "throttle": QColor(color_cfg.get("throttle", "#50DF42")),
            "brake": QColor(color_cfg.get("brake", "#FF2438")),
            "clutch": QColor(color_cfg.get("clutch", "#29A8FF")),
            "speed": QColor(color_cfg.get("speed", "#22D3EE")),
            "steering": QColor(color_cfg.get("steering_graph", "#C084FC")),
            "throttle_reference": QColor(color_cfg.get("personal_best_throttle", "#37B9FF")),
            "brake_reference": QColor(color_cfg.get("personal_best_brake", "#FFB547")),
            # Amarelo do trecho com TC atuando (mesmo amarelo dos
            # pontos de destaque do grafico).
            "tc_highlight": QColor(color_cfg.get("tc_highlight", "#FFD21F")),
            # Laranja do trecho com ABS atuando na linha do freio.
            "abs_highlight": QColor(color_cfg.get("abs_highlight", "#FF8A00")),
        }

        # Conteudo proporcional 1600x650 centrado: esticar um eixo so
        # vira margem, secoes/fontes nao deformam nem se espalham.
        _cx, _cy, _cw, _ch, _cs = proportional_content_rect(
            bounds.width(), bounds.height(), 1600.0, 650.0)
        bounds = QRectF(bounds.left() + _cx, bounds.top() + _cy, _cw, _ch)
        scale = max(0.12, min(2.5, _cs))
        radius = max(0.0, min(48.0, float(config.get("border_radius", 0.0))) * scale)
        elements = config.get("elements", {})
        show = lambda key: config_bool(elements.get(key, True), True)
        pedal_flags = config.get("pedal_elements", {})

        # Faixa superior fica fora da moldura principal, mas encostada nela.
        rpm_header_height = (
            max(18.0 * scale, bounds.height() * 0.13) if show("rpm") else 0.0
        )
        main_bounds = QRectF(
            bounds.left(),
            min(bounds.bottom(), bounds.top() + rpm_header_height),
            bounds.width(),
            max(0.0, bounds.height() - rpm_header_height),
        )
        self._surface(
            painter, main_bounds.adjusted(1, 0, -1, -1),
            outer_bg, outer_border, scale, radius,
        )
        if show("rpm") and rpm_header_height > 0.0:
            self._rpm_header(
                painter, bounds, main_bounds.top(), rpm_header_height,
                data, config, text, scale,
            )

        content = main_bounds.adjusted(
            max(7.0, 16.0 * scale), max(4.0, 8.0 * scale),
            -max(7.0, 16.0 * scale), -max(4.0, 8.0 * scale),
        )
        pedal_flags = config.get("pedal_elements", {})

        speed_beside_gear = (
            str(config.get("speed_position", "inside")) == "beside_gear"
            and show("gear")
        )
        speed_below_gear = (
            str(config.get("speed_position", "inside")) == "below_gear"
            and show("gear")
        )
        wheel_visible = show("steering") or (
            show("speed") and not speed_beside_gear and not speed_below_gear
        )
        pedal_count = (
            sum(config_bool(pedal_flags.get(key, key != "clutch"), key != "clutch") for key in ("brake", "throttle", "clutch"))
            if show("pedals") else 0
        )

        rpm_height = content.height() * (0.25 if show("rpm") else 0.0)
        rpm_rect = QRectF(content.left(), content.top(), content.width(), rpm_height)
        if show("rpm") and rpm_rect.width() > 0 and rpm_rect.height() > 0:
            self._rpm(painter, rpm_rect, data, config, colors, text, muted, scale)

        gap = max(4.0, 8.0 * scale)
        body_top = rpm_rect.bottom() + (gap if rpm_height else 0.0)
        body = QRectF(
            content.left(), body_top, content.width(),
            max(0.0, content.bottom() - body_top),
        )

        # Proporções da referência: gráfico, pedais, marcha e velocímetro.
        sections: list[tuple[str, float]] = []
        if show("graph"):
            graph_width_scale = max(0.5, min(2.5, float(config.get("graph_width_scale", 1.0))))
            sections.append(("graph", 0.42 * graph_width_scale))
        if show("pedals") and pedal_count:
            sections.append(("pedals", 0.18))
        if show("gear"):
            sections.append(("gear", 0.14))
        if wheel_visible:
            sections.append(("wheel", 0.22))

        section_rects: dict[str, QRectF] = {}
        if sections and body.width() > 0:
            available_width = max(0.0, body.width() - gap * (len(sections) - 1))
            total_weight = sum(weight for _, weight in sections)
            cursor_x = body.left()
            for name, weight in sections:
                section_width = available_width * weight / total_weight
                section_rects[name] = QRectF(
                    cursor_x, body.top(), section_width, body.height()
                )
                cursor_x += section_width + gap

        if "graph" in section_rects:
            graph_series = {
                "throttle": throttle_history,
                "brake": brake_history,
                "clutch": clutch_history,
                "throttle_reference": reference_throttle_history,
                "brake_reference": reference_brake_history,
            }
            self._graph(
                painter, section_rects["graph"], graph_series, colors,
                text, muted, config, scale, tc_history, abs_history,
            )

        if "pedals" in section_rects:
            self._pedals(
                painter, section_rects["pedals"], data, colors,
                text, muted, config, scale,
            )

        if "gear" in section_rects:
            self._gear(
                painter, section_rects["gear"], data, config, scale
            )

        if "wheel" in section_rects:
            self._wheel(
                painter, section_rects["wheel"], data, colors,
                text, config, scale,
            )

        if edit_mode:
            edit_pen = QPen(QColor(color_cfg.get("edit_border", resolve_tokens(config).accent)), max(1.5, 2.5 * scale))
            edit_pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(edit_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(bounds.adjusted(3, 3, -3, -3))
        painter.restore()

    @staticmethod
    def _surface(
        painter: QPainter, rect: QRectF, background: QColor,
        border: QColor, scale: float, radius: float = 8.0,
    ) -> None:
        painter.setPen(QPen(border, max(1.0, 1.0 * scale)))
        painter.setBrush(opaque_enough(background))
        if radius > 0.0:
            painter.drawRoundedRect(rect, radius, radius)
        else:
            painter.drawRect(rect)

    def _rpm_header(
        self, painter: QPainter, bounds: QRectF, panel_top: float,
        header_height: float, data: DriverPanelViewData,
        config: dict[str, Any], text: QColor, scale: float,
    ) -> None:
        color_cfg = config.get("colors", {})
        layout = config.get("layout", {})
        raw_ratio = data.rpm / max(1.0, data.max_rpm)

        blue_at = max(0.0, min(1.0, float(layout.get("shift_start", 0.88))))
        light_1_at = max(blue_at, min(1.1, float(layout.get("shift_light_1", 0.91))))
        light_2_at = max(light_1_at, min(1.1, float(layout.get("shift_light_2", 0.94))))
        light_3_at = max(light_2_at, min(1.1, float(layout.get("shift_light_3", 0.96))))
        flash_at = max(light_3_at, min(1.2, float(layout.get("rpm_flash_start", 0.99))))

        # Apenas o número exibido recebe +25%; barra e luzes usam o RPM real.
        value = format_rpm_readout(data.rpm)
        rpm_font_scale = max(0.35, min(3.0, float(config.get("rpm_font_scale", 1.1))))
        # Caixa medida na fonte FINAL desenhada (escala do editor x
        # multiplicador): medir numa fonte menor fazia a caixa
        # nascer estreita e o numero ser encolhido/cortado, e a
        # altura da fonte a 250% vazava pelo topo da faixa.
        final_size = (
            header_height * 0.34 * rpm_font_scale
            * RPM_READOUT_FONT_MULTIPLIER
        )
        font = self._font(config, final_size, True)
        max_value_width = bounds.width() * 0.25
        value_width = min(
            max_value_width,
            max(72.0 * scale, measure_text_width(font, value) + 16.0 * scale),
        )
        value_height = min(
            header_height,
            max(12.0 * scale, header_height * 0.60,
                measure_text_height(font)),
        )
        value_rect = QRectF(
            bounds.left() + 10.0 * scale,
            panel_top - value_height,
            value_width,
            value_height,
        )
        value_bg = opaque_enough(str(color_cfg.get("rpm_value_background", "#050505")))
        value_border = QColor(color_cfg.get("rpm_value_border", "#292929"))
        painter.setPen(QPen(value_border, max(0.8, 1.0 * scale)))
        painter.setBrush(value_bg)
        painter.drawRect(value_rect)
        painter.setFont(self._fit(
            config, value_rect, value, final_size, 1.0, True,
        ))
        painter.setPen(text)
        draw_text_legible(painter, value_rect, Qt.AlignmentFlag.AlignCenter, value)

        # Três luzes centralizadas, grupo limitado a 35% da largura do overlay.
        max_group_width = max(0.0, bounds.width() * 0.35)
        lights_scale = max(0.35, min(2.5, float(config.get("rpm_lights_scale", 1.2))))
        requested_group_width = min(
            max_group_width,
            max(108.0 * scale, bounds.width() * 0.12) * lights_scale,
        )
        light_gap = max(2.0 * scale, 4.0 * scale)
        light_width = max(1.0, (requested_group_width - 2.0 * light_gap) / 3.0)
        # Luzes limitadas a faixa do cabecalho (250% cortava o topo).
        light_height = min(
            header_height,
            scaled_rpm_indicator_height(
                max(8.0 * scale, header_height * 0.58) * lights_scale
            ),
        )
        actual_group_width = light_width * 3.0 + light_gap * 2.0
        group_left = bounds.center().x() - actual_group_width / 2.0
        light_top = panel_top - light_height
        thresholds = (light_1_at, light_2_at, light_3_at)
        red = QColor(color_cfg.get("rpm_high", "#FF2438"))
        purple = QColor(color_cfg.get("rpm_flash", "#9B5CFF"))

        for index, threshold in enumerate(thresholds):
            active = raw_ratio >= threshold
            light = QRectF(
                group_left + index * (light_width + light_gap),
                light_top, light_width, light_height,
            )
            if raw_ratio >= flash_at and active:
                fill = purple if data.rpm_flash_phase else red
            else:
                fill = red if active else QColor("#321014")
            painter.setPen(QPen(value_border, max(1.0, 1.0 * scale)))
            painter.setBrush(opaque_enough(fill))
            painter.drawRect(light)

    def _rpm(
        self, painter: QPainter, rect: QRectF, data: DriverPanelViewData,
        config: dict[str, Any], colors: dict[str, QColor],
        text: QColor, muted: QColor, scale: float,
    ) -> None:
        del text, muted
        color_cfg = config.get("colors", {})
        raw_ratio = data.rpm / max(1.0, data.max_rpm)
        ratio = max(0.0, min(1.0, raw_ratio))
        rpm_layout = config.get("layout", {})
        # Seis estágios da barra: verde 75/88%, amarelo 90/92% e azul 95/96,5%.
        # As três luzes superiores continuam usando limites independentes.
        bar_thresholds = (
            max(0.0, min(1.0, float(rpm_layout.get("rpm_green_1_start", 0.75)))),
            max(0.0, min(1.0, float(rpm_layout.get("rpm_green_2_start", 0.88)))),
            max(0.0, min(1.0, float(rpm_layout.get("rpm_yellow_1_start", 0.90)))),
            max(0.0, min(1.0, float(rpm_layout.get("rpm_yellow_2_start", 0.92)))),
            max(0.0, min(1.0, float(rpm_layout.get("rpm_blue_1_start", 0.95)))),
            max(0.0, min(1.0, float(rpm_layout.get("rpm_blue_2_start", 0.965)))),
        )
        flash_at = max(
            0.0,
            min(1.2, float(rpm_layout.get("rpm_bar_flash_start", 0.97))),
        )

        # Doze blocos espelhados: seis estágios, dois blocos por estágio,
        # avançando das extremidades verdes para os blocos azuis centrais.
        bar_height_scale = max(0.5, min(1.5, float(config.get("rpm_bar_height_scale", 1.0))))
        bar_height = min(
            rect.height(),
            scaled_rpm_indicator_height(
                max(5.0 * scale, rect.height() * 0.46 * bar_height_scale)
            ),
        )
        bar = QRectF(
            rect.left() + 2.0 * scale,
            rect.center().y() - bar_height / 2.0,
            max(0.0, rect.width() - 4.0 * scale),
            bar_height,
        )
        green = QColor(color_cfg.get("rpm_green", "#2BD158"))
        yellow = QColor(color_cfg.get("rpm_yellow", color_cfg.get("rpm_shift", "#FFC400")))
        blue = QColor(color_cfg.get("rpm_blue", color_cfg.get("rpm_low", "#258DFF")))
        red = QColor(color_cfg.get("rpm_high", "#FF2438"))
        purple = QColor(color_cfg.get("rpm_flash", "#9B5CFF"))
        flash_color = purple if data.rpm_flash_phase else red
        cell_colors = [
            green, green, yellow, yellow, blue, blue,
            blue, blue, yellow, yellow, green, green,
        ]
        block_count = 12
        block_gap = max(1.5, 3.0 * scale)
        block_width = max(
            1.0,
            (bar.width() - block_gap * (block_count - 1)) / block_count,
        )
        block_border = QColor(color_cfg.get("rpm_border", color_cfg.get("border", "#FFFFFF")))
        for index, base_color in enumerate(cell_colors):
            cell = QRectF(
                bar.left() + index * (block_width + block_gap),
                bar.top(), block_width, bar.height(),
            )
            stage = min(index, block_count - 1 - index)
            threshold = bar_thresholds[stage]
            active = ratio + 1e-9 >= threshold
            fill = flash_color if raw_ratio >= flash_at and active else base_color if active else QColor("#171717")
            # Borda fina em todos os blocos: estágio inativo (#171717 sobre
            # preto) continua localizado sem trocar as cores do RPM.
            painter.setPen(QPen(block_border, max(0.8, 1.0 * scale)))
            painter.setBrush(opaque_enough(fill))
            painter.drawRect(cell)

    def _graph(
        self, painter: QPainter, rect: QRectF,
        series: dict[str, Sequence[float]], colors: dict[str, QColor],
        text: QColor, muted: QColor, config: dict[str, Any], scale: float,
        tc_history: Sequence[bool] = (),
        abs_history: Sequence[bool] = (),
    ) -> None:
        color_cfg = config.get("colors", {})
        panel = QColor(color_cfg.get("graph_background", "#000000"))
        border = QColor(color_cfg.get("graph_border", "#000000"))
        self._surface(painter, rect, panel, border, scale, 0.0)

        graph = rect.adjusted(5.0 * scale, 7.0 * scale, -5.0 * scale, -7.0 * scale)
        if graph.width() <= 4 or graph.height() <= 4:
            return

        enabled = config.get("pedal_elements", {})
        glow = config_bool(config.get("graph_curve_glow", True), True)
        drawn: list[tuple[str, Sequence[float], float, bool]] = []
        for name, values in series.items():
            base_name = name.removesuffix("_reference")
            if not config_bool(enabled.get(base_name, True), True):
                continue
            if name.endswith("_reference"):
                width = float(config.get("reference_line_width", 2.0))
                dashed = True
            else:
                individual_width = float(config.get(f"{base_name}_line_width", 3.6))
                global_width = max(0.5, min(12.0, float(config.get("graph_line_width", 3.6))))
                width = individual_width * (global_width / 3.6)
                dashed = False
            drawn.append((
                name, values,
                # Espessura quantizada: sem isso a tremida da escala
                # entre quadros fazia a linha (e o trecho TC/ABS)
                # variar de grossura com o antialiasing.
                stable_line_width(
                    max(0.5, min(12.0, width * (1.35 if not dashed else 1.0) * scale))
                ),
                dashed,
            ))
        # Area util com margem interna: a linha em 0% e em 100% fica
        # inteira dentro do grafico, sem colar/cortar na borda.
        # Margem comporta também o trecho destacado, mais grosso.
        max_line_width = highlight_line_width(
            max((item[2] for item in drawn), default=3.0)
        )
        plot_left, plot_top, plot_width, plot_height = graph_plot_rect(
            graph.left(), graph.top(), graph.width(), graph.height(),
            max_line_width,
        )
        plot = QRectF(plot_left, plot_top, plot_width, plot_height)
        if plot.width() <= 4 or plot.height() <= 4:
            return

        if config_bool(config.get("graph_show_grid", False), False):
            grid = QColor(color_cfg.get("grid", "#242424"))
            grid_pen = QPen(grid, max(0.5, 0.65 * scale))
            grid_pen.setStyle(Qt.PenStyle.DotLine)
            painter.setPen(grid_pen)
            for index in range(1, 4):
                y = plot.bottom() - plot.height() * index / 4
                painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            vertical_count = max(2, min(40, int(config.get("graph_vertical_lines", 8))))
            for index in range(1, vertical_count):
                x = plot.left() + plot.width() * index / vertical_count
                painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))

        # Linha horizontal fina que representa o topo da escala (100%),
        # alinhada ao topo da area util (onde a curva de 100% passa).
        reference = QColor(color_cfg.get("graph_reference", "#AAB2BD"))
        painter.setPen(QPen(reference, max(0.6, 0.8 * scale)))
        painter.drawLine(QPointF(plot.left(), plot.top()), QPointF(plot.right(), plot.top()))

        if config_bool(config.get("graph_show_scale_labels", False), False):
            painter.setPen(muted)
            for percent in (100, 75, 50, 25, 0):
                y = plot.bottom() - plot.height() * percent / 100.0
                label_rect = QRectF(rect.left(), y - 5 * scale, 25 * scale, 10 * scale)
                painter.setFont(self._fit(
                    config, label_rect, f"{percent}",
                    max(6.5, 8.0 * scale), 1.0, False))
                draw_text_legible(painter,
                    label_rect,
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    f"{percent}",
                )

        painter.save()
        painter.setClipRect(graph)
        highlight_tc = tc_highlight_enabled(config)
        highlight_abs = abs_highlight_enabled(config)
        for name, values, width, dashed in drawn:
            # TC destaca o acelerador; ABS destaca o freio. Cada um
            # com sua cor, mais grosso que as outras linhas.
            if name == "throttle" and highlight_tc and not dashed:
                segments = active_segment_indexes(values, tc_history)
                segment_color = colors["tc_highlight"]
            elif name == "brake" and highlight_abs and not dashed:
                segments = active_segment_indexes(values, abs_history)
                segment_color = colors["abs_highlight"]
            else:
                segments = []
                segment_color = colors["tc_highlight"]
            self._draw_curve(
                painter, plot, values, colors[name], width, dashed,
                glow and not dashed,
                highlight_segments=segments,
                highlight_color=segment_color,
            )
        painter.restore()

        # Dois pequenos pontos amarelos assinalam os extremos recentes do acelerador.
        throttle_values = series.get("throttle", ())
        if config_bool(config.get("graph_extrema_markers", True), True) and len(throttle_values) >= 2:
            normalized: list[tuple[float, float]] = []
            for index, raw in enumerate(throttle_values):
                if isinstance(raw, (tuple, list)) and len(raw) >= 2:
                    x_ratio, value = float(raw[0]), float(raw[1])
                else:
                    x_ratio, value = index / (len(throttle_values) - 1), float(raw)
                normalized.append((
                    max(0.0, min(1.0, x_ratio)),
                    max(0.0, min(1.0, value)),
                ))
            min_index = min(range(len(normalized)), key=lambda i: normalized[i][1])
            max_index = max(range(len(normalized)), key=lambda i: normalized[i][1])
            marker_indices = {min_index, max_index}
            painter.save()
            painter.setClipRect(graph)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(color_cfg.get("graph_marker", "#FFD21F")))
            marker_scale = max(0.25, min(3.0, float(config.get("graph_marker_scale", 1.0))))
            marker_radius = max(1.0, 3.2 * scale * marker_scale)
            for index in marker_indices:
                x_ratio, value = normalized[index]
                point = QPointF(
                    plot.left() + plot.width() * x_ratio,
                    plot.bottom() - plot.height() * value,
                )
                painter.drawEllipse(point, marker_radius, marker_radius)
            painter.restore()

        if series.get("throttle_reference") or series.get("brake_reference"):
            legend_width = min(graph.width(), 84 * scale)
            legend_rect = QRectF(graph.right() - legend_width - 4 * scale,
                                 graph.top() + 2 * scale,
                                 legend_width, 12 * scale)
            painter.setFont(self._fit(
                config, legend_rect, tr("PB tracejada"),
                max(6.5, 7.0 * scale), 1.0, False))
            painter.setPen(muted)
            draw_text_legible(painter, legend_rect, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                             tr("PB tracejada"))

    @staticmethod
    def _draw_curve(
        painter: QPainter, rect: QRectF, values: Sequence[float],
        color: QColor, width: float, dashed: bool = False, glow: bool = False,
        highlight_segments: Sequence[tuple[int, int]] = (),
        highlight_color: QColor | None = None,
    ) -> None:
        if len(values) < 2:
            return
        points: list[QPointF] = []
        for index, raw in enumerate(values):
            if isinstance(raw, (tuple, list)) and len(raw) >= 2:
                x_ratio, value = float(raw[0]), float(raw[1])
            else:
                x_ratio, value = index / (len(values) - 1), float(raw)
            x_ratio = max(0.0, min(1.0, x_ratio))
            value = max(0.0, min(1.0, value))
            points.append(QPointF(
                rect.left() + rect.width() * x_ratio,
                rect.bottom() - rect.height() * value,
            ))
        path = QPainterPath()
        path.moveTo(points[0])
        for point in points[1:]:
            path.lineTo(point)

        if glow and not dashed:
            glow_color = QColor(color)
            glow_color.setAlpha(48)
            glow_pen = QPen(glow_color, width * 2.4)
            glow_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            glow_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(glow_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)

        pen = QPen(color, width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        if dashed:
            pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

        # Trechos com TC/ABS atuando: mesma linha, na cor do sistema,
        # MAIS GROSSA que as outras linhas e por cima da cor normal.
        # Ao desativar, os segmentos seguintes voltam a cor do pedal;
        # o historico guarda onde o sistema atuou.
        if highlight_segments and highlight_color is not None:
            tc_pen = QPen(highlight_color, highlight_line_width(width))
            tc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            tc_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(tc_pen)
            run_start: int | None = None
            run_end: int | None = None
            for start_index, end_index in highlight_segments:
                if run_start is None:
                    run_start, run_end = start_index, end_index
                elif start_index == run_end:
                    run_end = end_index
                else:
                    tc_path = QPainterPath()
                    tc_path.moveTo(points[run_start])
                    for point in points[run_start + 1:run_end + 1]:
                        tc_path.lineTo(point)
                    painter.drawPath(tc_path)
                    run_start, run_end = start_index, end_index
            if run_start is not None and run_end is not None:
                tc_path = QPainterPath()
                tc_path.moveTo(points[run_start])
                for point in points[run_start + 1:run_end + 1]:
                    tc_path.lineTo(point)
                painter.drawPath(tc_path)

    def _pedals(
        self, painter: QPainter, rect: QRectF, data: DriverPanelViewData,
        colors: dict[str, QColor], text: QColor, muted: QColor,
        config: dict[str, Any], scale: float,
    ) -> None:
        color_cfg = config.get("colors", {})
        show_labels = config_bool(config.get("pedal_show_labels", False), False)
        label_height = max(10.0 * scale, rect.height() * 0.12) if show_labels else 0.0
        panel = QColor(color_cfg.get("pedals_background", "#000000"))
        border = QColor(color_cfg.get("pedals_border", "#000000"))
        self._surface(painter, rect, panel, border, scale, 0.0)

        pedal_flags = config.get("pedal_elements", {})
        items = [
            ("BRK", data.brake, data.max_brake_seen, "brake", data.brake_abrupt),
            ("THR", data.throttle, data.max_throttle_seen, "throttle", data.throttle_abrupt),
            ("CLT", data.clutch, data.max_clutch_seen, "clutch", False),
        ]
        items = [item for item in items if config_bool(pedal_flags.get(item[3], item[3] != "clutch"), item[3] != "clutch")]
        if not items:
            return

        gap = max(3.0, float(config.get("pedal_bar_gap", 10.0)) * scale)
        bar_width = min(
            max(4.0, float(config.get("pedal_bar_width", 38.0)) * scale),
            max(4.0, (rect.width() - gap * (len(items) + 1)) / len(items)),
        )
        group_width = len(items) * bar_width + (len(items) - 1) * gap
        start_x = rect.center().x() - group_width / 2.0
        value_height = max(20.0 * scale, rect.height() * 0.17)
        bar_top = rect.top() + value_height + 4.0 * scale
        bar_bottom = rect.bottom() - 5.0 * scale - label_height
        track_color = QColor(color_cfg.get("pedal_track", "#292929"))

        for index, (_short_label, value, maximum, key, alert) in enumerate(items):
            x = start_x + index * (bar_width + gap)
            value_text = f"{value * 100:.0f}"
            value_rect = QRectF(
                x - 3.0 * scale, rect.top() + 1.0 * scale,
                bar_width + 6.0 * scale, value_height - 2.0 * scale,
            )
            painter.setFont(self._fit(
                config, value_rect, value_text,
                max(12.0 * scale, value_height * 0.56)
                * max(0.35, min(3.0, float(config.get("pedal_value_font_scale", 1.0)))),
                7.5, True,
            ))
            painter.setPen(text)
            draw_text_legible(painter, value_rect, Qt.AlignmentFlag.AlignCenter, value_text)

            bar = QRectF(
                x, bar_top, bar_width,
                max(6.0 * scale, bar_bottom - bar_top),
            )
            painter.setPen(QPen(
                QColor(color_cfg.get("pedals_border", color_cfg.get("border", "#FFFFFF"))),
                max(0.8, 1.0 * scale),
            ))
            painter.setBrush(opaque_enough(track_color))
            painter.drawRect(bar)

            fill_height = max(0.0, min(1.0, value)) * bar.height()
            if fill_height > 0.0:
                fill = QRectF(
                    bar.left(), bar.bottom() - fill_height,
                    bar.width(), fill_height,
                )
                painter.setBrush(colors[key])
                painter.drawRect(fill)

            if config_bool(config.get("pedal_show_peaks", False), False) and maximum > 0.0:
                peak_y = bar.bottom() - bar.height() * max(0.0, min(1.0, maximum))
                painter.setPen(QPen(text, max(1.0, 1.2 * scale)))
                painter.drawLine(
                    QPointF(bar.left() - 2 * scale, peak_y),
                    QPointF(bar.right() + 2 * scale, peak_y),
                )
            if alert:
                painter.setPen(QPen(colors[key], max(1.0, 1.3 * scale)))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(value_rect.adjusted(1, 1, -1, -1))

            if show_labels:
                label_rect = QRectF(
                    x - 3.0 * scale, rect.bottom() - label_height,
                    bar_width + 6.0 * scale, label_height,
                )
                painter.setFont(self._fit(
                    config, label_rect, tr(_short_label),
                    max(6.5, 8.0 * scale), 1.0, True))
                painter.setPen(muted)
                draw_text_legible(painter, label_rect, Qt.AlignmentFlag.AlignCenter, tr(_short_label))

    def _gear(
        self, painter: QPainter, rect: QRectF, data: DriverPanelViewData,
        config: dict[str, Any], scale: float,
    ) -> None:
        gear = self._format_gear(data.gear)
        gear_color = QColor(
            "#FFFFFF" if data.gear_flash
            else config.get("colors", {}).get("gear", "#FFD21F")
        )
        gear_scale = max(0.35, min(3.0, float(config.get("gear_font_scale", 1.0))))
        speed_beside = (
            config_bool(config.get("elements", {}).get("speed", True), True)
            and str(config.get("speed_position", "inside")) == "beside_gear"
        )
        speed_below = (
            config_bool(config.get("elements", {}).get("speed", True), True)
            and str(config.get("speed_position", "inside")) == "below_gear"
        )
        inner = rect.adjusted(3.0 * scale, 2.0 * scale, -3.0 * scale, -2.0 * scale)
        if speed_beside:
            gear_rect = QRectF(inner.left(), inner.top(), inner.width() * 0.42, inner.height())
            speed_rect = QRectF(
                inner.left() + inner.width() * 0.44, inner.top(),
                inner.width() * 0.56, inner.height(),
            )
            gear_preferred = min(inner.height() * 0.68, gear_rect.width() * 0.88) * gear_scale
            painter.setFont(self._fit(config, gear_rect, gear, gear_preferred, 8.0, True))
            painter.setPen(gear_color)
            draw_text_legible(painter, gear_rect, Qt.AlignmentFlag.AlignCenter, gear)

            unit = str(config.get("speed_unit", "km/h"))
            speed_value = convert_speed_kmh(data.speed_kmh, unit)
            speed_text = f"{speed_value:.0f}"
            speed_scale = max(0.35, min(3.0, float(config.get("speed_font_scale", 1.0))))
            speed_preferred = min(inner.height() * 0.58, speed_rect.width() * 0.45) * speed_scale
            painter.setFont(self._fit(config, speed_rect, speed_text, speed_preferred, 7.0, True))
            painter.setPen(QColor(config.get("colors", {}).get("speed", "#FFFFFF")))
            draw_text_legible(painter, speed_rect, Qt.AlignmentFlag.AlignCenter, speed_text)
        elif speed_below:
            gear_rect = QRectF(
                inner.left(), inner.top(), inner.width(), inner.height() * 0.58
            )
            speed_rect = QRectF(
                inner.left(), inner.top() + inner.height() * 0.58,
                inner.width(), inner.height() * 0.42
            )
            gear_preferred = min(gear_rect.height() * 0.82, gear_rect.width() * 0.88) * gear_scale
            painter.setFont(self._fit(config, gear_rect, gear, gear_preferred, 8.0, True))
            painter.setPen(gear_color)
            draw_text_legible(painter, gear_rect, Qt.AlignmentFlag.AlignCenter, gear)

            unit = str(config.get("speed_unit", "km/h"))
            speed_value = convert_speed_kmh(data.speed_kmh, unit)
            speed_text = f"{speed_value:.0f}"
            speed_scale = max(0.35, min(3.0, float(config.get("speed_font_scale", 1.0))))
            speed_preferred = min(speed_rect.height() * 0.78, speed_rect.width() * 0.40) * speed_scale
            painter.setFont(self._fit(config, speed_rect, speed_text, speed_preferred, 7.0, True))
            painter.setPen(QColor(config.get("colors", {}).get("speed", "#FFFFFF")))
            draw_text_legible(painter, speed_rect, Qt.AlignmentFlag.AlignCenter, speed_text)
        else:
            preferred = min(inner.height() * 0.68, inner.width() * 0.88) * gear_scale
            painter.setFont(self._fit(config, inner, gear, preferred, 9.0, True))
            painter.setPen(gear_color)
            draw_text_legible(painter, inner, Qt.AlignmentFlag.AlignCenter, gear)

    def _wheel(
        self, painter: QPainter, rect: QRectF, data: DriverPanelViewData,
        colors: dict[str, QColor], text: QColor, config: dict[str, Any], scale: float,
    ) -> None:
        elements = config.get("elements", {})
        center = QPointF(rect.center().x(), rect.center().y())
        wheel_scale = max(0.35, min(2.0, float(config.get("steering_size_scale", 1.0))))
        # Limitado a secao: a 200% o aro invadia marcha/pedais.
        # Reserva para a bolinha do marcador e a espessura do aro.
        marker_scale_cap = max(
            0.35, min(2.5, float(config.get("steering_marker_scale", 1.0))))
        section_radius = min(rect.width(), rect.height()) / 2.0
        radius = min(
            max(7.0 * scale,
                min(rect.width() * 0.39, rect.height() * 0.43) * wheel_scale),
            max(1.0, section_radius / (1.0 + 0.10 * marker_scale_cap)),
        )
        angle = data.steering * float(config.get("steering_visual_degrees", 180))
        color_cfg = config.get("colors", {})
        style = str(config.get("steering_style", "Circular"))
        wheel_color = QColor(color_cfg.get("wheel", "#292929"))

        if config_bool(elements.get("steering", True), True):
            line_width = steering_ring_line_width(
                config.get("steering_line_width", 4.0), scale
            )
            custom_image = str(config.get("custom_wheel_image", "")).strip()
            image_is_valid = (
                style == "Imagem personalizada"
                and bool(custom_image)
                and Path(custom_image).is_file()
            )

            if style != "Somente ângulo":
                # Aro quase da cor do painel (ex.: #1A1A1A sobre preto no
                # Alto contraste) ganha halo claro por baixo, preservando
                # a cor configurada do volante.
                if contrast_ratio(
                    wheel_color.name(),
                    str(color_cfg.get("background", "#000000")),
                ) < 2.0:
                    painter.save()
                    painter.translate(center)
                    painter.rotate(angle)
                    painter.setPen(QPen(
                        QColor(color_cfg.get("muted", "#E8E8E8")),
                        line_width + max(2.0, 2.0 * scale),
                    ))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    if style == "GT":
                        painter.drawRoundedRect(
                            QRectF(-radius, -radius * 0.78, radius * 2.0, radius * 1.56),
                            radius * 0.28, radius * 0.28,
                        )
                    elif style == "Fórmula":
                        painter.drawRoundedRect(
                            QRectF(-radius, -radius * 0.62, radius * 2.0, radius * 1.24),
                            radius * 0.16, radius * 0.16,
                        )
                    elif not image_is_valid:
                        painter.drawEllipse(QPointF(0.0, 0.0), radius, radius)
                    painter.restore()
                painter.save()
                painter.translate(center)
                painter.rotate(angle)
                if image_is_valid:
                    wheel_image = QImage(custom_image)
                    if not wheel_image.isNull():
                        painter.drawImage(
                            QRectF(-radius, -radius, radius * 2.0, radius * 2.0),
                            wheel_image,
                        )
                    else:
                        painter.setPen(QPen(wheel_color, line_width))
                        painter.setBrush(Qt.BrushStyle.NoBrush)
                        painter.drawEllipse(QPointF(0.0, 0.0), radius, radius)
                elif style == "GT":
                    painter.setPen(QPen(wheel_color, line_width))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawRoundedRect(
                        QRectF(-radius, -radius * 0.78, radius * 2.0, radius * 1.56),
                        radius * 0.28, radius * 0.28,
                    )
                elif style == "Fórmula":
                    painter.setPen(QPen(wheel_color, line_width))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawRoundedRect(
                        QRectF(-radius, -radius * 0.62, radius * 2.0, radius * 1.24),
                        radius * 0.16, radius * 0.16,
                    )
                else:
                    # Circular é o padrão atual: apenas o aro, sem raios ou cubo.
                    painter.setPen(QPen(wheel_color, line_width))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawEllipse(QPointF(0.0, 0.0), radius, radius)
                painter.restore()

            # A bolinha amarela acompanha o contorno do volante e gira com o ângulo.
            if config_bool(elements.get("steering_marker", True), True):
                marker_angle = math.radians(angle)
                marker_center = QPointF(
                    center.x() + radius * math.sin(marker_angle),
                    center.y() - radius * math.cos(marker_angle),
                )
                marker_scale = max(0.35, min(2.5, float(config.get("steering_marker_scale", 1.0))))
                marker_radius = max(3.5 * scale, radius * 0.10 * marker_scale)
                painter.setPen(QPen(QColor("#050505"), max(0.7, 1.0 * scale)))
                painter.setBrush(QColor(color_cfg.get("steering_marker", "#FFD21F")))
                painter.drawEllipse(marker_center, marker_radius, marker_radius)

        speed_position = str(config.get("speed_position", "inside"))
        gear_visible = config_bool(elements.get("gear", True), True)
        draw_speed_inside = speed_position == "inside" or not gear_visible
        if config_bool(elements.get("speed", True), True) and draw_speed_inside:
            unit = str(config.get("speed_unit", "km/h"))
            speed_value = convert_speed_kmh(data.speed_kmh, unit)
            speed_text = f"{speed_value:.0f}"
            speed_scale = max(0.35, min(3.0, float(config.get("speed_font_scale", 1.0))))
            speed_rect = QRectF(
                center.x() - radius * 0.82,
                center.y() - radius * 0.52,
                radius * 1.64,
                radius * 1.04,
            )
            preferred = radius * 0.62 * speed_scale
            painter.setFont(self._fit(config, speed_rect, speed_text, preferred, 8.0, True))
            painter.setPen(text)
            draw_text_legible(painter, speed_rect, Qt.AlignmentFlag.AlignCenter, speed_text)

    @staticmethod
    def _font(config: dict[str, Any], pixels: float, bold: bool = False) -> QFont:
        font_config = config.get("font", {})
        family = str(font_config.get("family", "Segoe UI"))
        font_scale = max(0.65, min(1.8, float(font_config.get("scale", 1.0))))
        font = QFont(family)
        font.setPixelSize(max(1, int(pixels * font_scale)))
        font.setBold(bold)
        # RPM/marcha/velocidade/pedais estáveis, sem tremer de largura.
        return apply_tabular_numbers(font)

    def _fit(
        self, config: dict[str, Any], rect: QRectF, value: str,
        preferred: float, minimum: float, bold: bool = False,
    ) -> QFont:
        # Sem piso que transborda e conferindo altura tambem:
        # fonte a 250-300% cortava pelo topo da secao.
        size = max(1.0, preferred)
        while size > 1.0:
            font = self._font(config, size, bold)
            if (
                measure_text_width(font, value) <= rect.width() * 0.98
                and measure_text_height(font) <= rect.height() * 0.98
            ):
                return font
            size -= 1
        return self._font(config, 1.0, bold)

    @staticmethod
    def _format_gear(gear: int) -> str:
        return "R" if gear < 0 else "N" if gear == 0 else str(gear)
