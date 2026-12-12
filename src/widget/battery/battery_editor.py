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
from src.widget.base.config_defaults import BATTERY_COLOR_DEFAULTS, config_bool
from src.widget.base.config_defaults import config_bool


class BatteryEditor(QDialog):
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
        self._toggles: dict[str, QCheckBox] = {}
        self._toggle_controls: dict[str, list[QCheckBox]] = {}

        self.setWindowTitle(
            "Editar Battery"
        )
        fit_window_to_screen(self, 610, 800)

        root = QVBoxLayout(self)
        build_editor_tabs(root, self, (
            ("Geral", (self._build_data,)),
            ("Comparação", (self._build_tracking,)),
            ("Layout", (self._build_responsive,)),
            ("Aparência", (self._build_appearance,)),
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

    def _toggle(self, form, key, label, default):
        check = QCheckBox()
        check.setChecked(config_bool(self.config.get(key, default), default))
        check.toggled.connect(lambda value, current=key: self._set(current, value))
        form.addRow(label, check)
        self._toggles.setdefault(key, check)
        self._toggle_controls.setdefault(key, []).append(check)
        return check

    def _group(self, title, options):
        group = QGroupBox(title)
        form = QFormLayout(group)
        for key, label, default in options:
            self._toggle(form, key, label, default)
        self.content_layout.addWidget(group)
        return form

    def _build_data(self) -> None:
        form = self._group("Exibição", [
            ("hide_when_unavailable", "Ocultar em carro sem híbrido:", True),
            ("always_show", "Forçar exibição:", False),
        ])
        source = QComboBox()
        for label, data in (("Automático", "auto"),
                            ("Battery Charge Fraction", "battery_fraction"),
                            ("State of Charge", "state_of_charge"),
                            ("Virtual Energy", "virtual_energy")):
            source.addItem(label, data)
        source.setCurrentIndex(max(0, source.findData(
            self.config.get("charge_source", "auto"))))
        source.currentIndexChanged.connect(
            lambda: self._set("charge_source", source.currentData()))
        form.addRow("Fonte da carga:", source)
        self._toggle(form, "allow_virtual_energy_fallback",
                     "Usar Virtual Energy se faltar a carga:", False)
        temp_unit = QComboBox()
        for label, code in (("Celsius", "C"), ("Kelvin", "K"), ("Fahrenheit", "F")):
            temp_unit.addItem(label, code)
        temp_unit.setCurrentIndex(max(0, temp_unit.findData(
            str(self.config.get("temperature_unit", "C")).upper())))
        temp_unit.currentIndexChanged.connect(
            lambda: self._set("temperature_unit", temp_unit.currentData()))
        form.addRow("Unidade de temperatura:", temp_unit)
        model = QComboBox()
        for label, data in (("Personalizado", "custom"),
                            ("Porcentagem grande", "percent"),
                            ("kW com setinha", "kw_arrow"),
                            ("Painel completo híbrido", "full")):
            model.addItem(label, data)
        model.setCurrentIndex(max(0, model.findData(
            self.config.get("display_model", "custom"))))
        model.currentIndexChanged.connect(
            lambda: self._set_model(model.currentData()))
        form.addRow("Modelo de exibição:", model)
        # Mesmo interruptor da aba Aparencia, aqui do lado do
        # modelo: desligar deixa so a bateria e a porcentagem,
        # transparente, sem a caixa preta ao redor.
        self._toggle(form, "background_enabled", "Fundo do widget:", True)
        self._toggle(form, "show_section_titles",
                     "Títulos das seções:", True)

        # Grupos na mesma ordem das secoes do painel: volta,
        # energia, motor. Cada bloco liga/desliga sozinho, tambem
        # no modelo completo.
        self._group("Volta e comparação", [
            ("show_current_lap_use", "Consumo da volta atual:", True),
            ("show_last_lap_use", "Consumo da última volta:", True),
            ("show_delta_vs_last", "Diferença para última volta:", True),
            ("show_comparison_bar", "Barra comparativa:", True),
        ])
        self._group("Energia", [
            ("show_drain", "Descarga acumulada:", True),
            ("show_regen", "Regeneração acumulada:", True),
            ("show_projected_use", "Estimativa por volta:", True),
            ("show_laps_remaining", "Voltas restantes estimadas:", True),
        ])
        self._group("Motor e detalhes", [
            ("show_motor_power", "Potência do motor elétrico:", True),
            ("show_regen_kw", "Regeneração em kW:", True),
            ("show_motor_temperature", "Temperatura do motor:", True),
            ("show_virtual_energy", "Virtual Energy:", False),
            ("show_lap_progress", "Progresso da volta:", False),
        ])
        self._group("Dentro da bateria", [
            ("gauge_show_motor_power", "Motor dentro da bateria:", False),
            ("gauge_show_regen_kw",
             "Regeneração dentro da bateria:", False),
            ("gauge_show_delta", "Diferença dentro da bateria:", False),
            ("gauge_show_laps_remaining",
             "Voltas restantes dentro da bateria:", False),
            ("gauge_show_motor_temperature",
             "Temperatura dentro da bateria:", False),
            ("gauge_show_virtual_energy",
             "Virtual Energy dentro da bateria:", False),
        ])
        self.content_layout.addStretch()

    def _build_tracking(self) -> None:
        group = QGroupBox(
            "Comparação entre voltas"
        )
        form = QFormLayout(group)

        settings = [
            (
                "sample_distance_m",
                "Amostra a cada:",
                5.0,
                250.0,
                5.0,
                25.0,
                " m",
            ),
            (
                "comparison_max_delta_pct",
                "Escala máxima da barra:",
                0.1,
                10.0,
                0.1,
                2.0,
                " %",
            ),
            (
                "projection_min_progress",
                "Projeção após:",
                0.05,
                0.90,
                0.05,
                0.15,
                "",
            ),
            (
                "maximum_valid_step_pct",
                "Mudança máxima por leitura:",
                0.1,
                20.0,
                0.5,
                5.0,
                " %",
            ),
        ]

        for (
            key,
            label,
            minimum,
            maximum,
            step,
            default,
            suffix,
        ) in settings:
            spin = QDoubleSpinBox()
            spin.setRange(
                minimum,
                maximum,
            )
            spin.setSingleStep(
                step
            )
            spin.setValue(
                float(
                    self.config.get(
                        key,
                        default,
                    )
                )
            )
            spin.setSuffix(
                suffix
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

        minimum_samples = QSpinBox()
        minimum_samples.setRange(2, 200)
        minimum_samples.setValue(
            int(self.config.get("minimum_lap_samples", 8))
        )
        minimum_samples.valueChanged.connect(
            lambda value: self._set("minimum_lap_samples", value)
        )
        form.addRow("Amostras mínimas por volta:", minimum_samples)

        ignore_pit = QCheckBox()
        ignore_pit.setChecked(
            config_bool(self.config.get(
                    "ignore_pit_charge_changes",
                    True,
                ), True)
        )
        ignore_pit.toggled.connect(
            lambda value:
            self._set(
                "ignore_pit_charge_changes",
                value,
            )
        )
        form.addRow(
            "Ignorar mudanças no box:",
            ignore_pit,
        )

        low = QDoubleSpinBox()
        low.setRange(0.0, 50.0)
        low.setSuffix(" %")
        low.setValue(
            float(
                self.config.get(
                    "low_battery_threshold",
                    10.0,
                )
            )
        )
        low.valueChanged.connect(
            lambda value:
            self._set(
                "low_battery_threshold",
                value,
            )
        )

        high = QDoubleSpinBox()
        high.setRange(50.0, 100.0)
        high.setSuffix(" %")
        high.setValue(
            float(
                self.config.get(
                    "high_battery_threshold",
                    95.0,
                )
            )
        )
        high.valueChanged.connect(
            lambda value:
            self._set(
                "high_battery_threshold",
                value,
            )
        )

        form.addRow(
            "Alerta de bateria baixa:",
            low,
        )
        form.addRow(
            "Bateria alta:",
            high,
        )
        self.content_layout.addWidget(group)

        arrow_group = QGroupBox("Setinha da diferença")
        arrow_form = QFormLayout(arrow_group)
        self._toggle(arrow_form, "show_delta_arrow",
                     "Mostrar setinha de variação:", True)
        position = QComboBox()
        position.addItem("Antes do valor", "before")
        position.addItem("Depois do valor", "after")
        position.setCurrentIndex(max(0, position.findData(
            self.config.get("delta_arrow_position", "before"))))
        position.currentIndexChanged.connect(
            lambda: self._set("delta_arrow_position", position.currentData()))
        arrow_form.addRow("Posição da setinha:", position)
        self.content_layout.addWidget(arrow_group)
        self.content_layout.addStretch()

    def _build_responsive(self) -> None:
        group = QGroupBox(
            "Redimensionamento"
        )
        form = QFormLayout(group)

        for (
            key,
            label,
            minimum,
            maximum,
            step,
            default,
        ) in (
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
        ):
            spin = QDoubleSpinBox()
            spin.setRange(
                minimum,
                maximum,
            )
            spin.setSingleStep(
                step
            )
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

        gauge_width = QSpinBox()
        gauge_width.setRange(35, 130)
        gauge_width.setValue(
            int(
                self.config.get(
                    "battery_base_width",
                    62,
                )
            )
        )
        gauge_width.valueChanged.connect(
            lambda value:
            self._set(
                "battery_base_width",
                value,
            )
        )

        gauge_height = QSpinBox()
        gauge_height.setRange(
            80,
            280,
        )
        gauge_height.setValue(
            int(
                self.config.get(
                    "battery_base_height",
                    154,
                )
            )
        )
        gauge_height.valueChanged.connect(
            lambda value:
            self._set(
                "battery_base_height",
                value,
            )
        )

        form.addRow(
            "Largura base da bateria:",
            gauge_width,
        )
        form.addRow(
            "Altura base da bateria:",
            gauge_height,
        )
        self.content_layout.addWidget(
            group
        )

    def _build_appearance(self) -> None:
        group = QGroupBox("Fundo e contorno")
        form = QFormLayout(group)
        self._toggle(form, "background_enabled", "Fundo do widget:", True)
        self._toggle(form, "panel_background_enabled",
                     "Fundo dos painéis:", True)
        opacity = QDoubleSpinBox()
        opacity.setRange(0.10, 1.00)
        opacity.setSingleStep(0.05)
        opacity.setValue(float(self.config.get("opacity", 1.0)))
        opacity.valueChanged.connect(lambda v: self._set("opacity", v))
        form.addRow("Opacidade:", opacity)
        # Piso de 0.88 = legible_panel_opacity do widget; sem a chave
        # salva vale o mesmo 0.94 que o widget usa ao ler.
        for key, label in (
                ("background_opacity", "Opacidade do fundo:"),
                ("panel_opacity", "Opacidade do fundo do painel:")):
            spin = QDoubleSpinBox()
            spin.setRange(0.88, 1.00)
            spin.setSingleStep(0.01)
            spin.setDecimals(2)
            spin.setValue(float(self.config.get(key, 0.94)))
            spin.valueChanged.connect(
                lambda v, current=key: self._set(current, v))
            form.addRow(label, spin)
        for key, label, lo, hi, default in (
                ("gauge_border_width", "Espessura do contorno:", 1, 8, 3),
                ("gauge_corner_radius", "Arredondamento dos cantos:", 0, 30, 10)):
            spin = QSpinBox()
            spin.setRange(lo, hi)
            spin.setValue(int(self.config.get(key, default)))
            spin.valueChanged.connect(
                lambda v, current=key: self._set(current, v))
            form.addRow(label, spin)
        self.content_layout.addWidget(group)

        group = QGroupBox("Fonte")
        form = QFormLayout(group)
        font_name = QComboBox()
        font_name.addItems(QFontDatabase.families())
        prepare_font_combo(font_name, self.config.get("font_name", "Segoe UI"))
        font_name.currentTextChanged.connect(
            lambda v: self._set("font_name", v))
        form.addRow("Fonte:", font_name)
        font_size = QSpinBox()
        font_size.setRange(8, 36)
        font_size.setValue(int(self.config.get("font_size", 14)))
        font_size.valueChanged.connect(lambda v: self._set("font_size", v))
        form.addRow("Fonte base:", font_size)
        self.content_layout.addWidget(group)

        color_groups = (
            ("Cores do fundo e painéis", {
                "background": "Fundo", "panel": "Painéis",
                "border": "Borda", "bar_background": "Fundo da barra",
                "bar_center": "Centro da barra",
                "edit_border": "Borda de edição"}),
            ("Cores do texto", {
                "title": "Título", "text": "Texto",
                "muted": "Texto secundário", "accent": "Destaque"}),
            ("Cores da carga e contorno", {
                "normal": "Carga normal", "high": "Carga alta",
                "low": "Carga baixa", "regen": "Regeneração",
                "gauge_border": "Contorno da bateria",
                "gauge_empty": "Parte vazia da bateria",
                "gauge_terminal": "Terminal da bateria"}),
            ("Cores da comparação e modos", {
                "better": "Menos consumo", "worse": "Mais consumo",
                "delta_arrow_up": "Setinha para cima",
                "delta_arrow_down": "Setinha para baixo",
                "mode_boost": "Modo boost",
                "mode_regen": "Modo regeneração",
                "mode_idle": "Modo inativo"}),
        )
        for title, labels in color_groups:
            group = QGroupBox(title)
            form = QFormLayout(group)
            for key, label in labels.items():
                value = self.config.setdefault("colors", {}).get(
                    key, BATTERY_COLOR_DEFAULTS.get(key, "#FFFFFF"))
                button = QPushButton(value)
                style_color_button(button, value)
                button.clicked.connect(
                    lambda checked=False, current=key:
                    self._choose_color(current))
                self.color_buttons[key] = button
                form.addRow(label + ":", button)
            self.content_layout.addWidget(group)
        self.content_layout.addStretch()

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
                BATTERY_COLOR_DEFAULTS.get(key, "#FFFFFF"),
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

    def _set_model(self, model: str) -> None:
        self.config["display_model"] = model
        if model == "full":
            # Painel completo liga os blocos principais uma vez;
            # depois cada bloco pode ser desligado sozinho.
            for key in ("show_current_lap_use", "show_last_lap_use",
                        "show_delta_vs_last", "show_comparison_bar",
                        "show_drain", "show_regen",
                        "show_projected_use", "show_laps_remaining",
                        "show_motor_power", "show_regen_kw",
                        "show_motor_temperature"):
                self.config[key] = True
                for toggle in self._toggle_controls.get(key, []):
                    toggle.blockSignals(True)
                    toggle.setChecked(True)
                    toggle.blockSignals(False)
        self._emit()

    def _set(
        self,
        key: str,
        value: Any,
    ) -> None:
        self.config[key] = value
        # Interruptor repetido em duas abas (fundo do widget):
        # os dois mostram sempre o mesmo estado.
        for toggle in self._toggle_controls.get(key, []):
            if toggle.isChecked() != bool(value):
                toggle.blockSignals(True)
                toggle.setChecked(bool(value))
                toggle.blockSignals(False)
        self._emit()

    def _emit(self) -> None:
        self.config_changed.emit(
            deepcopy(
                self.config
            )
        )
