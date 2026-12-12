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

import math
import time
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

from PySide6.QtCore import (
    QLineF,
    QPoint,
    QPointF,
    QRectF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QMouseEvent,
    QPaintEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QSizePolicy,
    QWidget,
)

from src.widget.base.classes import canonical_class, driver_class_text
from src.widget.base.yellow import is_yellow_causer
from src.widget.base.style import (
    apply_tabular_numbers,
    contrast_ratio,
    draw_panel,
    draw_text_legible,
    legible_panel_opacity,
    resolve_tokens,
)
from src.widget.base.text_fit import (
    clamp_geometry,
    common_fit_factor,
    measure_text_width,
)

from .map_builder import TrackMapBuilder
from .map_models import MapPoint, TrackMapData
from .map_motion import (
    RepaintGate,
    config_fingerprint,
    garage_dnf_state,
    hide_garage_dnf_cars,
    effective_map_fps,
    is_teleport,
    kept_point_indices,
    leader_badge_rect_top,
    leader_marker_kind,
    PitExitTracker,
    marker_colors,
    pit_exit_blue_number,
    predict_position,
    nearest_index_by_distance,
    normalized_leader_text,
    star_polygon_points,
    static_layer_key,
)
from src.widget.base.config_defaults import config_bool


PROJECT_ROOT = Path(
    __file__
).resolve().parents[3]


@dataclass(slots=True)
class MapProjection:
    project: Callable[
        [float, float],
        QPointF,
    ]
    scale: float
    world_center_x: float
    world_center_y: float


def map_vehicle_marker_size(
    vehicle_size: float,
    scale: float,
    is_player: bool = False,
    player_scale: float = 1.10,
) -> float:
    size = max(7.0, float(vehicle_size) * float(scale))
    return size * max(1.0, float(player_scale)) if is_player else size


def map_leader_roles(
    driver: Any,
    config: dict[str, Any],
) -> tuple[str, ...]:
    if (
        config_bool(config.get("show_overall_leader_marker", True), True)
        and int(getattr(driver, "position", 0) or 0) == 1
    ):
        # O líder geral já é, necessariamente, o destaque máximo. Não
        # desenhe uma segunda coroa de categoria sobre a mesma bolinha.
        return ("overall",)
    if (
        config_bool(config.get("show_class_leader_markers", True), True)
        and int(getattr(driver, "position_in_class", 0) or 0) == 1
    ):
        return ("class",)
    return ()


