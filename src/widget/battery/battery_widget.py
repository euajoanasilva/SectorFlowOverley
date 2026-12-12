#  SectorFlow is an open-source overlay application for racing simulation.
#  Copyright (C) 2022-2026 SectorFlow developers
#  Based on TinyPedal - Copyright (C) 2022-2026 TinyPedal developers
#
#  This file is part of SectorFlow.
#
#  This program is free software: you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.

from __future__ import annotations

from typing import Any

from PySide6.QtCore import (
    QPoint,
    QLineF,
    QRectF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QMouseEvent,
    QPaintEvent,
    QPainter,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from src.widget.base.style import (
    apply_tabular_numbers,
    draw_text_legible,
    legible_panel_opacity,
    opaque_enough,
    resolve_tokens,
    rgba_css,
)

from .battery_models import (
    BatteryViewData,
)
from .battery_tracker import (
    BatteryLapTracker,
)
from src.ui.performance import (
    StructuralGate,
    set_stylesheet_if_changed,
    structural_signature,
)
from src.widget.base.config_defaults import config_bool
from src.widget.base.text_fit import (
    clamp_geometry,
    measure_text_width,
    resize_width_from_delta,
)
from src.widget.base.units import format_temperature_c


class BatteryGauge(QWidget):
    def __init__(
        self,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        self.charge_pct = 0.0
        self.motor_state = 0
        self.low_threshold = 10.0
        self.high_threshold = 95.0
        self.colors: dict[
            str,
            str,
        ] = {}
        self.scale = 1.0
        self.info_lines: list[str] = []
        self.config: dict[str, Any] = {}
        self.setSizePolicy(
            QSizePolicy.Policy.Fixed,
            QSizePolicy.Policy.Fixed,
        )

    def set_data(
        self,
        charge_pct: float,
        motor_state: int,
        config: dict[str, Any],
        scale: float,
        info_lines: list[str] | None = None,
    ) -> None:
        self.info_lines = list(info_lines or [])
        self.charge_pct = max(
            0.0,
            min(
                100.0,
                float(charge_pct),
            ),
        )
        self.motor_state = int(
            motor_state
        )
        self.low_threshold = float(
            config.get(
                "low_battery_threshold",
                10.0,
            )
        )
        self.high_threshold = float(
            config.get(
                "high_battery_threshold",
                95.0,
            )
        )
        self.config = config
        self.colors = dict(
            config.get(
                "colors",
                {},
            )
        )
        self.scale = max(
            0.05,
            float(scale),
        )
        width = max(
            1,
            round(
                float(
                    config.get(
                        "battery_base_width",
                        62,
                    )
                )
                * self.scale
            ),
        )
        height = max(
            1,
            round(
                float(
                    config.get(
                        "battery_base_height",
                        154,
                    )
                )
                * self.scale
            ),
        )
        self.setFixedSize(
            width,
            height,
        )
        self.update()

    def _fill_color(self) -> QColor:
        if self.motor_state == 3:
            return QColor(
                self.colors.get(
                    "regen",
                    "#16C784",
                )
            )

        if (
            self.charge_pct
            >= self.high_threshold
        ):
            return QColor(
                self.colors.get(
                    "high",
                    "#9333EA",
                )
            )

        if (
            self.charge_pct
            <= self.low_threshold
        ):
            return QColor(
                self.colors.get(
                    "low",
                    "#DC2626",
                )
            )

        return QColor(
            self.colors.get(
                "normal",
                "#2563EB",
            )
        )

    def paintEvent(
        self,
        event: QPaintEvent,
    ) -> None:
        del event

        painter = QPainter(self)
        painter.setRenderHint(
            QPainter.RenderHint.Antialiasing,
            True,
        )

        w = float(
            self.width()
        )
        h = float(
            self.height()
        )
        s = self.scale
        text_height = max(
            18.0,
            30.0 * s,
        )
        battery_area_h = max(
            40.0,
            h - text_height,
        )

        nipple_h = max(
            3.0,
            battery_area_h * 0.055,
        )
        nipple_w = w * 0.40
        nipple_x = (
            w - nipple_w
        ) / 2.0
        nipple_y = max(
            1.0,
            2.0 * s,
        )

        body_x = max(
            2.0,
            4.0 * s,
        )
        body_y = (
            nipple_y
            + nipple_h
        )
        body_w = (
            w - body_x * 2.0
        )
        body_h = max(
            20.0,
            battery_area_h
            - body_y
            - max(
                2.0,
                3.0 * s,
            ),
        )
        # Contorno no estilo das referencias: grosso, cantos bem
        # arredondados e terminal centrado; espessura/raio ajustaveis.
        try:
            outline = float(self.config.get("gauge_border_width", 3) or 3)
        except (TypeError, ValueError):
            outline = 3.0
        try:
            corner = float(self.config.get("gauge_corner_radius", 10) or 10)
        except (TypeError, ValueError):
            corner = 10.0
        radius = max(2.0, min(corner * s, body_w / 2.0, body_h / 2.0))
        border_width = max(1.0, outline * s)

        body_rect = QRectF(body_x, body_y, body_w, body_h)
        # Interior do medidor com piso de opacidade (trilho uniforme da
        # base) e halo escuro sob a borda: a silhueta da bateria nao
        # some sobre fundo claro, e a faixa de carga continua semantica.
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(
            opaque_enough(
                str(self.colors.get(
                    "gauge_empty",
                    self.colors.get("bar_background", "#1A1A1A")))
            )
        )
        painter.drawRoundedRect(body_rect, radius, radius)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(
            QPen(QColor(0, 0, 0, 170), border_width + max(1.5, 2.0 * s))
        )
        painter.drawRoundedRect(body_rect, radius, radius)
        painter.setPen(
            QPen(
                QColor(
                    self.colors.get(
                        "gauge_border",
                        "#FFFFFF",
                    )
                ),
                border_width,
            )
        )
        painter.drawRoundedRect(body_rect, radius, radius)

        painter.setPen(QPen(QColor(0, 0, 0, 170), max(1.0, 1.2 * s)))
        painter.setBrush(
            QBrush(
                QColor(
                    self.colors.get(
                        "gauge_terminal",
                        "#C8CDD4",
                    )
                )
            )
        )
        painter.drawRoundedRect(
            QRectF(
                nipple_x,
                nipple_y,
                nipple_w,
                nipple_h + 1.0,
            ),
            max(1.0, 2.0 * s),
            max(1.0, 2.0 * s),
        )

        fill_ratio = (
            self.charge_pct
            / 100.0
        )
        pad = max(
            2.0,
            4.0 * s,
        )
        maximum_fill_h = max(
            0.0,
            body_h - pad * 2.0,
        )
        fill_h = (
            maximum_fill_h
            * fill_ratio
        )

        if fill_h > 0.0:
            painter.setBrush(
                QBrush(
                    self._fill_color()
                )
            )
            fill_rect = QRectF(
                body_x + pad,
                body_y + body_h - pad - fill_h,
                body_w - pad * 2.0,
                fill_h,
            )
            painter.drawRoundedRect(
                fill_rect,
                max(1.0, 3.0 * s),
                max(1.0, 3.0 * s),
            )
            painter.setPen(QPen(QColor(0, 0, 0, 150), max(1.0, 1.2 * s)))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(
                fill_rect,
                max(1.0, 3.0 * s),
                max(1.0, 3.0 * s),
            )

        # Valores escolhidos dentro do desenho da bateria
        # (motor/regen kW, diferenca, voltas...), centrados no
        # corpo e legiveis sobre a carga ou o trilho.
        if self.info_lines:
            info_font = QFont(str(
                self.property("fontFamily") or "Bahnschrift Condensed"))
            info_font.setBold(True)
            info_font.setPixelSize(max(1, round(13 * s)))
            info_font = apply_tabular_numbers(info_font)
            widest = max(self.info_lines, key=len)
            while info_font.pixelSize() > 1 and (
                    measure_text_width(info_font, widest)
                    > body_w - pad * 2.0
                    or info_font.pixelSize() * 1.25
                    * len(self.info_lines) > body_h - pad * 2.0):
                info_font.setPixelSize(info_font.pixelSize() - 1)
            painter.setFont(info_font)
            painter.setPen(QPen(QColor(
                self.colors.get("text", "#F4F6F8"))))
            line_h = info_font.pixelSize() * 1.25
            top = body_y + (body_h - line_h * len(self.info_lines)) / 2.0
            for index, line in enumerate(self.info_lines):
                draw_text_legible(
                    painter,
                    QRectF(body_x + pad, top + index * line_h,
                           body_w - pad * 2.0, line_h),
                    Qt.AlignmentFlag.AlignCenter,
                    line,
                )

        font = QFont(
            str(
                self.property(
                    "fontFamily"
                )
                or "Bahnschrift Condensed"
            )
        )
        font.setBold(True)
        font.setPixelSize(
            max(
                1,
                round((26 if str(self.config.get('display_model','custom'))=='percent' else 18) * s),
            )
        )
        font = apply_tabular_numbers(font)
        while font.pixelSize() > 1 and measure_text_width(
            font, "100%"
        ) > w:
            font.setPixelSize(font.pixelSize() - 1)
        painter.setFont(font)
        painter.setPen(
            QPen(
                QColor(
                    self.colors.get(
                        "text",
                        "#F4F6F8",
                    )
                )
            )
        )
        draw_text_legible(
            painter,
            QRectF(0, battery_area_h, w, h - battery_area_h),
            Qt.AlignmentFlag.AlignCenter,
            f"{self.charge_pct:.0f}%",
        )


class ComparisonBar(QWidget):
    def __init__(
        self,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        self.delta: float | None = None
        self.maximum = 2.0
        self.colors: dict[
            str,
            str,
        ] = {}
        self.scale = 1.0
        self.setMinimumHeight(10)

    def set_data(
        self,
        delta: float | None,
        config: dict[str, Any],
        scale: float,
    ) -> None:
        self.delta = delta
        self.maximum = max(
            0.1,
            float(
                config.get(
                    "comparison_max_delta_pct",
                    2.0,
                )
            ),
        )
        self.colors = dict(
            config.get(
                "colors",
                {},
            )
        )
        self.scale = max(
            0.35,
            float(scale),
        )
        self.setFixedHeight(
            max(
                10,
                round(18 * self.scale),
            )
        )
        self.update()

    def paintEvent(
        self,
        event: QPaintEvent,
    ) -> None:
        del event

        painter = QPainter(self)
        painter.setRenderHint(
            QPainter.RenderHint.Antialiasing
        )
        rect = QRectF(
            self.rect()
        ).adjusted(
            1,
            2,
            -1,
            -2,
        )
        radius = max(
            2.0,
            4.0 * self.scale,
        )

        # Trilho uniforme com piso de opacidade e contorno escuro.
        painter.setBrush(
            opaque_enough(
                str(self.colors.get("bar_background", "#191F26"))
            )
        )
        painter.setPen(QPen(QColor(0, 0, 0, 170), max(1.0, 1.2 * self.scale)))
        painter.drawRoundedRect(
            rect,
            radius,
            radius,
        )

        center = rect.center().x()
        # Halo sob a linha central (amarela some sobre fundo claro).
        painter.setPen(
            QPen(QColor(0, 0, 0, 190), max(2.0, 3.5 * self.scale))
        )
        painter.drawLine(QLineF(center, rect.top(), center, rect.bottom()))
        painter.setPen(
            QPen(
                QColor(
                    self.colors.get(
                        "bar_center",
                        "#43BDCA",
                    )
                ),
                max(
                    1.0,
                    1.5 * self.scale,
                ),
            )
        )
        painter.drawLine(
            QLineF(
                center,
                rect.top(),
                center,
                rect.bottom(),
            )
        )

        if self.delta is None:
            return

        normalized = max(
            -1.0,
            min(
                1.0,
                self.delta
                / self.maximum,
            ),
        )
        half = rect.width() / 2.0
        width = abs(
            normalized
        ) * half

        if width <= 0.5:
            return

        # Menos consumo que a volta anterior = esquerda e verde.
        if normalized < 0.0:
            fill = QRectF(
                center - width,
                rect.top(),
                width,
                rect.height(),
            )
            color = QColor(
                self.colors.get(
                    "better",
                    "#16C784",
                )
            )
        else:
            fill = QRectF(
                center,
                rect.top(),
                width,
                rect.height(),
            )
            color = QColor(
                self.colors.get(
                    "worse",
                    "#EF4444",
                )
            )

        painter.setBrush(color)
        painter.setPen(QPen(QColor(0, 0, 0, 150), max(1.0, 1.2 * self.scale)))
        painter.drawRoundedRect(
            fill,
            radius,
            radius,
        )


class MetricCard(QFrame):
    def __init__(
        self,
        title: str,
        parent: QWidget | None = None,
        tier: str = "secondary",
    ) -> None:
        super().__init__(parent)
        # Hierarquia do painel: volta (primary) > energia
        # (secondary) > motor/detalhes (detail).
        self.tier = tier

        self.setObjectName(
            "BatteryMetricCard"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(
            4,
            3,
            4,
            3,
        )
        layout.setSpacing(0)

        self.title_label = QLabel(title)
        self.title_label.setObjectName(
            f"BatteryMetricTitle{tier.capitalize()}"
        )
        self.title_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        self.value_label = QLabel("--")
        self.value_label.setObjectName(
            f"BatteryMetricValue{tier.capitalize()}"
        )
        self.value_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        layout.addWidget(
            self.title_label
        )
        layout.addWidget(
            self.value_label
        )
        self._layout = layout

    def set_value(
        self,
        value: str,
        color: str | None = None,
    ) -> None:
        self.value_label.setText(
            value
        )

        set_stylesheet_if_changed(
            self.value_label,
            f"color: {color};" if color else "",
        )


class BatteryWidget(QWidget):
    geometry_changed = Signal(
        str,
        float,
        float,
        float,
        float,
    )
    selected = Signal(str)

    BASE_WIDTH = 520.0
    COMPACT_BASE_WIDTH = 100.0

    def __init__(
        self,
        widget_id: str,
        config: dict[str, Any],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        self.widget_id = widget_id
        self.config = config
        self.tracker = BatteryLapTracker(
            config
        )
        self.view_data = (
            self.tracker.preview()
        )
        self.edit_mode = False

        self._dragging = False
        self._resizing = False
        self._drag_offset = QPoint()
        self._resize_start_global = QPoint()
        self._resize_start_width = 0
        self._resize_start_height = 0
        self._responsive_scale = 1.0
        self._metrics_pending = False
        self._metrics_gate = StructuralGate()
        self._fitting = False

        self.setWindowTitle(
            "Sector Flow Drive - Battery"
        )
        self.setAttribute(
            Qt.WidgetAttribute.WA_TranslucentBackground,
            True,
        )
        self.setAutoFillBackground(False)
        self.setMinimumWidth(290)
        self.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Fixed,
        )

        self.root_layout = QVBoxLayout(
            self
        )
        self.root_layout.setContentsMargins(
            0,
            0,
            0,
            0,
        )

        self.main_frame = QFrame()
        self.main_frame.setObjectName(
            "BatteryMainFrame"
        )
        self.main_frame.setAutoFillBackground(False)
        self.main_layout = QHBoxLayout(
            self.main_frame
        )
        self.root_layout.addWidget(
            self.main_frame
        )

        self.gauge = BatteryGauge()
        self.main_layout.addWidget(
            self.gauge,
            0,
            Qt.AlignmentFlag.AlignVCenter,
        )

        self.info_frame = QFrame()
        self.info_frame.setObjectName(
            "BatteryInfoFrame"
        )
        self.info_frame.setAutoFillBackground(False)
        self.info_layout = QVBoxLayout(
            self.info_frame
        )
        self.main_layout.addWidget(
            self.info_frame,
            1,
        )

        self.header_layout = QHBoxLayout()
        self.title_label = QLabel(
            "HYBRID BATTERY"
        )
        self.title_label.setObjectName(
            "BatteryTitle"
        )
        self.mode_label = QLabel("OFF")
        self.mode_label.setObjectName(
            "BatteryMode"
        )
        self.mode_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        self.header_layout.addWidget(
            self.title_label
        )
        self.header_layout.addStretch()
        self.header_layout.addWidget(
            self.mode_label
        )
        self.info_layout.addLayout(
            self.header_layout
        )

        def section(title, grid, extra=None):
            frame = QFrame()
            frame.setObjectName("BatterySection")
            layout = QVBoxLayout(frame)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(2)
            header = QLabel(title)
            header.setObjectName("BatterySectionTitle")
            layout.addWidget(header)
            layout.addLayout(grid)
            if extra is not None:
                layout.addWidget(extra)
            self.info_layout.addWidget(frame)
            return frame, header, layout

        self.primary_grid = QGridLayout()
        self.this_card = MetricCard("THIS LAP", tier="primary")
        self.last_card = MetricCard("LAST LAP", tier="primary")
        self.delta_card = MetricCard("VS LAST", tier="primary")
        for column, card in enumerate(
                (self.this_card, self.last_card, self.delta_card)):
            self.primary_grid.addWidget(card, 0, column)
            self.primary_grid.setColumnStretch(column, 1)
        self.comparison_bar = ComparisonBar()
        (self.lap_section, self.lap_section_title,
         self.lap_section_layout) = section(
            "LAP", self.primary_grid, self.comparison_bar)

        self.secondary_grid = QGridLayout()
        self.drain_card = MetricCard("DRAIN")
        self.regen_card = MetricCard("REGEN")
        self.projected_card = MetricCard("EST/LAP")
        self.laps_card = MetricCard("LAPS LEFT")
        for column, card in enumerate(
                (self.drain_card, self.regen_card,
                 self.projected_card, self.laps_card)):
            self.secondary_grid.addWidget(card, 0, column)
            self.secondary_grid.setColumnStretch(column, 1)
        (self.energy_section, self.energy_section_title,
         self.energy_section_layout) = section(
            "ENERGY", self.secondary_grid)

        self.details_grid = QGridLayout()
        self.motor_power_card = MetricCard("MOTOR", tier="detail")
        self.regen_kw_card = MetricCard("REGEN kW", tier="detail")
        self.motor_temp_card = MetricCard("TEMP", tier="detail")
        self.virtual_energy_card = MetricCard("VIRTUAL", tier="detail")
        self.lap_progress_card = MetricCard("LAP %", tier="detail")
        for column, card in enumerate(
                (self.motor_power_card, self.regen_kw_card,
                 self.motor_temp_card, self.virtual_energy_card,
                 self.lap_progress_card)):
            self.details_grid.addWidget(card, 0, column)
            self.details_grid.setColumnStretch(column, 1)
        (self.motor_section, self.motor_section_title,
         self.motor_section_layout) = section(
            "MOTOR", self.details_grid)

        self.apply_config()
        self._render()

    def _background_enabled(self) -> bool:
        # Config antiga pode nao ter a chave (nasce ligada, como
        # antes) ou guardar "false"/0/"off" como texto/numero.
        return config_bool(
            self.config.get("background_enabled", True), True)

    def _panel_background_enabled(self) -> bool:
        return config_bool(
            self.config.get("panel_background_enabled", True), True)

    def _outer_margin(self, scale: float) -> int:
        # So bateria + porcentagem, sem fundo: a janela abraca o
        # desenho (margem minima p/ borda de edicao/sombra do
        # texto), sem a caixa transparente larga ao redor. Continua
        # arrastavel/redimensionavel no modo edicao.
        if getattr(self, "_compact_mode", False) and not (
                self._background_enabled()):
            return max(2, round(2 * scale))
        return max(4, round(12 * scale))

    def apply_config(self) -> None:
        self.tracker.update_config(
            self.config
        )
        self.setWindowOpacity(
            max(
                0.10,
                min(
                    1.0,
                    float(
                        self.config.get(
                            "opacity",
                            1.0,
                        )
                    ),
                ),
            )
        )
        self.comparison_bar.setVisible(
            config_bool(self.config.get(
                    "show_comparison_bar",
                    True,
                ), True)
        )
        self.this_card.setVisible(
            config_bool(self.config.get(
                    "show_current_lap_use",
                    True,
                ), True)
        )
        self.last_card.setVisible(
            config_bool(self.config.get(
                    "show_last_lap_use",
                    True,
                ), True)
        )
        self.delta_card.setVisible(
            config_bool(self.config.get(
                    "show_delta_vs_last",
                    True,
                ), True)
        )
        self.drain_card.setVisible(
            config_bool(self.config.get(
                    "show_drain",
                    True,
                ), True)
        )
        self.regen_card.setVisible(
            config_bool(self.config.get(
                    "show_regen",
                    True,
                ), True)
        )
        self.projected_card.setVisible(
            config_bool(self.config.get(
                    "show_projected_use",
                    True,
                ), True)
        )
        self.laps_card.setVisible(
            config_bool(self.config.get(
                    "show_laps_remaining",
                    True,
                ), True)
        )
        detail_options = (
            (
                self.motor_power_card,
                "show_motor_power",
                True,
            ),
            (
                self.regen_kw_card,
                "show_regen_kw",
                True,
            ),
            (
                self.motor_temp_card,
                "show_motor_temperature",
                True,
            ),
            (
                self.virtual_energy_card,
                "show_virtual_energy",
                False,
            ),
            (
                self.lap_progress_card,
                "show_lap_progress",
                False,
            ),
        )
        for card, option, default in detail_options:
            card.setVisible(
                config_bool(self.config.get(option, default), default)
            )

        model = str(self.config.get("display_model", "custom"))
        if model == "percent":
            for card in (self.this_card, self.last_card, self.delta_card,
                         self.drain_card, self.regen_card,
                         self.projected_card, self.laps_card,
                         *(c for c, _, _ in detail_options)):
                card.setVisible(False)
            self.comparison_bar.setVisible(False)
        elif model == "kw_arrow":
            for card in (self.this_card, self.last_card, self.drain_card,
                         self.regen_card, self.projected_card,
                         self.laps_card, self.motor_temp_card,
                         self.virtual_energy_card, self.lap_progress_card):
                card.setVisible(False)
            self.delta_card.setVisible(True)
            self.motor_power_card.setVisible(True)
            self.regen_kw_card.setVisible(True)
            self.comparison_bar.setVisible(False)
        # Modelo "full" nao forca mais os blocos: cada bloco segue
        # o interruptor do editor (escolher o modelo no editor liga
        # os blocos principais uma vez; depois da para desligar
        # qualquer um sem trocar de modelo).
        show_titles = (
            config_bool(self.config.get("show_section_titles", True), True)
            and model not in ("percent", "kw_arrow"))
        for frame, header, cards in (
                (self.lap_section, self.lap_section_title,
                 (self.this_card, self.last_card, self.delta_card,
                  self.comparison_bar)),
                (self.energy_section, self.energy_section_title,
                 (self.drain_card, self.regen_card,
                  self.projected_card, self.laps_card)),
                (self.motor_section, self.motor_section_title,
                 tuple(card for card, _, _ in detail_options))):
            visible = any(not card.isHidden() for card in cards)
            frame.setVisible(visible)
            header.setVisible(show_titles and visible)
        optional_widgets = (
            self.comparison_bar,
            self.this_card,
            self.last_card,
            self.delta_card,
            self.drain_card,
            self.regen_card,
            self.projected_card,
            self.laps_card,
            *(card for card, _, _ in detail_options),
        )
        was_compact = getattr(
            self,
            "_compact_mode",
            False,
        )
        self._compact_mode = not any(
            not widget.isHidden()
            for widget in optional_widgets
        )
        if self._compact_mode and not was_compact:
            self._compact_needs_fit = True
        self.info_frame.setVisible(not self._compact_mode)
        self.setMinimumWidth(
            1 if self._compact_mode else 290
        )
        self._schedule_metrics()
        self._render()

    def update_config(
        self,
        config: dict[str, Any],
    ) -> None:
        self.config = config
        self.apply_config()
        if (
            not config_bool(config.get("hide_when_unavailable", True), True)
            and config_bool(config.get("enabled", True), True)
            and not self.isVisible()
        ):
            self.show()

    def apply_normalized_geometry(
        self,
        screen_geometry,
    ) -> None:
        position = self.config.get(
            "position",
            {},
        )
        size = self.config.get(
            "size",
            {},
        )
        scale = max(
            0.35,
            float(
                self.config.get(
                    "scale",
                    1.0,
                )
            ),
        )
        width = max(
            self.minimumWidth(),
            int(
                screen_geometry.width()
                * float(
                    size.get(
                        "width",
                        0.27,
                    )
                )
                * scale
            ),
        )
        # A largura salva pelo editor representa a escolha do usuário.
        # No modo compacto ela não deve ser substituída pelo ajuste inicial.
        self._compact_needs_fit = False
        x = int(
            screen_geometry.left()
            + screen_geometry.width()
            * float(
                position.get(
                    "x",
                    0.05,
                )
            )
        )
        y = int(
            screen_geometry.top()
            + screen_geometry.height()
            * float(
                position.get(
                    "y",
                    0.18,
                )
            )
        )
        clamped = clamp_geometry(
            x, y, width, max(100, self.height()),
            screen_geometry.left(), screen_geometry.top(),
            screen_geometry.width(), screen_geometry.height(),
            minimum_width=self.minimumWidth(),
            minimum_height=1,
        )
        self.setGeometry(*clamped)
        self._schedule_metrics()

    def update_from_session(
        self,
        session: Any,
    ) -> None:
        self.view_data = (
            self.tracker.update(
                session
            )
        )

        hide_unsupported = config_bool(self.config.get(
                "hide_when_unavailable",
                True,
            ), True)

        if (
            hide_unsupported
            and not self.view_data.available
            and not self.edit_mode
        ):
            self.hide()
        elif config_bool(self.config.get(
                "enabled",
                True,
            ), True) and (
            self.view_data.available or not hide_unsupported
        ):
            # Desligar "ocultar quando indisponivel" no editor traz o
            # widget de volta mesmo sem bateria no carro atual.
            self.show()

        self._render()

    def _gauge_info_lines(self) -> list[str]:
        """Valores ligados para aparecer dentro da bateria."""
        data = self.view_data
        lines = []
        if config_bool(self.config.get(
                "gauge_show_motor_power", False), False):
            lines.append(f"{abs(data.motor_power_kw):.0f} kW")
        if config_bool(self.config.get(
                "gauge_show_regen_kw", False), False):
            lines.append(f"{data.regen_kw:.0f} kW")
        if config_bool(self.config.get(
                "gauge_show_delta", False), False):
            lines.append("--" if data.delta_vs_last_pct is None
                         else f"{data.delta_vs_last_pct:+.2f}%")
        if config_bool(self.config.get(
                "gauge_show_laps_remaining", False), False):
            lines.append("--" if data.laps_remaining is None
                         else f"{data.laps_remaining:.1f} L")
        if config_bool(self.config.get(
                "gauge_show_motor_temperature", False), False):
            lines.append(format_temperature_c(
                data.motor_temp_c,
                self.config.get("temperature_unit", "C"), 0,
                bare_degree=True))
        if config_bool(self.config.get(
                "gauge_show_virtual_energy", False), False):
            lines.append(f"{data.virtual_energy_pct:.0f}% VE")
        return lines

    def _render(self) -> None:
        data = self.view_data
        colors = self.config.get(
            "colors",
            {},
        )

        self.gauge.set_data(
            data.charge_pct,
            data.motor_state,
            self.config,
            self._responsive_scale,
            self._gauge_info_lines(),
        )
        self.mode_label.setText(
            data.motor_state_text
        )

        mode_color = colors.get(
            "mode_idle",
            "#9CA3AF",
        )
        if data.motor_state == 2:
            mode_color = colors.get(
                "mode_boost",
                "#A855F7",
            )
        elif data.motor_state == 3:
            mode_color = colors.get(
                "mode_regen",
                "#16C784",
            )
        set_stylesheet_if_changed(
            self.mode_label,
            f"color: {mode_color};",
        )

        self.this_card.set_value(
            f"{data.current.net_use_pct:.2f}%"
        )
        self.last_card.set_value(
            (
                f"{data.last.net_use_pct:.2f}%"
                if data.last.completed
                else "--"
            )
        )

        if data.delta_vs_last_pct is None:
            self.delta_card.set_value(
                "--"
            )
        else:
            delta = (
                data.delta_vs_last_pct
            )
            delta_color = (
                colors.get(
                    "better",
                    "#16C784",
                )
                if delta <= 0.0
                else colors.get(
                    "worse",
                    "#EF4444",
                )
            )
            value = f"{delta:+.2f}%"
            if config_bool(self.config.get("show_delta_arrow", True), True):
                arrow = "\u25b2" if delta > 0 else "\u25bc" if delta < 0 else "\u25ac"
                arrow_color = colors.get(
                    "delta_arrow_up" if delta > 0 else "delta_arrow_down",
                    delta_color,
                )
                span = f'<span style="color:{arrow_color}">{arrow}</span>'
                value = (f"{value} {span}" if str(self.config.get(
                    "delta_arrow_position", "before")) == "after"
                    else f"{span} {value}")
            self.delta_card.set_value(value, delta_color)

        self.drain_card.set_value(
            f"{data.current.drain_pct:.2f}%"
        )
        self.regen_card.set_value(
            f"{data.current.regen_pct:.2f}%"
        )
        self.projected_card.set_value(
            (
                f"{data.projected_lap_use_pct:.2f}%"
                if data.projected_lap_use_pct
                is not None
                else "--"
            )
        )
        self.laps_card.set_value(
            (
                f"{data.laps_remaining:.1f}"
                if data.laps_remaining
                is not None
                else "--"
            )
        )

        self.comparison_bar.set_data(
            data.delta_vs_last_pct,
            self.config,
            self._responsive_scale,
        )

        self.motor_power_card.set_value(
            f"{abs(data.motor_power_kw):.0f} kW"
        )
        self.regen_kw_card.set_value(
            f"{data.regen_kw:.0f} kW"
        )
        self.motor_temp_card.set_value(
            format_temperature_c(data.motor_temp_c, self.config.get("temperature_unit","C"),0,bare_degree=True)
        )
        self.virtual_energy_card.set_value(
            f"{data.virtual_energy_pct:.0f}%"
        )
        self.lap_progress_card.set_value(
            f"{data.lap_progress_pct:.0f}%"
        )
        self._schedule_metrics()

    def resizeEvent(
        self,
        event: QResizeEvent,
    ) -> None:
        super().resizeEvent(event)
        self._schedule_metrics()

    def _schedule_metrics(self) -> None:
        if self._metrics_pending:
            return

        self._metrics_pending = True
        QTimer.singleShot(
            0,
            self._apply_responsive_metrics,
        )

    def _apply_responsive_metrics(
        self,
    ) -> None:
        self._metrics_pending = False
        # Fase B: atualizacao comum nao reaplica layout/estilo.
        if not self._metrics_gate.should_apply(
            structural_signature(
                self.width(),
                self.config,
                (
                    bool(getattr(self, "_compact_mode", False)),
                    not self.info_frame.isHidden(),
                ),
            )
        ):
            return
        minimum = max(
            0.35,
            float(
                self.config.get(
                    "responsive_min_scale",
                    0.55,
                )
            ),
        )
        maximum = max(
            minimum,
            float(
                self.config.get(
                    "responsive_max_scale",
                    2.20,
                )
            ),
        )
        internal = max(
            0.50,
            float(
                self.config.get(
                    "internal_scale",
                    1.0,
                )
            ),
        )
        reference_width = (
            self.COMPACT_BASE_WIDTH
            if getattr(self, "_compact_mode", False)
            else self.BASE_WIDTH
        )
        self._responsive_scale = max(
            minimum,
            min(
                maximum,
                self.width()
                / reference_width
                * internal,
            ),
        )
        # Fator comum pela necessidade medida na fonte real: fonte
        # maior/larga (editor ate 36px) com a largura minima cortava
        # os cartoes porque a stylesheet nao tinha fit nenhum. Se o
        # conteudo medido nao couber, tudo encolhe pelo mesmo fator
        # (inclusive abaixo da escala minima responsiva).
        need = self._measured_width_need(self._responsive_scale)
        if need > self.width() and need > 0:
            self._responsive_scale *= self.width() / need
        s = self._responsive_scale
        margin = self._outer_margin(s)
        gap = max(
            2,
            round(6 * s),
        )

        self.main_layout.setContentsMargins(
            margin,
            margin,
            margin,
            margin,
        )
        self.main_layout.setSpacing(
            gap
        )
        self.info_layout.setContentsMargins(
            0,
            0,
            0,
            0,
        )
        self.info_layout.setSpacing(
            max(
                2,
                round(7 * s),
            )
        )
        for layout in (self.lap_section_layout,
                       self.energy_section_layout,
                       self.motor_section_layout):
            layout.setSpacing(max(1, round(2 * s)))
        self.header_layout.setSpacing(
            gap
        )
        self.primary_grid.setHorizontalSpacing(
            gap
        )
        self.primary_grid.setVerticalSpacing(
            gap
        )
        self.secondary_grid.setHorizontalSpacing(
            gap
        )
        self.secondary_grid.setVerticalSpacing(
            gap
        )
        self.details_grid.setHorizontalSpacing(gap)
        self.details_grid.setVerticalSpacing(gap)

        card_margin = max(
            2,
            round(4 * s),
        )
        for card in (
            self.this_card,
            self.last_card,
            self.delta_card,
            self.drain_card,
            self.regen_card,
            self.projected_card,
            self.laps_card,
            self.motor_power_card,
            self.regen_kw_card,
            self.motor_temp_card,
            self.virtual_energy_card,
            self.lap_progress_card,
        ):
            card._layout.setContentsMargins(
                card_margin,
                max(
                    1,
                    round(2 * s),
                ),
                card_margin,
                max(
                    1,
                    round(2 * s),
                ),
            )

        self.gauge.setProperty(
            "fontFamily",
            str(
                self.config.get(
                    "font_name",
                    "Bahnschrift Condensed",
                )
            ),
        )
        self.gauge.set_data(
            self.view_data.charge_pct,
            self.view_data.motor_state,
            self.config,
            s,
            self._gauge_info_lines(),
        )
        self.comparison_bar.set_data(
            self.view_data.delta_vs_last_pct,
            self.config,
            s,
        )
        self._apply_style(s)
        QTimer.singleShot(
            0,
            self._fit_content,
        )

    def _measured_width_need(self, scale: float) -> float:
        """Largura que o conteudo pede na fonte real escolhida."""
        import re as _re

        font_name = str(self.config.get(
            "font_name", "Bahnschrift Condensed"))
        try:
            base_font = max(1, int(self.config.get("font_size", 14)))
        except (TypeError, ValueError):
            base_font = 14

        def font_for(ratio: float) -> QFont:
            font = QFont(font_name)
            font.setBold(True)
            font.setPixelSize(max(1, round(base_font * ratio * scale)))
            return apply_tabular_numbers(font)

        title_font = font_for(0.88)
        small_font = font_for(0.58)
        tier_fonts = {
            "primary": (font_for(0.58), font_for(1.02)),
            "secondary": (font_for(0.55), font_for(0.90)),
            "detail": (font_for(0.52), font_for(0.80)),
        }
        margin = float(self._outer_margin(scale))
        gap = max(1.0, round(6 * scale))
        card_margin = max(1.0, round(4 * scale))
        gauge_width = max(1.0, float(
            self.config.get("battery_base_width", 62) or 62) * scale)
        if getattr(self, "_compact_mode", False):
            return 2 * margin + gauge_width

        def card_need(card) -> float:
            plain = _re.sub(r"<[^>]+>", "", card.value_label.text() or "--")
            value = _re.sub(r"\d", "8", plain)
            if len(value) < 6:
                value = "-88.88%"
            if card is self.delta_card and config_bool(
                    self.config.get("show_delta_arrow", True), True):
                value = "\u25b2 " + value
            card_title_font, card_value_font = tier_fonts[card.tier]
            return max(
                measure_text_width(card_title_font,
                                   card.title_label.text()),
                measure_text_width(card_value_font, value),
            ) + 2 * card_margin + 2

        def row_need(cards) -> float:
            visible = [c for c in cards if not c.isHidden()]
            if not visible:
                return 0.0
            return sum(card_need(c) for c in visible) + gap * (
                len(visible) - 1)

        header_need = (
            measure_text_width(title_font, self.title_label.text())
            + gap
            + measure_text_width(small_font, "REGEN")
            + 2 * max(1.0, round(4 * scale))
        )
        info_need = max(
            header_need,
            row_need((self.this_card, self.last_card, self.delta_card)),
            row_need((self.drain_card, self.regen_card,
                      self.projected_card, self.laps_card)),
            row_need((self.motor_power_card, self.regen_kw_card,
                      self.motor_temp_card, self.virtual_energy_card,
                      self.lap_progress_card)),
        )
        return 2 * margin + gauge_width + gap + info_need

    def _apply_style(
        self,
        scale: float,
    ) -> None:
        colors = self.config.get(
            "colors",
            {},
        )
        tokens = resolve_tokens(self.config)
        # Fundo com piso de opacidade: config legada com alfa baixo
        # no hex (ou background_opacity pequeno) deixava o fundo cru
        # quase transparente sobre o jogo claro.
        background = rgba_css(
            opaque_enough(str(colors.get(
                "background", tokens.background))).name(
                QColor.NameFormat.HexRgb),
            legible_panel_opacity(
                self.config.get("background_opacity", 0.94)),
        )
        panel = rgba_css(
            opaque_enough(str(colors.get(
                "panel", tokens.panel))).name(QColor.NameFormat.HexRgb),
            legible_panel_opacity(
                self.config.get("panel_opacity", 0.94)),
        )
        background_enabled = self._background_enabled()
        panel_enabled = self._panel_background_enabled()
        if not background_enabled:
            background = "transparent"
            if getattr(self, "_compact_mode", False):
                # So bateria + porcentagem: nenhum painel/cartao
                # pode repintar uma caixa atras do desenho.
                panel = "transparent"
                panel_enabled = False
        if not panel_enabled:
            panel = "transparent"
        border = colors.get(
            "border",
            "#35404A",
        )
        accent = colors.get(
            "accent",
            "#43BDCA",
        )
        title = colors.get(
            "title",
            "#F4F6F8",
        )
        text = colors.get(
            "text",
            "#F4F6F8",
        )
        muted = colors.get(
            "muted",
            "#A7B0BA",
        )
        font_name = str(
            self.config.get(
                "font_name",
                "Bahnschrift Condensed",
            )
        )
        base_font = max(
            1,
            int(
                self.config.get(
                    "font_size",
                    14,
                )
            ),
        )
        title_size = max(
            1,
            round(
                base_font
                * 0.88
                * scale
            ),
        )
        value_size = max(1, round(base_font * 0.90 * scale))
        primary_value_size = max(1, round(base_font * 1.02 * scale))
        detail_value_size = max(1, round(base_font * 0.80 * scale))
        small_size = max(
            1,
            round(
                base_font
                * 0.58
                * scale
            ),
        )
        radius = max(
            4,
            round(tokens.border_radius * scale),
        )
        card_radius = max(
            3,
            round((tokens.border_radius - 4) * scale),
        )
        border_width = max(
            1,
            round(1 * scale),
        )
        mode_padding = max(
            2,
            round(4 * scale),
        )

        for label in self.findChildren(QLabel):
            font = label.font()
            font.setFamily(font_name)
            label.setFont(apply_tabular_numbers(font))

        self.setStyleSheet(
            f"""
            BatteryWidget {{
                background: transparent;
                border: none;
                font-family: "{font_name}";
            }}

            QFrame#BatteryMainFrame {{
                background-color: {background};
                border: {border_width if background_enabled else 0}px
                solid {border if background_enabled else "transparent"};
                border-top: {max(2, border_width) if background_enabled else 0}px solid {accent if background_enabled else "transparent"};
                border-radius: {radius}px;
            }}

            QFrame#BatteryInfoFrame {{
                background: transparent;
                border: none;
            }}

            QLabel {{
                color: {text};
                background: transparent;
                border: none;
                font-family: "{font_name}";
            }}

            QLabel#BatteryTitle {{
                color: {title};
                font-size: {title_size}px;
                font-weight: 900;
            }}

            QLabel#BatteryMode {{
                background-color: {panel};
                border: {border_width if panel_enabled else 0}px
                solid {border if panel_enabled else "transparent"};
                border-radius: {card_radius}px;
                padding: {mode_padding}px;
                font-size: {small_size}px;
                font-weight: 900;
            }}

            QFrame#BatteryMetricCard {{
                background-color: {panel};
                border: {border_width if panel_enabled else 0}px
                solid {border if panel_enabled else "transparent"};
                border-radius: {card_radius}px;
            }}

            QFrame#BatterySection {{
                background: transparent;
                border: none;
            }}

            QLabel#BatterySectionTitle {{
                color: {muted};
                font-size: {max(1, round(base_font * 0.50 * scale))}px;
                font-weight: 900;
                letter-spacing: 2px;
            }}

            QLabel#BatteryMetricTitlePrimary,
            QLabel#BatteryMetricTitleSecondary,
            QLabel#BatteryMetricTitleDetail {{
                color: {muted};
                font-size: {small_size}px;
                font-weight: bold;
            }}

            QLabel#BatteryMetricValuePrimary {{
                color: {text};
                font-size: {primary_value_size}px;
                font-weight: 900;
            }}

            QLabel#BatteryMetricValueSecondary {{
                color: {text};
                font-size: {value_size}px;
                font-weight: 900;
            }}

            QLabel#BatteryMetricValueDetail {{
                color: {text};
                font-size: {detail_value_size}px;
                font-weight: 900;
            }}

            """
        )

    def set_edit_mode(
        self,
        enabled: bool,
    ) -> None:
        self.edit_mode = bool(
            enabled
        )

        if self.edit_mode:
            self.view_data = (
                self.tracker.preview()
            )
            self.show()

        self.setCursor(
            Qt.CursorShape.SizeAllCursor
            if self.edit_mode
            else Qt.CursorShape.ArrowCursor
        )
        self._render()
        self.update()

    def reset_session_state(self) -> None:
        self.tracker.reset()

    def paintEvent(
        self,
        event: QPaintEvent,
    ) -> None:
        super().paintEvent(event)

        if not self.edit_mode:
            return

        painter = QPainter(self)
        painter.setRenderHint(
            QPainter.RenderHint.Antialiasing
        )
        color = QColor(
            self.config.get(
                "colors",
                {},
            ).get(
                "edit_border",
                resolve_tokens(self.config).accent,
            )
        )
        pen = QPen(
            color,
            max(
                1.0,
                2.0
                * self._responsive_scale,
            ),
        )
        pen.setStyle(
            Qt.PenStyle.DashLine
        )
        painter.setPen(pen)
        painter.setBrush(
            Qt.BrushStyle.NoBrush
        )
        painter.drawRoundedRect(
            QRectF(self.rect()).adjusted(
                1,
                1,
                -1,
                -1,
            ),
            10,
            10,
        )
        painter.setPen(
            Qt.PenStyle.NoPen
        )
        painter.setBrush(
            QColor("#FFFFFF")
        )
        painter.drawRect(
            self._resize_handle_rect()
        )

    def mousePressEvent(
        self,
        event: QMouseEvent,
    ) -> None:
        if (
            not self.edit_mode
            or event.button()
            != Qt.MouseButton.LeftButton
        ):
            event.ignore()
            return

        self.selected.emit(
            self.widget_id
        )

        if self._resize_handle_rect().contains(
            event.position()
        ):
            self._resizing = True
            self._resize_start_global = (
                event.globalPosition().toPoint()
            )
            self._resize_start_width = (
                self.width()
            )
            self._resize_start_height = (
                self.height()
            )
            self.setCursor(
                Qt.CursorShape.SizeFDiagCursor
            )
        else:
            self._dragging = True
            self._drag_offset = (
                event.globalPosition().toPoint()
                - self.frameGeometry().topLeft()
            )
            self.setCursor(
                Qt.CursorShape.ClosedHandCursor
            )

        event.accept()

    def mouseMoveEvent(
        self,
        event: QMouseEvent,
    ) -> None:
        if not self.edit_mode:
            event.ignore()
            return

        if self._resizing:
            delta = (
                event.globalPosition().toPoint()
                - self._resize_start_global
            )
            # Altura segue o conteudo: arrastar na vertical tambem
            # escala o widget inteiro, sem deformar.
            self.resize(
                max(
                    self.minimumWidth(),
                    round(resize_width_from_delta(
                        self._resize_start_width,
                        self._resize_start_height,
                        delta.x(), delta.y(),
                    )),
                ),
                self.height(),
            )
            self._schedule_metrics()
            event.accept()
            return

        if self._dragging:
            self.move(
                event.globalPosition().toPoint()
                - self._drag_offset
            )
            event.accept()
            return

        self.setCursor(
            Qt.CursorShape.SizeFDiagCursor
            if self._resize_handle_rect().contains(
                event.position()
            )
            else Qt.CursorShape.SizeAllCursor
        )

    def mouseReleaseEvent(
        self,
        event: QMouseEvent,
    ) -> None:
        if (
            event.button()
            != Qt.MouseButton.LeftButton
        ):
            event.ignore()
            return

        changed = (
            self._dragging
            or self._resizing
        )
        self._dragging = False
        self._resizing = False
        self.setCursor(
            Qt.CursorShape.SizeAllCursor
            if self.edit_mode
            else Qt.CursorShape.ArrowCursor
        )

        if changed:
            self._fit_content()
            self._emit_geometry()
            event.accept()
        else:
            event.ignore()

    def _fit_content(self) -> None:
        if self._fitting:
            return

        self._fitting = True
        self.root_layout.activate()
        desired = max(
            95,
            self.root_layout.sizeHint().height(),
        )
        desired_width = self.width()
        if getattr(
            self,
            "_compact_needs_fit",
            False,
        ):
            desired_width = max(
                1,
                self.root_layout.sizeHint().width(),
            )
            self._compact_needs_fit = False

        if abs(
            self.height() - desired
        ) > 1 or abs(
            self.width() - desired_width
        ) > 1:
            self.resize(
                desired_width,
                desired,
            )

        self._fitting = False

    def _resize_handle_rect(
        self,
    ) -> QRectF:
        size = max(
            8,
            round(
                12
                * self._responsive_scale
            ),
        )
        return QRectF(
            self.width() - size - 3,
            self.height() - size - 3,
            size,
            size,
        )

    def _emit_geometry(self) -> None:
        screen = self.screen()

        if screen is None:
            return

        rect = screen.geometry()
        self.geometry_changed.emit(
            self.widget_id,
            (
                self.x()
                - rect.left()
            )
            / rect.width(),
            (
                self.y()
                - rect.top()
            )
            / rect.height(),
            self.width()
            / rect.width(),
            self.height()
            / rect.height(),
        )
