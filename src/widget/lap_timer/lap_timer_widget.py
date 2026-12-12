from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import QWidget

from src.widget.base.style import (
    BADGE_RADIUS,
    apply_tabular_numbers,
    draw_panel,
    draw_text_legible,
    opaque_enough,
    resolve_tokens,
)

from .lap_timer_tracker import (
    LapTimerData,
    LapTimerTracker,
    estimated_total_laps_text,
)
from src.widget.base.config_defaults import config_bool
from src.widget.base.text_fit import (
    clamp_geometry,
    fitted_font,
    header_layout,
    measure_text_width,
    proportional_content_rect,
    proportional_resize_size,
    row_height_for,
)


def format_lap(seconds: float, decimals: int = 3) -> str:
    if seconds <= 0.0:
        return "--:--.---" if decimals == 3 else "--:--.--"
    minutes = int(seconds // 60.0)
    rest = seconds - minutes * 60.0
    width = 3 + decimals
    return f"{minutes}:{rest:0{width}.{decimals}f}"


class LapTimerWidget(QWidget):
    geometry_changed = Signal(str, float, float, float, float)
    selected = Signal(str)

    def __init__(self, widget_id: str, config: dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self.widget_id = widget_id
        self.config = config
        self.tracker = LapTimerTracker()
        self.data = LapTimerData()
        self.edit_mode = False
        self._dragging = self._resizing = False
        self._drag_offset = QPoint()
        self._start_global = QPoint()
        self._start_size = self.size()
        self.setWindowTitle("Sector Flow Overlay - Lap Timer")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self._geometry_applied = False
        self.setMinimumSize(170, 120)
        # Timer exclusivamente visual. Dados e estimativas continuam no loop
        # central; aqui apenas interpolamos os milissegundos do cronometro.
        self._paint_timer = QTimer(self)
        self._paint_timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._paint_timer.setInterval(16)
        self._paint_timer.timeout.connect(self._smooth_repaint)
        self._paint_timer.start()
        self.update_config(config)

    def _smooth_repaint(self) -> None:
        if self.isVisible() and self.tracker._running:
            self.update()

    def update_from_session(self, session: Any) -> None:
        self.data = self.tracker.update(session)
        self.update()

    def update_config(self, config: dict[str, Any]) -> None:
        self.config = config
        # A configuracao inicial usava #RRGGBBAA, mas QColor interpreta oito
        # digitos como #AARRGGBB. Isso fazia E8 virar azul e 0A/15 virarem um
        # alfa quase invisivel. Migra somente os dois valores antigos exatos.
        colors = self.config.setdefault("colors", {})
        if str(colors.get("background", "")).upper() == "#0A0F17E8":
            colors["background"] = "#090D12"
        if str(colors.get("panel", "")).upper() == "#151B26E8":
            colors["panel"] = "#12171D"
        # Sem mutar a config: forcar 0.98 -> 1.0 fazia o widget divergir
        # do valor salvo/editado (a migracao de opacidade antiga ja
        # acontece no overlay_manager).
        self.setWindowOpacity(max(0.10, min(1.0, float(config.get("opacity", 1.0)))))
        row_keys = (
            ("show_current", True), ("show_last", True),
            ("show_best", True), ("show_predicted", True),
            ("show_theoretical", False), ("show_laps", True),
            ("show_remaining", False),
        )
        enabled_rows = sum(
            1 for key, default in row_keys
            if config_bool(config.get(key, default), default)
        )
        self._enabled_rows = max(1, enabled_rows)
        design_w, design_h = self._design_size()
        # Minimo proporcional ao desenho (escala 0.5): minimo fixo
        # antigo impedia encolher sem deformar.
        self.setMinimumSize(round(design_w * 0.5), round(design_h * 0.5))
        if self._geometry_applied and self.width() > 0:
            # Ligar/desligar linha muda a altura do desenho: a altura
            # acompanha a largura atual na mesma escala, sem espremer
            # as linhas restantes nem deixar caixa vazia.
            scale = self.width() / design_w
            self.resize(self.width(), max(
                self.minimumHeight(), round(design_h * scale)))
        self.update()

    def _design_size(self) -> tuple[float, float]:
        rows = getattr(self, "_enabled_rows", 5)
        return 340.0, 52.0 + 44.0 * rows

    def apply_normalized_geometry(self, screen) -> None:
        pos, size = self.config.get("position", {}), self.config.get("size", {})
        design_w, design_h = self._design_size()
        # A largura salva manda na escala e a altura deriva da
        # proporcao do desenho: geometria salva esticada num eixo so
        # (ou de monitor com outra proporcao) nao deforma o conteudo.
        scale = screen.width() * float(size.get("width", 0.18)) / design_w
        scale = max(0.5, min(scale, screen.width() / design_w,
                             screen.height() / design_h))
        self._geometry_applied = True
        self.setGeometry(*clamp_geometry(
            screen.x() + screen.width() * float(pos.get("x", 0.70)),
            screen.y() + screen.height() * float(pos.get("y", 0.48)),
            design_w * scale,
            design_h * scale,
            screen.x(), screen.y(), screen.width(), screen.height(),
            minimum_width=self.minimumWidth(),
            minimum_height=self.minimumHeight(),
        ))

    def set_edit_mode(self, enabled: bool) -> None:
        self.edit_mode = enabled
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not enabled)
        self.update()

    def closeEvent(self, event) -> None:
        self._paint_timer.stop()
        event.accept()

    def _rows(self) -> list[tuple[str, str, str]]:
        c = self.config
        d = self.data
        decimals = int(c.get("decimals", 3))
        rows: list[tuple[str, str, str]] = []
        current = self.tracker.current_lap_time()
        if config_bool(c.get("show_current", True), True):
            rows.append(("VOLTA ATUAL", format_lap(current, decimals), "invalid" if d.current_invalid else "current"))
        if config_bool(c.get("show_last", True), True):
            label = "ULTIMA  INV" if d.last_invalid and d.last_lap_s > 0 else "ULTIMA"
            rows.append((label, format_lap(d.last_lap_s, decimals), "invalid" if d.last_invalid else "text"))
        if config_bool(c.get("show_best", True), True):
            rows.append(("MELHOR", format_lap(d.best_lap_s, decimals), "best"))
        if config_bool(c.get("show_predicted", True), True):
            rows.append(("PREVISTA", format_lap(d.predicted_lap_s, decimals), "predicted"))
        if config_bool(c.get("show_theoretical", False), False):
            rows.append(("TEORICA", format_lap(d.theoretical_lap_s, decimals), "theoretical"))
        if config_bool(c.get("show_laps", True), True):
            total = estimated_total_laps_text(d.estimated_total_laps)
            rows.append(("VOLTAS", f"{d.current_lap} / {total}", "text"))
        if config_bool(c.get("show_remaining", False), False):
            value = "--" if d.remaining_laps is None else f"~{d.remaining_laps:.1f}"
            rows.append(("RESTANTES", value, "text"))
        return rows

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        colors = self.config.get("colors", {})
        tokens = resolve_tokens(self.config)
        outer = QRectF(1, 1, self.width() - 2, self.height() - 2)
        if config_bool(self.config.get("background_enabled", True), True):
            # Moldura da base com piso de opacidade: fundo ligado legível
            # sobre qualquer fundo do jogo. Desligado = respeitado, e o
            # texto se garante pelo contorno (draw_text_legible).
            draw_panel(
                p, outer, tokens,
                fill=opaque_enough(str(colors.get("background", tokens.background))).name(QColor.NameFormat.HexArgb),
                opacity=1.0,
                radius=float(self.config.get("border_radius", tokens.border_radius)) * proportional_content_rect(self.width(), self.height(), *self._design_size())[4],
            )

        # Escala uniforme do conteudo: esticar um eixo so nao deforma
        # fonte/linhas; o excedente vira margem simetrica.
        design_w, design_h = self._design_size()
        cx, cy, cw, ch, scale = proportional_content_rect(
            self.width(), self.height(), design_w, design_h)
        margin = 12.0 * scale
        area = QRectF(cx + margin, cy + margin,
                      cw - 2 * margin, ch - 2 * margin)
        font = p.font()
        font.setFamily(str(self.config.get("font_name", tokens.font_family)))
        apply_tabular_numbers(font)
        title_h = max(20, int(area.height() * 0.13))
        position_parts = []
        d = self.data
        if config_bool(self.config.get("show_position", True), True) and d.position:
            position_parts.append(f"P {d.position}/{d.field_count}")
        if config_bool(self.config.get("show_class_position", True), True) and d.class_position:
            position_parts.append(f"C {d.class_position}/{d.class_count}")
        position_text = "   ".join(position_parts)
        # Cabecalho medido no texto/fonte reais e repartido
        # proporcionalmente, com fator comum de encolhimento: as
        # fracoes fixas 0.58/0.58 se sobrepunham e fonte diferente
        # (familia/tamanho/negrito) cortava titulo ou posicoes.
        title_size = max(1, int(title_h * float(self.config.get("title_font_scale", 0.52))))
        position_size = max(1, int(title_h * float(self.config.get("position_font_scale", 0.40))))
        font.setBold(config_bool(self.config.get("title_bold", True), True))
        font.setPixelSize(title_size)
        title_need = measure_text_width(font, "LAP TIMER")
        font.setBold(config_bool(self.config.get("position_bold", True), True))
        font.setPixelSize(position_size)
        # Modelo maximo P 88/88   C 88/88: nao oscila nem corta ao
        # crescer o grid.
        position_need = (
            measure_text_width(font, "P 88/88   C 88/88")
            if position_text else 0.0
        )
        header_gap = 8.0 * scale
        needs = [title_need] + ([position_need] if position_text else [])
        widths, factor = header_layout(
            needs, area.width(), gap=header_gap if position_text else 0.0
        )
        font.setBold(config_bool(self.config.get("title_bold", True), True))
        font.setPixelSize(max(1, round(title_size * factor)))
        p.setFont(fitted_font(font, "LAP TIMER", widths[0], title_h))
        p.setPen(QColor(colors.get("title", "#F4F6F8")))
        draw_text_legible(p, QRectF(area.left(), area.top(), widths[0], title_h), Qt.AlignmentFlag.AlignVCenter, "LAP TIMER")
        if position_text:
            font.setBold(config_bool(self.config.get("position_bold", True), True))
            font.setPixelSize(max(1, round(position_size * factor)))
            p.setFont(fitted_font(font, position_text, widths[1], title_h))
            p.setPen(QColor(colors.get("muted", "#A7B0BA")))
            draw_text_legible(p, QRectF(area.right() - widths[1], area.top(), widths[1], title_h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, position_text)
        accent_width = max(1.0, title_h * 0.07)
        p.setPen(QPen(QColor(0, 0, 0, 170), accent_width + 2.0))
        p.drawLine(area.left(), area.top() + title_h, area.right(), area.top() + title_h)
        p.setPen(QPen(QColor(colors.get("accent", tokens.accent)), accent_width))
        p.drawLine(area.left(), area.top() + title_h, area.right(), area.top() + title_h)

        rows = self._rows()
        gap = max(2.0 * scale, area.height() * 0.009) * float(self.config.get("row_gap_scale", 1.0))
        y = area.top() + title_h + gap
        row_h = row_height_for(area.bottom() - y, len(rows), gap)
        color_map = {
            "text": colors.get("text", "#F4F6F8"), "current": colors.get("current", "#FFFFFF"),
            "best": colors.get("best", "#8B4DFF"), "predicted": colors.get("predicted", "#43BDCA"),
            "theoretical": colors.get("theoretical", "#E49127"), "invalid": colors.get("invalid", "#FF5E6B"),
        }
        for label, value, role in rows:
            box = QRectF(area.left(), y, area.width(), row_h)
            if config_bool(self.config.get("row_backgrounds", True), True):
                current_row = role == "current"
                row_background = colors.get("panel", "#12171D")
                row_border = colors.get("panel_border", "#26303A")
                if current_row:
                    row_background = colors.get("current_background", "#B51B69")
                    row_border = colors.get("current_accent", "#FF54B8")
                p.setPen(QPen(QColor(row_border), 1))
                p.setBrush(opaque_enough(str(row_background)))
                row_radius = min(BADGE_RADIUS * scale, box.height() / 2.0)
                p.drawRoundedRect(box, row_radius, row_radius)
            # Rotulo/valor repartidos pela necessidade medida na
            # fonte real, com fator comum: fracao fixa cortava o
            # rotulo longo ou o tempo em fonte mais larga.
            pad = max(4.0 * scale, row_h * .18)
            label_size = max(1, int(row_h * float(self.config.get("label_font_scale", 0.28))))
            value_size = max(1, int(row_h * float(self.config.get("value_font_scale", 0.46))))
            font.setBold(config_bool(self.config.get("label_bold", False), False))
            font.setPixelSize(label_size)
            label_need = measure_text_width(font, label)
            font.setBold(config_bool(self.config.get("value_bold", True), True))
            font.setPixelSize(value_size)
            value_need = measure_text_width(font, "--:--.---")
            cell_widths, cell_factor = header_layout(
                [label_need, value_need],
                max(2.0, box.width() - 2 * pad), gap=6.0 * scale,
            )
            font.setBold(config_bool(self.config.get("label_bold", False), False))
            font.setPixelSize(max(1, round(label_size * cell_factor)))
            p.setFont(fitted_font(font, label, cell_widths[0], row_h))
            label_color = colors.get("text", "#F4F6F8") if role == "current" else colors.get("muted", "#A7B0BA")
            p.setPen(QColor(label_color))
            draw_text_legible(p, QRectF(box.left() + pad, box.top(), cell_widths[0], row_h), Qt.AlignmentFlag.AlignVCenter, label)
            font.setBold(config_bool(self.config.get("value_bold", True), True))
            font.setPixelSize(max(1, round(value_size * cell_factor)))
            p.setFont(fitted_font(font, value, cell_widths[1], row_h))
            p.setPen(QColor(color_map.get(role, color_map["text"])))
            draw_text_legible(p, QRectF(box.right() - pad - cell_widths[1], box.top(), cell_widths[1], row_h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, value)
            y += row_h + gap

        if self.edit_mode:
            p.setPen(QPen(QColor(colors.get("edit_border", tokens.accent)), 2, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(self.rect().adjusted(1, 1, -2, -2))
            handle = max(10.0, 14.0 * scale)
            p.fillRect(QRectF(self.width() - handle, self.height() - handle, handle, handle), QColor(colors.get("edit_border", tokens.accent)))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self.edit_mode and event.button() == Qt.MouseButton.LeftButton:
            self.selected.emit(self.widget_id)
            self._resizing = event.position().x() >= self.width() - 18 and event.position().y() >= self.height() - 18
            self._dragging = not self._resizing
            self._start_global = event.globalPosition().toPoint()
            self._start_size = self.size()
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._resizing:
            delta = event.globalPosition().toPoint() - self._start_global
            screen = self.screen().geometry() if self.screen() else None
            width, height = proportional_resize_size(
                self._start_size.width(), self._start_size.height(),
                delta.x(), delta.y(), *self._design_size(),
                maximum_width=screen.width() if screen else 0,
                maximum_height=screen.height() if screen else 0,
            )
            self.resize(width, height)
            self.update()
        elif self._dragging:
            self.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if (self._dragging or self._resizing) and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = self._resizing = False
            screen = self.screen().geometry()
            self.geometry_changed.emit(self.widget_id, (self.x() - screen.x()) / screen.width(), (self.y() - screen.y()) / screen.height(), self.width() / screen.width(), self.height() / screen.height())
