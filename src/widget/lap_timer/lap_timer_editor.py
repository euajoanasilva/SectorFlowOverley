from __future__ import annotations

from copy import deepcopy
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QColorDialog, QComboBox, QDialog, QDoubleSpinBox, QFontComboBox,
    QFormLayout, QGroupBox, QHBoxLayout, QPushButton, QVBoxLayout, QWidget, QTabWidget,
)

from src.ui.animated_toggle import AnimatedToggle as QCheckBox
from src.i18n import tr
from src.widget.base.editor_layout import (
    add_editor_tab,
    fit_window_to_screen,
)
from src.widget.base.style import apply_editor_style, style_color_button
from src.widget.base.config_defaults import LAP_TIMER_COLOR_DEFAULTS, config_bool
from src.widget.base.config_defaults import config_bool


class LapTimerEditor(QDialog):
    config_changed = Signal(dict)
    restore_requested = Signal()

    def __init__(self, config: dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self.config = deepcopy(config)
        self.setWindowTitle("Editar Lap Timer")
        fit_window_to_screen(self, 760, 620)
        root = QVBoxLayout(self)
        tabs = QTabWidget()
        root.addWidget(tabs, 1)

        information_page = add_editor_tab(tabs, "Informações")
        fields = QGroupBox("Informações visíveis")
        form = QFormLayout(fields)
        choices = (
            ("show_current", "Cronômetro da volta atual"),
            ("show_last", "Última volta"),
            ("show_best", "Melhor volta"),
            ("show_predicted", "Tempo previsto"),
            ("show_theoretical", "Volta teórica (melhores setores)"),
            ("show_laps", "Voltas atual / total"),
            ("show_remaining", "Voltas restantes"),
            ("show_position", "Posição geral"),
            ("show_class_position", "Posição na categoria"),
        )
        for key, label in choices:
            check = QCheckBox()
            check.setChecked(config_bool(self.config.get(key, key not in {"show_theoretical", "show_remaining"}), key not in {"show_theoretical", "show_remaining"}))
            check.toggled.connect(lambda value, name=key: self._set(name, value))
            form.addRow(label + ":", check)
        information_page.addWidget(fields)
        information_page.addStretch(1)

        appearance_page = add_editor_tab(tabs, "Aparência")
        visual = QGroupBox("Tipografia, dimensões e cores")
        vf = QFormLayout(visual)
        family = QFontComboBox()
        configured_font = QFont(str(self.config.get("font_name", "Segoe UI")))
        configured_font.setPointSize(10)
        family.setCurrentFont(configured_font)
        family.currentFontChanged.connect(lambda font: self._set("font_name", font.family()))
        vf.addRow("Fonte:", family)
        decimals = QComboBox()
        decimals.addItem("Milissegundos (3)", 3)
        decimals.addItem("Centésimos (2)", 2)
        decimals.setCurrentIndex(max(0, decimals.findData(int(self.config.get("decimals", 3)))))
        decimals.currentIndexChanged.connect(lambda _: self._set("decimals", int(decimals.currentData())))
        vf.addRow("Precisão:", decimals)
        for key, label, low, high, step in (
            ("title_font_scale", "Tamanho do título", .25, .85, .01),
            ("value_font_scale", "Tamanho dos valores", .25, .80, .01),
            ("label_font_scale", "Tamanho dos nomes", .18, .55, .01),
            ("position_font_scale", "Tamanho da posição", .20, .75, .01),
            ("opacity", "Opacidade da janela", .10, 1.0, .05),
            ("border_radius", "Raio da borda", 0, 32, 1),
            ("row_gap_scale", "Espaçamento das linhas", .25, 3.0, .05),
        ):
            spin = QDoubleSpinBox()
            spin.setRange(low, high)
            spin.setSingleStep(step)
            spin.setDecimals(2)
            default = {"title_font_scale": .52, "value_font_scale": .46, "label_font_scale": .28, "position_font_scale": .40, "opacity": 1.0, "border_radius": 10, "row_gap_scale": 1.0}[key]
            spin.setValue(float(self.config.get(key, default)))
            spin.valueChanged.connect(lambda value, name=key: self._set(name, value))
            vf.addRow(label + ":", spin)
        for key, label, default in (
            ("title_bold", "Título em negrito", True),
            ("position_bold", "Posição em negrito", True),
            ("label_bold", "Nomes em negrito", False),
            ("value_bold", "Valores em negrito", True),
        ):
            check = QCheckBox()
            check.setChecked(config_bool(self.config.get(key, default), default))
            check.toggled.connect(lambda value, name=key: self._set(name, value))
            vf.addRow(label + ":", check)
        background = QCheckBox()
        background.setChecked(config_bool(self.config.get("background_enabled", True), True))
        background.toggled.connect(lambda value: self._set("background_enabled", value))
        vf.addRow("Fundo principal:", background)
        panels = QCheckBox()
        panels.setChecked(config_bool(self.config.get("row_backgrounds", True), True))
        panels.toggled.connect(lambda value: self._set("row_backgrounds", value))
        vf.addRow("Fundo das linhas:", panels)
        for key, label in (
            ("background", "Cor do fundo principal"), ("panel", "Cor do fundo das linhas"),
            ("panel_border", "Cor da borda das linhas"),
            ("current_background", "Fundo da volta atual"), ("border", "Cor da borda"),
            ("accent", "Cor do destaque"),
            ("current_accent", "Cor do destaque da volta atual"),
            ("title", "Cor do título"), ("muted", "Cor dos nomes"), ("text", "Cor do texto"),
            ("current", "Cor da volta atual"), ("best", "Cor da melhor volta"),
            ("predicted", "Cor da previsão"), ("theoretical", "Cor da volta teórica"),
            ("invalid", "Cor da volta inválida"),
            ("edit_border", "Cor da borda de edição"),
        ):
            default_color = LAP_TIMER_COLOR_DEFAULTS.get(key, "#FFFFFF")
            value = str(self.config.get("colors", {}).get(key, default_color))
            button = QPushButton(value)
            style_color_button(button, value)
            button.clicked.connect(lambda _=False, name=key, target=button: self._pick_color(name, target))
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
        default_color = LAP_TIMER_COLOR_DEFAULTS.get(key, "#FFFFFF")
        current = QColor(str(self.config.get("colors", {}).get(key, default_color)))
        color = QColorDialog.getColor(current, self, tr("Escolher cor"),
            QColorDialog.ColorDialogOption.ShowAlphaChannel)
        if not color.isValid():
            return
        value = color.name(QColor.NameFormat.HexArgb if color.alpha() < 255 else QColor.NameFormat.HexRgb)
        self.config.setdefault("colors", {})[key] = value
        button.setText(value)
        style_color_button(button, value)
        self.config_changed.emit(deepcopy(self.config))
