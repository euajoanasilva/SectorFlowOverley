from __future__ import annotations

from copy import deepcopy
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog, QComboBox, QDialog, QDoubleSpinBox, QFormLayout,
    QGroupBox, QHBoxLayout, QPushButton, QVBoxLayout, QWidget, QTabWidget,
)

from src.ui.animated_toggle import AnimatedToggle as QCheckBox
from src.i18n import tr
from src.widget.base.editor_layout import (
    add_editor_tab,
    fit_window_to_screen,
)
from src.widget.base.style import apply_editor_style, style_color_button
from src.widget.base.config_defaults import RADAR_COLOR_DEFAULTS, config_bool
from src.widget.base.units import convert_length_m, length_to_meters, normalize_length_unit


class RadarEditor(QDialog):
    config_changed = Signal(dict)
    restore_requested = Signal()

    def __init__(self, config: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = deepcopy(config)
        self.color_buttons: dict[str, QPushButton] = {}
        self.setWindowTitle("Editar Radar")
        fit_window_to_screen(self, 760, 620)
        root = QVBoxLayout(self)
        tabs = QTabWidget()
        root.addWidget(tabs, 1)

        display_page = add_editor_tab(tabs, "Exibição")
        display = QGroupBox("Elementos do radar")
        display_form = QFormLayout(display)
        for key, label, default in (
            ("auto_hide_when_clear", "Ocultar sem carros próximos", True),
            ("show_background", "Mostrar fundo (legibilidade)", False),
            ("show_marks", "Mostrar círculos de distância", True),
            ("use_class_colors", "Cores de classe (como no Standings)", True),
        ):
            box = QCheckBox()
            box.setChecked(config_bool(self.config.get(key, default), default))
            box.toggled.connect(lambda value, current=key: self._set(current, value))
            display_form.addRow(label, box)
        display_page.addWidget(display)
        display_page.addStretch(1)

        range_page = add_editor_tab(tabs, "Distâncias e dimensões")
        dimensions = QGroupBox("Alcance e dimensões dos veículos")
        form = QFormLayout(dimensions)
        # Comprimento em metros ou polegadas: a tela converte, o
        # valor guardado continua em metros.
        length_unit = normalize_length_unit(self.config.get("length_unit", "m"))
        unit_combo = QComboBox()
        unit_combo.addItem("Metros", "m")
        unit_combo.addItem("Polegadas", "in")
        unit_combo.setCurrentIndex(max(0, unit_combo.findData(length_unit)))
        unit_combo.currentIndexChanged.connect(
            lambda: self._set("length_unit", unit_combo.currentData()))
        form.addRow("Unidade de comprimento:", unit_combo)
        for key, label, low, high, step, default in (
            ("radar_radius_m", "Alcance lateral", 5, 40, 1, 15),
            ("vehicle_width_m", "Largura do carro", 1, 4, 0.1, 2),
            ("vehicle_length_m", "Comprimento do carro", 3, 8, 0.1, 5),
            ("nearby_side_distance_m", "Aviso de proximidade", 2, 8, 0.1, 4),
            ("critical_side_distance_m", "Aviso crítico", 1, 5, 0.1, 2.2),
        ):
            spin = QDoubleSpinBox()
            spin.setRange(convert_length_m(low, length_unit),
                          convert_length_m(high, length_unit))
            spin.setSingleStep(convert_length_m(step, length_unit))
            spin.setDecimals(2 if length_unit == "in" else 1)
            spin.setSuffix(" in" if length_unit == "in" else " m")
            # Default de fabrica, nao o minimo da faixa: sem a chave o
            # editor mostrava o minimo e o primeiro toque gravava ele.
            spin.setValue(convert_length_m(
                float(self.config.get(key, default)), length_unit))
            spin.valueChanged.connect(
                lambda value, current=key, unit=length_unit:
                self._set(current, length_to_meters(value, unit)))
            form.addRow(label, spin)
        indicator = QDoubleSpinBox()
        indicator.setRange(1.0, 20.0)
        indicator.setSingleStep(0.5)
        indicator.setDecimals(1)
        indicator.setValue(
            float(self.config.get("indicator_size_multiplier", 8.0))
        )
        indicator.valueChanged.connect(
            lambda value: self._set("indicator_size_multiplier", value)
        )
        form.addRow("Largura do indicador lateral:", indicator)
        range_page.addWidget(dimensions)
        range_page.addStretch(1)

        appearance_page = add_editor_tab(tabs, "Aparência")
        colors_group = QGroupBox("Cores")
        colors_form = QFormLayout(colors_group)
        opacity = QDoubleSpinBox()
        opacity.setRange(0.10, 1.00)
        opacity.setSingleStep(0.05)
        opacity.setDecimals(2)
        opacity.setValue(float(self.config.get("opacity", 1.0)))
        opacity.valueChanged.connect(lambda value: self._set("opacity", value))
        colors_form.addRow("Opacidade:", opacity)
        background_opacity = QDoubleSpinBox()
        background_opacity.setRange(0.88, 1.00)
        background_opacity.setSingleStep(0.01)
        background_opacity.setDecimals(2)
        background_opacity.setValue(
            float(self.config.get("background_opacity", 0.92))
        )
        background_opacity.valueChanged.connect(
            lambda value: self._set("background_opacity", value)
        )
        colors_form.addRow(
            "Opacidade do fundo (mín. 88%):", background_opacity
        )
        for key, label in (
            ("background", "Fundo:"),
            ("border", "Borda:"),
            ("marks", "Círculos de distância:"),
            ("player", "Jogador:"),
            ("leader", "Líder:"),
            ("same_lap", "Mesma volta:"),
            ("laps_ahead", "Voltas à frente:"),
            ("laps_behind", "Voltas atrás:"),
            ("in_pit", "Carro nos boxes:"),
            ("yellow", "Bandeira amarela:"),
            ("blue", "Bandeira azul:"),
            ("vehicle_outline", "Contorno dos carros:"),
            ("nearby", "Aviso de proximidade:"),
            ("critical", "Aviso crítico:"),
            ("edit_border", "Borda de edição:"),
        ):
            value = str(
                self.config.get("colors", {}).get(
                    key, RADAR_COLOR_DEFAULTS.get(key, "#FFFFFF")
                )
            )
            button = QPushButton(value)
            style_color_button(button, value)
            button.clicked.connect(
                lambda _=False, current=key: self._pick_color(current)
            )
            self.color_buttons[key] = button
            colors_form.addRow(label, button)
        appearance_page.addWidget(colors_group)
        appearance_page.addStretch(1)

        actions = QHBoxLayout()
        restore = QPushButton("Restaurar padrão")
        close = QPushButton("Fechar")
        restore.clicked.connect(self.restore_requested.emit)
        close.clicked.connect(self.accept)
        actions.addWidget(restore)
        actions.addStretch()
        actions.addWidget(close)
        root.addLayout(actions)
        self._tokens = apply_editor_style(self, self.config)

    def _set(self, key: str, value: Any) -> None:
        self.config[key] = value
        self.config_changed.emit(deepcopy(self.config))

    def _pick_color(self, key: str) -> None:
        current = QColor(
            str(
                self.config.get("colors", {}).get(
                    key, RADAR_COLOR_DEFAULTS.get(key, "#FFFFFF")
                )
            )
        )
        color = QColorDialog.getColor(
            current, self, tr("Escolher cor"),
            QColorDialog.ColorDialogOption.ShowAlphaChannel,
        )
        if not color.isValid():
            return
        value = color.name(
            QColor.NameFormat.HexArgb if color.alpha() < 255
            else QColor.NameFormat.HexRgb
        )
        self.config.setdefault("colors", {})[key] = value
        button = self.color_buttons[key]
        button.setText(value)
        style_color_button(button, value)
        self.config_changed.emit(deepcopy(self.config))
