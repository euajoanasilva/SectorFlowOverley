
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPainterPath,
    QPen,
)

from .delta_animation import fastest_lap_enabled
from src.widget.base.config_defaults import (
    DELTA_COLOR_DEFAULTS,
    DELTA_DEFAULTS,
    DELTA_SECTION_STYLE_DEFAULTS,
    config_bool,
    delta_background_mode,
    delta_element_enabled,
    delta_section_style,
)
from .delta_layout import DeltaLayoutEngine
from .delta_logo_manager import DeltaLogoManager
from .delta_models import (
    DeltaSectorData,
    format_day_time,
    format_temperature_c,
    DeltaViewData,
    FastestLapData,
    announcement_kind,
    fastest_strip_font_factor,
    fastest_strip_segments,
    fastest_text_color,
    session_flag_color,
    themed_header_section_styles,
    session_type_abbreviation,
    session_type_font_size,
    gain_loss_enabled,
    header_font_sizes,
    SECTOR_BETTER,
    SECTOR_SESSION_BEST,
    SECTOR_WORSE,
)
from src.widget.base.style import (
    apply_tabular_numbers,
    draw_text_legible,
    legible_panel_opacity,
    pixmap_contain_rect,
    readable_text_color,
    resolve_tokens,
)
from src.widget.standings.standings_assets import CountryFlagStore, flag_emoji
from src.widget.base.text_fit import header_layout, measure_text_width


