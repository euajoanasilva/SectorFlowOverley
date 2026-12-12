# SectorFlow is an open-source overlay application for racing simulation.
# Copyright (C) 2022-2026 SectorFlow developers
# Based on the user-provided Standings Hybrid reference.
#
# This file is part of SectorFlow.
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.


from __future__ import annotations

from copy import deepcopy
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor, QFontDatabase
from PySide6.QtWidgets import (
    QColorDialog, QComboBox, QDialog, QDoubleSpinBox, QFormLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
    QSpinBox, QVBoxLayout, QWidget,
)

from src.ui.animated_toggle import AnimatedToggle as QCheckBox
from src.widget.base.config_defaults import (
    LOCAL_POLL_MAX_SECONDS,
    LOCAL_POLL_MIN_SECONDS,
    STANDINGS_COLOR_DEFAULTS,
    config_bool,
    standings_default,
)
from src.widget.base.classes import CLASS_DEFINITIONS
from src.widget.base.default_flag_controls import add_default_flag_rows
from src.widget.base.editor_layout import (
    build_editor_tabs,
    fit_window_to_screen,
    prepare_font_combo,
)
from src.widget.base.style import (
    BADGE_RADIUS,
    CONTROL_MIN_HEIGHT,
    SPACING_MD,
    SPACING_SM,
    apply_editor_style,
    readable_text_color,
    resolve_tokens,
    section_label,
    style_color_button,
)


