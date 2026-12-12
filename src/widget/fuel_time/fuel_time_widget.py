from __future__ import annotations
from decimal import Decimal, ROUND_CEILING
from typing import Any
from PySide6.QtCore import QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import QWidget
from src.widget.base.style import (
    BADGE_RADIUS,
    CLASS_STRIPE_WIDTH,
    apply_tabular_numbers,
    draw_panel,
    draw_text_legible,
    opaque_enough,
    resolve_tokens,
)
from .fuel_time_tracker import FuelTimeData, FuelTimeTracker
from src.i18n import tr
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

class FuelTimeWidget(QWidget):
    geometry_changed=Signal(str,float,float,float,float); selected=Signal(str)
    def __init__(self, widget_id:str, config:dict[str,Any], parent=None)->None:
        super().__init__(parent); self.widget_id=widget_id; self.config=config; self.tracker=FuelTimeTracker(config); self.data=FuelTimeData(); self.edit_mode=False
        self._dragging=self._resizing=False; self._drag_offset=QPoint(); self._start_global=QPoint(); self._start_size=self.size()
        self.setWindowTitle("Sector Flow Drive - Fuel Time"); self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground,True); self.setMouseTracking(True); self._geometry_applied=False; self.setMinimumSize(280,100); self.update_config(config)
    def update_from_session(self,session:Any)->None: self.data=self.tracker.update(session); self.update()
    def update_config(self,config:dict[str,Any])->None:
        self.config=config; self.tracker.update_config(config); self.setWindowOpacity(max(.1,min(1.0,float(config.get("opacity",1.0)))))
        rows = 5 + (1 if config_bool(config.get("show_energy", True), True) else 0)
        self._row_count = rows
        design_w, design_h = self._design_size()
        # Minimo proporcional ao desenho (escala 0.5): o minimo fixo
        # antigo impedia encolher/esticar sem deformar as linhas.
        self.setMinimumSize(round(design_w * 0.5), round(design_h * 0.5))
        if self._geometry_applied and self.width() > 0:
            # Ligar/desligar a energia muda a altura do desenho: a
            # altura acompanha a largura na mesma escala.
            scale = self.width() / design_w
            self.resize(self.width(), max(
                self.minimumHeight(), round(design_h * scale)))
        self.update()
    def _design_size(self)->tuple[float,float]:
        return 560.0, 44.0 + 26.0 * getattr(self, "_row_count", 6)
    def apply_normalized_geometry(self,screen)->None:
        pos,size=self.config.get("position",{}),self.config.get("size",{})
        design_w,design_h=self._design_size()
        # A largura salva manda na escala e a altura deriva da
        # proporcao do desenho: geometria esticada num eixo so nao
        # deforma fonte/linhas ao reabrir.
        scale=screen.width()*float(size.get("width",.30))/design_w
        scale=max(0.5,min(scale,screen.width()/design_w,screen.height()/design_h))
        self._geometry_applied=True
        self.setGeometry(*clamp_geometry(
            screen.x()+screen.width()*float(pos.get("x",.35)),
            screen.y()+screen.height()*float(pos.get("y",.72)),
            design_w*scale,design_h*scale,
            screen.x(),screen.y(),screen.width(),screen.height(),
            minimum_width=self.minimumWidth(),
            minimum_height=self.minimumHeight()))
    def set_edit_mode(self,enabled:bool)->None: self.edit_mode=enabled; self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents,not enabled); self.update()
    @staticmethod
    def _v(value:float|None,suffix:str="",decimals:int=1)->str: return "--" if value is None else f"{value:.{decimals}f}{suffix}"
    @staticmethod
    def _pit_text(pit_in_laps:float|None,limiting:str)->str:
        # Só exibição: o fator limitante já vem calculado da estratégia
        # (combustível/energia/pneus); nenhum número muda aqui.
        if pit_in_laps is None: return "--"
        text=f"{pit_in_laps:.1f} v"
        factor=str(limiting or "").strip()
        return f"{text} · {tr(factor)}" if factor else text
    @staticmethod
    def _fuel_ratio(value:float|None)->str:
        if value is None: return "--"
        rounded=Decimal(str(value)).quantize(Decimal("0.01"),rounding=ROUND_CEILING)
        return f"{rounded:.2f}"
    def paintEvent(self,_event)->None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        colors = self.config.get("colors", {})
        tokens = resolve_tokens(self.config)
        background = opaque_enough(str(colors.get("background", tokens.background)))
        accent = QColor(colors.get("accent", tokens.accent))
        panel = opaque_enough(str(colors.get("panel", tokens.panel)))
        panel_border = QColor(colors.get("panel_border", tokens.border))
        text = QColor(colors.get("text", tokens.text))
        muted = QColor(colors.get("muted", tokens.muted))

        # Moldura da base: raio/borda do tema e fundo com piso de
        # opacidade (este widget não tem chave para desligar o fundo).
        if config_bool(self.config.get("background_enabled", True), True):
            draw_panel(
                painter, QRectF(1, 1, self.width() - 2, self.height() - 2), tokens,
                fill=background.name(QColor.NameFormat.HexArgb),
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
        title_height = max(22, int(area.height() * 0.16))
        font = painter.font()
        font.setFamily(str(self.config.get("font_name", tokens.font_family)))
        apply_tabular_numbers(font)
        # Cabecalho medido no texto/fonte reais, repartido
        # proporcionalmente com fator comum: as fracoes fixas
        # 0.55/0.45 cortavam titulo/status em fonte mais larga.
        status = f"{self.data.sample_count}/{int(self.config.get('average_laps', 5))} VOLTAS"
        title_size = max(1, int(title_height * float(self.config.get("title_font_scale", 0.52))))
        status_size = max(1, int(title_height * float(self.config.get("status_font_scale", 0.42))))
        font.setBold(config_bool(self.config.get("title_bold", True), True))
        font.setPixelSize(title_size)
        title_need = measure_text_width(font, "FUEL TIME")
        font.setBold(config_bool(self.config.get("status_bold", True), True))
        font.setPixelSize(status_size)
        status_need = measure_text_width(font, "88/88 VOLTAS")
        widths, factor = header_layout(
            [title_need, status_need], area.width() - 8 * scale,
            gap=8.0 * scale)
        font.setBold(config_bool(self.config.get("title_bold", True), True))
        font.setPixelSize(max(1, round(title_size * factor)))
        painter.setFont(fitted_font(font, "FUEL TIME", widths[0], title_height))
        painter.setPen(QColor(colors.get("title", tokens.text)))
        draw_text_legible(painter,
            QRectF(area.left() + 4 * scale, area.top(), widths[0], title_height),
            Qt.AlignmentFlag.AlignVCenter,
            "FUEL TIME",
        )
        font.setBold(config_bool(self.config.get("status_bold", True), True))
        font.setPixelSize(max(1, round(status_size * factor)))
        painter.setFont(fitted_font(font, status, widths[1], title_height))
        painter.setPen(QColor(colors.get("status", muted.name())))
        draw_text_legible(painter,
            QRectF(area.right() - 4 * scale - widths[1], area.top(), widths[1], title_height),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
            status,
        )

        accent_width = max(1.0, title_height * 0.07 * float(self.config.get("accent_width_scale", 1.0)))
        painter.setPen(QPen(QColor(0, 0, 0, 170), accent_width + 2.0))
        painter.drawLine(area.left(), area.top() + title_height, area.right(), area.top() + title_height)
        painter.setPen(QPen(accent, accent_width))
        painter.drawLine(area.left(), area.top() + title_height, area.right(), area.top() + title_height)

        data = self.data
        rows = [
            ("COMBUSTIVEL", self._v(data.fuel_l, " L"), "MEDIA/VOLTA", self._v(data.fuel_per_lap_l, " L")),
            ("VOLTAS REST.", self._v(data.laps_remaining), "AUTONOMIA", self._v(data.fuel_laps, " v")),
            ("NECESSARIO", self._v(data.fuel_needed_l, " L"), "ADICIONAR", self._v(data.fuel_to_add_l, " L")),
            ("ALVO/VOLTA", self._v(data.target_fuel_per_lap_l, " L"), "FINAL", self._v(data.finish_fuel_l, " L")),
            ("PIT EM", self._pit_text(data.pit_in_laps, data.pit_limiting), "PARADAS", "--" if data.stops_needed is None else str(data.stops_needed)),
        ]
        if config_bool(self.config.get("show_energy", True), True):
            rows.append(
                (
                    "ENERGIA/VOLTA",
                    self._v(data.energy_per_lap_pct, "%"),
                    "FUEL RATIO",
                    self._fuel_ratio(data.fuel_ratio),
                )
            )

        # Gap vertical pela altura/escala, nunca pela largura: com o
        # gap antigo (largura) esticar na horizontal empurrava as
        # linhas para fora e cortava a ultima.
        gap = max(3.0 * scale, area.height() * 0.014) * float(self.config.get("row_gap_scale", 1.0))
        gap_x = max(6.0 * scale, area.width() * 0.01)
        y = area.top() + title_height + gap
        # Sem piso de 18px: o piso cortava a ultima linha quando a
        # altura nao comportava 6 linhas nesse tamanho.
        row_height = row_height_for(area.bottom() - y, len(rows), gap)
        half_width = (area.width() - gap_x) / 2

        for left_label, left_value, right_label, right_value in rows:
            for x, label, value in (
                (area.left(), left_label, left_value),
                (area.left() + half_width + gap_x, right_label, right_value),
            ):
                box = QRectF(x, y, half_width, row_height)
                if config_bool(self.config.get("row_backgrounds", True), True):
                    painter.setPen(QPen(panel_border, 1))
                    painter.setBrush(panel)
                    cell_radius = min(BADGE_RADIUS * scale, box.height() / 2.0)
                    painter.drawRoundedRect(box, cell_radius, cell_radius)

                marker = QRectF(
                    box.left() + 1 * scale, box.top() + 4 * scale,
                    max(1.0, (CLASS_STRIPE_WIDTH - 1) * scale),
                    max(1.0, box.height() - 8 * scale),
                )
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(accent)
                painter.drawRoundedRect(marker, 1, 1)

                # Rotulo/valor medidos na fonte real e repartidos
                # proporcionalmente com fator comum (fracao fixa
                # cortava rotulo longo/valor largo em outra fonte).
                label_size = max(1, int(row_height * float(self.config.get("label_font_scale", 0.31))))
                value_size = max(1, int(row_height * float(self.config.get("value_font_scale", 0.43))))
                font.setBold(config_bool(self.config.get("label_bold", True), True))
                font.setPixelSize(label_size)
                label_need = measure_text_width(font, label)
                font.setBold(config_bool(self.config.get("value_bold", True), True))
                font.setPixelSize(value_size)
                value_need = measure_text_width(font, value)
                pad = max(5.0 * scale, row_height * 0.18)
                cell_widths, cell_factor = header_layout(
                    [label_need, value_need],
                    max(2.0, box.width() - 2 * pad), gap=6.0 * scale)
                font.setBold(config_bool(self.config.get("label_bold", True), True))
                font.setPixelSize(max(1, round(label_size * cell_factor)))
                painter.setFont(fitted_font(
                    font, label, cell_widths[0], row_height))
                painter.setPen(muted)
                draw_text_legible(painter,
                    QRectF(box.left() + pad, box.top(),
                           cell_widths[0], row_height),
                    Qt.AlignmentFlag.AlignVCenter,
                    label,
                )
                font.setBold(config_bool(self.config.get("value_bold", True), True))
                font.setPixelSize(max(1, round(value_size * cell_factor)))
                painter.setFont(fitted_font(font, value, cell_widths[1], row_height))
                value_color = text
                if label == "PIT EM" and data.pit_in_laps is not None:
                    # Pit iminente na cor de alerta já configurada; a
                    # estratégia lê de relance sem trocar a semântica.
                    try:
                        reserve = float(self.config.get("reserve_laps", 1.0))
                    except (TypeError, ValueError):
                        reserve = 1.0
                    if data.pit_in_laps <= max(1.0, reserve):
                        value_color = QColor(colors.get("warning", tokens.warning))
                if label in {"ADICIONAR", "FINAL"} and value != "--":
                    numeric = data.fuel_to_add_l if label == "ADICIONAR" else data.finish_fuel_l
                    if numeric is not None and numeric < 0.05:
                        value_color = QColor(colors.get("good", "#55D98A"))
                    if numeric is not None and numeric < 0:
                        value_color = QColor(colors.get("warning", "#FF5E6B"))
                painter.setPen(value_color)
                # Valor na celula medida (o "PIT EM 3.2 v · energia"
                # longo ja entra na necessidade medida) e fonte
                # encolhida sem piso ate caber, sem cortar o fator.
                value_rect = QRectF(
                    box.right() - pad - cell_widths[1], box.top(),
                    cell_widths[1], row_height)
                painter.setFont(fitted_font(
                    font, value, value_rect.width(), row_height))
                draw_text_legible(painter,
                    value_rect,
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                    value,
                )
            y += row_height + gap

        if self.edit_mode:
            edit_border = QColor(colors.get("edit_border", tokens.accent))
            painter.setPen(QPen(edit_border, 2, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(self.rect().adjusted(1, 1, -2, -2))
            handle = max(10.0, 14.0 * scale)
            painter.fillRect(QRectF(self.width() - handle, self.height() - handle, handle, handle), edit_border)
    def mousePressEvent(self,e:QMouseEvent)->None:
        if self.edit_mode and e.button()==Qt.MouseButton.LeftButton:
            self.selected.emit(self.widget_id); self._resizing=e.position().x()>=self.width()-18 and e.position().y()>=self.height()-18; self._dragging=not self._resizing; self._start_global=e.globalPosition().toPoint(); self._start_size=self.size(); self._drag_offset=e.globalPosition().toPoint()-self.frameGeometry().topLeft()
    def mouseMoveEvent(self,e:QMouseEvent)->None:
        if self._resizing:
            d=e.globalPosition().toPoint()-self._start_global; screen=self.screen().geometry() if self.screen() else None; width,height=proportional_resize_size(self._start_size.width(),self._start_size.height(),d.x(),d.y(),*self._design_size(),maximum_width=screen.width() if screen else 0,maximum_height=screen.height() if screen else 0); self.resize(width,height); self.update()
        elif self._dragging: self.move(e.globalPosition().toPoint()-self._drag_offset)
    def mouseReleaseEvent(self,e:QMouseEvent)->None:
        if (self._dragging or self._resizing) and e.button()==Qt.MouseButton.LeftButton:
            self._dragging=self._resizing=False; s=self.screen().geometry(); self.geometry_changed.emit(self.widget_id,(self.x()-s.x())/s.width(),(self.y()-s.y())/s.height(),self.width()/s.width(),self.height()/s.height())