class TrackMapWidget(QWidget):
    geometry_changed = Signal(
        str,
        float,
        float,
        float,
        float,
    )
    selected = Signal(str)

    BASE_SIZE = 480.0

    def __init__(
        self,
        widget_id: str,
        config: dict[str, Any],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        self.widget_id = widget_id
        self.config = config
        self.builder = TrackMapBuilder(
            PROJECT_ROOT,
            config,
        )
        self.map_data = TrackMapData()
        self.session: Any | None = None
        self.edit_mode = False
        self._last_rebuild_request = int(
            config.get(
                "rebuild_request",
                0,
            )
            or 0
        )

        self._dragging = False
        self._resizing = False
        self._drag_offset = QPoint()
        self._resize_start_global = QPoint()
        self._resize_start_size = 0
        self._responsive_scale = 1.0
        self._map_geometry_cache_key: tuple[Any, ...] | None = None
        self._map_geometry_cache: tuple[
            MapProjection,
            QPainterPath,
            bool,
        ] | None = None
        self._raw_drivers: list[Any] = []
        self._render_drivers: list[Any] = []
        self._player_driver: Any | None = None
        self._motion_start_positions: dict[
            tuple[str, str],
            tuple[float, float, float],
        ] = {}
        self._motion_target_positions: dict[
            tuple[str, str],
            tuple[float, float, float],
        ] = {}
        self._motion_start_time = 0.0
        self._motion_duration = 0.0
        self._motion_interval_ema: float | None = None
        self._last_motion_snapshot_time: float | None = None
        self._preview_map_data: TrackMapData | None = None
        self._preview_driver_cache: list[Any] | None = None
        self._marker_pixmap_cache: dict[
            tuple[str, int],
            QPixmap | None,
        ] = {}
        self._class_color_cache: dict[str, QColor] = {}
        self._vehicle_font_cache: dict[tuple[str, int], QFont] = {}
        # Path do numero (preenchimento + contorno preto) em cache
        # por texto/fonte: desenhar com contorno sem realocar por
        # carro/quadro.
        self._number_path_cache: dict[
            tuple[str, str, int], QPainterPath
        ] = {}
        self._track_distance_cache_key: int | None = None
        self._track_distances_cache: list[float] = []
        self._pit_states: dict[tuple[str, str], bool] = {}
        self._pit_exit_tracker = PitExitTracker()
        # Camada estatica (fundo + cabecalho + tracado) em pixmap: so e
        # redesenhada quando a chave de map_motion muda; por quadro vai
        # um blit + os marcadores. Brushes/pens/fontes em cache para nao
        # alocar objetos Qt por carro/quadro.
        self._config_fingerprint = config_fingerprint(config)
        self._repaint_gate = RepaintGate(effective_map_fps(config))
        self._static_pixmap: QPixmap | None = None
        self._static_key: tuple[Any, ...] | None = None
        self._static_projection: MapProjection | None = None
        self._static_map_rect = QRectF()
        self._static_circle_rect = QRectF()
        self._static_data: TrackMapData | None = None
        self._brush_cache: dict[tuple[Any, ...], QBrush] = {}
        self._pen_cache: dict[tuple[Any, ...], QPen] = {}
        self._leader_font_cache: dict[int, QFont] = {}
        # FPS configuravel (map_fps, padrao 60) governa o timer de
        # interpolacao e o RepaintGate. PreciseTimer: o CoarseTimer do
        # Windows tem granularidade ~15 ms e fazia os quadros chegarem
        # aos trancos, menos fluidos que o TinyPedal.
        self._motion_timer = QTimer(self)
        self._motion_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._motion_timer.setInterval(self._motion_interval_ms())
        self._motion_timer.timeout.connect(self._animate_motion)
        self._deferred_timer = QTimer(self)
        self._deferred_timer.setSingleShot(True)
        self._deferred_timer.timeout.connect(self._flush_deferred_repaint)

        self.setWindowTitle(
            "Sector Flow Drive - Track Map"
        )
        self.setAttribute(
            Qt.WidgetAttribute.WA_TranslucentBackground,
            True,
        )
        self.setMinimumSize(
            220,
            220,
        )
        self.setSizePolicy(
            QSizePolicy.Policy.Fixed,
            QSizePolicy.Policy.Fixed,
        )
        self.apply_config()

    def _motion_interval_ms(self) -> int:
        return max(1, round(1000.0 / effective_map_fps(self.config)))

    def _brush(self, color: QColor) -> QBrush:
        key = (color.rgba(),)
        brush = self._brush_cache.get(key)
        if brush is None:
            brush = QBrush(QColor(color))
            self._brush_cache[key] = brush
        return brush

    def _pen(
        self,
        color: QColor,
        width: float,
        style: Qt.PenStyle = Qt.PenStyle.SolidLine,
        *,
        round_caps: bool = False,
    ) -> QPen:
        key = (color.rgba(), round(float(width), 3), style, round_caps)
        pen = self._pen_cache.get(key)
        if pen is None:
            pen = QPen(QColor(color), float(width), style)
            if round_caps:
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            self._pen_cache[key] = pen
        return pen

    def _frame_signature(self, now: float) -> tuple[Any, ...]:
        """Assinatura do quadro com epsilon de 0,25 m nas posicoes.

        Igual a do ultimo quadro = nada se moveu o bastante para
        redesenhar (carros parados no pit nao custam rasterizacao).
        """
        positions = self._positions_at(now)
        cars = []
        for driver in self._render_drivers:
            key = self._driver_motion_key(driver)
            pos = positions.get(key)
            if pos is None:
                pos = (
                    self._float_attribute(driver, "world_x"),
                    self._float_attribute(driver, "world_z"),
                    self._float_attribute(driver, "lap_distance_m"),
                )
            cars.append((
                key,
                round(pos[0] * 4.0),
                round(pos[1] * 4.0),
                round(pos[2] * 4.0),
                bool(getattr(driver, "is_player", False)),
                int(getattr(driver, "position", 0) or 0),
                int(getattr(driver, "position_in_class", 0) or 0),
                bool(getattr(driver, "in_pits", False))
                or bool(getattr(driver, "in_garage", False)),
                garage_dnf_state(driver),
                int(getattr(driver, "flag", 0) or 0),
                bool(getattr(driver, "under_yellow", False)),
                str(getattr(driver, "vehicle_class", "") or ""),
            ))
        data = self.map_data
        return (
            self._config_fingerprint,
            self.width(),
            self.height(),
            self.edit_mode,
            data.track_key,
            data.complete,
            int(round(data.coverage * 100.0)),
            len(data.points),
            tuple(cars),
        )

    def _request_repaint(self, *, force: bool = False) -> None:
        """Pedido de redesenho filtrado pelo FPS e pela assinatura.

        Pedido dentro da janela do FPS e adiado (timer de um tiro),
        nao descartado: o estado final sempre aparece. Widget oculto
        nao redesenha nem acorda timer (o aprendizado do tracado segue
        no builder); ao reaparecer, showEvent forca um quadro.
        """
        if not self.isVisible() and not self.edit_mode:
            return
        now = time.monotonic()
        decision = self._repaint_gate.request(
            now,
            None if force else self._frame_signature(now),
            force=force,
        )
        if decision == "paint":
            self.update()
        elif decision == "defer" and not self._deferred_timer.isActive():
            delay_ms = max(
                1, round(self._repaint_gate.defer_delay_s(now) * 1000.0)
            )
            self._deferred_timer.start(delay_ms)

    def _flush_deferred_repaint(self) -> None:
        self._request_repaint()

    def showEvent(self, event) -> None:  # noqa: N802 - API do Qt
        super().showEvent(event)
        self._repaint_gate.invalidate()
        self._request_repaint(force=True)

    def hideEvent(self, event) -> None:  # noqa: N802 - API do Qt
        super().hideEvent(event)
        self._motion_timer.stop()
        self._deferred_timer.stop()

    def apply_config(self) -> None:
        self.builder.update_config(
            self.config
        )
        self._config_fingerprint = config_fingerprint(self.config)
        self._repaint_gate.set_fps(effective_map_fps(self.config))
        self._repaint_gate.invalidate()
        self._motion_timer.setInterval(self._motion_interval_ms())
        self._marker_pixmap_cache.clear()
        self._class_color_cache.clear()
        self._vehicle_font_cache.clear()
        self._number_path_cache.clear()
        self._leader_font_cache.clear()
        self._brush_cache.clear()
        self._pen_cache.clear()
        self._refresh_render_drivers()
        request = int(
            self.config.get(
                "rebuild_request",
                0,
            )
            or 0
        )

        if request != self._last_rebuild_request:
            self._last_rebuild_request = request
            self.builder.clear_cache(
                self.map_data.track_name or None,
                self.map_data.track_length_m,
            )
            self.map_data = TrackMapData()
            self._clear_map_geometry_cache()

        self.setWindowOpacity(
            max(
                0.10,
                min(
                    1.0,
                    float(
                        self.config.get(
                            "opacity",
                            0.96,
                        )
                    ),
                ),
            )
        )
        self._update_scale()
        self._request_repaint(force=True)

    def update_config(
        self,
        config: dict[str, Any],
    ) -> None:
        self.config = config
        self.apply_config()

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
                        0.25,
                    )
                )
                * scale
            ),
        )

        if config_bool(self.config.get(
                "lock_aspect_ratio",
                True,
            ), True):
            height = width
        else:
            height = max(
                self.minimumHeight(),
                int(
                    screen_geometry.height()
                    * float(
                        size.get(
                            "height",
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
                    0.73,
                )
            )
        )
        y = int(
            screen_geometry.top()
            + screen_geometry.height()
            * float(
                position.get(
                    "y",
                    0.32,
                )
            )
        )
        self.setGeometry(*clamp_geometry(
            x, y, width, height,
            screen_geometry.left(), screen_geometry.top(),
            screen_geometry.width(), screen_geometry.height(),
            minimum_width=self.minimumWidth(),
            minimum_height=self.minimumHeight(),
        ))
        self._update_scale()

    def update_from_session(
        self,
        session: Any,
    ) -> None:
        self.session = session
        for driver in list(getattr(session, "drivers", []) or []):
            self._pit_exit_tracker.update(
                self._driver_motion_key(driver),
                bool(getattr(driver, "in_pits", False))
                or bool(getattr(driver, "in_garage", False)),
                int(getattr(driver, "laps", 0) or 0),
            )
        self.map_data = self.builder.update(
            session
        )
        self._refresh_render_drivers()
        self._capture_vehicle_positions(
            self._raw_drivers
        )
        self._request_repaint()

    def set_edit_mode(
        self,
        enabled: bool,
    ) -> None:
        self.edit_mode = bool(enabled)

        if self.edit_mode:
            self.show()

        self._refresh_render_drivers()
        self.setCursor(
            Qt.CursorShape.SizeAllCursor
            if self.edit_mode
            else Qt.CursorShape.ArrowCursor
        )
        self._repaint_gate.invalidate()
        self._request_repaint(force=True)

    @staticmethod
    def _driver_motion_key(
        driver: Any,
    ) -> tuple[str, str]:
        for name in (
            "slot_id",
            "vehicle_id",
            "driver_id",
            "driver_name",
            "car_number",
        ):
            value = getattr(driver, name, None)
            if value not in (None, ""):
                return name, str(value)
        return "object", str(id(driver))

    @staticmethod
    def _float_attribute(
        driver: Any,
        name: str,
    ) -> float:
        try:
            value = float(getattr(driver, name, 0.0) or 0.0)
        except (TypeError, ValueError):
            return 0.0
        return value if math.isfinite(value) else 0.0

    def _refresh_render_drivers(self) -> None:
        if self.edit_mode and self.session is None:
            drivers = self._preview_drivers()
        else:
            drivers = list(
                getattr(self.session, "drivers", []) or []
            )
        self._raw_drivers = drivers
        self._player_driver = next(
            (
                driver
                for driver in drivers
                if bool(getattr(driver, "is_player", False))
            ),
            None,
        )
        self._render_drivers = self._filter_drivers(
            drivers,
            self._player_driver,
        )
        # Ordem de desenho: carros comuns, lider de classe, lider
        # geral, carros sob bandeira e por ultimo (por cima) o piloto.
        # Quem está sob amarela/azul precisa ser identificável no mapa
        # escolhido, não escondido atrás do pelotão.
        def _draw_priority(driver: Any) -> tuple[int, bool]:
            if garage_dnf_state(driver):
                # Garagem/DNF (cinza) desenha primeiro, por baixo dos
                # carros em corrida.
                leader = -1
            elif self._flag_ring_color(driver, {}) is not None:
                leader = 3
            elif int(getattr(driver, "position", 999) or 999) == 1:
                leader = 2
            elif int(
                getattr(driver, "position_in_class", 999) or 999
            ) == 1:
                leader = 1
            else:
                leader = 0
            return leader, bool(getattr(driver, "is_player", False))

        self._render_drivers.sort(key=_draw_priority)

    def _capture_vehicle_positions(
        self,
        drivers: list[Any],
        now: float | None = None,
    ) -> None:
        captured_at = time.monotonic() if now is None else float(now)
        targets = {
            self._driver_motion_key(driver): (
                self._float_attribute(driver, "world_x"),
                self._float_attribute(driver, "world_z"),
                self._float_attribute(driver, "lap_distance_m"),
            )
            for driver in drivers
        }
        previous_sample = self._last_motion_snapshot_time
        self._motion_start_positions = (
            self._positions_at(captured_at)
            if previous_sample is not None
            else dict(targets)
        )
        interval = (
            captured_at - previous_sample
            if previous_sample is not None
            else 0.0
        )
        # Teleporte (pit/garagem/reset) ou mudanca de estado de pit nao
        # interpola: o marcador salta direto, sem deslizar pelo mapa.
        track_length = max(
            0.0, self._float_attribute(self.session, "track_length_m")
        )
        pit_states = {
            self._driver_motion_key(driver): (
                bool(getattr(driver, "in_pits", False))
                or bool(getattr(driver, "in_garage", False))
            )
            for driver in drivers
        }
        if previous_sample is not None and interval > 0.0:
            for key, target in targets.items():
                start = self._motion_start_positions.get(key)
                if start is None:
                    continue
                pit_changed = (
                    key in self._pit_states
                    and self._pit_states[key] != pit_states.get(key, False)
                )
                if pit_changed or is_teleport(
                    start, target, interval, track_length
                ):
                    self._motion_start_positions[key] = target
        self._pit_states = pit_states
        smoothing_enabled = config_bool(self.config.get("smooth_vehicle_motion", True), True)
        if not smoothing_enabled or interval <= 0.0 or interval > 0.30:
            self._motion_start_positions = dict(targets)
            self._motion_duration = 0.0
            self._motion_interval_ema = None
            self._motion_timer.stop()
        else:
            # Duracao pela media movel do intervalo: jitter entre
            # amostras nao muda a velocidade da bolinha a cada trecho.
            ema = self._motion_interval_ema
            ema = interval if ema is None else ema + 0.35 * (interval - ema)
            self._motion_interval_ema = ema
            self._motion_duration = max(0.016, min(0.150, ema))
        self._motion_target_positions = targets
        self._motion_start_time = captured_at
        self._last_motion_snapshot_time = captured_at

        moving = any(
            key in self._motion_start_positions
            and any(
                abs(start - target) > 0.01
                for start, target in zip(
                    self._motion_start_positions[key],
                    target_values,
                )
            )
            for key, target_values in targets.items()
        )
        # Oculto aprendendo o tracado nao acorda o timer de animacao.
        if (
            smoothing_enabled
            and self._motion_duration > 0.0
            and moving
            and (self.isVisible() or self.edit_mode)
        ):
            self._motion_timer.start()
        else:
            self._motion_timer.stop()

    def _positions_at(
        self,
        now: float,
    ) -> dict[tuple[str, str], tuple[float, float, float]]:
        if not self._motion_target_positions:
            return {}
        if self._motion_duration <= 0.0:
            return dict(self._motion_target_positions)
        return {
            key: self._position_at(key, now)
            for key in self._motion_target_positions
        }

    def _position_at(
        self,
        key: tuple[str, str],
        now: float,
    ) -> tuple[float, float, float]:
        target = self._motion_target_positions[key]
        if self._motion_duration <= 0.0:
            return target

        start = self._motion_start_positions.get(key, target)
        progress = (now - self._motion_start_time) / self._motion_duration
        track_length = max(
            0.0,
            self._float_attribute(self.session, "track_length_m"),
        )
        return predict_position(start, target, progress, track_length)

    def _interpolated_driver_position(
        self,
        driver: Any,
    ) -> tuple[float, float, float]:
        key = self._driver_motion_key(driver)
        if key in self._motion_target_positions:
            return self._position_at(
                key,
                time.monotonic(),
            )
        return (
            self._float_attribute(driver, "world_x"),
            self._float_attribute(driver, "world_z"),
            self._float_attribute(driver, "lap_distance_m"),
        )

    def _animate_motion(self) -> None:
        # Continua prevendo por um curto periodo apos a ultima amostra
        # (predict_position amortece o avanco); parar exatamente no
        # fim do trecho fazia a bolinha andar e parar entre amostras.
        last_sample = self._last_motion_snapshot_time or 0.0
        if (
            not config_bool(self.config.get("smooth_vehicle_motion", True), True)
            or self._motion_duration <= 0.0
            or time.monotonic() > last_sample + max(0.35, self._motion_duration * 4.0)
        ):
            self._motion_timer.stop()
        # Passa pelo gate: FPS configuravel + assinatura com epsilon
        # (parado nao redesenha; pedido adiado nao e descartado).
        self._request_repaint()

    def reset_session_state(self) -> None:
        self.builder.reset()
        self.map_data = TrackMapData()
        self.session = None
        self._motion_timer.stop()
        self._motion_start_positions = {}
        self._motion_target_positions = {}
        self._motion_duration = 0.0
        self._motion_interval_ema = None
        self._last_motion_snapshot_time = None
        self._pit_states = {}
        self._pit_exit_tracker.reset()
        self._deferred_timer.stop()
        self._repaint_gate.invalidate()
        self._refresh_render_drivers()
        self._clear_map_geometry_cache()
        self._request_repaint(force=True)

    def _clear_map_geometry_cache(self) -> None:
        self._map_geometry_cache_key = None
        self._map_geometry_cache = None
        self._static_pixmap = None
        self._static_key = None
        self._static_projection = None
        self._static_data = None

    def resizeEvent(
        self,
        event: QResizeEvent,
    ) -> None:
        super().resizeEvent(event)
        self._repaint_gate.invalidate()
        self._update_scale()

    def _update_scale(self) -> None:
        internal = max(
            0.50,
            float(
                self.config.get(
                    "internal_scale",
                    1.0,
                )
            ),
        )
        minimum = max(
            0.30,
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
                    2.20,
                )
            ),
        )
        self._responsive_scale = max(
            minimum,
            min(
                maximum,
                min(
                    self.width(),
                    self.height(),
                )
                / self.BASE_SIZE
                * internal,
            ),
        )
        self._request_repaint(force=True)

    def paintEvent(
        self,
        event: QPaintEvent,
    ) -> None:
        del event
        # Por quadro: blit da camada estatica (fundo + cabecalho +
        # tracado/setores ou circulo temporario) + marcadores. Antes o
        # paintEvent redesenhava painel/cabecalho/path 4x + ~40 carros
        # a cada tick de telemetria, sem limite de FPS.
        self._ensure_static_layer()
        painter = QPainter(self)
        painter.setRenderHint(
            QPainter.RenderHint.Antialiasing,
            True,
        )
        painter.setRenderHint(
            QPainter.RenderHint.TextAntialiasing,
            True,
        )
        if self._static_pixmap is not None:
            painter.drawPixmap(0, 0, self._static_pixmap)
        data = self._static_data
        if data is not None and len(data.points) >= 3:
            if self._static_projection is not None:
                self._draw_vehicles_on_map(
                    painter,
                    self._static_projection,
                    self._static_map_rect,
                    data,
                )
        else:
            self._draw_circle_vehicles(painter, self._static_circle_rect)

    def _ensure_static_layer(self) -> None:
        """(Re)desenha a camada estatica so quando a chave muda.

        A chave (map_motion.static_layer_key) cobre pista, tamanho,
        DPR, tema/config (fingerprint), escala e estado de criacao.
        Sem thread de construcao: QPixmap/QPainter sao da GUI thread e
        o desenho e unico e limitado (path decimado pelos vertices
        mantidos), fora do caminho quente dos quadros.
        """
        data = (
            self._preview_map()
            if self.edit_mode
            and len(self.map_data.points) < 3
            else self.map_data
        )
        try:
            dpr = float(self.devicePixelRatioF())
        except Exception:
            dpr = 1.0
        key = static_layer_key(
            width=self.width(),
            height=self.height(),
            device_pixel_ratio=dpr,
            responsive_scale=self._responsive_scale,
            edit_mode=self.edit_mode,
            config_fingerprint_value=self._config_fingerprint,
            track_key=(
                f"{data.track_key}|{data.track_length_m:.1f}|"
                + ",".join(
                    f"{point.distance_m:.1f}"
                    for point in data.sector_points
                )
            ),
            track_name=f"{data.track_name}|{self.map_data.track_name}",
            complete=data.complete,
            loaded_from_cache=data.loaded_from_cache,
            coverage_percent=(
                100
                if self.map_data.complete
                else int(round(self.map_data.coverage * 100.0))
            ),
            points_id=id(data.points),
            points_count=len(data.points),
            sector_points_count=len(data.sector_points),
        )
        if key == self._static_key and self._static_pixmap is not None:
            return
        pixmap = QPixmap(
            max(1, round(self.width() * dpr)),
            max(1, round(self.height() * dpr)),
        )
        pixmap.setDevicePixelRatio(dpr)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        self._static_data = data
        self._draw_static_layer(painter, data)
        painter.end()
        self._static_pixmap = pixmap
        self._static_key = key

    def _draw_static_layer(
        self,
        painter: QPainter,
        data: TrackMapData,
    ) -> None:
        colors = self.config.get(
            "colors",
            {},
        )
        s = self._responsive_scale
        outer = QRectF(self.rect()).adjusted(
            1,
            1,
            -1,
            -1,
        )
        radius = max(
            5.0,
            12.0 * s,
        )

        if config_bool(self.config.get(
                "show_background",
                True,
            ), True):
            # Moldura padrao da base (tokens do tema, raio uniforme) com
            # piso de opacidade sobre o fundo claro do jogo.
            tokens = resolve_tokens(self.config)
            draw_panel(
                painter,
                outer,
                tokens,
                fill=colors.get("background", tokens.background),
                opacity=legible_panel_opacity(
                    self.config.get("background_opacity", 0.96)
                ),
                scale=s,
            )

        margin = max(
            8.0,
            float(
                self.config.get(
                    "area_margin",
                    24.0,
                )
            )
            * s,
        )
        header_height = (
            max(
                24.0,
                42.0 * s,
            )
            if config_bool(self.config.get(
                    "show_header",
                    True,
                ), True)
            else 0.0
        )

        if header_height > 0.0:
            self._draw_header(
                painter,
                QRectF(
                    outer.left() + margin,
                    outer.top() + margin * 0.45,
                    outer.width() - margin * 2.0,
                    header_height,
                ),
            )

        map_rect = QRectF(
            outer.left() + margin,
            outer.top()
            + margin
            + header_height,
            outer.width() - margin * 2.0,
            outer.height()
            - margin * 2.0
            - header_height,
        )
        self._static_map_rect = map_rect

        if len(data.points) >= 3:
            self._static_projection = self._draw_real_map(
                painter,
                data,
                map_rect,
            )
            self._static_circle_rect = QRectF()
        else:
            self._static_projection = None
            self._static_circle_rect = self._draw_circle_map(
                painter,
                map_rect,
            )

        if self.edit_mode:
            painter.setPen(
                self._pen(
                    QColor(
                        colors.get(
                            "edit_border",
                            resolve_tokens(self.config).accent,
                        )
                    ),
                    max(
                        1.0,
                        2.0 * s,
                    ),
                    Qt.PenStyle.DashLine,
                )
            )
            painter.setBrush(
                Qt.BrushStyle.NoBrush
            )
            painter.drawRoundedRect(
                outer,
                radius,
                radius,
            )
            painter.setPen(
                Qt.PenStyle.NoPen
            )
            painter.setBrush(
                self._brush(QColor("#FFFFFF"))
            )
            painter.drawRect(
                self._resize_handle_rect()
            )

    def _draw_header(
        self,
        painter: QPainter,
        rect: QRectF,
    ) -> None:
        """Cabecalho na linguagem da base: titulo em caixa alta, estado
        a direita na cor semantica, filete de destaque embaixo. O
        fonte comum encolhe antes de o titulo elidir com reticencias —
        nenhum dos dois corta nem sobrepoe o outro."""
        data = self.map_data
        colors = self.config.get("colors", {})
        tokens = resolve_tokens(self.config)
        s = self._responsive_scale
        font = QFont(
            str(self.config.get("font_name", tokens.font_family))
        )
        font.setBold(True)
        base_size = max(
            1,
            round(
                float(self.config.get("font_size", 14)) * 0.90 * s
            ),
        )
        font.setPixelSize(base_size)
        try:
            font.setLetterSpacing(
                QFont.SpacingType.AbsoluteSpacing, 1.0 * s
            )
        except Exception:
            pass
        apply_tabular_numbers(font)
        painter.setFont(font)

        if data.complete:
            status = (
                "CACHE" if data.loaded_from_cache else "MAPA SALVO"
            )
            status_color = colors.get("status_ready", "#00FF88")
        else:
            status = (
                f"CRIANDO MAPA {data.coverage * 100:.0f}%"
                if data.points
                else "AGUARDANDO VOLTA"
            )
            status_color = colors.get("status_recording", "#FFD21F")

        title = (
            data.track_name
            or (
                "TRACK MAP PREVIEW"
                if self.edit_mode
                else "TRACK MAP"
            )
        ).upper()
        # Fonte comum encolhe antes de elidir o titulo: o status
        # nunca encolhia e, em painel estreito/fonte larga, ele
        # comia o titulo inteiro (elidido a 1px) ou vazava.
        gap = 12.0 * s
        status_need = measure_text_width(font, status)
        title_need = min(
            measure_text_width(font, title), rect.width() * 0.62)
        factor = common_fit_factor(
            [title_need, status_need], rect.width(), gap=gap)
        if factor < 1.0:
            font.setPixelSize(max(1, round(base_size * factor)))
            painter.setFont(font)
        metrics = painter.fontMetrics()
        status_width = measure_text_width(font, status)
        title_rect = QRectF(
            rect.left(),
            rect.top(),
            max(1.0, rect.width() - status_width - gap),
            rect.height(),
        )
        title = metrics.elidedText(
            title,
            Qt.TextElideMode.ElideRight,
            max(1, int(title_rect.width())),
        )
        painter.setPen(QColor(colors.get("text", tokens.text)))
        draw_text_legible(
            painter,
            title_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            title,
        )
        painter.setPen(QColor(status_color))
        draw_text_legible(
            painter,
            rect,
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            status,
        )
        painter.setPen(
            QPen(
                QColor(colors.get("edit_border", tokens.accent)),
                max(1.0, 2.0 * s),
            )
        )
        painter.drawLine(rect.bottomLeft(), rect.bottomRight())

    def _draw_real_map(
        self,
        painter: QPainter,
        data: TrackMapData,
        rect: QRectF,
    ) -> MapProjection:
        detail = max(
            0,
            int(
                self.config.get(
                    "display_detail_level",
                    1,
                )
            ),
        )
        skip = max(
            1,
            5 - min(4, detail)
        )
        close_threshold = max(
            10.0,
            float(
                self.config.get(
                    "loop_close_distance_m",
                    500.0,
                )
            ),
        )
        cache_key = (
            id(data.points),
            len(data.points),
            round(rect.left(), 2),
            round(rect.top(), 2),
            round(rect.width(), 2),
            round(rect.height(), 2),
            detail,
            round(close_threshold, 2),
        )
        cached = (
            self._map_geometry_cache
            if data.complete and cache_key == self._map_geometry_cache_key
            else None
        )
        if cached is not None:
            projection, path, circular = cached
        else:
            projection = self._projection(
                data.points,
                rect,
            )
            path = QPainterPath()
            # So os vertices mantidos no nivel de detalhe sao
            # projetados (antes projetava todos e descartava a maioria).
            for position, index in enumerate(
                kept_point_indices(len(data.points), skip)
            ):
                point = data.points[index]
                screen = projection.project(point.world_x, point.world_y)
                if position == 0:
                    path.moveTo(screen)
                else:
                    path.lineTo(screen)

            first = data.points[0]
            last = data.points[-1]
            circular = (
                data.complete
                or math.hypot(
                    last.world_x - first.world_x,
                    last.world_y - first.world_y,
                )
                <= close_threshold
            )
            if circular:
                path.closeSubpath()
            if data.complete:
                self._map_geometry_cache_key = cache_key
                self._map_geometry_cache = (
                    projection,
                    path,
                    circular,
                )

        colors = self.config.get(
            "colors",
            {},
        )
        s = self._responsive_scale

        if (
            config_bool(self.config.get(
                    "show_map_background",
                    True,
                ), True)
            and circular
        ):
            fill = QColor(
                colors.get(
                    "map_background",
                    "#121821",
                )
            )
            # Piso de opacidade do preenchimento: a 58% sobre asfalto
            # claro o circuito lavava e os carros perdiam separacao.
            fill.setAlphaF(
                legible_panel_opacity(
                    self.config.get("map_background_opacity", 0.58),
                    minimum=0.72,
                )
            )
            painter.setPen(
                Qt.PenStyle.NoPen
            )
            painter.setBrush(self._brush(fill))
            painter.drawPath(path)

        outline_width = max(
            0.0,
            float(
                self.config.get(
                    "map_outline_width",
                    5.0,
                )
            )
            * s,
        )
        map_width = max(
            1.0,
            float(
                self.config.get(
                    "map_width",
                    3.0,
                )
            )
            * s,
        )

        # Halo escuro sob o contorno: traco legivel sobre fundo claro
        # mesmo se o contorno configurado for claro.
        painter.setPen(
            self._pen(
                QColor(0, 0, 0, 170),
                map_width + outline_width + max(2.0, 3.0 * s),
                round_caps=True,
            )
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

        if outline_width > 0:
            painter.setPen(
                self._pen(
                    QColor(colors.get("map_outline", "#05070B")),
                    map_width + outline_width,
                    round_caps=True,
                )
            )
            painter.setBrush(
                Qt.BrushStyle.NoBrush
            )
            painter.drawPath(path)

        painter.setPen(
            self._pen(
                QColor(colors.get("map", "#D6DEE9")),
                map_width,
                round_caps=True,
            )
        )
        painter.setBrush(
            Qt.BrushStyle.NoBrush
        )
        painter.drawPath(path)

        if config_bool(self.config.get(
                "show_start_line",
                True,
            ), True):
            self._draw_cross_line(
                painter,
                data.points,
                0,
                projection,
                colors.get(
                    "start_line",
                    "#FFFFFF",
                ),
                float(
                    self.config.get(
                        "start_line_width",
                        2.0,
                    )
                )
                * s,
                float(
                    self.config.get(
                        "start_line_length",
                        18.0,
                    )
                )
                * s,
            )

        if config_bool(self.config.get(
                "show_sector_lines",
                True,
            ), True):
            for sector_point in data.sector_points:
                index = self._nearest_point_index(
                    data.points,
                    sector_point.distance_m,
                )
                self._draw_cross_line(
                    painter,
                    data.points,
                    index,
                    projection,
                    colors.get(
                        "sector_line",
                        "#FFC42E",
                    ),
                    float(
                        self.config.get(
                            "sector_line_width",
                            2.0,
                        )
                    )
                    * s,
                    float(
                        self.config.get(
                            "sector_line_length",
                            14.0,
                        )
                    )
                    * s,
                )

        return projection

    def _draw_cross_line(
        self,
        painter: QPainter,
        points: list[MapPoint],
        index: int,
        projection: MapProjection,
        color: str,
        width: float,
        length: float,
    ) -> None:
        if len(points) < 2:
            return

        index = max(
            0,
            min(
                len(points) - 1,
                index,
            ),
        )
        other = (
            index + 1
            if index < len(points) - 1
            else index - 1
        )
        p0 = projection.project(
            points[index].world_x,
            points[index].world_y,
        )
        p1 = projection.project(
            points[other].world_x,
            points[other].world_y,
        )
        dx = p1.x() - p0.x()
        dy = p1.y() - p0.y()
        norm = math.hypot(dx, dy)

        if norm <= 0.001:
            return

        px = -dy / norm
        py = dx / norm
        half = length / 2.0
        line = QLineF(
            p0.x() - px * half,
            p0.y() - py * half,
            p0.x() + px * half,
            p0.y() + py * half,
        )
        # Halo escuro: linha branca/amarela nao some no fundo claro.
        painter.setPen(
            self._pen(QColor(0, 0, 0, 180), max(1.0, width) + 2.0)
        )
        painter.drawLine(line)
        painter.setPen(self._pen(QColor(color), max(1.0, width)))
        painter.drawLine(line)

    def _draw_vehicles_on_map(
        self,
        painter: QPainter,
        projection: MapProjection,
        map_rect: QRectF,
        data: TrackMapData | None = None,
    ) -> None:
        for driver in self._render_drivers:
            world_x, world_z, distance = (
                self._interpolated_driver_position(driver)
            )
            if data is not None and data.complete and config_bool(self.config.get("use_track_distance_positions", True), True):
                track_position = self._track_position_at_distance(
                    data.points,
                    distance,
                    data.track_length_m,
                )
                if track_position is not None:
                    world_x, track_y = track_position
                    world_z = -track_y
            point = projection.project(
                world_x,
                -world_z,
            )

            if not map_rect.adjusted(
                -20,
                -20,
                20,
                20,
            ).contains(point):
                continue

            self._draw_vehicle(
                painter,
                point,
                driver,
                self._player_driver,
            )

    def _track_position_at_distance(
        self,
        points: list[MapPoint],
        distance_m: float,
        track_length_m: float,
    ) -> tuple[float, float] | None:
        """Interpolate a marker on the recorded centerline.

        LMU world coordinates can move by a few centimetres between shared
        memory reads, especially in corners. Lap distance is monotonic and
        is a more stable key for a map marker when a complete map exists.
        """
        if len(points) < 2:
            return None
        try:
            distance = float(distance_m)
            track_length = float(track_length_m)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(distance) or not math.isfinite(track_length):
            return None

        cache_key = id(points)
        if cache_key != self._track_distance_cache_key:
            self._track_distance_cache_key = cache_key
            self._track_distances_cache = [
                point.distance_m for point in points
            ]
        distances = self._track_distances_cache
        if track_length > 0.0:
            distance %= track_length
        index = bisect_right(distances, distance)

        if index <= 0:
            first, second = points[0], points[1]
            sample_distance = distance
        elif index >= len(points):
            first, second = points[-1], points[0]
            sample_distance = distance
            if sample_distance < first.distance_m:
                sample_distance += track_length
            span = max(0.001, track_length + second.distance_m - first.distance_m)
            ratio = max(0.0, min(1.0, (sample_distance - first.distance_m) / span))
            return (
                first.world_x + (second.world_x - first.world_x) * ratio,
                first.world_y + (second.world_y - first.world_y) * ratio,
            )
        else:
            first, second = points[index - 1], points[index]
            sample_distance = distance

        span = max(0.001, second.distance_m - first.distance_m)
        ratio = max(0.0, min(1.0, (sample_distance - first.distance_m) / span))
        return (
            first.world_x + (second.world_x - first.world_x) * ratio,
            first.world_y + (second.world_y - first.world_y) * ratio,
        )

    def _draw_circle_map(
        self,
        painter: QPainter,
        rect: QRectF,
    ) -> QRectF:
        """Base estatica do circulo temporario (camada em pixmap)."""
        colors = self.config.get(
            "colors",
            {},
        )
        s = self._responsive_scale
        circle = QRectF(
            rect.center().x()
            - min(
                rect.width(),
                rect.height(),
            )
            * 0.42,
            rect.center().y()
            - min(
                rect.width(),
                rect.height(),
            )
            * 0.42,
            min(
                rect.width(),
                rect.height(),
            )
            * 0.84,
            min(
                rect.width(),
                rect.height(),
            )
            * 0.84,
        )
        circle_fill = QColor(
            colors.get(
                "map_background",
                "#121821",
            )
        )
        circle_fill.setAlphaF(
            legible_panel_opacity(
                self.config.get("map_background_opacity", 0.58),
                minimum=0.72,
            )
        )
        painter.setBrush(self._brush(circle_fill))
        painter.setPen(
            QPen(
                QColor(
                    colors.get(
                        "map_outline",
                        "#05070B",
                    )
                ),
                max(
                    2.0,
                    (
                        float(
                            self.config.get(
                                "map_width",
                                3.0,
                            )
                        )
                        + float(
                            self.config.get(
                                "map_outline_width",
                                5.0,
                            )
                        )
                    )
                    * s,
                ),
            )
        )
        painter.drawEllipse(circle)
        painter.setBrush(
            Qt.BrushStyle.NoBrush
        )
        painter.setPen(
            QPen(
                QColor(
                    colors.get(
                        "map",
                        "#D6DEE9",
                    )
                ),
                max(
                    1.0,
                    float(
                        self.config.get(
                            "map_width",
                            3.0,
                        )
                    )
                    * s,
                ),
            )
        )
        painter.drawEllipse(circle)

        if config_bool(self.config.get(
                "show_start_line",
                True,
            ), True):
            center_y = circle.center().y()
            painter.setPen(
                QPen(
                    QColor(
                        colors.get(
                            "start_line",
                            "#FFFFFF",
                        )
                    ),
                    max(
                        1.0,
                        float(
                            self.config.get(
                                "start_line_width",
                                2.0,
                            )
                        )
                        * s,
                    ),
                )
            )
            painter.drawLine(
                QLineF(
                    circle.left()
                    - 7.0 * s,
                    center_y,
                    circle.left()
                    + 7.0 * s,
                    center_y,
                )
            )

        return circle

    def _draw_circle_vehicles(
        self,
        painter: QPainter,
        circle: QRectF,
    ) -> None:
        """Marcadores dinamicos sobre o circulo temporario."""
        if circle.isEmpty():
            return
        if self.edit_mode and self.session is None:
            track_length = 13626.0
        else:
            track_length = max(
                1.0,
                float(
                    getattr(
                        self.session,
                        "track_length_m",
                        1.0,
                    )
                    or 1.0
                ),
            )

        for driver in self._render_drivers:
            _world_x, _world_z, lap_distance = (
                self._interpolated_driver_position(driver)
            )
            progress = (
                lap_distance / track_length
            ) % 1.0
            angle = (
                -math.pi
                + progress * math.tau
            )
            point = QPointF(
                circle.center().x()
                + math.cos(angle)
                * circle.width()
                * 0.5,
                circle.center().y()
                + math.sin(angle)
                * circle.height()
                * 0.5,
            )
            self._draw_vehicle(
                painter,
                point,
                driver,
                self._player_driver,
            )

    def _draw_vehicle(
        self,
        painter: QPainter,
        point: QPointF,
        driver: Any,
        player: Any | None,
    ) -> None:
        colors = self.config.get(
            "colors",
            {},
        )
        s = self._responsive_scale
        is_player = bool(
            getattr(
                driver,
                "is_player",
                False,
            )
        )
        size = map_vehicle_marker_size(
            float(self.config.get("vehicle_size", 18.0)),
            s,
            is_player,
            float(self.config.get("player_marker_scale", 1.10)),
        )
        # Regra unica de cor (marker_colors): carro em corrida na cor
        # da categoria, igual para todos da mesma categoria; causador
        # da amarela amarelo; garagem/DNF cinza neutro, independente
        # da categoria (regra da Joana).
        marker = marker_colors(
            self._driver_class_name(driver),
            self.config,
            is_player=is_player,
            # Bolinha amarela de TODO causador da amarela, a
            # qualquer distancia/tempo (regra da Joana). A janela
            # de -2 s a +10 s vale so para o radar/cartao do Flags.
            yellow_causer=is_yellow_causer(driver, self.session),
            pit_exit_blue=pit_exit_blue_number(
                self.config,
                self._pit_exit_tracker,
                self._driver_motion_key(driver),
                int(getattr(driver, "laps", 0) or 0),
            ),
            inactive_state=garage_dnf_state(driver),
            is_overall_leader=(
                int(getattr(driver, "position", 0) or 0) == 1
            ),
        )
        fill = QColor(marker.fill)
        outline_width = max(
            0.0,
            float(
                self.config.get(
                    "vehicle_outline_width",
                    2.0,
                )
            )
            * s,
        )
        if is_player:
            # A espessura do anel do jogador é independente do contorno
            # dos demais carros e pode ser personalizada no editor.
            outline_width = max(
                0.5,
                float(
                    self.config.get(
                        "vehicle_outline_player_width",
                        3.0,
                    )
                )
                * s,
            )

        rect = QRectF(
            point.x() - size / 2.0,
            point.y() - size / 2.0,
            size,
            size,
        )
        player_image = (
            self._cached_marker_pixmap(
                str(self.config.get("player_marker_image", "") or ""),
                size,
            )
            if is_player
            else None
        )
        painter.save()
        # Halo escuro atras do marcador: a cor de classe/estado fica
        # intacta e separada do traco e do fundo claro.
        halo = max(1.5, 2.0 * s)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._brush(QColor(0, 0, 0, 190)))
        painter.drawEllipse(rect.adjusted(-halo, -halo, halo, halo))
        # Linha bem fina ao redor da bolinha, so para demarcar
        # (regra da Joana): escura e fina mesmo com o contorno
        # configurado grosso; contorno zerado no editor desliga.
        edge_width = (
            max(0.8, min(1.25 * s, outline_width))
            if outline_width > 0
            else 0.0
        )
        painter.setPen(
            self._pen(QColor(marker.edge), edge_width)
            if edge_width > 0
            else Qt.PenStyle.NoPen
        )
        if player_image is not None:
            clip = QPainterPath()
            clip.addEllipse(rect)
            painter.setClipPath(clip)
            painter.drawPixmap(
                rect,
                player_image,
                QRectF(player_image.rect()),
            )
            painter.setClipping(False)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(rect)
        else:
            painter.setBrush(self._brush(fill))
            painter.drawEllipse(rect)

        # Desenha o anel depois da imagem/preenchimento para que o destaque
        # do jogador nunca seja encoberto por um marcador personalizado.
        if is_player:
            marker_color = QColor(
                colors.get("vehicle_player_marker", "#FFD21F")
            )
            ring_rect = rect.adjusted(
                -outline_width / 2.0,
                -outline_width / 2.0,
                outline_width / 2.0,
                outline_width / 2.0,
            )
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(
                self._pen(marker_color, max(0.5, outline_width))
            )
            painter.drawEllipse(ring_rect)
            # Anel duplo: anel interno fino em contraste com a cor do
            # marcador, legivel sobre classe clara ou escura.
            inner_inset = max(1.0, outline_width * 0.9)
            inner_color = (
                QColor("#10151D")
                if contrast_ratio("#10151D", marker_color.name())
                >= contrast_ratio("#FFFFFF", marker_color.name())
                else QColor("#FFFFFF")
            )
            painter.setPen(
                self._pen(
                    inner_color, max(0.8, outline_width * 0.45)
                )
            )
            painter.drawEllipse(
                rect.adjusted(
                    inner_inset, inner_inset, -inner_inset, -inner_inset
                )
            )
            # Mira vetorial: 4 marcas cardinais em codigo (sem emoji/
            # fonte), com halo escuro para fundo claro.
            radius = size / 2.0 + outline_width
            gap = max(1.5, 2.0 * s)
            tick = max(3.0, 4.5 * s)
            for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
                line = QLineF(
                    point.x() + dx * (radius + gap),
                    point.y() + dy * (radius + gap),
                    point.x() + dx * (radius + gap + tick),
                    point.y() + dy * (radius + gap + tick),
                )
                painter.setPen(
                    self._pen(
                        QColor(0, 0, 0, 190),
                        max(2.5, 3.5 * s),
                        round_caps=True,
                    )
                )
                painter.drawLine(line)
                painter.setPen(
                    self._pen(
                        marker_color,
                        max(1.5, 2.0 * s),
                        round_caps=True,
                    )
                )
                painter.drawLine(line)

        painter.restore()

        if config_bool(self.config.get(
                "show_vehicle_standings",
                True,
            ), True):
            if (
                config_bool(self.config.get(
                        "enable_multi_class_styling",
                        True,
                    ), True)
                and config_bool(self.config.get(
                        "show_position_in_class",
                        True,
                    ), True)
            ):
                position = int(
                    getattr(
                        driver,
                        "position_in_class",
                        0,
                    )
                    or 0
                )
            else:
                position = int(
                    getattr(
                        driver,
                        "position",
                        0,
                    )
                    or 0
                )

            font_name = str(self.config.get("font_name", "Arial"))
            # Numero um pouco maior e mais destacado (regra da
            # Joana): +20% sobre o tamanho configurado, valendo
            # tambem para a configuracao salva antiga.
            font_size = max(
                6,
                round(
                    float(
                        self.config.get(
                            "vehicle_number_font_size",
                            10.0,
                        )
                    )
                    * 1.2
                    * s
                ),
            )
            font_key = (font_name, font_size)
            font = self._vehicle_font_cache.get(font_key)
            if font is None:
                font = QFont(font_name)
                font.setBold(True)
                font.setPixelSize(font_size)
                self._vehicle_font_cache[font_key] = font
            # Numero branco (cor configurada, padrao branco) com
            # borda/contorno preto ao redor da letra; azul tambem
            # com borda preta quando a regra de saida do box manda.
            configured = str(
                colors.get(
                    "vehicle_text_player" if is_player else "vehicle_text",
                    "#FFFFFF",
                )
            )
            number_color = marker.number_color or configured
            if position > 0:
                text = str(position)
                path_key = (text, font_name, font_size)
                path = self._number_path_cache.get(path_key)
                if path is None:
                    metrics = QFontMetricsF(font)
                    bounds = metrics.boundingRect(text)
                    path = QPainterPath()
                    path.addText(
                        -bounds.center().x(),
                        -bounds.center().y(),
                        font,
                        text,
                    )
                    self._number_path_cache[path_key] = path
                painter.save()
                painter.translate(point)
                # Contorno primeiro, preenchimento depois: desenhar
                # os dois juntos deixava o contorno preto cobrir o
                # miolo de algarismos estreitos (o "1" do lider
                # geral virava preto solido no print da Joana).
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(
                    self._pen(
                        QColor(marker.number_outline),
                        max(1.0, font_size * 0.16),
                        round_caps=True,
                    )
                )
                painter.drawPath(path)
                painter.setBrush(self._brush(QColor(number_color)))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawPath(path)
                painter.restore()

        self._draw_leader_markers(
            painter,
            point,
            driver,
            size,
        )

    def _cached_marker_pixmap(
        self,
        path: str,
        size: float,
    ) -> QPixmap | None:
        path = path.strip()
        if not path:
            return None
        pixels = max(2, round(float(size) * 2.0))
        key = (path, pixels)
        if key not in self._marker_pixmap_cache:
            source = QPixmap(path)
            if source.isNull():
                self._marker_pixmap_cache[key] = None
            else:
                scaled = source.scaled(
                    pixels,
                    pixels,
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
                left = (scaled.width() - pixels) // 2
                top = (scaled.height() - pixels) // 2
                cropped = scaled.copy(left, top, pixels, pixels)
                cropped.setDevicePixelRatio(2.0)
                self._marker_pixmap_cache[key] = cropped
        return self._marker_pixmap_cache[key]

    @staticmethod
    def _class_marker_category(class_name: str) -> str:
        # Sigla canonica compartilhada: Camaro/Innovative vira IC e o
        # LMP2 do ELMS vira P2E, igual ao standings.
        return canonical_class(class_name, {})[0]

    @staticmethod
    def _driver_class_name(driver: Any) -> str:
        # Mesmo texto de classificacao do standings (driver_class_text):
        # todo Camaro e IC e todo LMP2 do ELMS e P2E tambem no mapa.
        return driver_class_text(driver)

    def _leader_marker_style(
        self,
        driver: Any,
        role: str,
    ) -> tuple[str, str, QColor]:
        if role == "overall":
            return (
                normalized_leader_text(
                    self.config.get("leader_marker_text", "")
                ),
                str(self.config.get("leader_marker_image", "") or ""),
                QColor(
                    self.config.get("colors", {}).get(
                        "leader_marker_overall",
                        "#F5C451",
                    )
                ),
            )

        vehicle_class = self._driver_class_name(driver)
        category = self._class_marker_category(vehicle_class)
        text = normalized_leader_text(
            self.config.get("class_leader_marker_text", "")
        )
        image = str(
            self.config.get("class_leader_marker_image", "") or ""
        )

        if not config_bool(self.config.get("same_class_leader_marker", True), True):
            text_overrides = self.config.get(
                "class_leader_marker_texts",
                {},
            )
            image_overrides = self.config.get(
                "class_leader_marker_images",
                {},
            )
            category_text = str(text_overrides.get(category, "") or "")
            category_image = str(image_overrides.get(category, "") or "")
            if category_image:
                image = category_image
            elif category_text.strip():
                # Um símbolo escolhido individualmente substitui a imagem
                # global, em vez de ficar escondido por ela. Emoji
                # legado normaliza para "" = emblema vetorial.
                text = normalized_leader_text(category_text)
                image = ""

        return text, image, self._class_color(vehicle_class)

    def _draw_leader_markers(
        self,
        painter: QPainter,
        point: QPointF,
        driver: Any,
        ball_size: float = 18.0,
    ) -> None:
        roles = map_leader_roles(driver, self.config)
        if not roles:
            return

        s = self._responsive_scale
        badge_size = max(
            8.0,
            float(self.config.get("leader_marker_size", 14.0)) * s,
        )
        gap = badge_size * 0.82
        count = len(roles)

        for index, role in enumerate(roles):
            icon_text, image_path, color = self._leader_marker_style(
                driver,
                role,
            )
            center_x = point.x() + (index - (count - 1) / 2.0) * gap
            # Emblema um pouco acima da bolinha, sem encostar nela
            # (regra da Joana), qualquer que seja o tamanho dela.
            badge = QRectF(
                center_x - badge_size / 2.0,
                leader_badge_rect_top(
                    point.y(), ball_size, badge_size, s
                ),
                badge_size,
                badge_size,
            )
            inner = badge.adjusted(
                badge_size * 0.14,
                badge_size * 0.14,
                -badge_size * 0.14,
                -badge_size * 0.14,
            )
            image = self._cached_marker_pixmap(
                image_path,
                badge_size * 0.72,
            )

            kind = leader_marker_kind(icon_text, image_path)
            painter.save()
            # Halo escuro: emblema legivel sobre fundo claro.
            halo = max(1.0, badge_size * 0.10)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._brush(QColor(0, 0, 0, 180)))
            painter.drawEllipse(badge.adjusted(-halo, -halo, halo, halo))
            painter.setPen(
                self._pen(
                    QColor("#10151D"), max(1.0, badge_size * 0.07)
                )
            )
            painter.setBrush(self._brush(color))
            painter.drawEllipse(badge)

            if kind == "image" and image is not None:
                clip = QPainterPath()
                clip.addEllipse(inner)
                painter.setClipPath(clip)
                painter.drawPixmap(
                    inner,
                    image,
                    QRectF(image.rect()),
                )
            elif kind == "text":
                # Simbolo personalizado respeitado; fonte em cache
                # (antes um QFont novo por carro/quadro).
                pixel_size = max(7, round(badge_size * 0.72))
                font = self._leader_font_cache.get(pixel_size)
                if font is None:
                    font = QFont("Segoe UI Emoji")
                    font.setBold(True)
                    font.setPixelSize(pixel_size)
                    self._leader_font_cache[pixel_size] = font
                painter.setFont(font)
                painter.setPen(QColor("#FFFFFF"))
                painter.drawText(
                    inner,
                    Qt.AlignmentFlag.AlignCenter,
                    icon_text,
                )
            else:
                # Padrao vetorial desenhado em codigo: coroa para o
                # lider geral (como esta), estrelinha para o lider
                # de categoria; glifo na cor de contraste sobre o
                # emblema. Sem depender da fonte de emoji do sistema.
                glyph_color = (
                    QColor("#10151D")
                    if contrast_ratio("#10151D", color.name())
                    >= contrast_ratio("#FFFFFF", color.name())
                    else QColor("#FFFFFF")
                )
                self._draw_leader_glyph(
                    painter, inner, role, glyph_color
                )
            painter.restore()

    def _draw_leader_glyph(
        self,
        painter: QPainter,
        rect: QRectF,
        role: str,
        color: QColor,
    ) -> None:
        x, y, w, h = rect.left(), rect.top(), rect.width(), rect.height()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._brush(color))
        if role == "overall":
            crown = QPainterPath()
            crown.moveTo(x + w * 0.08, y + h * 0.82)
            crown.lineTo(x + w * 0.02, y + h * 0.30)
            crown.lineTo(x + w * 0.30, y + h * 0.52)
            crown.lineTo(x + w * 0.50, y + h * 0.14)
            crown.lineTo(x + w * 0.70, y + h * 0.52)
            crown.lineTo(x + w * 0.98, y + h * 0.30)
            crown.lineTo(x + w * 0.92, y + h * 0.82)
            crown.closeSubpath()
            painter.drawPath(crown)
        else:
            # Estrelinha do lider de categoria.
            star = QPainterPath()
            points = star_polygon_points(
                x + w / 2.0, y + h / 2.0, min(w, h) * 0.48
            )
            star.moveTo(*points[0])
            for px, py in points[1:]:
                star.lineTo(px, py)
            star.closeSubpath()
            painter.drawPath(star)

    @staticmethod
    def _flag_ring_color(driver: Any, colors: dict) -> QColor | None:
        """Cor do anel de bandeira do carro, ou None sem bandeira.

        Amarela: mUnderYellow ou mFlag 1/2 (mesma leitura do widget
        de Flags). Azul: mFlag 6. Carro no pit/garagem não ganha anel.
        """
        if bool(getattr(driver, "in_pits", False)) or bool(
            getattr(driver, "in_garage", False)
        ):
            return None
        flag = int(getattr(driver, "flag", 0) or 0)
        if bool(getattr(driver, "under_yellow", False)) or flag in {1, 2}:
            return QColor(colors.get("vehicle_yellow", "#FFD21F"))
        if flag == 6:
            return QColor(colors.get("vehicle_blue", "#1E88E5"))
        return None

    def _vehicle_color(
        self,
        driver: Any,
        player: Any | None,
    ) -> QColor:
        """Preenchimento do marcador: sempre a cor da categoria.

        Pit, lider, diferenca de volta e bandeira nao recolorem a
        bolinha nem desenham pontinhos ao lado dela; carros da
        mesma categoria tem sempre a
        mesma cor, igual ao standings.
        """
        return QColor(
            marker_colors(
                self._driver_class_name(driver),
                self.config,
            ).fill
        )

    def _class_color(
        self,
        class_name: str,
    ) -> QColor:
        """Cor da categoria, identica a do standings (canonical_class).

        Categoria desconhecida usa a cor padrao unica do catalogo,
        nao um matiz sorteado por nome: mesma categoria, mesma cor.
        """
        cache_key = class_name.strip().casefold()
        cached = self._class_color_cache.get(cache_key)
        if cached is not None:
            return QColor(cached)
        _category, _display, default_color = canonical_class(
            class_name, self.config
        )
        color = QColor(default_color)
        self._class_color_cache[cache_key] = color
        return QColor(color)

    def _filter_drivers(
        self,
        drivers: list[Any],
        player: Any | None,
    ) -> list[Any]:
        same_class_only = config_bool(self.config.get(
                "show_only_same_class",
                False,
            ), False)
        maximum_lap_difference = max(
            0,
            int(
                self.config.get(
                    "maximum_visible_lap_difference",
                    99,
                )
            ),
        )
        result: list[Any] = []
        hide_inactive = hide_garage_dnf_cars(self.config)

        for driver in drivers:
            if hide_inactive and garage_dnf_state(driver):
                # Configurado para ignorar: bolinha de garagem/DNF
                # nao aparece no mapa.
                continue
            if same_class_only and player is not None:
                if self._class_marker_category(
                    self._driver_class_name(driver)
                ) != self._class_marker_category(
                    self._driver_class_name(player)
                ):
                    continue

            if (
                player is not None
                and maximum_lap_difference < 99
            ):
                lap_difference = abs(
                    int(
                        getattr(
                            driver,
                            "laps",
                            0,
                        )
                        or 0
                    )
                    - int(
                        getattr(
                            player,
                            "laps",
                            0,
                        )
                        or 0
                    )
                )

                if lap_difference > maximum_lap_difference:
                    continue

            result.append(driver)

        return result

    def _projection(
        self,
        points: list[MapPoint],
        rect: QRectF,
    ) -> MapProjection:
        angle = math.radians(
            float(
                self.config.get(
                    "display_orientation",
                    0.0,
                )
            )
            % 360.0
        )
        cosine = math.cos(angle)
        sine = math.sin(angle)
        # Passada unica pelos pontos para os limites rotacionados
        # (sem materializar a lista de todos os pontos rotacionados).
        min_x = min_y = math.inf
        max_x = max_y = -math.inf
        for point in points:
            rotated_x = cosine * point.world_x - sine * point.world_y
            rotated_y = sine * point.world_x + cosine * point.world_y
            min_x = min(min_x, rotated_x)
            max_x = max(max_x, rotated_x)
            min_y = min(min_y, rotated_y)
            max_y = max(max_y, rotated_y)
        width = max(1.0, max_x - min_x)
        height = max(1.0, max_y - min_y)
        scale = min(
            rect.width() / width,
            rect.height() / height,
        )
        center_x = (min_x + max_x) / 2.0
        center_y = (min_y + max_y) / 2.0
        flip_vertical = config_bool(self.config.get(
                "flip_vertical",
                True,
            ), True)

        def project(
            world_x: float,
            world_y: float,
        ) -> QPointF:
            rotated_x = (
                cosine * world_x
                - sine * world_y
            )
            rotated_y = (
                sine * world_x
                + cosine * world_y
            )
            screen_x = (
                rect.center().x()
                + (
                    rotated_x - center_x
                )
                * scale
            )
            screen_y = (
                rect.center().y()
                + (
                    (-1.0 if flip_vertical else 1.0)
                    * (
                        rotated_y - center_y
                    )
                    * scale
                )
            )
            return QPointF(
                screen_x,
                screen_y,
            )

        return MapProjection(
            project=project,
            scale=scale,
            world_center_x=center_x,
            world_center_y=center_y,
        )

    def _nearest_point_index(
        self,
        points: list[MapPoint],
        distance_m: float,
    ) -> int:
        # Busca binaria sobre as distancias cacheadas; antes era
        # varredura linear O(N) por linha de setor a cada quadro.
        if not points:
            return 0
        cache_key = id(points)
        if cache_key != self._track_distance_cache_key:
            self._track_distance_cache_key = cache_key
            self._track_distances_cache = [
                point.distance_m for point in points
            ]
        return nearest_index_by_distance(
            self._track_distances_cache, distance_m
        )

    def _preview_map(self) -> TrackMapData:
        if self._preview_map_data is None:
            self._preview_map_data = self.builder.preview()
        return self._preview_map_data

    def _preview_drivers(
        self,
    ) -> list[Any]:
        if self._preview_driver_cache is not None:
            return self._preview_driver_cache

        data = self._preview_map()
        indexes = [
            8,
            34,
            71,
            104,
            143,
            188,
            220,
        ]
        classes = [
            "HYPERCAR",
            "LMGT3",
            "HYPERCAR",
            "LMP2",
            "LMGT3",
            "LMP2",
            "HYPERCAR",
        ]
        drivers: list[Any] = []

        for index, point_index in enumerate(
            indexes,
        ):
            point = data.points[
                point_index
            ]
            drivers.append(
                SimpleNamespace(
                    world_x=point.world_x,
                    world_z=-point.world_y,
                    lap_distance_m=point.distance_m,
                    vehicle_class=classes[index],
                    position=index + 1,
                    position_in_class=(
                        1
                        + sum(
                            1
                            for previous
                            in classes[:index]
                            if previous
                            == classes[index]
                        )
                    ),
                    laps=8,
                    is_player=index == 3,
                    in_pits=False,
                    # Preview mostra a bolinha cinza de garagem.
                    in_garage=index == 5,
                    finish_status=0,
                    finish_status_name="",
                    under_yellow=index == 1,
                    flag=2 if index == 1 else 0,
                )
            )

        self._preview_driver_cache = drivers
        return drivers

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
            self._resize_start_size = (
                max(
                    self.width(),
                    self.height(),
                )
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
            size = max(
                self.minimumWidth(),
                self._resize_start_size
                + max(
                    delta.x(),
                    delta.y(),
                ),
            )

            if config_bool(self.config.get(
                    "lock_aspect_ratio",
                    True,
                ), True):
                self.resize(
                    size,
                    size,
                )
            else:
                self.resize(
                    max(
                        self.minimumWidth(),
                        self.width()
                        + delta.x(),
                    ),
                    max(
                        self.minimumHeight(),
                        self.height()
                        + delta.y(),
                    ),
                )
                self._resize_start_global = (
                    event.globalPosition().toPoint()
                )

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
            self._emit_geometry()
            event.accept()
        else:
            event.ignore()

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
            self.width() - size - 4,
            self.height() - size - 4,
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
                self.x() - rect.left()
            )
            / rect.width(),
            (
                self.y() - rect.top()
            )
            / rect.height(),
            self.width()
            / rect.width(),
            self.height()
            / rect.height(),
        )