class StandingsEditor(QDialog):
    config_changed = Signal(dict)
    restore_requested = Signal()
    # Relative herda este editor: IS_RELATIVE decide defaults de
    # fábrica e quais controles existem (sem cabeçalho de categoria,
    # sem DELTA/melhor volta, fonte de dados única do Standings).
    IS_RELATIVE = False
    COLUMN_WIDTHS = (
        ("position", "Posição", 46.0),
        ("change", "Mudança de posição", 60.0),
        ("flag", "Bandeira", 62.5),
        ("badge", "Badge", 60.0),
        ("driver", "Nome do piloto", 180.0),
        ("pit", "Tempo do pit", 90.0),
        ("brand", "Marca", 72.0),
        ("number", "Número do carro", 58.0),
        ("laps", "Voltas", 70.0),
        ("best", "Melhor volta", 140.0),
        ("last", "Última volta", 140.0),
        ("interval", "Intervalo da categoria", 100.0),
        ("delta", "Delta acumulado", 90.0),
        ("gap", "Gap", 100.0),
        ("tyre", "Pneus", 76.0),
        ("energy", "Energia", 105.0),
        ("damage", "Danos", 80.0),
        ("track_limits", "Punição", 88.0),
        ("penalty", "Informação", 90.0),
    )

    def __init__(self, config: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = deepcopy(config)
        self.color_buttons: dict[str, QPushButton] = {}
        self.setWindowTitle("Editar Standings Hybrid")
        fit_window_to_screen(self, 650, 820)
        root = QVBoxLayout(self)
        root.setContentsMargins(
            int(SPACING_MD), int(SPACING_MD), int(SPACING_MD), int(SPACING_MD)
        )
        root.setSpacing(int(SPACING_SM))
        build_editor_tabs(root, self, (
            ("Geral", (self._build_rules, self._build_columns,)),
            ("Pit", (self._build_pit,)),
            ("Layout e dados", (self._build_dimensions, self._build_local_source,)),
            ("Aparência", (self._build_colors,)),
        ))
        actions = QHBoxLayout()
        actions.setSpacing(int(SPACING_SM))
        restore = QPushButton("Restaurar padrão")
        close = QPushButton("Fechar")
        restore.clicked.connect(self.restore_requested.emit)
        close.clicked.connect(self.accept)
        actions.addWidget(restore)
        actions.addStretch()
        actions.addWidget(close)
        root.addLayout(actions)
        # Mesma linguagem visual do menu principal, gerada dos tokens do
        # tema resolvido a partir da config (personalizações preservadas).
        self._tokens = apply_editor_style(self, self.config)

    def _default(self, key: str) -> Any:
        return standings_default(key, self.IS_RELATIVE)

    def _value(self, key: str) -> Any:
        return self.config.get(key, self._default(key))

    def _checked(self, key: str, default: Any = None) -> bool:
        fallback = self._default(key) if default is None else default
        return config_bool(self.config.get(key, fallback), bool(fallback))

    def _build_rules(self) -> None:
        group = QGroupBox("Categorias e regras fixas")
        form = QFormLayout(group)
        text = QLabel(
            "Escolha quantas categorias e linhas deseja ver. A categoria "
            "do jogador aparece por último."
        )
        text.setWordWrap(True)
        form.addRow(text)
        maximum_categories = QSpinBox()
        maximum_categories.setRange(1, 10)
        maximum_categories.setValue(
            int(self.config.get("maximum_categories", 3))
        )
        maximum_categories.valueChanged.connect(
            lambda value: self._set("maximum_categories", value)
        )
        player_rows = QSpinBox()
        player_rows.setRange(1, 10)
        player_rows.setValue(
            int(self.config.get("player_category_rows", 8))
        )
        player_rows.valueChanged.connect(
            lambda value: self._set("player_category_rows", value)
        )
        other_rows = QSpinBox()
        other_rows.setRange(1, 5)
        other_rows.setValue(
            int(self.config.get("other_category_rows", 3))
        )
        other_rows.valueChanged.connect(
            lambda value: self._set("other_category_rows", value)
        )
        form.addRow("Categorias visíveis:", maximum_categories)
        form.addRow("Linhas da categoria do jogador:", player_rows)
        form.addRow("Linhas das outras categorias:", other_rows)
        for key, label in (
            ("show_global_header", "Cabeçalho global:"),
            ("show_column_legend", "Legenda das colunas:"),
            ("position_change_in_class", "Mudança na categoria:"),
        ):
            check = QCheckBox()
            check.setChecked(self._checked(key))
            check.toggled.connect(lambda value, current=key: self._set(current, value))
            form.addRow(label, check)
        header_label = section_label("INFORMAÇÕES DO CABEÇALHO")
        form.addRow(header_label)
        for key, label in (
            ("show_header_session_type", "Tipo da sessão:"),
            ("show_header_session_time", "Tempo da sessão:"),
            ("show_header_server_time", "Horário do jogo:"),
            ("show_header_local_time", "Horário do computador:"),
            ("show_header_grip", "Estado da pista:"),
            ("show_header_track_limits", "Limites de pista:"),
            ("show_header_split", "Split da sessão:"),
        ):
            check = QCheckBox()
            check.setChecked(self._checked(key, True))
            check.toggled.connect(
                lambda value, current=key: self._set(current, value)
            )
            form.addRow(label, check)
        self.layout_content.addWidget(group)

    def _build_columns(self) -> None:
        group = QGroupBox("Colunas")
        form = QFormLayout(group)
        options = (
            ("show_position_change", "Mudança de posição:", True),
            ("show_country_flag", "Bandeira do piloto:", True),
            ("use_flag_images", "Usar imagem da bandeira:", True),
            ("show_badge", "Badge do piloto:", True),
            ("use_badge_images", "Usar imagem do badge:", True),
            ("show_brand_logo", "Logo da marca:", True),
            ("show_car_number", "Número do carro:", True),
            ("show_laps", "Voltas:", True),
            ("show_best_lap", "Melhor volta (BEST):", True),
            ("show_last_lap", "Última volta (LAST):", True),
            ("show_interval", "Intervalo da categoria (INT):", True),
            ("show_delta", "Delta acumulado (DELTA):", False),
            ("show_gap", "Gap:", True),
            ("show_tyre", "Pneu:", True),
            ("show_invalid_lap_status", "Volta inválida:", True),
            ("show_track_limits_column", "Coluna de punição:", True),
            ("show_penalty_column", "Coluna de informação:", True),
            ("detach_penalty_column", "Informação fora do bloco:", True),
            ("show_energy", "Bateria/Energia:", True),
            ("show_damage", "Dano:", True),
        )
        for key, label, default in options:
            if key == "show_delta" and self.IS_RELATIVE:
                continue
            check = QCheckBox()
            check.setChecked(self._checked(key, default))
            check.toggled.connect(lambda value, current=key: self._set(current, value))
            form.addRow(label, check)

        add_default_flag_rows(form, self.config, self._set, self)

        name_format = QComboBox()
        name_format.addItem("Nome completo (Romario Santos)", "full")
        name_format.addItem(
            "Nome + sobrenome abreviado (Romario S.)",
            "first_last_initial",
        )
        name_format.addItem(
            "Nome abreviado + sobrenome (R. Santos)",
            "first_initial_last",
        )
        selected_format = str(self._value("driver_name_format"))
        selected_index = name_format.findData(selected_format)
        name_format.setCurrentIndex(max(0, selected_index))
        name_format.currentIndexChanged.connect(
            lambda _index: self._set(
                "driver_name_format", str(name_format.currentData())
            )
        )
        form.addRow("Formato do nome do piloto:", name_format)

        if not self.IS_RELATIVE:
            delta_laps = QSpinBox()
            delta_laps.setRange(1, 10)
            delta_laps.setValue(int(self._value("delta_sample_laps")))
            delta_laps.valueChanged.connect(
                lambda value: self._set("delta_sample_laps", value)
            )
            form.addRow("Voltas usadas no DELTA:", delta_laps)

            delta_opacity = QDoubleSpinBox()
            delta_opacity.setRange(0.0, 100.0)
            delta_opacity.setDecimals(0)
            delta_opacity.setSingleStep(5.0)
            delta_opacity.setSuffix(" %")
            delta_opacity.setValue(
                float(self._value("delta_background_opacity")) * 100.0
            )
            delta_opacity.valueChanged.connect(
                lambda value: self._set("delta_background_opacity", value / 100.0)
            )
            form.addRow("Opacidade do DELTA:", delta_opacity)
        width_title = section_label("LARGURA INDIVIDUAL DAS COLUNAS")
        form.addRow(width_title)
        width_note = QLabel(
            "Cada largura vale em px na escala do widget e o painel acompanha "
            "a soma das colunas. As outras acompanham automaticamente o "
            "texto e a altura da linha."
        )
        width_note.setObjectName("mutedNote")
        width_note.setWordWrap(True)
        form.addRow(width_note)
        widths = self.config.setdefault("column_widths", {})
        for key, label, default_width in self.COLUMN_WIDTHS:
            if key not in {
                "driver", "flag", "tyre", "badge", "brand"
            }:
                continue
            control = QDoubleSpinBox()
            control.setRange(24.0, 600.0)
            control.setSingleStep(2.0)
            control.setSuffix(" px")
            control.setValue(float(widths.get(key, default_width)))
            control.valueChanged.connect(
                lambda value, current=key: self._set_column_width(current, value)
            )
            form.addRow(label + ":", control)
        self.layout_content.addWidget(group)

    def _build_pit(self) -> None:
        """Aba Pit: todos os controles da célula de pit num lugar só.

        Antes ficavam espalhados (largura no fim da aba Geral, fonte e
        volta da parada no meio de "Tamanho e fonte") e a usuária não
        encontrava as opções novas no editor.
        """
        group = QGroupBox("Pit")
        form = QFormLayout(group)
        note = QLabel(
            "Tempo de pit, volta da parada (só em corrida) e tamanho "
            "da célula de pit."
        )
        note.setObjectName("mutedNote")
        note.setWordWrap(True)
        form.addRow(note)
        show_pit_status = QCheckBox()
        show_pit_status.setChecked(self._checked("show_pit_status", True))
        show_pit_status.toggled.connect(
            lambda value: self._set("show_pit_status", value)
        )
        form.addRow("Tempo/status do pit:", show_pit_status)
        widths = self.config.setdefault("column_widths", {})
        pit_width = QDoubleSpinBox()
        pit_width.setRange(24.0, 600.0)
        pit_width.setSingleStep(2.0)
        pit_width.setSuffix(" px")
        pit_width.setValue(float(widths.get("pit", 90.0)))
        pit_width.valueChanged.connect(
            lambda value: self._set_column_width("pit", value)
        )
        form.addRow("Largura da coluna Tempo do pit:", pit_width)
        pit_status_laps = QSpinBox()
        pit_status_laps.setRange(0, 10)
        pit_status_laps.setSuffix(" voltas")
        pit_status_laps.setValue(
            int(self._value("pit_status_laps"))
        )
        pit_status_laps.valueChanged.connect(
            lambda value: self._set("pit_status_laps", value)
        )
        pit_font_size = QSpinBox()
        pit_font_size.setRange(8, 42)
        pit_font_size.setValue(int(self._value("pit_font_size")))
        pit_font_size.valueChanged.connect(
            lambda value: self._set("pit_font_size", value)
        )
        show_pit_stop_lap = QCheckBox()
        show_pit_stop_lap.setChecked(self._checked("show_pit_stop_lap", True))
        show_pit_stop_lap.toggled.connect(
            lambda value: self._set("show_pit_stop_lap", value)
        )
        pit_alternate_seconds = QDoubleSpinBox()
        pit_alternate_seconds.setRange(0.5, 30.0)
        pit_alternate_seconds.setSingleStep(0.5)
        pit_alternate_seconds.setSuffix(" s")
        pit_alternate_seconds.setValue(
            float(self._value("pit_alternate_seconds"))
        )
        pit_alternate_seconds.valueChanged.connect(
            lambda value: self._set("pit_alternate_seconds", value)
        )
        pit_stop_lap_laps = QSpinBox()
        pit_stop_lap_laps.setRange(0, 10)
        pit_stop_lap_laps.setSuffix(" voltas")
        pit_stop_lap_laps.setValue(int(self._value("pit_stop_lap_laps")))
        pit_stop_lap_laps.valueChanged.connect(
            lambda value: self._set("pit_stop_lap_laps", value)
        )
        form.addRow("Manter tempo do pit por:", pit_status_laps)
        form.addRow("Fonte da célula do pit:", pit_font_size)
        form.addRow("Mostrar volta da parada no pit:", show_pit_stop_lap)
        form.addRow(
            "Alternar tempo/volta do pit a cada:", pit_alternate_seconds
        )
        form.addRow("Manter volta da parada por:", pit_stop_lap_laps)
        if not self.IS_RELATIVE:
            # Relative não desenha o cabeçalho de categoria: o desconto
            # de pit das voltas do cabeçalho seria controle morto aqui.
            planned_pit_loss = QDoubleSpinBox()
            planned_pit_loss.setRange(0.0, 900.0)
            planned_pit_loss.setSingleStep(5.0)
            planned_pit_loss.setDecimals(0)
            planned_pit_loss.setSuffix(" s")
            planned_pit_loss.setValue(
                float(self._value("planned_pit_loss_seconds") or 0.0)
            )
            planned_pit_loss.valueChanged.connect(
                lambda value: self._set(
                    "planned_pit_loss_seconds", value
                )
            )
            form.addRow(
                "Perda prevista no pit (voltas do cabeçalho):",
                planned_pit_loss,
            )
        self.layout_content.addWidget(group)

    def _build_dimensions(self) -> None:
        group = QGroupBox("Tamanho e fonte")
        form = QFormLayout(group)
        background_enabled = QCheckBox()
        background_enabled.setChecked(self._checked("background_enabled"))
        background_enabled.toggled.connect(
            lambda value: self._set("background_enabled", value)
        )
        form.addRow("Fundo geral do widget:", background_enabled)
        font = QComboBox()
        font.addItems(QFontDatabase.families())
        prepare_font_combo(font, self._value("font_name"))
        font.currentTextChanged.connect(lambda value: self._set("font_name", value))
        size = QSpinBox()
        size.setRange(12, 42)
        size.setValue(int(self._value("font_size")))
        size.valueChanged.connect(lambda value: self._set("font_size", value))
        row_height = QDoubleSpinBox()
        row_height.setRange(24.0, 120.0)
        row_height.setValue(float(self._value("row_height")))
        row_height.valueChanged.connect(lambda value: self._set("row_height", value))
        header_height = QDoubleSpinBox()
        header_height.setRange(20.0, 120.0)
        header_height.setValue(float(self._value("global_header_height")))
        header_height.valueChanged.connect(lambda value: self._set("global_header_height", value))
        category_height = QDoubleSpinBox()
        category_height.setRange(20.0, 120.0)
        category_height.setValue(
            float(self._value("category_header_height"))
        )
        category_height.valueChanged.connect(
            lambda value: self._set("category_header_height", value)
        )
        global_header_font = QSpinBox()
        global_header_font.setRange(8, 48)
        global_header_font.setValue(int(self._value("global_header_font_size")))
        global_header_font.valueChanged.connect(
            lambda value: self._set("global_header_font_size", value)
        )
        category_header_font = QSpinBox()
        category_header_font.setRange(8, 48)
        category_header_font.setValue(int(self._value("category_header_font_size")))
        category_header_font.valueChanged.connect(
            lambda value: self._set("category_header_font_size", value)
        )
        legend_font = QSpinBox()
        legend_font.setRange(6, 36)
        legend_font.setValue(int(self._value("column_legend_font_size")))
        legend_font.valueChanged.connect(
            lambda value: self._set("column_legend_font_size", value)
        )
        scale = QDoubleSpinBox()
        scale.setRange(0.40, 2.00)
        scale.setSingleStep(0.05)
        scale.setValue(float(self._value("internal_scale")))
        scale.valueChanged.connect(lambda value: self._set("internal_scale", value))
        tyre_scale = QDoubleSpinBox()
        tyre_scale.setRange(0.70, 2.00)
        tyre_scale.setSingleStep(0.05)
        tyre_scale.setValue(float(self._value("tyre_icon_scale")))
        tyre_scale.valueChanged.connect(
            lambda value: self._set("tyre_icon_scale", value)
        )
        lap_highlight = QDoubleSpinBox()
        lap_highlight.setRange(0.0, 15.0)
        lap_highlight.setSingleStep(0.5)
        lap_highlight.setSuffix(" s")
        lap_highlight.setValue(
            float(self._value("lap_highlight_seconds"))
        )
        lap_highlight.valueChanged.connect(
            lambda value: self._set("lap_highlight_seconds", value)
        )
        position_animation = QCheckBox()
        position_animation.setChecked(
            self._checked("position_animation_enabled", True)
        )
        position_animation.toggled.connect(
            lambda value: self._set("position_animation_enabled", value)
        )
        position_animation_seconds = QDoubleSpinBox()
        position_animation_seconds.setRange(0.5, 10.0)
        position_animation_seconds.setSingleStep(0.5)
        position_animation_seconds.setSuffix(" s")
        position_animation_seconds.setValue(
            float(self._value("position_animation_seconds"))
        )
        position_animation_seconds.valueChanged.connect(
            lambda value: self._set("position_animation_seconds", value)
        )
        auto_fit = QCheckBox()
        auto_fit.setChecked(self._checked("auto_fit_height"))
        auto_fit.toggled.connect(
            lambda value: self._set("auto_fit_height", value)
        )
        opacity = QDoubleSpinBox()
        opacity.setRange(0.10, 1.00)
        opacity.setSingleStep(0.05)
        opacity.setValue(float(self._value("opacity")))
        opacity.valueChanged.connect(lambda value: self._set("opacity", value))
        panel_opacity = QDoubleSpinBox()
        panel_opacity.setRange(0.0, 100.0)
        panel_opacity.setDecimals(0)
        panel_opacity.setSingleStep(5.0)
        panel_opacity.setSuffix(" %")
        panel_opacity.setValue(float(self._value("panel_opacity")) * 100.0)
        panel_opacity.valueChanged.connect(
            lambda value: self._set("panel_opacity", value / 100.0)
        )
        row_opacity = QDoubleSpinBox()
        row_opacity.setRange(0.0, 100.0)
        row_opacity.setDecimals(0)
        row_opacity.setSingleStep(5.0)
        row_opacity.setSuffix(" %")
        row_opacity.setValue(float(self._value("row_opacity")) * 100.0)
        row_opacity.valueChanged.connect(
            lambda value: self._set("row_opacity", value / 100.0)
        )
        player_opacity = QDoubleSpinBox()
        player_opacity.setRange(0.0, 100.0)
        player_opacity.setDecimals(0)
        player_opacity.setSingleStep(5.0)
        player_opacity.setSuffix(" %")
        player_opacity.setValue(
            float(self._value("player_opacity")) * 100.0
        )
        player_opacity.valueChanged.connect(
            lambda value: self._set("player_opacity", value / 100.0)
        )
        panel_margin = QDoubleSpinBox()
        panel_margin.setRange(0.0, 24.0)
        panel_margin.setSingleStep(1.0)
        panel_margin.setSuffix(" px")
        panel_margin.setValue(float(self._value("panel_margin")))
        panel_margin.valueChanged.connect(
            lambda value: self._set("panel_margin", value)
        )
        penalty_gap = QDoubleSpinBox()
        penalty_gap.setRange(0.0, 80.0)
        penalty_gap.setSingleStep(1.0)
        penalty_gap.setSuffix(" px")
        penalty_gap.setValue(float(self._value("penalty_column_gap")))
        penalty_gap.valueChanged.connect(
            lambda value: self._set("penalty_column_gap", value)
        )
        # Pisos/tetos reais do desenho (standings_widget._scale_bounds):
        # oferecer abaixo de 0,20 era prometer escala que nunca vale.
        responsive_min = QDoubleSpinBox()
        responsive_min.setRange(0.20, 1.00)
        responsive_min.setSingleStep(0.01)
        responsive_min.setValue(
            float(self.config.get("responsive_min_scale", 0.22))
        )
        responsive_min.valueChanged.connect(
            lambda value: self._set("responsive_min_scale", value)
        )
        responsive_max = QDoubleSpinBox()
        responsive_max.setRange(1.00, 3.00)
        responsive_max.setSingleStep(0.05)
        responsive_max.setValue(
            float(self.config.get("responsive_max_scale", 2.25))
        )
        responsive_max.valueChanged.connect(
            lambda value: self._set("responsive_max_scale", value)
        )
        render_interval = QDoubleSpinBox()
        render_interval.setRange(0.05, 2.00)
        render_interval.setSingleStep(0.05)
        render_interval.setSuffix(" s")
        render_interval.setValue(
            float(self.config.get("render_interval_seconds", 0.20))
        )
        render_interval.valueChanged.connect(
            lambda value: self._set("render_interval_seconds", value)
        )
        data_hold = QDoubleSpinBox()
        data_hold.setRange(0.0, 10.0)
        data_hold.setSingleStep(0.5)
        data_hold.setSuffix(" s")
        data_hold.setValue(
            float(self.config.get("standings_data_hold_seconds", 2.0))
        )
        data_hold.valueChanged.connect(
            lambda value: self._set("standings_data_hold_seconds", value)
        )
        logo_dir = QLineEdit(str(self._value("logo_directory")))
        logo_dir.editingFinished.connect(lambda: self._set("logo_directory", logo_dir.text().strip()))
        badge_dir = QLineEdit(
            str(self._value("badge_directory"))
        )
        badge_dir.editingFinished.connect(
            lambda: self._set("badge_directory", badge_dir.text().strip())
        )
        form.addRow("Fonte:", font)
        form.addRow("Tamanho da fonte das linhas:", size)
        form.addRow("Altura da linha:", row_height)
        form.addRow("Altura do cabeçalho principal:", header_height)
        form.addRow("Fonte do cabeçalho principal:", global_header_font)
        if not self.IS_RELATIVE:
            # Relative não desenha cabeçalho de categoria: altura/fonte
            # da faixa seriam controles mortos aqui.
            form.addRow("Altura da faixa Categoria/Pilotos/Volta:", category_height)
            form.addRow("Fonte de Categoria/Pilotos/Volta:", category_header_font)
        form.addRow("Fonte da legenda das colunas:", legend_font)
        form.addRow("Escala interna:", scale)
        form.addRow("Tamanho do desenho do pneu:", tyre_scale)
        form.addRow("Destaque de nova melhor volta:", lap_highlight)
        form.addRow(
            "Animação de troca de posição:", position_animation
        )
        form.addRow(
            "Duração da animação de posição:",
            position_animation_seconds,
        )
        form.addRow("Ajustar fundo ao conteúdo:", auto_fit)
        form.addRow("Opacidade geral do widget:", opacity)
        form.addRow("Opacidade do fundo do painel (borda mín. 35%):", panel_opacity)
        form.addRow("Opacidade das linhas e faixas (cabeçalho mín. 92%):", row_opacity)
        form.addRow("Opacidade da linha do piloto:", player_opacity)
        form.addRow("Margem do fundo:", panel_margin)
        form.addRow("Espaçamento da informação fora do bloco:", penalty_gap)
        form.addRow("Escala mínima:", responsive_min)
        form.addRow("Escala máxima:", responsive_max)
        form.addRow("Intervalo de atualização da tela:", render_interval)
        form.addRow("Manter dados sem atualização por:", data_hold)
        form.addRow("Pasta de logos:", logo_dir)
        form.addRow("Pasta de badges:", badge_dir)
        self.layout_content.addWidget(group)

    def _build_local_source(self) -> None:
        group = QGroupBox("Fontes de dados do LMU")
        form = QFormLayout(group)
        enabled = QCheckBox()
        enabled.setChecked(self._checked("enable_local_api"))
        enabled.toggled.connect(lambda value: self._set("enable_local_api", value))
        interval = QDoubleSpinBox()
        # Faixa real do worker (piso de 15 s): oferecer menos era
        # prometer uma atualização que nunca acontecia.
        interval.setRange(LOCAL_POLL_MIN_SECONDS, LOCAL_POLL_MAX_SECONDS)
        interval.setSuffix(" s")
        interval.setValue(float(self._value("local_poll_interval_seconds")))
        interval.valueChanged.connect(lambda value: self._set("local_poll_interval_seconds", value))
        timeout = QDoubleSpinBox()
        timeout.setRange(0.2, 5.0)
        timeout.setSuffix(" s")
        timeout.setValue(float(self._value("local_api_timeout_seconds")))
        timeout.valueChanged.connect(lambda value: self._set("local_api_timeout_seconds", value))
        online = QCheckBox()
        online.setChecked(self._checked("online_enrichment"))
        online.toggled.connect(
            lambda value: self._set("online_enrichment", value)
        )
        cloud = QCheckBox()
        cloud.setChecked(self._checked("use_cloud_profiles"))
        cloud.toggled.connect(
            lambda value: self._set("use_cloud_profiles", value)
        )
        online_interval = QDoubleSpinBox()
        online_interval.setRange(30.0, 3600.0)
        online_interval.setSingleStep(60.0)
        online_interval.setSuffix(" s")
        online_interval.setValue(
            float(self._value("online_refresh_seconds"))
        )
        online_interval.valueChanged.connect(
            lambda value: self._set("online_refresh_seconds", value)
        )
        online_note = QLabel(
            "Pa\u00eds e badge v\u00eam do REST local. "
            "A consulta externa verifica o split da sess\u00e3o."
        )
        online_note.setObjectName("mutedNote")
        online_note.setWordWrap(True)
        form.addRow("REST local:", enabled)
        form.addRow("Atualização:", interval)
        form.addRow("Timeout:", timeout)
        form.addRow("Consulta externa:", online)
        form.addRow("Perfis/split na nuvem (RaceOS):", cloud)
        form.addRow("Atualizar split:", online_interval)
        form.addRow(online_note)
        self.layout_content.addWidget(group)

    def _build_colors(self) -> None:
        group = QGroupBox("Cores principais")
        form = QFormLayout(group)
        labels = {
            "background": "Fundo do painel",
            "header_background": "Cabeçalho global",
            "category_header_background": "Cabeçalho da categoria",
            "legend_background": "Fundo da legenda",
            "text": "Texto",
            "muted": "Texto secundário",
            "row_background": "Linha normal",
            "alternate_row_background": "Linha alternada",
            "player_background": "Fundo da linha do piloto",
            "player_accent": "Marcador do piloto",
            "pit_row_background": "Linha em pit/garagem",
            "row_separator": "Separador das linhas",
            "header_separator": "Divisor do cabeçalho",
            "header_line": "Linha de destaque do cabeçalho",
            "position_gain": "Posição ganha",
            "position_loss": "Posição perdida",
            "personal_best": "Melhor volta",
            "delta_gain": "DELTA — ganhando",
            "delta_loss": "DELTA — perdendo",
            "invalid_lap": "Volta inválida",
            "brand_text": "Texto da marca",
            "column_separator": "Separador das colunas",
            "best_lap": "Melhor volta da sessão",
            "last_lap": "Última volta",
            "energy_high": "Energia alta",
            "energy_mid": "Energia média",
            "energy_low": "Energia baixa",
            "damage_low": "Dano baixo",
            "damage_mid": "Dano médio",
            "damage_high": "Dano alto",
            "badge_staff": "Badge da equipe",
            "badge_creator": "Badge de criador",
            "badge_warning": "Badge de aviso",
            "edit_border": "Borda de edição",
        }
        if self.IS_RELATIVE:
            # Sem cabeçalho de categoria, sem coluna DELTA e sem melhor
            # volta no Relative: estas cores não têm leitor aqui.
            for dead in (
                "category_header_background",
                "delta_gain",
                "delta_loss",
                "personal_best",
                # Relative força BEST/LAST desligados: sem leitor aqui.
                "best_lap",
                "last_lap",
            ):
                labels.pop(dead, None)
            labels["relative_lapping_name"] = (
                "Nome — vai dar volta em você"
            )
            labels["relative_lapped_name"] = (
                "Nome — você vai dar volta nele"
            )
        colors = self.config.setdefault("colors", {})
        for key, label in labels.items():
            value = str(
                colors.setdefault(key, STANDINGS_COLOR_DEFAULTS[key])
            )
            button = QPushButton(value)
            self._style_color_button(button, value)
            button.clicked.connect(lambda checked=False, current=key: self._choose_color(current))
            self.color_buttons[key] = button
            form.addRow(label + ":", button)
        self.layout_content.addWidget(group)
        self._build_badge_palette()
        self._build_class_colors()
        self.layout_content.addStretch()

    def _build_badge_palette(self) -> None:
        """Cores dos badges comuns (colors.badge_palette, lista).

        Badge de equipe/criador/aviso tem cor própria acima; os demais
        caem nesta paleta pela assinatura do nome do badge.
        """
        group = QGroupBox("Cores dos badges comuns")
        form = QFormLayout(group)
        colors = self.config.setdefault("colors", {})
        palette = colors.get("badge_palette")
        if not isinstance(palette, list) or not palette:
            palette = list(STANDINGS_COLOR_DEFAULTS["badge_palette"])
            colors["badge_palette"] = palette
        self.badge_palette_buttons: list[QPushButton] = []
        for index, value in enumerate(palette):
            button = QPushButton(str(value))
            self._style_color_button(button, str(value))
            button.clicked.connect(
                lambda checked=False, current=index:
                self._choose_badge_palette_color(current)
            )
            self.badge_palette_buttons.append(button)
            form.addRow(f"Badge — cor {index + 1}:", button)
        self.layout_content.addWidget(group)

    def _choose_badge_palette_color(self, index: int) -> None:
        colors = self.config.setdefault("colors", {})
        palette = colors.get("badge_palette")
        if not isinstance(palette, list) or not palette:
            palette = list(STANDINGS_COLOR_DEFAULTS["badge_palette"])
            colors["badge_palette"] = palette
        current = QColor(str(palette[index]))
        selected = QColorDialog.getColor(current, self)
        if not selected.isValid():
            return
        value = selected.name(QColor.NameFormat.HexRgb)
        palette[index] = value
        button = self.badge_palette_buttons[index]
        button.setText(value)
        self._style_color_button(button, value)
        self._emit()

    def _build_class_colors(self) -> None:
        """Cor de cada categoria (class_colors), como no editor do mapa.

        Vale na célula de posição (e no cabeçalho da categoria do
        Standings); a chave antiga INV continua valendo para o IC
        enquanto o IC não for personalizado aqui.
        """
        group = QGroupBox("Cores das categorias")
        form = QFormLayout(group)
        class_labels = {
            "IC": "Innovative (IC)",
            "P2E": "LMP2 ELMS (P2E)",
            "HYPERCAR": "Hypercar",
        }
        class_colors = self.config.setdefault("class_colors", {})
        self.class_color_buttons: dict[str, QPushButton] = {}
        for key, display_name, _keywords, default_color in CLASS_DEFINITIONS:
            value = str(
                class_colors.get(key)
                or (class_colors.get("INV") if key == "IC" else None)
                or default_color
            )
            button = QPushButton(value)
            self._style_color_button(button, value)
            button.clicked.connect(
                lambda checked=False, current=key:
                self._choose_class_color(current)
            )
            self.class_color_buttons[key] = button
            form.addRow(class_labels.get(key, display_name) + ":", button)
        self.layout_content.addWidget(group)

    def _choose_class_color(self, key: str) -> None:
        class_colors = self.config.setdefault("class_colors", {})
        button = self.class_color_buttons[key]
        selected = QColorDialog.getColor(QColor(button.text()), self)
        if not selected.isValid():
            return
        value = selected.name(QColor.NameFormat.HexRgb)
        class_colors[key] = value
        button.setText(value)
        self._style_color_button(button, value)
        self._emit()

    def _choose_color(self, key: str) -> None:
        current = QColor(str(self.config.setdefault("colors", {}).get(key, STANDINGS_COLOR_DEFAULTS.get(key, "#FFFFFF"))))
        selected = QColorDialog.getColor(current, self)
        if not selected.isValid():
            return
        value = selected.name(QColor.NameFormat.HexRgb)
        self.config["colors"][key] = value
        self.color_buttons[key].setText(value)
        self._style_color_button(self.color_buttons[key], value)
        self._emit()

    def _style_color_button(self, button: QPushButton, value: str) -> None:
        """Padrao unico de botao de cor (o mesmo de todos os editores)."""
        tokens = getattr(self, "_tokens", None) or resolve_tokens(self.config)
        style_color_button(button, value, tokens.border)

    def _set(self, key: str, value: Any) -> None:
        self.config[key] = value
        self._emit()

    def _set_column_width(self, key: str, value: float) -> None:
        self.config.setdefault("column_widths", {})[key] = float(value)
        self._emit()

    def _emit(self) -> None:
        self.config_changed.emit(deepcopy(self.config))
