from __future__ import annotations

from copy import deepcopy
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QGroupBox,
    QHBoxLayout, QPushButton, QVBoxLayout, QWidget, QTabWidget,
)

from src.ui.animated_toggle import AnimatedToggle as QCheckBox
from src.widget.base.editor_layout import (
    add_editor_tab,
    fit_window_to_screen,
)
from src.widget.base.style import apply_editor_style
from src.widget.base.config_defaults import config_bool
from src.widget.base.units import convert_length_m, length_to_meters, normalize_length_unit


class RadarEditor(QDialog):
    config_changed = Signal(dict)
    restore_requested = Signal()

    def __init__(self, config: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = deepcopy(config)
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
        range_page.addWidget(dimensions)
        range_page.addStretch(1)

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
