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
    QFileDialog,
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
from src.widget.base.units import convert_length_m, length_to_meters, normalize_length_unit

from .map_motion import (
    MAP_FPS_OPTIONS,
    effective_map_fps,
    normalized_leader_text,
)
from src.widget.base.config_defaults import MAP_CLASS_COLOR_DEFAULTS, MAP_COLOR_DEFAULTS, config_bool
from src.widget.base.config_defaults import config_bool


class MapEditor(QDialog):
    config_changed = Signal(dict)
    restore_requested = Signal()

    def __init__(
        self,
        config: dict[str, Any],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        self.config = deepcopy(config)
        self.color_buttons: dict[
            str,
            QPushButton,
        ] = {}
        self.class_color_buttons: dict[
            str,
            QPushButton,
        ] = {}
        self.class_marker_override_widgets: list[QWidget] = []

        self.setWindowTitle(
            "Editar Mapa"
        )
        fit_window_to_screen(self, 620, 840)

        root = QVBoxLayout(self)
        build_editor_tabs(root, self, (
            ("Exibição", (self._build_display, self._build_mapping,)),
            ("Dimensões", (self._build_sizes,)),
            ("Aparência", (self._build_appearance,)),
        ))

        actions = QHBoxLayout()
        rebuild = QPushButton(
            "Reconstruir mapa na próxima volta"
        )
        restore = QPushButton(
            "Restaurar padrão"
        )
        close = QPushButton(
            "Fechar"
        )
        rebuild.clicked.connect(
            self._request_rebuild
        )
        restore.clicked.connect(
            self.restore_requested.emit
        )
        close.clicked.connect(
            self.accept
        )
        actions.addWidget(rebuild)
        actions.addWidget(restore)
        actions.addStretch()
        actions.addWidget(close)
        root.addLayout(actions)
        self._tokens = apply_editor_style(self, self.config)

    def _build_display(self) -> None:
        group = QGroupBox(
            "Elementos do mapa"
        )
        form = QFormLayout(group)

        options = [
            (
                "show_background",
                "Fundo do widget:",
                True,
            ),
            (
                "show_header",
                "Nome e estado da pista:",
                True,
            ),
            (
                "show_map_background",
                "Preenchimento do circuito:",
                True,
            ),
            (
                "show_start_line",
                "Linha de chegada:",
                True,
            ),
            (
                "show_sector_lines",
                "Linhas de setor:",
                True,
            ),
            (
                "show_vehicle_standings",
                "Posição dentro dos carros:",
                True,
            ),
            (
                "enable_multi_class_styling",
                "Cores por categoria:",
                True,
            ),
            (
                "show_position_in_class",
                "Posição da categoria:",
                True,
            ),
            (
                "show_pit_exit_blue_number",
                "Número azul ao sair do box:",
                True,
            ),
            (
                "hide_garage_dnf_cars",
                "Ignorar carros na garagem/DNF:",
                False,
            ),
            (
                "show_overall_leader_marker",
                "Ícone do líder geral:",
                True,
            ),
            (
                "show_class_leader_markers",
                "Ícones dos líderes por categoria:",
                True,
            ),
            (
                "smooth_vehicle_motion",
                "Suavizar movimento dos carros:",
                True,
            ),
            (
                "use_track_distance_positions",
                "Usar posição pelo traçado (mais estável):",
                True,
            ),
            (
                "show_only_same_class",
                "Mostrar somente mesma categoria:",
                False,
            ),
            (
                "lock_aspect_ratio",
                "Manter mapa quadrado:",
                True,
            ),
            (
                "flip_vertical",
                "Inverter eixo vertical:",
                True,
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

        lap_difference = QSpinBox()
        lap_difference.setRange(
            0,
            99,
        )
        lap_difference.setSpecialValueText(
            "Somente mesma volta"
        )
        lap_difference.setValue(
            int(
                self.config.get(
                    "maximum_visible_lap_difference",
                    99,
                )
            )
        )
        lap_difference.valueChanged.connect(
            lambda value:
            self._set(
                "maximum_visible_lap_difference",
                value,
            )
        )
        form.addRow(
            "Diferença máxima de voltas:",
            lap_difference,
        )

        pit_exit_blue_laps = QSpinBox()
        pit_exit_blue_laps.setRange(1, 10)
        pit_exit_blue_laps.setValue(
            max(
                1,
                min(
                    10,
                    int(self.config.get("pit_exit_blue_laps", 2) or 2),
                ),
            )
        )
        pit_exit_blue_laps.valueChanged.connect(
            lambda value: self._set("pit_exit_blue_laps", value)
        )
        form.addRow(
            "Voltas com número azul após o box:",
            pit_exit_blue_laps,
        )

        map_fps = QComboBox()
        for fps in MAP_FPS_OPTIONS:
            map_fps.addItem(f"{fps} FPS", fps)
        map_fps.setCurrentIndex(
            MAP_FPS_OPTIONS.index(
                effective_map_fps(self.config)
            )
        )
        def _choose_map_fps(_index: int, combo=map_fps) -> None:
            # Marca escolha do usuario: 30 FPS escolhido vale, sem a
            # migracao do antigo padrao de fabrica para 60.
            self.config["map_fps_user_set"] = True
            self._set("map_fps", int(combo.currentData()))

        map_fps.currentIndexChanged.connect(_choose_map_fps)
        form.addRow(
            "Atualização do mapa:",
            map_fps,
        )

        self.content_layout.addWidget(
            group
        )

    def _build_mapping(self) -> None:
        group = QGroupBox(
            "Aprendizado e cache da pista"
        )
        form = QFormLayout(group)

        for key, label, default in (
            (
                "save_map_cache",
                "Salvar mapa automaticamente:",
                True,
            ),
            (
                "load_map_cache",
                "Carregar mapa salvo:",
                True,
            ),
        ):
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

        # Comprimento em metros ou polegadas: a tela converte, o
        # valor guardado continua em metros.
        length_unit = normalize_length_unit(
            self.config.get("length_unit", "m"))
        unit_combo = QComboBox()
        unit_combo.addItem("Metros", "m")
        unit_combo.addItem("Polegadas", "in")
        unit_combo.setCurrentIndex(
            max(0, unit_combo.findData(length_unit)))
        unit_combo.currentIndexChanged.connect(
            lambda: self._set(
                "length_unit", unit_combo.currentData()))
        form.addRow("Unidade de comprimento:", unit_combo)

        sample = QDoubleSpinBox()
        sample.setRange(
            convert_length_m(2.0, length_unit),
            convert_length_m(100.0, length_unit),
        )
        sample.setSingleStep(
            convert_length_m(2.0, length_unit)
        )
        sample.setDecimals(2 if length_unit == "in" else 1)
        sample.setSuffix(" in" if length_unit == "in" else " m")
        sample.setValue(
            convert_length_m(
                float(
                    self.config.get(
                        "mapping_sample_distance_m",
                        18.0,
                    )
                ),
                length_unit,
            )
        )
        sample.valueChanged.connect(
            lambda value:
            self._set(
                "mapping_sample_distance_m",
                length_to_meters(value, length_unit),
            )
        )

        minimum_points = QSpinBox()
        minimum_points.setRange(
            30,
            1000,
        )
        minimum_points.setValue(
            int(
                self.config.get(
                    "minimum_mapping_points",
                    120,
                )
            )
        )
        minimum_points.valueChanged.connect(
            lambda value:
            self._set(
                "minimum_mapping_points",
                value,
            )
        )

        coverage = QDoubleSpinBox()
        coverage.setRange(
            95.0,
            98.0,
        )
        coverage.setSuffix(" %")
        coverage.setValue(
            float(
                self.config.get(
                    "minimum_mapping_coverage",
                    0.95,
                )
            )
            * 100.0
        )
        coverage.valueChanged.connect(
            lambda value:
            self._set(
                "minimum_mapping_coverage",
                value / 100.0,
            )
        )

        lateral = QDoubleSpinBox()
        lateral.setRange(
            convert_length_m(5.0, length_unit),
            convert_length_m(100.0, length_unit),
        )
        lateral.setDecimals(2 if length_unit == "in" else 1)
        lateral.setSuffix(" in" if length_unit == "in" else " m")
        lateral.setValue(
            convert_length_m(
                float(
                    self.config.get(
                        "maximum_mapping_path_lateral_m",
                        35.0,
                    )
                ),
                length_unit,
            )
        )
        lateral.valueChanged.connect(
            lambda value:
            self._set(
                "maximum_mapping_path_lateral_m",
                length_to_meters(value, length_unit),
            )
        )

        loop_close = QDoubleSpinBox()
        loop_close.setRange(
            convert_length_m(10.0, length_unit),
            convert_length_m(2000.0, length_unit),
        )
        loop_close.setSingleStep(
            convert_length_m(10.0, length_unit)
        )
        loop_close.setDecimals(2 if length_unit == "in" else 1)
        loop_close.setSuffix(" in" if length_unit == "in" else " m")
        loop_close.setValue(
            convert_length_m(
                float(
                    self.config.get(
                        "loop_close_distance_m",
                        500.0,
                    )
                ),
                length_unit,
            )
        )
        loop_close.valueChanged.connect(
            lambda value:
            self._set(
                "loop_close_distance_m",
                length_to_meters(value, length_unit),
            )
        )

        orientation = QSpinBox()
        orientation.setRange(
            0,
            359,
        )
        orientation.setSuffix("°")
        orientation.setValue(
            int(
                self.config.get(
                    "display_orientation",
                    0,
                )
            )
        )
        orientation.valueChanged.connect(
            lambda value:
            self._set(
                "display_orientation",
                value,
            )
        )

        detail = QSpinBox()
        detail.setRange(
            0,
            4,
        )
        detail.setValue(
            int(
                self.config.get(
                    "display_detail_level",
                    1,
                )
            )
        )
        detail.valueChanged.connect(
            lambda value:
            self._set(
                "display_detail_level",
                value,
            )
        )

        form.addRow(
            "Amostra de coordenadas:",
            sample,
        )
        form.addRow(
            "Mínimo de pontos:",
            minimum_points,
        )
        form.addRow(
            "Cobertura mínima:",
            coverage,
        )
        form.addRow(
            "Lateral máxima para mapear:",
            lateral,
        )
        form.addRow(
            "Distância de fechamento do circuito:",
            loop_close,
        )
        form.addRow(
            "Orientação:",
            orientation,
        )
        form.addRow(
            "Detalhe do traçado:",
            detail,
        )

        self.content_layout.addWidget(
            group
        )

    def _build_sizes(self) -> None:
        group = QGroupBox(
            "Tamanhos e redimensionamento"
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
                "",
            ),
            (
                "responsive_min_scale",
                "Escala mínima:",
                0.25,
                1.00,
                0.05,
                0.48,
                "",
            ),
            (
                "responsive_max_scale",
                "Escala máxima:",
                1.00,
                3.00,
                0.10,
                2.20,
                "",
            ),
            (
                "area_margin",
                "Margem do mapa:",
                8.0,
                80.0,
                2.0,
                24.0,
                " px",
            ),
            (
                "map_width",
                "Espessura do traçado:",
                1.0,
                15.0,
                0.5,
                3.0,
                " px",
            ),
            (
                "map_outline_width",
                "Contorno do traçado:",
                0.0,
                20.0,
                0.5,
                5.0,
                " px",
            ),
            (
                "start_line_length",
                "Comprimento da linha de chegada:",
                0.0,
                60.0,
                1.0,
                18.0,
                " px",
            ),
            (
                "start_line_width",
                "Espessura da linha de chegada:",
                0.0,
                12.0,
                0.5,
                2.0,
                " px",
            ),
            (
                "sector_line_length",
                "Comprimento das linhas de setor:",
                0.0,
                60.0,
                1.0,
                14.0,
                " px",
            ),
            (
                "sector_line_width",
                "Espessura das linhas de setor:",
                0.0,
                12.0,
                0.5,
                2.0,
                " px",
            ),
            (
                "vehicle_size",
                "Tamanho dos carros:",
                7.0,
                40.0,
                1.0,
                18.0,
                " px",
            ),
            (
                "vehicle_number_font_size",
                "Tamanho dos números:",
                5.0,
                32.0,
                1.0,
                10.0,
                " px",
            ),
            (
                "leader_marker_size",
                "Tamanho dos ícones de líder:",
                6.0,
                32.0,
                1.0,
                14.0,
                " px",
            ),
            (
                "vehicle_outline_width",
                "Contorno dos carros:",
                0.0,
                8.0,
                0.5,
                2.0,
                " px",
            ),
            (
                "vehicle_outline_player_width",
                "Espessura do anel do jogador:",
                0.5,
                12.0,
                0.5,
                3.0,
                " px",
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
            spin.setSuffix(suffix)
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

        player_scale = QDoubleSpinBox()
        player_scale.setRange(100.0, 200.0)
        player_scale.setSingleStep(5.0)
        player_scale.setSuffix(" %")
        player_scale.setValue(
            float(self.config.get("player_marker_scale", 1.10)) * 100.0
        )
        player_scale.valueChanged.connect(
            lambda value: self._set(
                "player_marker_scale",
                value / 100.0,
            )
        )
        form.addRow("Destaque de tamanho do jogador:", player_scale)

        self.content_layout.addWidget(
            group
        )

    def _build_appearance(self) -> None:
        group = QGroupBox(
            "Aparência"
        )
        form = QFormLayout(group)

        font_name = QComboBox()
        font_name.addItems(
            QFontDatabase.families()
        )
        prepare_font_combo(
            font_name,
            self.config.get("font_name", "Segoe UI"),
        )
        font_name.currentTextChanged.connect(
            lambda value:
            self._set(
                "font_name",
                value,
            )
        )

        font_size = QSpinBox()
        font_size.setRange(
            8,
            32,
        )
        font_size.setValue(
            int(
                self.config.get(
                    "font_size",
                    14,
                )
            )
        )
        font_size.valueChanged.connect(
            lambda value:
            self._set(
                "font_size",
                value,
            )
        )

        opacity = QDoubleSpinBox()
        opacity.setRange(
            0.10,
            1.00,
        )
        opacity.setSingleStep(
            0.05
        )
        opacity.setValue(
            float(
                self.config.get(
                    "opacity",
                    0.96,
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

        map_opacity = QDoubleSpinBox()
        map_opacity.setRange(
            0.72,
            1.0,
        )
        map_opacity.setSingleStep(
            0.05
        )
        map_opacity.setValue(
            float(
                self.config.get(
                    "map_background_opacity",
                    0.58,
                )
            )
        )
        map_opacity.valueChanged.connect(
            lambda value:
            self._set(
                "map_background_opacity",
                value,
            )
        )

        form.addRow(
            "Fonte:",
            font_name,
        )
        form.addRow(
            "Fonte base:",
            font_size,
        )
        form.addRow(
            "Opacidade do widget:",
            opacity,
        )
        form.addRow(
            "Opacidade interna da pista (mín. 72%):",
            map_opacity,
        )

        labels = {
            "background": "Fundo",
            "border": "Borda",
            "text": "Texto",
            "map": "Traçado",
            "map_outline": "Contorno do traçado",
            "map_background": "Área interna",
            "start_line": "Linha de chegada",
            "sector_line": "Linhas de setor",
            "vehicle_player_marker": "Anel de identificação do jogador",
            "leader_marker_overall": "Cor do emblema do líder geral",
            "vehicle_yellow": "Indicador de bandeira amarela",
            "vehicle_blue": "Indicador de bandeira azul",
            "vehicle_garage_dnf": "Carros na garagem/DNF",
            "vehicle_same_lap": "Carros (sem cores por categoria)",
            "vehicle_text": "Texto dos carros",
            "vehicle_text_player": "Texto do jogador",
            "status_ready": "Status pronto",
            "status_recording": "Status gravando",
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
                    MAP_COLOR_DEFAULTS.get(key, "#FFFFFF"),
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

        leader_icon = QLineEdit(
            normalized_leader_text(
                self.config.get("leader_marker_text", "")
            )
        )
        leader_icon.setPlaceholderText(
            "Padrão: coroa vetorial (deixe vazio)"
        )
        leader_icon.editingFinished.connect(
            lambda: self._set(
                "leader_marker_text",
                leader_icon.text(),
            )
        )
        form.addRow("Símbolo do líder geral:", leader_icon)
        self._add_image_picker(
            form,
            "leader_marker_image",
            "Imagem do líder geral:",
        )
        self._add_image_picker(
            form,
            "player_marker_image",
            "Imagem do marcador do jogador:",
        )

        self.content_layout.addWidget(
            group
        )

        class_group = QGroupBox("Cores das categorias")
        class_form = QFormLayout(class_group)
        class_labels = {
            "IC": "Innovative (IC)",
            "P2E": "LMP2 ELMS (P2E)",
            "HYPERCAR": "Hypercar",
            "LMGT3": "LMGT3",
            "LMGT4": "LMGT4",
            "LMP2": "LMP2",
            "LMP3": "LMP3",
            "GTE": "GTE",
        }
        class_colors = self.config.setdefault("class_colors", {})
        for category, label in class_labels.items():
            default_color = MAP_CLASS_COLOR_DEFAULTS.get(category, "#FFFFFF")
            button = QPushButton(
                str(class_colors.get(category, default_color))
            )
            button.clicked.connect(
                lambda checked=False, current=category:
                self._choose_class_color(current)
            )
            self.class_color_buttons[category] = button
            class_form.addRow(label + ":", button)
        self.content_layout.addWidget(class_group)

        marker_group = QGroupBox("Emblemas dos líderes por categoria")
        marker_form = QFormLayout(marker_group)
        same_marker = QCheckBox("Usar o mesmo emblema em todas as categorias")
        same_marker.setChecked(
            config_bool(self.config.get("same_class_leader_marker", True), True)
        )
        same_marker.toggled.connect(self._set_same_class_marker)
        marker_form.addRow(same_marker)

        shared_text = QLineEdit(
            normalized_leader_text(
                self.config.get("class_leader_marker_text", "")
            )
        )
        shared_text.setPlaceholderText(
            "Padrão: estrelinha vetorial (deixe vazio)"
        )
        shared_text.editingFinished.connect(
            lambda: self._set(
                "class_leader_marker_text",
                shared_text.text().strip(),
            )
        )
        marker_form.addRow("Emblema padrão das categorias:", shared_text)
        self._add_image_picker(
            marker_form,
            "class_leader_marker_image",
            "Imagem padrão das categorias:",
        )

        overrides_group = QGroupBox(
            "Personalização individual (ative o modo individual)"
        )
        overrides_form = QFormLayout(overrides_group)
        marker_texts = self.config.setdefault(
            "class_leader_marker_texts",
            {},
        )
        for category, label in class_labels.items():
            text_edit = QLineEdit(
                normalized_leader_text(marker_texts.get(category, ""))
            )
            text_edit.setPlaceholderText(
                "Herdar emblema padrão (vetorial)"
            )
            text_edit.editingFinished.connect(
                lambda current=category, edit=text_edit:
                self._set_class_marker_text(current, edit.text())
            )
            overrides_form.addRow(label + " — símbolo:", text_edit)
            self.class_marker_override_widgets.append(text_edit)
            image_row = self._add_class_image_picker(
                overrides_form,
                category,
                label + " — imagem:",
            )
            self.class_marker_override_widgets.append(image_row)

        self.content_layout.addWidget(marker_group)
        self.content_layout.addWidget(overrides_group)
        for widget in self.class_marker_override_widgets:
            widget.setEnabled(not same_marker.isChecked())
        self.content_layout.addStretch()

    def _request_rebuild(self) -> None:
        self.config["rebuild_request"] = (
            int(
                self.config.get(
                    "rebuild_request",
                    0,
                )
                or 0
            )
            + 1
        )
        self._emit()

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
                MAP_COLOR_DEFAULTS.get(key, "#FFFFFF"),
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
        self.config["colors"][key] = value
        self.color_buttons[key].setText(
            value
        )
        style_color_button(self.color_buttons[key], value)
        self._emit()

    def _choose_class_color(
        self,
        category: str,
    ) -> None:
        class_colors = self.config.setdefault("class_colors", {})
        current = QColor(class_colors.get(category, MAP_CLASS_COLOR_DEFAULTS.get(category, "#FFFFFF")))
        selected = QColorDialog.getColor(current, self)
        if not selected.isValid():
            return
        value = selected.name(QColor.NameFormat.HexRgb)
        class_colors[category] = value
        self.class_color_buttons[category].setText(value)
        style_color_button(self.class_color_buttons[category], value)
        self._emit()

    def _add_image_picker(
        self,
        form: QFormLayout,
        key: str,
        label: str,
    ) -> None:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        path_edit = QLineEdit(
            str(self.config.get(key, "") or "")
        )
        path_edit.setReadOnly(True)
        path_edit.setPlaceholderText("Sem imagem personalizada")
        select = QPushButton("Escolher…")
        clear = QPushButton("Limpar")
        select.clicked.connect(
            lambda checked=False, current=key, edit=path_edit:
            self._select_image(current, edit)
        )
        clear.clicked.connect(
            lambda checked=False, current=key, edit=path_edit:
            self._set_image_path(current, edit, "")
        )
        layout.addWidget(path_edit, 1)
        layout.addWidget(select)
        layout.addWidget(clear)
        form.addRow(label, row)

    def _select_image(
        self,
        key: str,
        path_edit: QLineEdit,
    ) -> None:
        path, _selected_filter = QFileDialog.getOpenFileName(
            self,
            "Selecione uma imagem",
            path_edit.text(),
            "Imagens (*.png *.jpg *.jpeg *.webp *.bmp)",
        )
        if path:
            self._set_image_path(key, path_edit, path)

    def _set_image_path(
        self,
        key: str,
        path_edit: QLineEdit,
        path: str,
    ) -> None:
        path_edit.setText(path)
        self._set(key, path)

    def _set_same_class_marker(self, enabled: bool) -> None:
        self.config["same_class_leader_marker"] = bool(enabled)
        for widget in self.class_marker_override_widgets:
            widget.setEnabled(not enabled)
        self._emit()

    def _set_class_marker_text(
        self,
        category: str,
        value: str,
    ) -> None:
        self.config.setdefault(
            "class_leader_marker_texts",
            {},
        )[category] = str(value or "").strip()
        self._emit()

    def _set_class_marker_image(
        self,
        category: str,
        path_edit: QLineEdit,
        path: str,
    ) -> None:
        path_edit.setText(path)
        self.config.setdefault(
            "class_leader_marker_images",
            {},
        )[category] = path
        self._emit()

    def _add_class_image_picker(
        self,
        form: QFormLayout,
        category: str,
        label: str,
    ) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        image_paths = self.config.setdefault(
            "class_leader_marker_images",
            {},
        )
        path_edit = QLineEdit(str(image_paths.get(category, "") or ""))
        path_edit.setReadOnly(True)
        path_edit.setPlaceholderText("Herdar imagem padrão")
        select = QPushButton("Escolher…")
        clear = QPushButton("Limpar")
        select.clicked.connect(
            lambda checked=False, current=category, edit=path_edit:
            self._select_class_marker_image(current, edit)
        )
        clear.clicked.connect(
            lambda checked=False, current=category, edit=path_edit:
            self._set_class_marker_image(current, edit, "")
        )
        layout.addWidget(path_edit, 1)
        layout.addWidget(select)
        layout.addWidget(clear)
        form.addRow(label, row)
        return row

    def _select_class_marker_image(
        self,
        category: str,
        path_edit: QLineEdit,
    ) -> None:
        path, _selected_filter = QFileDialog.getOpenFileName(
            self,
            "Selecione uma imagem para o líder da categoria",
            path_edit.text(),
            "Imagens (*.png *.jpg *.jpeg *.webp *.bmp)",
        )
        if path:
            self._set_class_marker_image(category, path_edit, path)

    def _set(
        self,
        key: str,
        value: Any,
    ) -> None:
        self.config[key] = value
        self._emit()

    def _emit(self) -> None:
        self.config_changed.emit(
            deepcopy(self.config)
        )
