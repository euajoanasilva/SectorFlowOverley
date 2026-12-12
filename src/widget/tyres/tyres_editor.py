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

from copy import deepcopy
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtGui import (
    QColor,
    QFontDatabase,
)
from PySide6.QtWidgets import (
    QColorDialog,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from src.ui.animated_toggle import AnimatedToggle as QCheckBox
from src.widget.base.editor_layout import (
    build_editor_tabs,
    fit_window_to_screen,
    prepare_font_combo,
)
from src.widget.base.style import apply_editor_style, style_color_button
from src.widget.base.config_defaults import TYRES_COLOR_DEFAULTS, config_bool
from src.widget.base.config_defaults import config_bool
from .tyres_widget import (
    TYRES_FONT_ELEMENTS,
    tyres_font_name,
    tyres_font_sizes,
)


class TyresEditor(QDialog):
    config_changed = Signal(dict)
    restore_requested = Signal()

    def __init__(
        self,
        config: dict[str, Any],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        self.config = deepcopy(
            config
        )
        self.color_buttons: dict[
            str,
            QPushButton,
        ] = {}

        self.setWindowTitle(
            "Editar Tyres"
        )
        fit_window_to_screen(self, 610, 820)

        root = QVBoxLayout(self)
        build_editor_tabs(root, self, (
            ("Geral", (self._build_data, self._build_units,)),
            ("Temperaturas", (self._build_lmp3_temperature, self._build_lmp2_temperature, self._build_gte_temperature, self._build_gt3_temperature, self._build_hyper_temperature,)),
            ("Alertas", (self._build_thresholds,)),
            ("Layout e aparência", (self._build_responsive, self._build_appearance, self._build_fonts,)),
        ))

        actions = QHBoxLayout()
        restore = QPushButton(
            "Restaurar padrão"
        )
        close = QPushButton(
            "Fechar"
        )
        restore.clicked.connect(
            self.restore_requested.emit
        )
        close.clicked.connect(
            self.accept
        )
        actions.addWidget(restore)
        actions.addStretch()
        actions.addWidget(close)
        root.addLayout(actions)
        # Mesma linguagem do menu principal (tokens do tema resolvido da
        # config), controles >=32px e rolagem sem corte em janela pequena.
        self._tokens = apply_editor_style(self, self.config)

    def _build_data(self) -> None:
        group = QGroupBox(
            "Informações exibidas"
        )
        form = QFormLayout(group)

        options = [
            (
                "show_compound",
                "Composto dianteiro/traseiro:",
                False,
            ),
            (
                "show_position_labels",
                "Identificação FL/FR/RL/RR:",
                True,
            ),
            (
                "show_pressure",
                "Pressão dos pneus:",
                True,
            ),
            (
                "show_surface_temperatures",
                "Temperaturas L/C/R:",
                True,
            ),
            (
                "show_carcass_temperature",
                "Temperatura da carcaça:",
                False,
            ),
            (
                "show_optimal_temperature",
                "Temperatura ótima do jogo:",
                False,
            ),
            (
                "show_brake_pressure",
                "Pressão dos freios:",
                False,
            ),
            (
                "show_tire_load",
                "Carga do pneu:",
                False,
            ),
            (
                "show_grip_fraction",
                "Fração de deslizamento:",
                False,
            ),
            (
                "show_camber",
                "Cambagem:",
                False,
            ),
            (
                "show_toe",
                "Convergência/toe:",
                False,
            ),
            (
                "show_deflection",
                "Deflexão do pneu:",
                False,
            ),
            (
                "show_value_prefixes",
                "Prefixos nos valores:",
                False,
            ),
        ]

        for key, label, default in options:
            check = QCheckBox()
            check.setChecked(
                config_bool(self.config.get(
                        key,
                        default,
                    ), default)
            )
            check.toggled.connect(
                lambda value, current=key:
                self._set(
                    current,
                    value,
                )
            )
            form.addRow(
                label,
                check,
            )

        source = QComboBox()
        source.addItem(
            "Jogo/MFD - carcaça + camada interna",
            "lmu_weighted",
        )
        source.addItem(
            "Camada interna — média",
            "inner_average",
        )
        source.addItem(
            "Camada interna — centro",
            "inner_center",
        )
        source.addItem(
            "Superfície — média",
            "surface_average",
        )
        source.addItem(
            "Superfície — centro",
            "surface_center",
        )
        source.addItem(
            "Carcaça",
            "carcass",
        )
        index = source.findData(
            self.config.get(
                "temperature_source",
                "lmu_weighted",
            )
        )
        source.setCurrentIndex(
            max(0, index)
        )
        source.currentIndexChanged.connect(
            lambda:
            self._set(
                "temperature_source",
                source.currentData(),
            )
        )

        wear = QComboBox()
        wear.addItem(
            "Vida restante — 100% novo",
            "remaining",
        )
        wear.addItem(
            "Desgaste usado — 0% novo",
            "used",
        )
        index = wear.findData(
            self.config.get(
                "wear_display",
                "remaining",
            )
        )
        wear.setCurrentIndex(
            max(0, index)
        )
        wear.currentIndexChanged.connect(
            lambda:
            self._set(
                "wear_display",
                wear.currentData(),
            )
        )

        form.addRow(
            "Temperatura principal:",
            source,
        )
        form.addRow(
            "Exibição do desgaste:",
            wear,
        )
        self.content_layout.addWidget(
            group
        )

    def _build_lmp3_temperature(self) -> None:
        group = QGroupBox("Temperatura especial — LMP3")
        form = QFormLayout(group)

        enabled = QCheckBox()
        enabled.setChecked(
            config_bool(self.config.get("lmp3_temperature_mode", True), True)
        )
        enabled.toggled.connect(
            lambda value: self._set("lmp3_temperature_mode", value)
        )

        source = QComboBox()
        source.addItem("Camada interna — média", "inner_average")
        source.addItem("Média jogo/MFD", "lmu_weighted")
        source.addItem("Carcaça", "carcass")
        source.addItem("Superfície — média", "surface_average")
        source.addItem("Camada interna — centro", "inner_center")
        source.addItem("Superfície — centro", "surface_center")
        index = source.findData(
            self.config.get("lmp3_temperature_source", "inner_average")
        )
        source.setCurrentIndex(max(0, index))
        source.currentIndexChanged.connect(
            lambda: self._set("lmp3_temperature_source", source.currentData())
        )

        form.addRow("Ativar automaticamente no LMP3:", enabled)
        form.addRow("Leitura principal:", source)
        self.content_layout.addWidget(group)

    def _build_lmp2_temperature(self) -> None:
        group = QGroupBox("Temperatura especial — LMP2")
        form = QFormLayout(group)

        enabled = QCheckBox()
        enabled.setChecked(
            config_bool(self.config.get("lmp2_temperature_mode", True), True)
        )
        enabled.toggled.connect(
            lambda value: self._set("lmp2_temperature_mode", value)
        )

        source = QComboBox()
        source.addItem(
            "Perfil do painel do jogo (44% carcaça + 56% interna)",
            "lmp2_panel_weighted",
        )
        source.addItem("Carcaça", "carcass")
        source.addItem("Camada interna — média", "inner_average")
        source.addItem("Média atual do overlay", "lmu_weighted")
        source.addItem("Superfície — ponto mais quente", "surface_peak")
        source.addItem("Superfície — média", "surface_average")
        index = source.findData(
            self.config.get(
                "lmp2_temperature_source", "lmp2_panel_weighted"
            )
        )
        source.setCurrentIndex(max(0, index))
        source.currentIndexChanged.connect(
            lambda: self._set("lmp2_temperature_source", source.currentData())
        )

        form.addRow("Ativar automaticamente no LMP2:", enabled)
        form.addRow("Leitura principal:", source)
        self.content_layout.addWidget(group)

    def _build_gte_temperature(self) -> None:
        group = QGroupBox("Temperatura especial — GTE")
        form = QFormLayout(group)

        enabled = QCheckBox()
        enabled.setChecked(config_bool(self.config.get("gte_profile_mode", True), True))
        enabled.toggled.connect(
            lambda value: self._set("gte_profile_mode", value)
        )

        source = QComboBox()
        source.addItem(
            "Superfície — ponto mais quente (igual ao jogo)",
            "surface_peak",
        )
        source.addItem(
            "Superfície — borda externa (igual ao jogo)",
            "surface_outer",
        )
        source.addItem(
            "Superfície + camada interna — média",
            "surface_inner_average",
        )
        source.addItem("Camada interna — média", "inner_average")
        source.addItem("Superfície — média", "surface_average")
        source.addItem("Carcaça", "carcass")
        source.addItem("Média atual do overlay", "lmu_weighted")
        source.addItem("Camada interna — centro", "inner_center")
        source.addItem("Superfície — centro", "surface_center")
        index = source.findData(
            self.config.get("gte_profile_source", "surface_peak")
        )
        source.setCurrentIndex(max(0, index))
        source.currentIndexChanged.connect(
            lambda: self._set("gte_profile_source", source.currentData())
        )

        keywords = QLineEdit(
            str(self.config.get("gte_profile_detection_keywords", "gte"))
        )
        keywords.setPlaceholderText("gte")
        keywords.editingFinished.connect(
            lambda: self._set(
                "gte_profile_detection_keywords", keywords.text()
            )
        )

        form.addRow("Ativar automaticamente no GTE:", enabled)
        form.addRow("Leitura principal:", source)
        form.addRow("Identificação do carro:", keywords)
        self.content_layout.addWidget(group)

    def _build_hyper_temperature(self) -> None:
        group = QGroupBox("Temperatura especial — Hypercar")
        form = QFormLayout(group)

        enabled = QCheckBox()
        enabled.setChecked(
            config_bool(self.config.get("hyper_temperature_mode", True), True)
        )
        enabled.toggled.connect(
            lambda value: self._set("hyper_temperature_mode", value)
        )

        source = QComboBox()
        source.addItem(
            "Perfil do painel do jogo (42% carcaça + 58% interna)",
            "hyper_panel_weighted",
        )
        source.addItem("Carcaça", "carcass")
        source.addItem("Camada interna — média", "inner_average")
        source.addItem("Média atual do overlay", "lmu_weighted")
        source.addItem("Superfície — ponto mais quente", "surface_peak")
        source.addItem("Superfície — média", "surface_average")
        index = source.findData(
            self.config.get(
                "hyper_temperature_source", "hyper_panel_weighted"
            )
        )
        source.setCurrentIndex(max(0, index))
        source.currentIndexChanged.connect(
            lambda: self._set("hyper_temperature_source", source.currentData())
        )

        form.addRow("Ativar automaticamente no Hypercar:", enabled)
        form.addRow("Leitura principal:", source)
        self.content_layout.addWidget(group)

    def _build_gt3_temperature(self) -> None:
        group = QGroupBox("Temperatura especial — GT3")
        form = QFormLayout(group)

        enabled = QCheckBox()
        enabled.setChecked(
            config_bool(self.config.get("gt3_temperature_mode", True), True)
        )
        enabled.toggled.connect(
            lambda value: self._set("gt3_temperature_mode", value)
        )

        source = QComboBox()
        source.addItem(
            "Perfil do painel do jogo (média interna)",
            "inner_average",
        )
        source.addItem("Carcaça", "carcass")
        source.addItem("Média atual do overlay", "lmu_weighted")
        source.addItem("Superfície — ponto mais quente", "surface_peak")
        source.addItem("Superfície — média", "surface_average")
        index = source.findData(
            self.config.get("gt3_temperature_source", "inner_average")
        )
        source.setCurrentIndex(max(0, index))
        source.currentIndexChanged.connect(
            lambda: self._set("gt3_temperature_source", source.currentData())
        )

        form.addRow("Ativar automaticamente no GT3:", enabled)
        form.addRow("Leitura principal:", source)
        self.content_layout.addWidget(group)

    def _build_units(self) -> None:
        group = QGroupBox(
            "Unidades"
        )
        form = QFormLayout(group)

        temperature = QComboBox()
        temperature.addItem(
            "Celsius",
            "C",
        )
        temperature.addItem(
            "Fahrenheit",
            "F",
        )
        temperature.addItem(
            "Kelvin",
            "K",
        )
        index = temperature.findData(
            str(
                self.config.get(
                    "temperature_unit",
                    "C",
                )
            ).upper()
        )
        temperature.setCurrentIndex(
            max(0, index)
        )
        temperature.currentIndexChanged.connect(
            lambda:
            self._set(
                "temperature_unit",
                temperature.currentData(),
            )
        )

        pressure = QComboBox()
        pressure.addItem(
            "kPa",
            "kpa",
        )
        pressure.addItem(
            "PSI",
            "psi",
        )
        pressure.addItem(
            "bar",
            "bar",
        )
        index = pressure.findData(
            str(
                self.config.get(
                    "pressure_unit",
                    "kpa",
                )
            ).lower()
        )
        pressure.setCurrentIndex(
            max(0, index)
        )
        pressure.currentIndexChanged.connect(
            lambda:
            self._set(
                "pressure_unit",
                pressure.currentData(),
            )
        )

        form.addRow(
            "Temperatura:",
            temperature,
        )
        form.addRow(
            "Pressão:",
            pressure,
        )
        self.content_layout.addWidget(
            group
        )

    def _build_thresholds(self) -> None:
        group = QGroupBox(
            "Faixas de temperatura"
        )
        form = QFormLayout(group)

        mode = QComboBox()
        mode.addItem(
            "Temperatura ótima fornecida pelo LMU",
            "optimal",
        )
        mode.addItem(
            "Limites fixos da referência",
            "fixed",
        )
        index = mode.findData(
            self.config.get(
                "temperature_color_mode",
                "optimal",
            )
        )
        mode.setCurrentIndex(
            max(0, index)
        )
        mode.currentIndexChanged.connect(
            lambda:
            self._set(
                "temperature_color_mode",
                mode.currentData(),
            )
        )
        form.addRow(
            "Cores do pneu:",
            mode,
        )

        settings = [
            (
                "tyre_cold_limit_c",
                "Pneu: fim do azul (modo fixo):",
                0.0,
                150.0,
                70.0,
            ),
            (
                "tyre_optimal_limit_c",
                "Pneu: fim do verde (modo fixo):",
                0.0,
                180.0,
                90.0,
            ),
            (
                "tyre_warm_limit_c",
                "Pneu: fim do amarelo (modo fixo):",
                0.0,
                220.0,
                100.0,
            ),
            (
                "brake_cool_limit_c",
                "Freio: fim do frio:",
                0.0,
                1200.0,
                200.0,
            ),
            (
                "brake_optimal_limit_c",
                "Freio: fim do verde:",
                0.0,
                1500.0,
                500.0,
            ),
            (
                "brake_hot_limit_c",
                "Freio: fim do laranja:",
                0.0,
                1800.0,
                700.0,
            ),
        ]

        for (
            key,
            label,
            minimum,
            maximum,
            default,
        ) in settings:
            spin = QDoubleSpinBox()
            spin.setRange(
                minimum,
                maximum,
            )
            spin.setSingleStep(
                5.0
            )
            spin.setSuffix(" °C")
            spin.setValue(
                float(
                    self.config.get(
                        key,
                        default,
                    )
                )
            )
            spin.valueChanged.connect(
                lambda value, current=key:
                self._set(
                    current,
                    value,
                )
            )
            form.addRow(
                label,
                spin,
            )

        self.content_layout.addWidget(
            group
        )

    def _build_responsive(self) -> None:
        group = QGroupBox(
            "Redimensionamento"
        )
        form = QFormLayout(group)

        settings = [
            (
                "internal_scale",
                "Escala interna:",
                0.50,
                2.00,
                0.05,
                1.0,
            ),
            (
                "responsive_min_scale",
                "Escala mínima:",
                0.25,
                1.00,
                0.05,
                0.55,
            ),
            (
                "responsive_max_scale",
                "Escala máxima:",
                1.00,
                3.00,
                0.10,
                2.20,
            ),
        ]

        for (
            key,
            label,
            minimum,
            maximum,
            step,
            default,
        ) in settings:
            spin = QDoubleSpinBox()
            spin.setRange(
                minimum,
                maximum,
            )
            spin.setSingleStep(step)
            spin.setValue(
                float(
                    self.config.get(
                        key,
                        default,
                    )
                )
            )
            spin.valueChanged.connect(
                lambda value, current=key:
                self._set(
                    current,
                    value,
                )
            )
            form.addRow(
                label,
                spin,
            )

        tyre_width = QSpinBox()
        tyre_width.setRange(45, 140)
        tyre_width.setValue(
            int(
                self.config.get(
                    "tyre_base_width",
                    70,
                )
            )
        )
        tyre_width.valueChanged.connect(
            lambda value:
            self._set(
                "tyre_base_width",
                value,
            )
        )

        tyre_height = QSpinBox()
        tyre_height.setRange(60, 190)
        tyre_height.setValue(
            int(
                self.config.get(
                    "tyre_base_height",
                    105,
                )
            )
        )
        tyre_height.valueChanged.connect(
            lambda value:
            self._set(
                "tyre_base_height",
                value,
            )
        )

        form.addRow(
            "Largura base do pneu:",
            tyre_width,
        )
        form.addRow(
            "Altura base do pneu:",
            tyre_height,
        )

        self.content_layout.addWidget(
            group
        )

    def _build_appearance(self) -> None:
        group = QGroupBox(
            "Aparência"
        )
        form = QFormLayout(group)

        show_background = QCheckBox()
        show_background.setChecked(
            config_bool(self.config.get(
                    "show_background",
                    True,
                ), True)
        )
        show_background.toggled.connect(
            lambda value: self._set(
                "show_background",
                value,
            )
        )

        panel_margin = QDoubleSpinBox()
        panel_margin.setRange(0.0, 24.0)
        panel_margin.setSingleStep(1.0)
        panel_margin.setSuffix(" px")
        panel_margin.setValue(
            float(
                self.config.get(
                    "panel_margin",
                    4.0,
                )
            )
        )
        panel_margin.valueChanged.connect(
            lambda value: self._set(
                "panel_margin",
                value,
            )
        )

        opacity = QDoubleSpinBox()
        opacity.setRange(0.10, 1.00)
        opacity.setSingleStep(0.05)
        opacity.setValue(
            float(
                self.config.get(
                    "opacity",
                    1.0,
                )
            )
        )
        opacity.valueChanged.connect(
            lambda value:
            self._set(
                "opacity",
                value,
            )
        )

        form.addRow(
            "Exibir fundo do painel:",
            show_background,
        )
        form.addRow(
            "Margem do fundo:",
            panel_margin,
        )
        form.addRow(
            "Opacidade:",
            opacity,
        )

        labels = {
            "background": "Fundo",
            "border": "Borda",
            "text": "Texto",
            "muted": "Texto secundário",
            "tyre_cold": "Pneu frio",
            "tyre_optimal": "Pneu ideal",
            "tyre_warm": "Pneu quente",
            "tyre_hot": "Pneu crítico",
            "brake_cold": "Freio frio",
            "brake_optimal": "Freio ideal",
            "brake_hot": "Freio quente",
            "brake_critical": "Freio crítico",
            "wear_new": "Desgaste novo",
            "wear_good": "Desgaste bom",
            "wear_warning": "Desgaste atenção",
            "wear_critical": "Desgaste crítico",
            "flat": "Pneu furado",
            "detached": "Roda solta",
            "warning": "Avisos",
            "edit_border": "Borda de edição",
        }

        for key, label in labels.items():
            button = QPushButton(
                self.config
                .setdefault(
                    "colors",
                    {},
                )
                .get(
                    key,
                    TYRES_COLOR_DEFAULTS.get(key, "#FFFFFF"),
                )
            )
            button.clicked.connect(
                lambda checked=False, current=key:
                self._choose_color(
                    current
                )
            )
            self.color_buttons[key] = button
            form.addRow(
                label + ":",
                button,
            )

        self.content_layout.addWidget(
            group
        )
        self.content_layout.addStretch()

    def _build_fonts(self) -> None:
        # Fonte e tamanho próprios de cada texto: aumentar o freio
        # não mexe no pneu e vice-versa. Sem chave própria salva, o
        # controle nasce no valor derivado da configuração antiga,
        # então abrir o editor não muda o visual.
        group = QGroupBox(
            "Fontes separadas"
        )
        form = QFormLayout(group)
        labels = {
            "tyre_temp": "Temperatura do pneu:",
            "brake_temp": "Temperatura do freio:",
            "wear": "Desgaste (porcentagem):",
            "pressure": "Pressão:",
            "surface": "Superfície L/C/R:",
            "position": "Posição da roda:",
            "detail": "Detalhes (carcaça/ótima/extra):",
            "brake_pressure": "Pressão do freio:",
            "compound": "Composto:",
            "status": "Avisos e status:",
        }
        sizes = tyres_font_sizes(self.config, 1.0)
        families = QFontDatabase.families()
        for element in TYRES_FONT_ELEMENTS:
            combo = QComboBox()
            combo.addItems(families)
            prepare_font_combo(
                combo,
                tyres_font_name(self.config, element),
            )
            combo.currentTextChanged.connect(
                lambda value, current=element: self._set(
                    f"{current}_font_name",
                    value,
                )
            )
            size = QSpinBox()
            size.setRange(6, 48)
            size.setSuffix(" px")
            size.setValue(sizes[element])
            size.valueChanged.connect(
                lambda value, current=element: self._set(
                    f"{current}_font_size",
                    value,
                )
            )
            row = QHBoxLayout()
            row.addWidget(combo, 1)
            row.addWidget(size)
            form.addRow(labels[element], row)

        self.content_layout.addWidget(
            group
        )

    def _choose_color(
        self,
        key: str,
    ) -> None:
        current = QColor(
            self.config
            .setdefault(
                "colors",
                {},
            )
            .get(
                key,
                TYRES_COLOR_DEFAULTS.get(key, "#FFFFFF"),
            )
        )
        selected = QColorDialog.getColor(
            current,
            self,
        )

        if not selected.isValid():
            return

        value = selected.name(
            QColor.NameFormat.HexRgb
        )
        self.config["colors"][key] = (
            value
        )
        self.color_buttons[key].setText(
            value
        )
        style_color_button(self.color_buttons[key], value)
        self._emit()

    def _set(
        self,
        key: str,
        value: Any,
    ) -> None:
        self.config[key] = value
        self._emit()

    def _emit(self) -> None:
        self.config_changed.emit(
            deepcopy(
                self.config
            )
        )
