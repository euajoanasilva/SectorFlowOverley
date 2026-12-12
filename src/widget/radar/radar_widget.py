from __future__ import annotations

import math
from typing import Any

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QMouseEvent, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from src.widget.base.style import (
    draw_panel,
    legible_panel_opacity,
    resolve_tokens,
)
from src.widget.base.classes import canonical_class
from src.widget.base.config_defaults import config_bool
from src.widget.base.text_fit import (
    proportional_content_rect,
    proportional_resize_size,
)


class RadarWidget(QWidget):
    """Radar de proximidade. REST do LMU primeiro, Shared Memory como fallback."""

    geometry_changed = Signal(str, float, float, float, float)
    selected = Signal(str)

    def __init__(self, widget_id: str, config: dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self.widget_id = widget_id
        self.config = config
        self.session: Any = None
        self.targets: list[tuple[Any, float, float, str]] = []
        self._radar_samples: dict[int, tuple[float, float, float]] = {}
        self.edit_mode = False
        self._dragging = self._resizing = False
        self._drag_offset = QPoint()
        self._resize_start_global = QPoint()
        self._resize_start_size = self.size()
        self.setWindowTitle("Sector Flow Drive - Radar")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self.setMinimumSize(110, 110)
        self.update_config(config)

    def update_config(self, config: dict[str, Any]) -> None:
        self.config = config
        self.setWindowOpacity(max(.1, min(1.0, float(config.get("opacity", 1.0)))))
        self.update()

    def update_from_session(self, session: Any) -> None:
        self.session = session
        drivers = list(getattr(session, "drivers", []) or [])
        player = next((d for d in drivers if bool(getattr(d, "is_player", False))), None)
        targets: list[tuple[Any, float, float, str]] = []
        if player is not None:
            track_length = float(getattr(session, "track_length_m", 0.0) or 0.0)
            for driver in drivers:
                if driver is player or bool(getattr(driver, "in_garage", False)):
                    continue
                reference_time = float(getattr(player, "radar_elapsed_time_s", 0.0) or 0.0)
                x, y, source = self._relative_position(player, driver, track_length, reference_time)
                if source == "INVALID":
                    continue
                if abs(x) <= self._side_range and -self._ahead_range <= y <= self._behind_range:
                    targets.append((driver, x, y, source))
        self.targets = targets
        # Amostras de carros que saíram da sessão não ficam para
        # sempre: sem poda, o dicionário só cresce entre sessões.
        live_slots = {
            int(getattr(driver, "slot_id", 0) or 0)
            for driver in drivers
            if getattr(driver, "slot_id", None) is not None
        }
        if live_slots:
            self._radar_samples = {
                slot: sample
                for slot, sample in self._radar_samples.items()
                if slot in live_slots
            }
        if config_bool(self.config.get("auto_hide_when_clear", True), True) and not self.edit_mode:
            self.setVisible(bool(targets))
        elif not self.isVisible():
            self.show()
        self.update()

    def _relative_position(
        self, player: Any, driver: Any, track_length: float, reference_time: float = 0.0
    ) -> tuple[float, float, str]:
        if (
            bool(getattr(player, "radar_position_valid", False))
            and bool(getattr(driver, "radar_position_valid", False))
        ):
            player_x = float(getattr(player, "radar_longitudinal_m", 0.0) or 0.0)
            player_y = float(getattr(player, "radar_lateral_m", 0.0) or 0.0)
            other_x, other_y = self._interpolated_radar_position(driver, reference_time)
            delta_x, delta_y = other_x-player_x, other_y-player_y
            yaw = float(getattr(player, "radar_orientation_yaw_rad", 0.0) or 0.0) - math.pi
            cos_yaw, sin_yaw = math.cos(yaw), math.sin(yaw)
            rotated_x = cos_yaw*delta_x - sin_yaw*delta_y
            rotated_y = cos_yaw*delta_y + sin_yaw*delta_x
            return rotated_x, rotated_y, "MEM"
        # O radar precisa da posição relativa no referencial do jogador, como
        # no TinyPedal. A projeção lapDistance/pathLateral é fallback pois
        # achata a pista e não acompanha a geometria das curvas.
        if (
            bool(getattr(player, "api_spatial_position", False))
            and bool(getattr(driver, "api_spatial_position", False))
            and bool(getattr(player, "api_lateral_position", False))
            and bool(getattr(driver, "api_lateral_position", False))
            and track_length > 100.0
        ):
            delta = float(getattr(driver, "lap_distance_m", 0.0)) - float(getattr(player, "lap_distance_m", 0.0))
            delta = (delta + track_length * .5) % track_length - track_length * .5
            x = float(getattr(driver, "path_lateral_m", 0.0)) - float(getattr(player, "path_lateral_m", 0.0))
            return x, -delta, "API"
        return 0.0, 0.0, "INVALID"

    def _interpolated_radar_position(self, driver: Any, reference_time: float) -> tuple[float, float]:
        """Interpola o último ponto dos carros como o módulo do TinyPedal."""
        x = float(getattr(driver, "radar_longitudinal_m", 0.0) or 0.0)
        y = float(getattr(driver, "radar_lateral_m", 0.0) or 0.0)
        sample_time = float(getattr(driver, "radar_elapsed_time_s", 0.0) or 0.0)
        slot_value = getattr(driver, "slot_id", None)
        slot_id = int(slot_value) if slot_value is not None else id(driver)
        previous = self._radar_samples.get(slot_id)
        if previous is not None:
            previous_time, previous_x, previous_y = previous
            sample_delta = sample_time-previous_time
            reference_delta = reference_time-sample_time
            if 0 < sample_delta <= 1.0 and 0 < reference_delta <= 1.0:
                # Extrapola no máximo um intervalo de amostra: amostra
                # velha (pausa/troca de sessão) não joga o carro longe.
                factor = min(1.0, reference_delta/sample_delta)
                x += (x-previous_x)*factor
                y += (y-previous_y)*factor
        self._radar_samples[slot_id] = (
            sample_time,
            float(getattr(driver, "radar_longitudinal_m", 0.0) or 0.0),
            float(getattr(driver, "radar_lateral_m", 0.0) or 0.0),
        )
        return x, y

    @property
    def _radius_m(self) -> float:
        return max(5.0, float(self.config.get("radar_radius_m", 15.0)))

    @property
    def _side_range(self) -> float:
        return self._radius_m

    @property
    def _ahead_range(self) -> float:
        return self._radius_m

    @property
    def _behind_range(self) -> float:
        return self._radius_m

    def apply_normalized_geometry(self, screen) -> None:
        pos, size = self.config.get("position", {}), self.config.get("size", {})
        # Radar e circular: largura salva manda e o tamanho deriva
        # quadrado, sem painel esticado num eixo so.
        side = screen.width() * float(size.get("width", .12))
        side = max(110.0, min(side, screen.width(), screen.height()))
        w = h = int(side)
        from src.widget.base.text_fit import clamp_geometry
        x, y, w, h = clamp_geometry(
            screen.x()+int(screen.width()*float(pos.get("x", .72))),
            screen.y()+int(screen.height()*float(pos.get("y", .39))),
            w, h, screen)
        self.setGeometry(x, y, w, h)

    def set_edit_mode(self, enabled: bool) -> None:
        self.edit_mode = bool(enabled)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not enabled)
        if enabled:
            self.show()
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        colors = self.config.get("colors", {})
        tokens = resolve_tokens(self.config)
        _cx, _cy, _cw, _ch, _s = proportional_content_rect(
            self.width(), self.height(), 240.0, 240.0)
        area = QRectF(_cx + 2, _cy + 2, _cw - 4, _ch - 4)
        if config_bool(self.config.get("show_background", False), False):
            # Moldura padrao da base, com piso de opacidade: fundo ligado
            # nao lava sobre asfalto claro. Desligado continua desligado
            # e os halos abaixo garantem a leitura.
            draw_panel(
                p,
                area,
                tokens,
                fill=colors.get("background", tokens.background),
                opacity=legible_panel_opacity(
                    self.config.get("background_opacity", 0.92)
                ),
                scale=max(0.5, min(area.width(), area.height()) / 240.0),
            )
        cx, cy = area.center().x(), area.center().y()
        meters = max(self._side_range, self._ahead_range, self._behind_range)
        scale = min(area.width(), area.height()) * .46 / meters

        if config_bool(self.config.get("show_marks", True), True):
            p.setBrush(Qt.BrushStyle.NoBrush)
            # Halo escuro sob os circulos: a cor configurada (cinza
            # semitransparente no padrao) nao some sobre fundo claro.
            for pen in (
                QPen(QColor(0, 0, 0, 170), 3, Qt.PenStyle.DashLine),
                QPen(QColor(colors.get("marks", "#AAB5C5")), 1.4, Qt.PenStyle.DashLine),
            ):
                p.setPen(pen)
                for ratio in (.33, .66, 1.0):
                    radius = min(area.width(), area.height()) * .46 * ratio
                    p.drawEllipse(QRectF(cx-radius, cy-radius, radius*2, radius*2))

        # O TinyPedal limita o radar à área circular; evita carros surgindo
        # nos cantos do widget fora do alcance visual.
        clip_radius = min(area.width(), area.height()) * .46
        clip = QPainterPath()
        clip.addEllipse(QRectF(cx-clip_radius, cy-clip_radius, clip_radius*2, clip_radius*2))
        p.setClipPath(clip)

        car_w = max(7.0, float(self.config.get("vehicle_width_m", 2.0))*scale)
        car_h = max(13.0, float(self.config.get("vehicle_length_m", 5.0))*scale)
        outline_w = max(1.0, min(area.width(), area.height())*.008)
        # Halo escuro atras de cada carro: cores de estado/classe
        # intactas, separadas de qualquer fundo.
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 190))
        halo = max(1.5, outline_w * 1.6)
        p.drawRoundedRect(
            QRectF(cx-car_w/2-halo, cy-car_h/2-halo, car_w+2*halo, car_h+2*halo),
            4, 4,
        )
        # Jogador: preenchimento configurado com anel na cor da
        # própria classe (a mesma do Standings) e triângulo de direção
        # em contraste, para não confundir com carro da mesma classe.
        player_driver = next(
            (
                d
                for d in getattr(self.session, "drivers", []) or []
                if bool(getattr(d, "is_player", False))
            ),
            None,
        )
        if player_driver is not None and self._use_class_colors():
            ring_w = max(1.6, outline_w * 1.8)
            p.setPen(QPen(self._class_color(player_driver), ring_w))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(
                QRectF(
                    cx-car_w/2-ring_w,
                    cy-car_h/2-ring_w,
                    car_w+2*ring_w,
                    car_h+2*ring_w,
                ),
                4, 4,
            )
        p.setPen(QPen(QColor(colors.get("vehicle_outline", "#050505")), outline_w))
        p.setBrush(QColor(colors.get("player", "#FFFFFF")))
        p.drawRoundedRect(QRectF(cx-car_w/2, cy-car_h/2, car_w, car_h), 3, 3)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(16, 21, 29, 235))
        p.drawPolygon(QPolygonF((
            QPointF(cx-car_w*.28, cy-car_h*.22),
            QPointF(cx, cy-car_h*.48),
            QPointF(cx+car_w*.28, cy-car_h*.22),
        )))

        vehicle_width = float(self.config.get("vehicle_width_m", 2.0))
        vehicle_length = float(self.config.get("vehicle_length_m", 5.0))
        overlap_min_x = vehicle_width * .9
        # As distancias do editor (nearby/critical_side_distance_m) nao
        # eram lidas: o indicador usava multiplicadores internos fora
        # do editor. Agora valem as distancias configuradas; os
        # multiplicadores antigos so entram se a chave faltar.
        if "nearby_side_distance_m" in self.config:
            overlap_max_x = max(overlap_min_x, float(self.config["nearby_side_distance_m"]))
        else:
            overlap_max_x = vehicle_width * (float(self.config.get("overlap_nearby_range_multiplier", 5.0)) + .9)
        if "critical_side_distance_m" in self.config:
            overlap_critical_x = max(overlap_min_x, float(self.config["critical_side_distance_m"]))
        else:
            overlap_critical_x = vehicle_width * (float(self.config.get("overlap_critical_range_multiplier", 1.0)) + .9)
        nearest_left, nearest_right = -overlap_max_x, overlap_max_x
        for driver, x, y, _source in self.targets:
            px, py = cx + x*scale, cy + y*scale
            if abs(y) < vehicle_length * 1.2 and abs(x) < overlap_max_x:
                if -overlap_min_x > x > nearest_left:
                    nearest_left = x
                if overlap_min_x < x < nearest_right:
                    nearest_right = x
            color = self._target_color(driver, colors)
            # Carro lado a lado dentro da distância crítica ganha anel
            # vermelho próprio, além do indicador lateral: é o carro
            # que exige reação imediata.
            critical_side = (
                abs(y) < vehicle_length * 1.2
                and overlap_min_x < abs(x) <= overlap_critical_x
            )
            p.save()
            p.translate(px, py)
            p.rotate(-float(getattr(driver, "relative_orientation_rad", 0.0) or 0.0) * 180.0 / math.pi)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 190))
            p.drawRoundedRect(
                QRectF(-car_w/2-halo, -car_h/2-halo, car_w+2*halo, car_h+2*halo),
                4, 4,
            )
            if critical_side:
                ring_w = max(1.8, outline_w * 2.0)
                p.setPen(QPen(QColor(colors.get("critical", "#FF3B45")), ring_w))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(
                    QRectF(
                        -car_w/2-halo-ring_w,
                        -car_h/2-halo-ring_w,
                        car_w+2*(halo+ring_w),
                        car_h+2*(halo+ring_w),
                    ),
                    5, 5,
                )
            # Contorno = estado (líder/pit/amarela/volta), preenchimento
            # = classe. Sem cores de classe, volta o desenho antigo.
            state_color = self._state_color(driver, colors)
            if self._use_class_colors() and state_color is not None:
                p.setPen(QPen(state_color, max(1.6, outline_w * 1.8)))
            else:
                p.setPen(QPen(QColor(colors.get("vehicle_outline", "#050505")), outline_w))
            p.setBrush(color)
            p.drawRoundedRect(QRectF(-car_w/2, -car_h/2, car_w, car_h), 3, 3)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 230))
            p.drawPolygon(QPolygonF((
                QPointF(-car_w*.28, -car_h*.22),
                QPointF(0, -car_h*.48),
                QPointF(car_w*.28, -car_h*.22),
            )))
            p.restore()

        self._draw_overlap_indicator(
            p, area, nearest_left, nearest_right, overlap_min_x,
            overlap_max_x, overlap_critical_x, scale, vehicle_width, colors,
        )

        if self.edit_mode:
            p.setClipping(False)
            p.setPen(QPen(QColor(colors.get("edit_border", tokens.accent)), 2, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush); p.drawRect(area.adjusted(-1,-1,1,1))
            handle = max(10, int(min(area.width(), area.height())*.08))
            p.fillRect(QRectF(area.right()-handle, area.bottom()-handle, handle, handle), QColor(colors.get("edit_border", tokens.accent)))

    def _draw_overlap_indicator(
        self, p: QPainter, area: QRectF, nearest_left: float, nearest_right: float,
        min_range_x: float, max_range_x: float, critical_range_x: float,
        scale: float, vehicle_width: float, colors: dict,
    ) -> None:
        """Indicador de sobreposição alinhado à posição do carro, como no TinyPedal."""
        width = max(1.0, vehicle_width * float(self.config.get("indicator_size_multiplier", 8.0)) * scale)
        edge = max((width-3.0)/width, .001)
        offset = vehicle_width * scale * .5
        center_x = area.center().x()
        for x, left in ((nearest_left, True), (nearest_right, False)):
            distance = abs(x)
            if distance >= max_range_x or distance <= min_range_x:
                continue
            intensity = max(0.0, min(1.0, 1.0-(distance-min_range_x)/(max_range_x-min_range_x)))
            critical = distance <= critical_range_x
            color = QColor(colors.get("critical" if critical else "nearby", "#FF2638" if critical else "#FFC400"))
            color.setAlphaF(color.alphaF()*intensity)
            gradient = QLinearGradient(0, 0, width, 0)
            if left:
                gradient.setColorAt(0.0, QColor(0, 0, 0, 0))
                gradient.setColorAt(edge, color)
                gradient.setColorAt(1.0, QColor(0, 0, 0, 0))
                x_pos = center_x + x*scale - width + offset
            else:
                gradient.setColorAt(0.0, QColor(0, 0, 0, 0))
                gradient.setColorAt(1.0-edge, color)
                gradient.setColorAt(1.0, QColor(0, 0, 0, 0))
                x_pos = center_x + x*scale - offset
            p.fillRect(QRectF(x_pos, area.top(), width, area.height()), gradient)

    def _use_class_colors(self) -> bool:
        return config_bool(
            self.config.get("use_class_colors", True), True
        )

    def _class_color(self, driver: Any) -> QColor:
        """Cor da classe do carro, a mesma do Standings/mapa."""
        label = " ".join(
            str(getattr(driver, name, "") or "")
            for name in ("vehicle_class", "vehicle_name")
        ).strip()
        _key, _display, color = canonical_class(label, self.config)
        return QColor(color)

    @staticmethod
    def _state_key(driver: Any) -> str:
        if int(getattr(driver, "position", 0) or 0) == 1:
            return "leader"
        if bool(getattr(driver, "in_pits", False)) or bool(
            getattr(driver, "pitting", False)
        ):
            return "in_pit"
        if bool(getattr(driver, "under_yellow", False)) or int(
            getattr(driver, "flag", 0) or 0
        ) in {1, 2}:
            return "yellow"
        if int(getattr(driver, "flag", 0) or 0) == 6:
            return "blue"
        if int(getattr(driver, "laps_behind_leader", 0) or 0) < 0:
            return "laps_ahead"
        if int(getattr(driver, "laps_behind_leader", 0) or 0) > 0:
            return "laps_behind"
        return "same_lap"

    def _state_color(self, driver: Any, colors: dict) -> QColor | None:
        """Cor do anel de estado; mesma volta não ganha anel."""
        key = self._state_key(driver)
        if key == "same_lap":
            return None
        defaults = {
            "leader": "#F5C451",
            "in_pit": "#9AA5B1",
            "yellow": "#FFD21F",
            "blue": "#1E88E5",
            "laps_ahead": "#FF44CC",
            "laps_behind": "#00AAFF",
        }
        return QColor(colors.get(key, defaults[key]))

    def _target_color(self, driver: Any, colors: dict) -> QColor:
        # Preenchimento na cor da classe (alinhado ao Standings); o
        # estado vai no anel. Desligado no editor, o preenchimento
        # volta a ser a cor de estado de antes.
        if self._use_class_colors():
            return self._class_color(driver)
        key = self._state_key(driver)
        return QColor(colors.get(key, "#23A8FF"))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self.edit_mode and event.button() == Qt.MouseButton.LeftButton:
            self.selected.emit(self.widget_id)
            handle = max(12, int(min(self.width(), self.height())*.12))
            if event.position().x() >= self.width()-handle and event.position().y() >= self.height()-handle:
                self._resizing = True; self._resize_start_global = event.globalPosition().toPoint(); self._resize_start_size = self.size()
            else:
                self._dragging = True; self._drag_offset = event.globalPosition().toPoint()-self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._resizing:
            delta = event.globalPosition().toPoint()-self._resize_start_global
            screen = self.screen().geometry() if self.screen() else None
            width, height = proportional_resize_size(
                self._resize_start_size.width(),
                self._resize_start_size.height(),
                delta.x(), delta.y(), 240.0, 240.0,
                minimum_scale=110.0/240.0,
                maximum_width=screen.width() if screen else 0,
                maximum_height=screen.height() if screen else 0,
            )
            self.resize(width, height); self.update()
        elif self._dragging:
            self.move(event.globalPosition().toPoint()-self._drag_offset)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if (self._dragging or self._resizing) and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = self._resizing = False
            screen = self.screen().geometry()
            self.geometry_changed.emit(self.widget_id, (self.x()-screen.x())/screen.width(), (self.y()-screen.y())/screen.height(), self.width()/screen.width(), self.height()/screen.height())