class DeltaRenderer:
    def __init__(self, logo_manager: DeltaLogoManager) -> None:
        self.logo_manager = logo_manager
        self.layout_engine = DeltaLayoutEngine()
        self.flag_store = CountryFlagStore(
            logo_manager.project_root,
            {
                "use_flag_images": True,
                "flag_cache_directory": "data/flags",
                "flag_provider_url": CountryFlagStore.DEFAULT_URL,
            },
        )

    def preferred_height(
        self,
        width: int,
        config: dict[str, Any],
        fastest_count: int,
        sectors_visible: bool = False,
    ) -> int:
        layout_config = self._sector_layout_config(config, sectors_visible)
        return self.layout_engine.preferred_height(
            width,
            layout_config,
            fastest_count,
        )

    def draw(
        self,
        painter: QPainter,
        bounds: QRectF,
        data: DeltaViewData,
        delta_history: Sequence[float],
        config: dict[str, Any],
        edit_mode: bool = False,
    ) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(
            QPainter.RenderHint.SmoothPixmapTransform,
            True,
        )

        # Bandeira padrao do anuncio segue a config do Delta
        # (padrao do programa / imagem propria / globinho).
        self.flag_store.update_config({
            "use_flag_images": True,
            "flag_cache_directory": "data/flags",
            "flag_provider_url": CountryFlagStore.DEFAULT_URL,
            "default_flag_mode": config.get("default_flag_mode", ""),
            "default_flag_image": config.get("default_flag_image", ""),
        })
        colors = config.get("colors", {})
        if not isinstance(colors, dict):
            colors = {}
        # Fundo/borda de fabrica das secoes (cabecalho, barra,
        # historico) seguem o tema; personalizacao e preservada.
        config = self._themed_header_config(
            config, colors, resolve_tokens(config))
        background = QColor(colors.get("background", DELTA_COLOR_DEFAULTS["background"]))
        border = QColor(colors.get("border", DELTA_COLOR_DEFAULTS["border"]))
        # Fundo ligado nunca fica transparente demais sobre o jogo claro.
        background.setAlphaF(
            legible_panel_opacity(config.get("background_opacity", DELTA_DEFAULTS["background_opacity"]))
        )

        # Elemento desligado no editor nunca desenha, mesmo se um dado
        # residual do anúncio ainda estiver no view_data.
        fastest_laps = (
            list(data.fastest_laps)
            if fastest_lap_enabled(config)
            else []
        )
        if (
            not fastest_laps
            and data.fastest_lap is not None
            and fastest_lap_enabled(config)
        ):
            fastest_laps = [data.fastest_lap]
        fastest_count = (
            len(fastest_laps)
            if data.fastest_alpha > 0.001
            else 0
        )
        layout = self.layout_engine.build(
            bounds,
            self._sector_layout_config(config, data.sector_visible),
            fastest_count,
        )
        # Escala do layout: com altura apertada ela ja encolheu para
        # caber; fonte acompanha as secoes, sem corte embaixo.
        scale = layout.scale
        radius = max(
            4.0,
            float(config.get("border_radius", 12)) * scale,
        )

        if self._draw_outer_background(config):
            frame_rect = layout.outer.adjusted(
                -max(4.0, 8.0 * scale),
                -max(4.0, 8.0 * scale),
                max(4.0, 8.0 * scale),
                max(4.0, 8.0 * scale),
            )
            painter.setPen(
                QPen(
                    border,
                    max(1.0, 1.5 * scale),
                )
            )
            painter.setBrush(background)
            painter.drawRoundedRect(
                frame_rect,
                radius,
                radius,
            )

        if layout.header is not None:
            self._draw_header(
                painter,
                layout.header,
                data,
                config,
                scale,
            )

        if layout.delta_bar is not None:
            self._draw_delta_bar(
                painter,
                layout.delta_bar,
                data.delta_s,
                config,
                scale,
                available=bool(getattr(data, "delta_available", True)),
            )

        if layout.history is not None:
            self._draw_history(
                painter,
                layout.history,
                delta_history,
                config,
                scale,
            )

        # Melhor setor e melhor volta na MESMA linha, sem fundo
        # colorido: quando os dois apareceriam, o setor tem prioridade
        # e a volta aguarda (tempos de exibicao/fade nao mudam).
        announcement = announcement_kind(
            layout.sectors is not None and bool(data.sectors),
            layout.fastest is not None and bool(fastest_laps),
        )
        if announcement == "sector":
            self._draw_sectors(
                painter,
                layout.sectors,
                data.sectors,
                config,
                scale,
            )
        elif announcement == "fastest":
            painter.save()
            painter.setOpacity(
                max(0.0, min(1.0, data.fastest_alpha))
            )
            self._draw_fastest_laps(
                painter,
                layout.fastest,
                fastest_laps,
                config,
                scale,
            )
            painter.restore()

        if edit_mode:
            edit = QColor(colors.get("edit_border", DELTA_COLOR_DEFAULTS["edit_border"]))
            pen = QPen(edit, max(1.2, 2.0 * scale))
            pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            frame_rect = layout.outer.adjusted(
                -max(4.0, 8.0 * scale),
                -max(4.0, 8.0 * scale),
                max(4.0, 8.0 * scale),
                max(4.0, 8.0 * scale),
            )
            painter.drawRoundedRect(
                frame_rect,
                radius,
                radius,
            )

        painter.restore()

    @staticmethod
    def _draw_outer_background(config: dict[str, Any]) -> bool:
        # Fundo agrupado (um painel atrás de tudo) só no modo "group",
        # que o editor expõe; no padrão "sections" cada seção tem o seu
        # fundo e estes controles ficam desabilitados no editor.
        if delta_background_mode(config) != "group":
            return False
        return config_bool(
            config.get("background_enabled", DELTA_DEFAULTS["background_enabled"]),
            DELTA_DEFAULTS["background_enabled"],
        )

    @staticmethod
    def _draw_section_panel(
        painter: QPainter,
        rect: QRectF,
        config: dict[str, Any],
        section: str,
        scale: float,
        fallback_background: str,
        fallback_border: str,
        fallback_radius: float,
    ) -> None:
        if not config_bool(config.get("section_backgrounds", True), True):
            return
        style = delta_section_style(config, section)
        if not config_bool(style.get("enabled", True), True):
            return

        background = QColor(str(style.get("background", fallback_background)))
        # Seção ligada ganha piso de opacidade (ex.: setores roxos a 72%
        # lavavam sobre asfalto claro); seção desligada continua desligada
        # e o texto se garante pelo contorno de draw_text_legible.
        opacity = legible_panel_opacity(style.get("opacity", 1.0))
        background.setAlphaF(max(background.alphaF() * opacity, opacity))

        border_enabled = config_bool(style.get("border_enabled", True), True)
        border_width = max(1.0, float(style.get("border_width", 0.8)) * scale)
        if border_enabled and border_width > 0.0:
            border = QColor(str(style.get("border", fallback_border)))
            painter.setPen(QPen(border, border_width))
        else:
            painter.setPen(Qt.PenStyle.NoPen)

        painter.setBrush(background)
        radius = max(0.0, float(style.get("radius", fallback_radius)) * scale)
        painter.drawRoundedRect(rect, radius, radius)

    @staticmethod
    def _themed_header_config(
        config: dict[str, Any],
        colors: dict[str, Any],
        tokens: Any,
    ) -> dict[str, Any]:
        """Config do cabecalho seguindo o tema, como standings/relative.

        Fundo/borda de fabrica das secoes do cabecalho nao vencem mais
        o tema escolhido; personalizacao do editor e preservada
        (regra pura em delta_models.themed_header_section_styles).
        """
        result = dict(config)
        result["section_styles"] = themed_header_section_styles(
            config,
            colors,
            background=tokens.background,
            panel=tokens.panel,
            border=tokens.border,
            factory_defaults=DELTA_SECTION_STYLE_DEFAULTS,
        )
        return result

    def _draw_header(
        self,
        painter: QPainter,
        rect: QRectF,
        data: DeltaViewData,
        config: dict[str, Any],
        scale: float,
    ) -> None:
        """Cabecalho em faixa de blocos (referencia da Joana).

        Faixa unica com blocos lado a lado nas cores do tema escolhido
        (como standings/relative), rotulo pequeno em cima, valor
        grande embaixo e divisorias sutis; o bloco do tipo de sessao
        em destaque reflete a bandeira ativa (amarela/azul/verde,
        mesma identificacao do Flags). Ordem: AIR, TRACK (temperatura),
        TIME LEFT, sessao destacada, DAY TIME, estado da pista, split e
        PEN/incidentes por ultimo. Liga/desliga e rotulos continuam nas
        chaves existentes (``elements``/``header_labels``); AIR, TRACK e
        DAY TIME sao chaves novas ligadas por padrao.
        """
        colors = config.get("colors", {})
        if not isinstance(colors, dict):
            colors = {}
        elements = config.get("elements", {})
        if not isinstance(elements, dict):
            elements = {}
        labels = config.get("header_labels", {})
        if not isinstance(labels, dict):
            labels = {}
        tokens = resolve_tokens(config)

        label_color = QColor(colors.get("header_label", tokens.muted))
        value_color = QColor(colors.get("header_value", tokens.text))
        separator = QColor(colors.get("header_separator", tokens.border))
        accent = QColor(colors.get("header_accent", tokens.accent))
        # Bloco do tipo de sessao: cor da bandeira ativa (amarela,
        # azul oficial para ela, ou verde sem bandeira), semantica
        # como no Flags -- nao e o accent do tema.
        flag_accent = QColor(session_flag_color(data.flag_state))
        # Texto sobre o bloco destacado: o mais legivel sobre a cor
        # dele (preto no amarelo, branco no azul/verde). Sem controle
        # próprio no editor: cor fixa quebraria a legibilidade ao
        # trocar de tema/bandeira.
        highlight_text = QColor(
            readable_text_color(accent.name(), tokens)
        )
        flag_text = QColor(
            readable_text_color(flag_accent.name(), tokens)
        )
        warning = QColor(colors.get("warning", tokens.warning))
        danger = QColor(colors.get("header_limit_danger", tokens.danger))

        header_font_config = dict(config)
        header_font = dict(config.get("header_font", {}) or {})
        font_settings = dict(config.get("font", {}) or {})
        font_settings["family"] = str(
            header_font.get("family", tokens.font_family) or tokens.font_family
        )
        header_font_config["font"] = font_settings

        def label_for(key: str, fallback: str) -> str:
            return str(labels.get(key, fallback) or fallback)

        items: list[tuple[str, str, str, QColor]] = []
        if self._enabled(elements, "air_temp"):
            items.append((
                "air_temp", label_for("air_temp", "AIR"),
                format_temperature_c(data.air_temp_c, config.get("temperature_unit", "C")), value_color,
            ))
        if self._enabled(elements, "track_temp"):
            items.append((
                "track_temp", label_for("track_temp", "TRACK"),
                format_temperature_c(data.track_temp_c, config.get("temperature_unit", "C")), value_color,
            ))
        if self._enabled(elements, "session_time"):
            items.append((
                "session_time", label_for("session_time", "TIME LEFT"),
                str(data.session_time_text or "--:--"), value_color,
            ))
        if self._enabled(elements, "session_type"):
            # Sem titulo: so o tipo de sessao, sem numero e em no
            # maximo 5 letras (pedido da Joana), para a fonte crescer.
            # O rotulo antigo salvo na config e ignorado aqui.
            items.append((
                "session_type", "",
                session_type_abbreviation(data.session_name), value_color,
            ))
        if self._enabled(elements, "day_time"):
            items.append((
                "day_time", label_for("day_time", "DAY TIME"),
                format_day_time(data.time_of_day_s), value_color,
            ))
        if self._enabled(elements, "track_state"):
            # Config antiga rotula o estado como TRACK, que agora e a
            # temperatura: desambigua so no desenho, sem tocar na config.
            state_label = label_for("track_state", "STATE")
            if state_label.strip().upper() == label_for(
                "track_temp", "TRACK"
            ).strip().upper() and self._enabled(elements, "track_temp"):
                state_label = "STATE"
            items.append((
                "track_state", state_label,
                str(data.track_state or "--").upper(), value_color,
            ))
        if self._enabled(elements, "split") and data.split_label:
            split_value = str(data.split_label).strip().upper()
            if split_value.startswith("SPLIT "):
                split_value = split_value[6:].strip()
            elif split_value.startswith("S "):
                split_value = split_value[2:].strip()
            items.append((
                "split", label_for("split", "SPLIT"),
                split_value or "--", value_color,
            ))
        if self._enabled(elements, "penalties"):
            current = max(0.0, float(data.penalties_current or 0.0))
            limit = max(0.0, float(data.penalties_limit or 0.0))
            if limit > 0 and current >= limit:
                limit_color = danger
            elif current > 0:
                limit_color = warning
            else:
                limit_color = value_color
            items.append((
                "penalties", label_for("penalties", "PEN"),
                str(data.track_limits_text or "--"), limit_color,
            ))

        if not items:
            return

        radius = max(3.0, float(config.get("header_radius", 6.0)) * scale)
        # Faixa unica (secao "header", com piso de opacidade da base).
        # Se o usuario desligou a secao, respeita: sem faixa, e o texto
        # se garante pelo contorno de draw_text_legible.
        self._draw_section_panel(
            painter, rect, config, "header", scale,
            colors.get("header_background", tokens.background),
            colors.get("header_separator", tokens.border),
            6.0,
        )

        # Reparticao pela necessidade medida no texto/fonte reais
        # (familia, tamanho e negrito escolhidos), nao por pesos
        # fixos: fonte diferente quebrava o cabecalho cortando
        # rotulos/valores. Se a soma nao couber, o fator comum
        # encolhe rotulo e valor de todos os blocos pelo mesmo tanto.
        label_base, value_base = header_font_sizes(config)
        label_size = label_base * scale
        value_size = value_base * scale
        needs = []
        for key, label, value, _color in items:
            item_value_size = (
                session_type_font_size(value_size)
                if key == "session_type" else value_size
            )
            need = measure_text_width(
                self._font(header_font_config, item_value_size, True),
                value,
            )
            if label:
                need = max(need, measure_text_width(
                    self._font(header_font_config, label_size, True),
                    label.upper(),
                ))
            needs.append(need + 6.0 * scale)
        cell_widths, header_factor = header_layout(needs, rect.width())
        label_size = max(1.0, label_size * header_factor)
        value_size = max(1.0, value_size * header_factor)
        highlight_item = str(
            config.get("header_highlight_item", "session_type") or "session_type"
        )
        highlight_style = delta_section_style(config, "header_highlight")
        highlight_enabled = config_bool(
            highlight_style.get("enabled", True), True
        )
        # Blocos normais do cabeçalho: estilo próprio (fundo/borda/
        # opacidade/raio) desenhado atrás de cada célula não destacada.
        cells_style = delta_section_style(config, "header_cells")
        cells_enabled = config_bool(cells_style.get("enabled", True), True)
        cell_gap = max(
            0.0, float(config.get("header_cell_gap", 3.0) or 0.0)
        ) * scale

        vertical_padding = max(1.0, 3.0 * scale)

        x = rect.left()
        for index, (key, label, value, status_color) in enumerate(items):
            width = cell_widths[index]
            if index == len(items) - 1:
                width = rect.right() - x
            cell = QRectF(x, rect.top(), width, rect.height())
            x += width
            highlighted = (
                key == highlight_item
                and highlight_item != "none"
                and highlight_enabled
            )
            # Tipo de sessao destacado pinta na cor da bandeira ativa;
            # outro bloco destacado continua no accent do tema.
            cell_accent = (
                flag_accent if key == "session_type" else accent
            )
            cell_text = (
                flag_text if key == "session_type" else highlight_text
            )

            if highlighted:
                # Bloco destacado de ponta a ponta da faixa, recortado no
                # raio dela para nao vazar nos cantos.
                painter.save()
                try:
                    clip = QPainterPath()
                    clip.addRoundedRect(rect, radius, radius)
                    painter.setClipPath(clip)
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(cell_accent)
                    painter.drawRect(cell)
                finally:
                    painter.restore()
            elif cells_enabled:
                inset = cell_gap / 2.0
                self._draw_section_panel(
                    painter,
                    cell.adjusted(inset, inset, -inset, -inset),
                    config, "header_cells", scale,
                    colors.get("header_cell_background", tokens.panel),
                    colors.get("header_separator", tokens.border),
                    4.0,
                )
            elif index > 0:
                # Divisoria sutil entre blocos (visivel, sem virar grade).
                divider = QColor(separator)
                divider.setAlpha(140)
                painter.setPen(QPen(divider, max(1.0, scale)))
                inset = max(4.0, rect.height() * 0.16)
                painter.drawLine(
                    QPointF(cell.left(), rect.top() + inset),
                    QPointF(cell.left(), rect.bottom() - inset),
                )

            if not label:
                # Sem titulo: valor centralizado na celula inteira.
                value_rect = QRectF(
                    cell.left() + 3.0 * scale,
                    cell.top() + vertical_padding,
                    max(1.0, cell.width() - 6.0 * scale),
                    max(1.0, cell.height() - 2.0 * vertical_padding),
                )
                # Tipo de sessao sozinho no bloco: fonte maior que os
                # outros valores, em negrito (True), sem cortar --
                # _fit_font ajusta ao retangulo da celula.
                item_value_size = (
                    session_type_font_size(value_size)
                    if key == "session_type"
                    else value_size
                )
                painter.setFont(self._fit_font(
                    header_font_config, value_rect, value,
                    item_value_size, 1, True,
                ))
                painter.setPen(cell_text if highlighted else status_color)
                draw_text_legible(
                    painter,
                    value_rect,
                    Qt.AlignmentFlag.AlignHCenter
                    | Qt.AlignmentFlag.AlignVCenter,
                    value,
                    outline=not highlighted,
                )
                continue

            label_rect = QRectF(
                cell.left() + 3.0 * scale,
                cell.top() + vertical_padding,
                max(1.0, cell.width() - 6.0 * scale),
                max(1.0, cell.height() * 0.34),
            )
            value_rect = QRectF(
                cell.left() + 3.0 * scale,
                cell.top() + cell.height() * 0.34,
                max(1.0, cell.width() - 6.0 * scale),
                max(1.0, cell.height() * 0.59 - vertical_padding * 0.35),
            )

            painter.setFont(self._fit_font(
                header_font_config, label_rect, label.upper(),
                label_size, 1, True,
            ))
            painter.setPen(cell_text if highlighted else label_color)
            draw_text_legible(
                painter,
                label_rect,
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
                label.upper(),
                outline=not highlighted,
            )

            painter.setFont(self._fit_font(
                header_font_config, value_rect, value,
                value_size, 1, True,
            ))
            painter.setPen(cell_text if highlighted else status_color)
            draw_text_legible(
                painter,
                value_rect,
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
                value,
                outline=not highlighted,
            )

        # Filete na base da faixa: cor da bandeira quando o tipo de
        # sessao e o bloco destacado, senao o accent do tema/config.
        filete = (
            flag_accent
            if highlight_item == "session_type" and highlight_enabled
            else accent
        )
        accent_height = max(1.0, float(config.get("header_accent_height", 2.0)) * scale)
        accent_rect = QRectF(
            rect.left() + radius,
            rect.bottom() - accent_height,
            max(1.0, rect.width() - radius * 2.0),
            accent_height,
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(filete)
        painter.drawRoundedRect(
            accent_rect, accent_height / 2.0, accent_height / 2.0,
        )

    def _draw_delta_bar(
        self,
        painter: QPainter,
        rect: QRectF,
        delta_s: float,
        config: dict[str, Any],
        scale: float,
        available: bool = True,
    ) -> None:
        """
        Direção solicitada:

        - centro para a esquerda: tempo pior, vermelho;
        - centro para a direita: tempo melhor, verde.

        No LMU, delta negativo normalmente significa ganho. Por isso a
        posição visual usa -delta_s.
        """
        colors = config.get("colors", {})
        text = QColor(colors.get("text", DELTA_COLOR_DEFAULTS["text"]))
        gain = QColor(colors.get("gain", DELTA_COLOR_DEFAULTS["gain"]))
        loss = QColor(colors.get("loss", DELTA_COLOR_DEFAULTS["loss"]))
        neutral = QColor(colors.get("neutral", DELTA_COLOR_DEFAULTS["neutral"]))
        muted = QColor(colors.get("muted", DELTA_COLOR_DEFAULTS["muted"]))

        self._draw_section_panel(
            painter, rect, config, "delta_bar", scale,
            colors.get("panel", DELTA_COLOR_DEFAULTS["panel"]),
            colors.get("border", DELTA_COLOR_DEFAULTS["border"]),
            8.0,
        )

        inner = rect.adjusted(
            max(8.0, 24.0 * scale),
            max(8.0, 18.0 * scale),
            -max(8.0, 24.0 * scale),
            -max(8.0, 14.0 * scale),
        )
        bar = QRectF(
            inner.left(),
            inner.top() + inner.height() * 0.08,
            inner.width(),
            inner.height() * 0.32,
        )
        number = QRectF(
            inner.left(),
            bar.bottom(),
            inner.width(),
            inner.bottom() - bar.bottom(),
        )

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(neutral)
        painter.drawRoundedRect(
            bar,
            max(1.0, 3.0 * scale),
            max(1.0, 3.0 * scale),
        )

        center_x = bar.center().x()
        # Linha central na cor que contrasta com o trilho (trilho claro
        # #E8E8E8 escondia a linha branca) com halo escuro por baixo.
        track_hex = colors.get("neutral", DELTA_COLOR_DEFAULTS["neutral"])
        center_color = QColor(
            readable_text_color(str(track_hex), resolve_tokens(config))
        )
        painter.setPen(QPen(QColor(0, 0, 0, 170), max(2.0, 3.5 * scale)))
        painter.drawLine(
            QPointF(center_x, bar.top() - 3 * scale),
            QPointF(center_x, bar.bottom() + 3 * scale),
        )
        painter.setPen(
            QPen(
                center_color,
                max(1.0, 2.0 * scale),
            )
        )
        painter.drawLine(
            QPointF(
                center_x,
                bar.top() - 3 * scale,
            ),
            QPointF(
                center_x,
                bar.bottom() + 3 * scale,
            ),
        )

        if not gain_loss_enabled(config):
            # Guarda defensiva: com ganho/perda desligado o layout nem
            # reserva esta seção, então aqui só chega config antiga
            # inconsistente — sem preenchimento, marcador nem número.
            return

        if not available:
            # Sem volta de referencia valida nesta pista/carro/categoria:
            # estado claro e neutro, nunca um numero inventado nem o
            # delta do jogo disfarcado de comparacao pessoal.
            value = "--.---"
            painter.setFont(
                self._fit_font(
                    config, number, value, number.height() * 0.63, 1, True,
                )
            )
            painter.setPen(muted)
            draw_text_legible(
                painter, number, Qt.AlignmentFlag.AlignCenter, value,
            )
            return

        max_delta = max(
            0.1,
            float(
                config.get(
                    "max_delta_seconds",
                    5.0,
                )
            ),
        )

        # Inverte o sinal apenas para a posição visual.
        visual_ratio = max(
            -1.0,
            min(1.0, -delta_s / max_delta),
        )
        travel = bar.width() / 2
        marker_x = center_x + visual_ratio * travel
        delta_color = gain if delta_s <= 0 else loss

        if marker_x >= center_x:
            fill = QRectF(
                center_x,
                bar.top(),
                marker_x - center_x,
                bar.height(),
            )
        else:
            fill = QRectF(
                marker_x,
                bar.top(),
                center_x - marker_x,
                bar.height(),
            )

        painter.fillRect(fill, delta_color)
        # Contorno escuro no preenchimento/marcador: verde e vermelho
        # continuam os mesmos, mas separados do trilho e do fundo claro.
        painter.setPen(QPen(QColor(0, 0, 0, 170), max(1.0, 1.2 * scale)))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if fill.width() > 0:
            painter.drawRect(fill)

        marker_width = max(
            4.0,
            7.0 * scale,
        )
        marker = QRectF(
            marker_x - marker_width / 2,
            bar.top() - 2 * scale,
            marker_width,
            bar.height() + 4 * scale,
        )
        painter.fillRect(
            marker.adjusted(-1.5 * scale, -1.5 * scale, 1.5 * scale, 1.5 * scale),
            QColor(0, 0, 0, 190),
        )
        painter.fillRect(marker, delta_color)

        value = f"{delta_s:+.3f}"
        painter.setFont(
            self._fit_font(
                config,
                number,
                value,
                number.height() * 0.63,
                12,
                True,
            )
        )
        painter.setPen(delta_color)
        draw_text_legible(painter,
            number,
            Qt.AlignmentFlag.AlignCenter,
            value,
        )

    def _draw_history(
        self,
        painter: QPainter,
        rect: QRectF,
        history: Sequence[float],
        config: dict[str, Any],
        scale: float,
    ) -> None:
        colors = config.get("colors", {})
        grid = QColor(colors.get("grid", DELTA_COLOR_DEFAULTS["grid"]))
        panel = QColor(colors.get("panel", DELTA_COLOR_DEFAULTS["panel"]))
        gain = QColor(colors.get("gain", DELTA_COLOR_DEFAULTS["gain"]))
        loss = QColor(colors.get("loss", DELTA_COLOR_DEFAULTS["loss"]))
        muted = QColor(colors.get("muted", DELTA_COLOR_DEFAULTS["muted"]))

        self._draw_section_panel(
            painter, rect, config, "history", scale,
            colors.get("history_background", "#12171D"),
            colors.get("history_border", "#26303A"),
            7.0,
        )

        graph = rect.adjusted(
            10 * scale,
            8 * scale,
            -10 * scale,
            -8 * scale,
        )
        center_y = graph.center().y()

        painter.setPen(
            QPen(
                grid,
                max(0.8, scale),
            )
        )

        for index in range(1, 6):
            x = (
                graph.left()
                + graph.width() * index / 6
            )
            painter.drawLine(
                QPointF(x, graph.top()),
                QPointF(x, graph.bottom()),
            )

        painter.setPen(
            QPen(
                muted,
                max(1.0, scale),
            )
        )
        painter.drawLine(
            QPointF(graph.left(), center_y),
            QPointF(graph.right(), center_y),
        )

        if len(history) < 2:
            # Sem ganho/perda: grade e linha central ficam, as linhas
            # coloridas do historico nao sao desenhadas.
            return

        max_delta = max(
            0.1,
            float(
                config.get(
                    "max_delta_seconds",
                    5.0,
                )
            ),
        )

        gain_path = QPainterPath()
        loss_path = QPainterPath()
        gain_started = False
        loss_started = False

        for index, value in enumerate(history):
            x = (
                graph.left()
                + graph.width()
                * index
                / max(1, len(history) - 1)
            )

            # Negativo/bom aparece para cima no histórico.
            normalized = max(
                -1.0,
                min(
                    1.0,
                    float(value) / max_delta,
                ),
            )
            y = (
                center_y
                + normalized
                * graph.height()
                / 2
            )

            if value <= 0:
                if not gain_started:
                    gain_path.moveTo(x, y)
                    gain_started = True
                else:
                    gain_path.lineTo(x, y)

                loss_started = False
            else:
                if not loss_started:
                    loss_path.moveTo(x, y)
                    loss_started = True
                else:
                    loss_path.lineTo(x, y)

                gain_started = False

        painter.setBrush(Qt.BrushStyle.NoBrush)
        # Halo escuro sob as linhas: ganho/perda legíveis mesmo com o
        # painel do histórico desligado sobre fundo claro.
        for path, color in ((gain_path, gain), (loss_path, loss)):
            painter.setPen(
                QPen(QColor(0, 0, 0, 170), max(2.4, 4.2 * scale))
            )
            painter.drawPath(path)
            painter.setPen(QPen(color, max(1.2, 2.2 * scale)))
            painter.drawPath(path)

    def _draw_fastest_laps(
        self,
        painter: QPainter,
        rect: QRectF,
        fastest_laps: Sequence[FastestLapData],
        config: dict[str, Any],
        scale: float,
    ) -> None:
        if not fastest_laps:
            return
        gap = max(2.0, 8.0 * scale)
        row_height = (
            rect.height() - gap * max(0, len(fastest_laps) - 1)
        ) / len(fastest_laps)
        for index, fastest in enumerate(fastest_laps):
            row = QRectF(
                rect.left(),
                rect.top() + index * (row_height + gap),
                rect.width(),
                row_height,
            )

            self._draw_fastest_lap(
                painter,
                row,
                fastest,
                config,
                scale,
            )

    def _draw_fastest_lap(
        self,
        painter: QPainter,
        rect: QRectF,
        fastest: FastestLapData,
        config: dict[str, Any],
        scale: float,
    ) -> None:
        """Anuncio de melhor volta na cor das LETRAS, sem fundo colorido.

        Ordem da Joana: marca, nome do piloto, posicao/categoria
        (ex. P2 LMGT4), bandeira e tempo da volta. Nome,
        posicao/categoria e tempo usam a MESMA fonte, no tamanho
        normal do nome/tempo: se apertar, o layout cede (espacos,
        marca, bandeira e abreviacao do nome), nunca a fonte da
        posicao/categoria para menor.
        """
        colors = config.get("colors", {})
        if not isinstance(colors, dict):
            colors = {}
        tokens = resolve_tokens(config)
        style = delta_section_style(config, "fastest_lap")
        on_strip = QColor(
            fastest_text_color(colors, style, tokens.background)
        )

        padding = max(6.0, 14.0 * scale)
        inner = rect.adjusted(padding, padding * 0.55, -padding, -padding * 0.55)
        gap = max(4.0, 10.0 * scale)

        driver_name = fastest.driver_name or "Fastest lap"
        lap_text = self._format_lap(fastest.lap_time_s)
        class_position = fastest.class_position or fastest.position
        class_name = str(fastest.vehicle_class or "").upper()
        position = (
            f"P{class_position} {class_name}".strip()
            if class_position > 0
            else class_name
        )

        # Fonte unica dos tres textos, no tamanho normal que o nome
        # e o tempo ja usavam. Ultimo degrau: se marca + bandeira +
        # posicao + tempo estourarem (nome ja abreviado), a fonte
        # comum encolhe pelo mesmo fator para os tres textos.
        common_size = inner.height() * 0.52
        common_font = self._font(config, common_size, True)
        metrics = QFontMetricsF(common_font)
        show_logo = config_bool(
            config.get("show_manufacturer_logo", True), True
        )
        logo_width = inner.height() * 1.35 if show_logo else 0.0
        flag_width = inner.height() * 0.72
        factor = fastest_strip_font_factor(
            inner.width(), gap, logo_width,
            measure_text_width(common_font, driver_name),
            measure_text_width(common_font, position) if position else 0.0,
            flag_width,
            measure_text_width(common_font, lap_text),
        )
        if factor < 1.0:
            common_size = max(1.0, common_size * factor)
            common_font = self._font(config, common_size, True)
            metrics = QFontMetricsF(common_font)
        segments = fastest_strip_segments(
            inner.width(),
            gap,
            logo_width,
            measure_text_width(common_font, driver_name),
            measure_text_width(common_font, position) if position else 0.0,
            flag_width,
            measure_text_width(common_font, lap_text),
        )

        def segment_rect(key: str) -> QRectF:
            x, width = segments[key]
            return QRectF(
                inner.left() + x, inner.top(), width, inner.height()
            )

        # --- Marca sobre fundo preto na celula dela ---
        if show_logo:
            logo_rect = segment_rect("logo")
            painter.fillRect(logo_rect, QColor("#000000"))
            pixmap = self.logo_manager.pixmap(fastest.logo_path)
            if pixmap is not None and not pixmap.isNull():
                target = pixmap_contain_rect(
                    logo_rect,
                    pixmap.width(),
                    pixmap.height(),
                    padding=max(2.0, 4.0 * scale),
                )
                painter.drawPixmap(target, pixmap, QRectF(pixmap.rect()))
            else:
                from src.ui.icons import manufacturer_initials

                initials = manufacturer_initials(
                    fastest.manufacturer or fastest.vehicle_name
                )
                painter.setFont(
                    self._fit_font(
                        config, logo_rect, initials,
                        logo_rect.height() * 0.42, 1, True,
                    )
                )
                painter.setPen(on_strip)
                draw_text_legible(
                    painter,
                    logo_rect,
                    Qt.AlignmentFlag.AlignCenter,
                    initials,
                    outline=True,
                )

        # --- Nome do piloto (abrevia na mesma fonte se apertar) ---
        name_rect = segment_rect("name")
        shown_name = metrics.elidedText(
            driver_name,
            Qt.TextElideMode.ElideRight,
            max(0.0, name_rect.width()),
        )
        painter.setFont(common_font)
        painter.setPen(on_strip)
        draw_text_legible(
            painter,
            name_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            shown_name,
            outline=True,
        )

        # --- Posicao e categoria, mesma fonte do nome/tempo ---
        if position:
            muted_on_strip = QColor(on_strip)
            muted_on_strip.setAlpha(210)
            painter.setFont(common_font)
            painter.setPen(muted_on_strip)
            draw_text_legible(
                painter,
                segment_rect("position"),
                Qt.AlignmentFlag.AlignHCenter
                | Qt.AlignmentFlag.AlignVCenter,
                position,
                outline=True,
            )

        # --- Bandeira antes do tempo ---
        flag_segment = segment_rect("flag")
        flag_rect = QRectF(
            flag_segment.left(),
            inner.top() + inner.height() * 0.22,
            flag_segment.width(),
            inner.height() * 0.56,
        )
        flag = self.flag_store.pixmap(
            fastest.nationality,
            fastest.country_code,
            max(1, round(flag_rect.width())),
            max(1, round(flag_rect.height())),
            # Globinho na cor das letras da faixa (tema/fonte).
            text_color=on_strip,
        )
        if flag is not None:
            painter.save()
            try:
                painter.setPen(QPen(QColor(0, 0, 0, 150), max(1.0, scale)))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(flag_rect)
            finally:
                painter.restore()
            fitted = QRectF(
                flag_rect.center().x() - flag.width() / 2.0,
                flag_rect.center().y() - flag.height() / 2.0,
                flag.width(),
                flag.height(),
            )
            painter.drawPixmap(fitted, flag, QRectF(flag.rect()))
        else:
            emoji = flag_emoji(fastest.nationality, fastest.country_code)
            if emoji:
                painter.setFont(
                    self._fit_font(
                        config, flag_rect, emoji,
                        flag_rect.height() * 0.8, 1, False,
                    )
                )
                painter.setPen(on_strip)
                painter.drawText(
                    flag_rect, Qt.AlignmentFlag.AlignCenter, emoji
                )

        # --- Tempo da volta, mesma fonte do nome/posicao ---
        painter.setFont(common_font)
        painter.setPen(on_strip)
        draw_text_legible(
            painter,
            segment_rect("time"),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            lap_text,
            outline=True,
        )

    def _draw_sectors(
        self,
        painter: QPainter,
        rect: QRectF,
        sectors: Sequence[DeltaSectorData],
        config: dict[str, Any],
        scale: float,
    ) -> None:
        colors = config.get("colors", {})
        neutral = QColor(
            colors.get(
                "sector_neutral",
                DELTA_COLOR_DEFAULTS["sector_neutral"],
            )
        )
        better = QColor(
            colors.get(
                "sector_better",
                DELTA_COLOR_DEFAULTS["sector_better"],
            )
        )
        worse = QColor(
            colors.get(
                "sector_worse",
                DELTA_COLOR_DEFAULTS["sector_worse"],
            )
        )
        session_best = QColor(
            colors.get(
                "sector_session_best",
                DELTA_COLOR_DEFAULTS["sector_session_best"],
            )
        )

        if not sectors:
            return

        color_by_status = {
            SECTOR_BETTER: better,
            SECTOR_WORSE: worse,
            SECTOR_SESSION_BEST: session_best,
        }

        sector = sectors[0]
        box = rect

        color = color_by_status.get(sector.status, neutral)
        # Sem fundo colorido (pedido da Joana): a indicacao do melhor
        # setor e a cor das letras, com contorno para legibilidade.

        if sector.delta_s is not None:
            label = f"{sector.label}  {sector.delta_s:+.3f}"
        elif sector.time_s is not None:
            label = f"{sector.label}  {sector.time_s:.3f}"
        else:
            label = sector.label

        font = self._fit_font(config, box, label, box.height() * 0.52, 1, True)
        font.setWeight(QFont.Weight.Black)
        painter.setFont(font)
        painter.setPen(color)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        # Opacidade do anúncio (editor de setores): sem fundo colorido,
        # ela vale para as letras, com o mesmo piso de legibilidade.
        painter.save()
        try:
            painter.setOpacity(
                legible_panel_opacity(
                    config.get(
                        "sector_background_opacity",
                        DELTA_DEFAULTS["sector_background_opacity"],
                    )
                )
            )
            draw_text_legible(painter, box, Qt.AlignmentFlag.AlignCenter, label)
        finally:
            painter.restore()

    @staticmethod
    def _sector_layout_config(config: dict[str, Any], visible: bool) -> dict[str, Any]:
        if visible:
            return config
        result = dict(config)
        elements = dict(config.get("elements", {}))
        sector = elements.get("sectors", {})
        if isinstance(sector, dict):
            sector = dict(sector)
            sector["enabled"] = False
        else:
            sector = False
        elements["sectors"] = sector
        result["elements"] = elements
        return result

    @staticmethod
    def _enabled(
        elements: dict[str, Any],
        key: str,
    ) -> bool:
        # Tabela única de defaults (editor/layout/renderer): sem a
        # chave, o bloco nasce como o editor mostra — inclusive o
        # Split, que antes nascia marcado e nunca desenhava.
        return delta_element_enabled(elements, key)

    @staticmethod
    def _font(
        config: dict[str, Any],
        pixel_size: float,
        bold: bool = False,
    ) -> QFont:
        font = QFont(
            str(
                config.get(
                    "font",
                    {},
                ).get(
                    "family",
                    DELTA_DEFAULTS["font_family"],
                )
            )
        )
        font.setPixelSize(
            max(1, int(pixel_size))
        )
        # Todas as fontes do Delta usam peso em negrito, inclusive
        # textos auxiliares e fallbacks que antes solicitavam fonte normal.
        font.setBold(True)
        font.setWeight(QFont.Weight.Bold)
        # Números estáveis (delta, tempos, setores) sem tremer de largura.
        return apply_tabular_numbers(font)

    def _fit_font(
        self,
        config: dict[str, Any],
        rect: QRectF,
        value: str,
        preferred: float,
        minimum: float,
        bold: bool = False,
    ) -> QFont:
        size = max(minimum, preferred)

        while size > minimum:
            font = self._font(
                config,
                size,
                bold,
            )
            metrics = QFontMetricsF(font)

            if (
                measure_text_width(font, value)
                <= rect.width() * 0.98
                and metrics.height()
                <= rect.height() * 0.98
            ):
                return font

            size -= 1

        return self._font(
            config,
            minimum,
            bold,
        )

    @staticmethod
    def _format_lap(seconds: float) -> str:
        if seconds <= 0:
            return "--:--.---"

        minutes = int(seconds // 60)
        remainder = seconds - minutes * 60
        return f"{minutes}:{remainder:06.3f}"

    @staticmethod
    def _format_counter(value: float) -> str:
        """
        Formata pontos de punição em intervalos de 0.25.

        Exemplos:
        0.00 -> 0
        0.25 -> 0.25
        0.50 -> 0.50
        0.75 -> 0.75
        1.00 -> 1
        """
        rounded_integer = round(value)

        if abs(value - rounded_integer) < 0.001:
            return str(int(rounded_integer))

        return f"{value:.2f}"
