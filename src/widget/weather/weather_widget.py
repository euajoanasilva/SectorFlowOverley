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

from pathlib import Path
from typing import Any

from PySide6.QtCore import (
    QPoint,
    QRectF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QPixmap,
    QMouseEvent,
    QPaintEvent,
    QPainter,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from src.i18n import tr
from src.widget.base.style import (
    apply_tabular_numbers,
    legible_panel_opacity,
    resolve_tokens,
    rgba_css,
)

from .weather_icons import WeatherIconManager
from .weather_layout import (
    unified_weather_layout,
    weather_background_enabled,
    weather_panel_color,
)
from .weather_models import (
    WeatherForecast,
    WeatherSample,
)
from .weather_predictor import (
    WeatherTrendPredictor,
)
from src.ui.performance import StructuralGate, structural_signature
from src.widget.base.config_defaults import config_bool
from src.widget.base.text_fit import clamp_geometry, measure_text_width


PROJECT_ROOT = Path(
    __file__
).resolve().parents[3]


class WeatherWidget(QWidget):
    """
    Tempo Completo adaptado ao Sector Flow Drive.

    Preserva o layer do arquivo de referência:
    - pista e temperatura à esquerda;
    - clima e temperatura do ar;
    - cartão condicional de chuva/pista molhada;
    - cinco blocos de tendência à direita.
    """

    geometry_changed = Signal(
        str,
        float,
        float,
        float,
        float,
    )
    selected = Signal(str)

    BASE_WIDTH = 760.0

    def __init__(
        self,
        widget_id: str,
        config: dict[str, Any],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        self.widget_id = widget_id
        self.config = config
        self.edit_mode = False

        self.predictor = WeatherTrendPredictor(
            max_samples=int(
                config.get(
                    "history_samples",
                    180,
                )
            ),
            sample_interval_seconds=float(
                config.get(
                    "sample_interval_seconds",
                    2.0,
                )
            ),
        )
        self.icons = WeatherIconManager(
            PROJECT_ROOT,
            str(
                config.get(
                    "icon_directory",
                    "images/tempo",
                )
            ),
        )

        self.current_sample: (
            WeatherSample | None
        ) = None
        self.forecasts: list[
            WeatherForecast
        ] = []

        self._dragging = False
        self._resizing = False
        self._drag_offset = QPoint()
        self._resize_start_global = QPoint()
        self._resize_start_width = 0
        self._responsive_scale = 1.0
        self._metrics_pending = False
        self._metrics_gate = StructuralGate()
        self._fitting = False

        self.setWindowTitle(
            "Sector Flow Drive - Weather"
        )
        self.setAttribute(
            Qt.WidgetAttribute.WA_TranslucentBackground,
            True,
        )
        self.setMinimumWidth(320)
        self.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Fixed,
        )

        self.main_layout = QVBoxLayout(
            self
        )
        self.main_layout.setContentsMargins(
            0,
            0,
            0,
            0,
        )
        self.main_layout.setSpacing(0)

        # Painel UNICO atras de todos os blocos (atual, previsao e
        # indicadores): um fundo continuo, blocos proximos e alinhados,
        # em vez de cada bloco com seu fundo solto e espacado.
        self.root_panel = QFrame()
        self.root_panel.setObjectName(
            "WeatherRootPanel"
        )
        # Garante que o fundo do painel unico da stylesheet seja
        # pintado de verdade (sem isso o QFrame pode nao pintar).
        self.root_panel.setAttribute(
            Qt.WidgetAttribute.WA_StyledBackground,
            True,
        )
        self.root_layout = QVBoxLayout(
            self.root_panel
        )
        self.root_layout.setContentsMargins(
            0,
            0,
            0,
            0,
        )
        self.root_layout.setSpacing(2)
        self.main_layout.addWidget(
            self.root_panel
        )

        self.top_layout = QHBoxLayout()
        self.top_layout.setContentsMargins(
            0,
            0,
            0,
            0,
        )
        self.top_layout.setSpacing(2)
        self.root_layout.addLayout(
            self.top_layout
        )

        self._build_current_panel()
        self._build_forecast_panel()
        self._build_status_panel()
        self.apply_config()

    def _build_current_panel(self) -> None:
        self.current_panel = QFrame()
        self.current_panel.setObjectName(
            "CurrentWeatherPanel"
        )
        self.current_grid = QGridLayout(
            self.current_panel
        )
        self.current_grid.setAlignment(
            Qt.AlignmentFlag.AlignHCenter
            | Qt.AlignmentFlag.AlignVCenter
        )

        self.track_icon = QLabel()
        self.track_icon.setObjectName(
            "CurrentIcon"
        )
        self.track_icon.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        self.weather_icon = QLabel()
        self.weather_icon.setObjectName(
            "CurrentIcon"
        )
        self.weather_icon.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        self.track_temp = QLabel("--")
        self.track_temp.setObjectName(
            "TrackTemp"
        )
        self.track_temp.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        self.air_temp = QLabel("--")
        self.air_temp.setObjectName(
            "AirTemp"
        )
        self.air_temp.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        self.wet_status = QLabel("")
        self.wet_status.setObjectName(
            "WetStatus"
        )
        self.wet_status.setAlignment(
            Qt.AlignmentFlag.AlignLeft
            | Qt.AlignmentFlag.AlignVCenter
        )
        self.wet_status.hide()

        self.current_grid.addWidget(
            self.track_icon,
            0,
            0,
        )
        self.current_grid.addWidget(
            self.weather_icon,
            0,
            1,
        )
        self.current_grid.addWidget(
            self.track_temp,
            1,
            0,
        )
        self.current_grid.addWidget(
            self.air_temp,
            1,
            1,
        )
        self.top_layout.addWidget(
            self.current_panel,
            0,
        )

    def _build_forecast_panel(
        self,
    ) -> None:
        self.forecast_panel = QFrame()
        self.forecast_panel.setObjectName(
            "ForecastPanel"
        )
        self.forecast_layout = QHBoxLayout(
            self.forecast_panel
        )
        self.forecast_cards: list[
            dict[str, Any]
        ] = []

        for index in range(5):
            card = QFrame()
            card.setObjectName(
                "ForecastCard"
            )
            card_policy = QSizePolicy(
                QSizePolicy.Policy.Expanding,
                QSizePolicy.Policy.Fixed,
            )
            # Mantem um dos cinco slots reservado quando a estimativa e
            # ocultada pelo tempo restante da sessao. Sem isso, o QHBoxLayout
            # alarga as caixas restantes para preencher o espaco vazio.
            card_policy.setRetainSizeWhenHidden(True)
            card.setSizePolicy(card_policy)
            card_layout = QVBoxLayout(
                card
            )
            card_layout.setAlignment(
                Qt.AlignmentFlag.AlignHCenter
                | Qt.AlignmentFlag.AlignVCenter
            )

            time_label = QLabel(
                f"{(index + 1) * 5}"
            )
            time_label.setObjectName(
                "ForecastTime"
            )
            time_label.setAlignment(
                Qt.AlignmentFlag.AlignCenter
            )

            icon_label = QLabel()
            icon_label.setObjectName(
                "ForecastIcon"
            )
            icon_label.setAlignment(
                Qt.AlignmentFlag.AlignCenter
            )

            temp_label = QLabel("--")
            temp_label.setObjectName(
                "ForecastTemp"
            )
            temp_label.setAlignment(
                Qt.AlignmentFlag.AlignCenter
            )

            rain_label = QLabel("")
            rain_label.setObjectName(
                "ForecastRain"
            )
            rain_label.setAlignment(
                Qt.AlignmentFlag.AlignCenter
            )
            rain_label.hide()

            card_layout.addWidget(
                time_label
            )
            card_layout.addWidget(
                icon_label,
                alignment=Qt.AlignmentFlag.AlignCenter,
            )
            card_layout.addWidget(
                temp_label
            )
            card_layout.addWidget(
                rain_label
            )
            # Nenhuma linha recebe espaco elastico: tempo, icone e
            # temperatura permanecem agrupados no centro da celula.
            card_layout.setStretch(0, 0)
            card_layout.setStretch(1, 0)
            card_layout.setStretch(2, 0)
            card_layout.setStretch(3, 0)

            self.forecast_layout.addWidget(
                card,
                1,
            )
            self.forecast_cards.append(
                {
                    "card": card,
                    "layout": card_layout,
                    "time": time_label,
                    "icon": icon_label,
                    "temp": temp_label,
                    "rain": rain_label,
                }
            )

        self.top_layout.addWidget(
            self.forecast_panel,
            1,
        )

    def _build_status_panel(self) -> None:
        self.status_panel = QFrame()
        self.status_panel.setObjectName(
            "WeatherStatusPanel"
        )
        self.status_layout = QHBoxLayout(
            self.status_panel
        )
        self.status_layout.setContentsMargins(
            0,
            0,
            0,
            0,
        )
        self.status_layout.setSpacing(2)
        self.rain_indicator = QFrame()
        self.rain_indicator.setObjectName("WeatherMetric")
        rain_layout = QHBoxLayout(self.rain_indicator)
        rain_layout.setContentsMargins(0, 0, 0, 0)
        rain_layout.setSpacing(3)
        self.rain_metric_icon = QLabel()
        self.rain_metric_icon.setObjectName("WeatherMetricIcon")
        self.rain_metric_value = QLabel("0%")
        self.rain_metric_value.setObjectName("WeatherMetricValue")
        rain_layout.addWidget(self.rain_metric_icon)
        rain_layout.addWidget(self.rain_metric_value)

        self.wet_indicator = QFrame()
        self.wet_indicator.setObjectName("WeatherMetric")
        wet_layout = QHBoxLayout(self.wet_indicator)
        wet_layout.setContentsMargins(0, 0, 0, 0)
        wet_layout.setSpacing(3)
        self.wet_metric_icon = QLabel()
        self.wet_metric_icon.setObjectName("WeatherMetricIcon")
        self.wet_metric_value = QLabel("0%")
        self.wet_metric_value.setObjectName("WeatherMetricValue")
        wet_layout.addWidget(self.wet_metric_icon)
        wet_layout.addWidget(self.wet_metric_value)

        self.status_layout.addWidget(self.rain_indicator)
        self.status_layout.addSpacing(8)
        self.status_layout.addWidget(self.wet_indicator)
        self.status_layout.addStretch(1)
        self.wet_status.hide()
        self.rain_indicator.hide()
        self.wet_indicator.hide()
        self.root_layout.addWidget(
            self.status_panel
        )
        self.status_panel.hide()

    def apply_config(self) -> None:
        self.setWindowOpacity(
            max(
                0.10,
                min(
                    1.0,
                    float(
                        self.config.get(
                            "opacity",
                            0.98,
                        )
                    ),
                ),
            )
        )
        self.predictor.update_config(
            float(
                self.config.get(
                    "sample_interval_seconds",
                    2.0,
                )
            )
        )
        self.icons.set_directory(
            str(
                self.config.get(
                    "icon_directory",
                    "images/tempo",
                )
            )
        )
        show_track = config_bool(self.config.get("show_track_temperature", True), True)
        show_air = config_bool(self.config.get("show_air_temperature", True), True)
        self.track_icon.setVisible(show_track)
        self.track_temp.setVisible(show_track)
        self.weather_icon.setVisible(show_air)
        self.air_temp.setVisible(show_air)
        self.current_panel.setVisible(show_track or show_air)
        self.forecast_panel.setVisible(
            config_bool(self.config.get(
                    "show_forecast",
                    True,
                ), True)
        )
        self._schedule_metrics()
        self.update()

    def update_config(
        self,
        config: dict[str, Any],
    ) -> None:
        self.config = config
        self.apply_config()

        if self.current_sample is not None:
            self._render(
                self.current_sample,
                self.forecasts,
            )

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
                        0.40,
                    )
                )
                * scale
            ),
        )
        x = int(
            screen_geometry.left()
            + screen_geometry.width()
            * float(
                position.get(
                    "x",
                    0.30,
                )
            )
        )
        y = int(
            screen_geometry.top()
            + screen_geometry.height()
            * float(
                position.get(
                    "y",
                    0.04,
                )
            )
        )

        self.setGeometry(*clamp_geometry(
            x, y, width, max(70, self.height()),
            screen_geometry.left(), screen_geometry.top(),
            screen_geometry.width(), screen_geometry.height(),
            minimum_width=self.minimumWidth(), minimum_height=1,
        ))
        self._schedule_metrics()

    def update_from_session(
        self,
        session: Any,
    ) -> None:
        sample = self.predictor.add_session(
            session
        )
        count = max(
            1,
            min(
                5,
                int(
                    self.config.get(
                        "forecast_count",
                        5,
                    )
                ),
            ),
        )
        interval = max(
            1,
            int(
                self.config.get(
                    "forecast_interval_minutes",
                    5,
                )
            ),
        )

        forecasts = self.predictor.official_forecast(
            session,
            sample,
            count=count,
            interval_minutes=interval,
        )
        if forecasts is None:
            forecasts = self.predictor.forecast(
                sample,
                count=count,
                interval_minutes=interval,
            )

        try:
            remaining_time_s = float(
                getattr(
                    session,
                    "remaining_time_s",
                    0.0,
                )
                or 0.0
            )
        except (TypeError, ValueError):
            remaining_time_s = 0.0

        try:
            current_time_s = float(
                getattr(
                    session,
                    "current_time_s",
                    0.0,
                )
                or 0.0
            )
        except (TypeError, ValueError):
            current_time_s = 0.0

        if remaining_time_s >= 0.0 and current_time_s > 0.0:
            forecasts = [
                forecast
                for forecast in forecasts
                if forecast.minutes_ahead * 60.0
                <= remaining_time_s
            ]

        self.current_sample = sample
        self.forecasts = forecasts
        self._render(
            sample,
            forecasts,
        )

    def _render(
        self,
        sample: WeatherSample,
        forecasts: list[
            WeatherForecast
        ],
    ) -> None:
        self.track_temp.setText(
            f"{self._temperature(sample.track_temp_c):.1f}"
        )
        self.air_temp.setText(
            f"{self._temperature(sample.air_temp_c):.1f}"
        )

        current_state = (
            WeatherTrendPredictor.weather_state(
                rain=sample.rain,
                wetness=sample.wetness,
                dark_cloud=sample.dark_cloud,
                cloud_coverage=sample.cloud_coverage,
                time_of_day_s=sample.time_of_day_s,
            )
        )

        self._set_icon(
            self.track_icon,
            "Pista",
        )
        self._set_icon(
            self.weather_icon,
            current_state,
        )

        rain_threshold = max(
            0.0,
            min(
                1.0,
                float(
                    self.config.get(
                        "rain_alert_threshold",
                        0.01,
                    )
                ),
            ),
        )
        wet_threshold = max(
            0.0,
            min(
                1.0,
                float(
                    self.config.get(
                        "wet_alert_threshold",
                        0.02,
                    )
                ),
            ),
        )
        rain_pct = round(
            sample.rain * 100
        )
        wet_pct = round(
            sample.wetness * 100
        )

        show_wet = (
            config_bool(self.config.get(
                    "show_wet_status",
                    True,
                ), True)
            and (
                sample.rain >= rain_threshold
                or sample.wetness >= wet_threshold
            )
        )

        show_rain_metric = (
            show_wet
            and config_bool(self.config.get("show_rain_indicator", True), True)
            and sample.rain >= rain_threshold
        )
        show_wet_metric = (
            show_wet
            and config_bool(self.config.get("show_wet_indicator", True), True)
            and sample.wetness >= wet_threshold
        )
        self.rain_metric_value.setText(f"{rain_pct}%")
        self.wet_metric_value.setText(f"{wet_pct}%")
        self.rain_indicator.setVisible(show_rain_metric)
        self.wet_indicator.setVisible(show_wet_metric)
        if show_rain_metric:
            self._set_metric_icon(
                self.rain_metric_icon,
                "rain_indicator_icon",
                "images/tempo/gotas.png",
                "Gotas",
            )
        if show_wet_metric:
            self._set_metric_icon(
                self.wet_metric_icon,
                "wet_indicator_icon",
                "images/tempo/Pista_molhada.png",
                "Pista molhada",
            )

        self.status_panel.setVisible(
            show_rain_metric or show_wet_metric
        )

        show_forecast_rain = config_bool(self.config.get(
                "show_forecast_rain",
                False,
            ), False)
        show_forecast = config_bool(self.config.get(
                "show_forecast",
                True,
            ), True)
        self.forecast_panel.setVisible(
            show_forecast and bool(forecasts)
        )

        for index, card in enumerate(
            self.forecast_cards
        ):
            visible = (
                index < len(forecasts)
                and show_forecast
            )
            card["card"].setVisible(
                visible
            )

            if not visible:
                continue

            forecast = forecasts[index]
            estimated_prefix = "~" if forecast.estimated else ""
            card["time"].setText(
                f"{estimated_prefix}{forecast.minutes_ahead}"
            )
            card["time"].setToolTip(
                "Tendência estimada; a API do LMU não forneceu agenda de clima."
                if forecast.estimated
                else "Tempo até o próximo bloco de clima informado pelo LMU."
            )
            card["temp"].setText(
                f"{self._temperature(forecast.air_temp_c):.1f}"
            )
            self._set_icon(
                card["icon"],
                forecast.weather_state,
                forecast=True,
            )

            if show_forecast_rain:
                card["rain"].setText(
                    f"{estimated_prefix}{round(forecast.rain * 100)}%"
                )
                card["rain"].setToolTip(
                    "Estimativa da intensidade atual, não probabilidade oficial de chuva."
                    if forecast.estimated
                    else "Probabilidade de chuva informada pela previsão do LMU."
                )
                card["rain"].show()
            else:
                card["rain"].hide()

        self._schedule_metrics()

    def _set_icon(
        self,
        label: QLabel,
        state: str,
        forecast: bool = False,
    ) -> None:
        configured_size = label.property("weather_icon_size")
        base_size = 24 if forecast else 30
        size = max(
            10,
            int(configured_size)
            if configured_size is not None
            else round(base_size * self._responsive_scale),
        )
        pixmap = self.icons.pixmap(
            state,
            size,
        )

        if pixmap is not None:
            label.setText("")
            label.setPixmap(pixmap)
        else:
            label.setPixmap(QPixmap())
            label.setText(
                self.icons.fallback_text(
                    state
                )
            )

    def _set_metric_icon(
        self,
        label: QLabel,
        config_key: str,
        default_path: str,
        fallback_state: str,
    ) -> None:
        configured = str(self.config.get(config_key, default_path) or "").strip()
        if not configured or configured == default_path:
            # Padrao: imagem de images/tempo (gotas/Pista_molhada) via
            # WeatherIconManager, sobre o painel/pilula escura. Imagem
            # propria configurada no editor continua sendo usada abaixo.
            self._set_icon(label, fallback_state)
            return
        path = Path(configured)
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        pixmap = QPixmap(str(path)) if path.is_file() else QPixmap()
        if pixmap.isNull():
            self._set_icon(label, fallback_state)
            return
        pixmap = WeatherIconManager._trim_transparent_margin(pixmap)
        size = max(10, int(label.property("weather_icon_size") or 24))
        label.setText("")
        label.setPixmap(
            pixmap.scaled(
                size,
                size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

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
        # Fase B: atualizacao comum (so valores mudaram) nao reaplica
        # layout/estilo; so largura/config/blocos visiveis reaplicam.
        if not self._metrics_gate.should_apply(
            structural_signature(
                self.width(),
                self.config,
                (
                    not self.current_panel.isHidden(),
                    not self.forecast_panel.isHidden(),
                    not self.status_panel.isHidden(),
                    not self.rain_indicator.isHidden(),
                    not self.wet_indicator.isHidden(),
                    sum(
                        1
                        for card in self.forecast_cards
                        if not card["card"].isHidden()
                    ),
                ),
            )
        ):
            return
        minimum = max(
            0.32,
            float(
                self.config.get(
                    "responsive_min_scale",
                    0.48,
                )
            ),
        )
        maximum = max(
            minimum,
            float(
                self.config.get(
                    "responsive_max_scale",
                    2.0,
                )
            ),
        )
        internal = max(
            0.5,
            float(
                self.config.get(
                    "internal_scale",
                    1.0,
                )
            ),
        )

        self._responsive_scale = max(
            minimum,
            min(
                maximum,
                self.width()
                / self.BASE_WIDTH
                * internal,
            ),
        )
        # Escala efetiva pela necessidade medida na fonte real:
        # fonte maior/larga ou painel estreito cortava temperaturas
        # e previsao (pisos de fonte/icone nao deixavam encolher).
        need = self._measured_width_need(self._responsive_scale)
        if need > self.width() and need > 0:
            self._responsive_scale *= self.width() / need
        s = self._responsive_scale

        metrics = unified_weather_layout(
            s,
            float(self.config.get("bar_gap", 4) or 4),
        )
        gap = metrics.gap
        pad = metrics.padding
        # Um painel so: respiro nas bordas do conjunto, blocos
        # proximos com o mesmo gap pequeno em todas as direcoes.
        self.root_layout.setSpacing(gap)
        self.root_layout.setContentsMargins(pad, pad, pad, pad)
        self.top_layout.setSpacing(gap)
        self.status_layout.setSpacing(gap)
        self.status_layout.setContentsMargins(0, 0, 0, 0)
        self.current_grid.setContentsMargins(0, 0, 0, 0)
        self.current_grid.setHorizontalSpacing(
            metrics.current_spacing
        )
        self.current_grid.setVerticalSpacing(
            max(1, round(2 * s))
        )
        self.forecast_layout.setContentsMargins(0, 0, 0, 0)
        self.forecast_layout.setSpacing(gap)

        icon_size = max(
            1,
            round(
                int(
                    self.config.get(
                        "icon_size",
                        30,
                    )
                )
                * s
            ),
        )

        for icon in (
            self.track_icon,
            self.weather_icon,
        ):
            icon.setProperty("weather_icon_size", icon_size)
            icon.setFixedSize(
                icon_size,
                icon_size,
            )

        metric_icon_size = icon_size
        for icon in (self.rain_metric_icon, self.wet_metric_icon):
            icon.setProperty("weather_icon_size", metric_icon_size)
            icon.setFixedSize(metric_icon_size, metric_icon_size)
        if self.rain_indicator.isVisible():
            self._set_metric_icon(
                self.rain_metric_icon, "rain_indicator_icon",
                "images/tempo/gotas.png", "Gotas"
            )
        if self.wet_indicator.isVisible():
            self._set_metric_icon(
                self.wet_metric_icon, "wet_indicator_icon",
                "images/tempo/Pista_molhada.png", "Pista molhada"
            )

        for card in self.forecast_cards:
            # Mesmo tamanho do icone atual: previsao legivel de relance,
            # sem icones maiores que o clima corrente.
            forecast_icon = icon_size
            card["icon"].setProperty(
                "weather_icon_size", forecast_icon
            )
            card["icon"].setFixedSize(
                forecast_icon,
                forecast_icon,
            )
            card_pad = unified_weather_layout(s).card_padding
            card["layout"].setContentsMargins(
                card_pad,
                card_pad,
                card_pad,
                card_pad,
            )
            card["layout"].setSpacing(
                0
            )

        if self.forecast_panel.isHidden():
            # Sem previsao o painel atual nao fica preso na largura
            # fixa: ocupa a largura toda do widget.
            self.current_panel.setMinimumWidth(0)
            self.current_panel.setMaximumWidth(16777215)
        else:
            current_width = max(
                1,
                round(168 * s),
            )
            self.current_panel.setFixedWidth(
                current_width
            )
        self._apply_style(s)

        if self.current_sample is not None:
            current_state = (
                WeatherTrendPredictor.weather_state(
                    rain=self.current_sample.rain,
                    wetness=self.current_sample.wetness,
                    dark_cloud=self.current_sample.dark_cloud,
                    cloud_coverage=self.current_sample.cloud_coverage,
                    time_of_day_s=self.current_sample.time_of_day_s,
                )
            )
            self._set_icon(
                self.track_icon,
                "Pista",
            )
            self._set_icon(
                self.weather_icon,
                current_state,
            )

            for index, forecast in enumerate(
                self.forecasts[:5]
            ):
                self._set_icon(
                    self.forecast_cards[index][
                        "icon"
                    ],
                    forecast.weather_state,
                    forecast=True,
                )

        QTimer.singleShot(
            0,
            self._fit_content,
        )

    def _measured_width_need(self, scale: float) -> float:
        """Largura pedida por atual + previsao na fonte real."""
        tokens = resolve_tokens(self.config)
        font_name = str(self.config.get(
            "font_name", tokens.font_family))
        try:
            base_font = max(1, int(self.config.get("font_size", 16)))
        except (TypeError, ValueError):
            base_font = 16

        def measured(ratio: float, text: str) -> float:
            font = QFont(font_name)
            font.setBold(True)
            font.setPixelSize(max(1, round(base_font * ratio * scale)))
            return measure_text_width(
                apply_tabular_numbers(font), text)

        metrics = unified_weather_layout(
            scale, float(self.config.get("bar_gap", 4) or 4))
        icon = max(1.0, float(
            self.config.get("icon_size", 30) or 30) * scale)
        temp_model = "888.8" + self._temperature_symbol()
        total = 2 * metrics.padding
        if not self.current_panel.isHidden():
            columns = sum(
                1 for label in (self.track_temp, self.air_temp)
                if not label.isHidden()
            ) or 1
            column_need = max(icon, measured(1.0, temp_model))
            total += (
                columns * column_need
                + metrics.current_spacing * (columns - 1)
            )
            if not self.forecast_panel.isHidden():
                total += metrics.gap
        if not self.forecast_panel.isHidden():
            cards = [
                card for card in self.forecast_cards
                if not card["card"].isHidden()
            ] or self.forecast_cards
            card_need = max(
                icon,
                measured(0.95, temp_model),
                measured(0.82, "888"),
                measured(0.82, "~100%"),
            ) + 2 * metrics.card_padding
            total += len(cards) * card_need + metrics.gap * (
                len(cards) - 1)
        return total

    def _apply_style(
        self,
        scale: float,
    ) -> None:
        colors = self.config.get(
            "colors",
            {},
        )
        tokens = resolve_tokens(self.config)
        font_name = str(
            self.config.get(
                "font_name",
                tokens.font_family,
            )
        )
        base_font = max(
            1,
            int(
                self.config.get(
                    "font_size",
                    16,
                )
            ),
        )
        value_size = max(
            1,
            round(base_font * scale),
        )
        forecast_size = max(
            1,
            round(
                base_font
                * 0.95
                * scale
            ),
        )
        time_size = max(
            1,
            round(
                base_font
                * 0.82
                * scale
            ),
        )
        radius = max(
            3,
            round(tokens.border_radius * scale),
        )
        card_radius = max(
            3,
            round((tokens.border_radius - 4) * scale),
        )
        border = max(
            1,
            round(1 * scale),
        )
        # Painel ligado nunca fica transparente demais: era o bug do
        # Weather (fundo transparente, numeros brancos e icones amarelos
        # sumindo sobre asfalto claro/arquibancada). Fundo desligado
        # explicitamente (show_background=False) e respeitado; ai os
        # rotulos ganham pilula escura e os icones tem halo.
        show_background = weather_background_enabled(self.config)
        panel_opacity = legible_panel_opacity(0.94)
        # Cor principal/geral do painel unico = cor do fundo dos
        # blocos (cinza-azulado), nao outra cor de painel.
        panel = rgba_css(
            weather_panel_color(colors, tokens.panel),
            panel_opacity,
        )
        border_color = colors.get(
            "border",
            tokens.border,
        )
        if show_background:
            # Fundo unificado: um painel continuo (cor de painel atual,
            # cinza-azulado) atras de todos os blocos juntos; blocos e
            # cartoes internos sem fundo proprio.
            root_style = (
                f"background-color: {panel};"
                f" border: {border}px solid {border_color};"
                f" border-radius: {radius}px;"
            )
            frame_style = "background: transparent; border: none;"
            card_style = "background: transparent; border: none;"
            label_pill = "background: transparent; border: none;"
        else:
            root_style = "background: transparent; border: none;"
            frame_style = "background: transparent; border: none;"
            card_style = "background: transparent; border: none;"
            # Desligado = sem fundo nenhum, nem pilula atras do texto.
            label_pill = "background: transparent; border: none;"
        # Icones PNG de images/tempo (sol amarelo etc.) tambem precisam
        # de separacao do cenario quando o pano de fundo esta desligado.
        icon_pill = "background: transparent; border: none;"

        track = colors.get(
            "track_temp",
            "#FFAA00",
        )
        air = colors.get(
            "air_temp",
            tokens.text,
        )
        muted = colors.get(
            "muted",
            tokens.muted,
        )
        forecast_text = colors.get(
            "forecast_text",
            tokens.text,
        )
        wet_background = rgba_css(
            colors.get("wet_background", "#0C274A"),
            panel_opacity,
        )
        wet_text = colors.get(
            "wet_text",
            "#00AAFF",
        )
        # Indicador tambem perde o fundo quando o pano esta desligado.
        metric_style = (
            f"background-color: {wet_background};"
            f" border: {border}px solid {wet_text};"
            f" border-radius: {card_radius}px;"
            if show_background
            else "background: transparent; border: none;"
        )
        self._apply_text_shadow(not show_background)

        # Temperaturas/minutos alinhados: algarismos tabulares nos rotulos
        # numericos (a stylesheet cuida de tamanho/peso/cor).
        for label in (
            [self.track_temp, self.air_temp,
             self.rain_metric_value, self.wet_metric_value]
            + [card["time"] for card in self.forecast_cards]
            + [card["temp"] for card in self.forecast_cards]
            + [card["rain"] for card in self.forecast_cards]
        ):
            font = label.font()
            font.setFamily(font_name)
            label.setFont(apply_tabular_numbers(font))

        self.setStyleSheet(
            f"""
            WeatherWidget {{
                background: transparent;
                border: none;
                font-family: "{font_name}";
            }}

            QFrame#WeatherRootPanel {{
                {root_style}
            }}

            QFrame#CurrentWeatherPanel,
            QFrame#ForecastPanel,
            QFrame#WeatherStatusPanel {{
                {frame_style}
            }}

            QLabel#TrackTemp {{
                {label_pill}
                color: {track};
                font-size: {value_size}px;
                font-weight: 900;
            }}

            QLabel#AirTemp {{
                {label_pill}
                color: {air};
                font-size: {value_size}px;
                font-weight: 900;
            }}

            QLabel#CurrentIcon,
            QLabel#ForecastIcon,
            QLabel#WeatherMetricIcon {{
                {icon_pill}
                color: {forecast_text};
                font-size: {time_size}px;
                font-weight: bold;
            }}

            QFrame#WeatherMetric {{
                {metric_style}
            }}

            QLabel#WeatherMetricValue {{
                background: transparent;
                border: none;
                color: {wet_text};
                padding: 0px {max(2, round(4 * scale))}px;
                font-size: {forecast_size}px;
                font-weight: 900;
            }}

            QFrame#ForecastCard {{
                {card_style}
            }}

            QLabel#ForecastTime {{
                {label_pill}
                color: {muted};
                font-size: {time_size}px;
                font-weight: 900;
            }}

            QLabel#ForecastTemp {{
                {label_pill}
                color: {forecast_text};
                font-size: {forecast_size}px;
                font-weight: 900;
            }}

            QLabel#ForecastRain {{
                {label_pill}
                color: {wet_text};
                font-size: {time_size}px;
                font-weight: bold;
            }}
            """
        )


    def _apply_text_shadow(self, enabled: bool) -> None:
        """Contorno/sombra nos textos e icones sem fundo atras.

        Com o pano desligado nao ha fundo nenhum; a sombra mantem a
        leitura sobre cenario claro sem virar um bloco de fundo.
        """
        labels = (
            [self.track_icon, self.weather_icon, self.track_temp,
             self.air_temp, self.rain_metric_icon,
             self.rain_metric_value, self.wet_metric_icon,
             self.wet_metric_value]
            + [card[key] for card in self.forecast_cards
               for key in ("time", "icon", "temp", "rain")]
        )
        for label in labels:
            if enabled:
                effect = QGraphicsDropShadowEffect(label)
                effect.setBlurRadius(4)
                effect.setOffset(1, 1)
                effect.setColor(QColor(0, 0, 0, 220))
                label.setGraphicsEffect(effect)
            else:
                label.setGraphicsEffect(None)

    def set_edit_mode(
        self,
        enabled: bool,
    ) -> None:
        self.edit_mode = bool(
            enabled
        )
        # Painéis, ícones e textos cobrem toda a área do Weather. Durante a
        # edição, encaminhamos o mouse para a janela que move/redimensiona.
        for child in self.findChildren(QWidget):
            child.setAttribute(
                Qt.WidgetAttribute.WA_TransparentForMouseEvents,
                self.edit_mode,
            )
        self.setCursor(
            Qt.CursorShape.SizeAllCursor
            if self.edit_mode
            else Qt.CursorShape.ArrowCursor
        )
        self.update()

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
            8,
            8,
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
            start_height = max(1, self.height())
            width_from_x = self._resize_start_width + delta.x()
            width_from_y = self._resize_start_width + delta.y() * (
                self._resize_start_width / start_height
            )
            self.resize(
                max(
                    self.minimumWidth(),
                    round(
                        width_from_x
                        if abs(delta.x()) >= abs(delta.y())
                        else width_from_y
                    ),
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
        self.main_layout.activate()
        desired = max(
            48,
            self.main_layout.sizeHint().height(),
        )

        if abs(
            self.height() - desired
        ) > 1:
            self.resize(
                self.width(),
                desired,
            )

        self._fitting = False

    def _resize_handle_rect(
        self,
    ) -> QRectF:
        size = max(
            18,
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

    def reset_session_state(self) -> None:
        self.predictor.reset()
        self.current_sample = None
        self.forecasts = []

    def _temperature(
        self,
        value_c: float,
    ) -> float:
        unit = str(
            self.config.get(
                "temperature_unit",
                "C",
            )
        ).upper()

        if unit == "F":
            return (
                float(value_c)
                * 9.0
                / 5.0
                + 32.0
            )

        return float(value_c)

    def _temperature_symbol(
        self,
    ) -> str:
        unit = str(
            self.config.get(
                "temperature_unit",
                "C",
            )
        ).upper()
        return "°F" if unit == "F" else "°C"
