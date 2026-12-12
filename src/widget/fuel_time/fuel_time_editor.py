from __future__ import annotations

from copy import deepcopy
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QColorDialog, QDialog, QDoubleSpinBox, QFontComboBox, QFormLayout,
    QGroupBox, QHBoxLayout, QPushButton, QSpinBox, QVBoxLayout, QWidget,
    QTabWidget,
)

from src.ui.animated_toggle import AnimatedToggle as QCheckBox
from src.i18n import tr
from src.widget.base.editor_layout import (
    add_editor_tab,
    fit_window_to_screen,
)
from src.widget.base.style import apply_editor_style, style_color_button
from src.widget.base.config_defaults import FUEL_TIME_COLOR_DEFAULTS, config_bool


class FuelTimeEditor(QDialog):
    config_changed = Signal(dict)
    restore_requested = Signal()

    def __init__(self, config: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = deepcopy(config)
        self.setWindowTitle("Editar Fuel Time")
        fit_window_to_screen(self, 760, 620)
        root = QVBoxLayout(self)
        tabs = QTabWidget()
        root.addWidget(tabs, 1)

        strategy_page = add_editor_tab(tabs, "Estratégia")
        strategy = QGroupBox("Consumo e margem")
        form = QFormLayout(strategy)
        average = QSpinBox()
        average.setRange(1, 20)
        average.setValue(int(self.config.get("average_laps", 5)))
        average.valueChanged.connect(lambda value: self._set("average_laps", value))
        form.addRow("Voltas usadas na média:", average)
        reserve = QDoubleSpinBox()
        reserve.setRange(0, 5)
        reserve.setDecimals(1)
        reserve.setSingleStep(0.1)
        reserve.setValue(float(self.config.get("reserve_laps", 1)))
        reserve.valueChanged.connect(lambda value: self._set("reserve_laps", value))
        form.addRow("Margem de segurança (voltas):", reserve)
        strategy_page.addWidget(strategy)
        strategy_page.addStretch(1)

        display_page = add_editor_tab(tabs, "Exibição")
        display = QGroupBox("Informações visíveis")
        display_form = QFormLayout(display)
        energy = QCheckBox()
        energy.setChecked(config_bool(self.config.get("show_energy", True), True))
        energy.toggled.connect(lambda value: self._set("show_energy", value))
        display_form.addRow("Mostrar Energia e Fuel Ratio:", energy)
        display_page.addWidget(display)
        display_page.addStretch(1)

        appearance_page = add_editor_tab(tabs, "Aparência")
        visual = QGroupBox("Tipografia, dimensões e cores")
        vf = QFormLayout(visual)
        family = QFontComboBox()
        configured_font = QFont(str(self.config.get("font_name", "Segoe UI")))
        configured_font.setPointSize(10)
        family.setCurrentFont(configured_font)
        family.currentFontChanged.connect(
            lambda font: self._set("font_name", font.family())
        )
        vf.addRow("Fonte:", family)
        for key, label, low, high, step, default in (
            ("title_font_scale", "Tamanho do título", .25, .85, .01, .52),
            ("status_font_scale", "Tamanho do status", .20, .75, .01, .42),
            ("label_font_scale", "Tamanho dos nomes", .15, .60, .01, .31),
            ("value_font_scale", "Tamanho dos valores", .20, .75, .01, .43),
            ("opacity", "Opacidade da janela", .10, 1.0, .05, 1.0),
            ("border_radius", "Raio da borda", 0, 32, 1, 12),
            ("row_gap_scale", "Espaçamento das linhas", .25, 3.0, .05, 1.0),
            ("accent_width_scale", "Largura do destaque", .25, 3.0, .05, 1.0),
        ):
            spin = QDoubleSpinBox()
            spin.setRange(low, high)
            spin.setSingleStep(step)
            spin.setDecimals(2)
            spin.setValue(float(self.config.get(key, default)))
            spin.valueChanged.connect(
                lambda value, name=key: self._set(name, value)
            )
            vf.addRow(label + ":", spin)
        for key, label, default in (
            ("title_bold", "Título em negrito", True),
            ("status_bold", "Status em negrito", True),
            ("label_bold", "Nomes em negrito", True),
            ("value_bold", "Valores em negrito", True),
            ("background_enabled", "Fundo principal", True),
            ("row_backgrounds", "Fundo das linhas", True),
        ):
            check = QCheckBox()
            check.setChecked(config_bool(self.config.get(key, default), default))
            check.toggled.connect(
                lambda value, name=key: self._set(name, value)
            )
            vf.addRow(label + ":", check)
        for key, label in (
            ("background", "Cor do fundo principal"),
            ("panel", "Cor do fundo das linhas"),
            ("panel_border", "Cor da borda das linhas"),
            ("border", "Cor da borda"),
            ("accent", "Cor do destaque"),
            ("title", "Cor do título"),
            ("status", "Cor do status"),
            ("muted", "Cor dos nomes"),
            ("text", "Cor do texto"),
            ("good", "Cor positiva"),
            ("warning", "Cor de alerta"),
            ("edit_border", "Cor da borda de edição"),
        ):
            default_color = FUEL_TIME_COLOR_DEFAULTS.get(key, "#FFFFFF")
            value = str(self.config.get("colors", {}).get(key, default_color))
            button = QPushButton(value)
            style_color_button(button, value)
            button.clicked.connect(
                lambda _=False, name=key, target=button:
                self._pick_color(name, target)
            )
            vf.addRow(label + ":", button)
        appearance_page.addWidget(visual)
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

    def _pick_color(self, key: str, button: QPushButton) -> None:
        default_color = FUEL_TIME_COLOR_DEFAULTS.get(key, "#FFFFFF")
        current = QColor(str(self.config.get("colors", {}).get(key, default_color)))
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
        button.setText(value)
        style_color_button(button, value)
        self.config_changed.emit(deepcopy(self.config))
