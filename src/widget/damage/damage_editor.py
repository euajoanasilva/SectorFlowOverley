from __future__ import annotations

from copy import deepcopy
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog, QDialog, QDoubleSpinBox, QFormLayout, QGroupBox,
    QHBoxLayout, QPushButton, QVBoxLayout, QWidget, QTabWidget,
)

from src.ui.animated_toggle import AnimatedToggle as QCheckBox
from src.i18n import tr
from src.widget.base.editor_layout import (
    add_editor_tab,
    fit_window_to_screen,
)
from src.widget.base.style import apply_editor_style, style_color_button
from src.widget.base.config_defaults import DAMAGE_COLOR_DEFAULTS, config_bool


class DamageEditor(QDialog):
    config_changed = Signal(dict)
    restore_requested = Signal()

    def __init__(self, config: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = deepcopy(config)
        self.color_buttons: dict[str, QPushButton] = {}
        self.setWindowTitle("Editar Damage")
        fit_window_to_screen(self, 760, 620)
        root = QVBoxLayout(self)
        tabs = QTabWidget()
        root.addWidget(tabs, 1)

        page = add_editor_tab(tabs, "Exibição")
        group = QGroupBox("Elementos do painel")
        form = QFormLayout(group)
        for key, label, default in (
            ("show_integrity", "Mostrar integridade", True),
            ("show_last_impact", "Mostrar direção do impacto", True),
            ("show_suspension_links", "Mostrar linhas da suspensão", False),
        ):
            box = QCheckBox()
            box.setChecked(config_bool(self.config.get(key, default), default))
            box.toggled.connect(lambda value, current=key: self._set(current, value))
            form.addRow(label, box)
        page.addWidget(group)

        limits = QGroupBox("Tempos e limiares")
        limits_form = QFormLayout(limits)
        impact = QDoubleSpinBox()
        impact.setRange(0.0, 30.0)
        impact.setSingleStep(0.5)
        impact.setDecimals(1)
        impact.setSuffix(" s")
        impact.setValue(float(self.config.get("impact_duration_s", 5.0)))
        impact.valueChanged.connect(
            lambda value: self._set("impact_duration_s", value)
        )
        limits_form.addRow("Duração da direção do impacto:", impact)
        # Limiares da suspensão em % do dano (0-1 na config): o
        # editor converte, o valor guardado continua a fração.
        for key, label, default in (
            ("susp_light_threshold", "Suspensão leve a partir de:", 0.005),
            ("susp_heavy_threshold", "Suspensão pesada a partir de:", 0.4),
            ("susp_totaled_threshold", "Suspensão destruída a partir de:", 0.8),
        ):
            spin = QDoubleSpinBox()
            spin.setRange(0.0, 100.0)
            spin.setSingleStep(0.5)
            spin.setDecimals(1)
            spin.setSuffix("%")
            spin.setValue(float(self.config.get(key, default)) * 100.0)
            spin.valueChanged.connect(
                lambda value, current=key: self._set(current, value / 100.0)
            )
            limits_form.addRow(label, spin)
        page.addWidget(limits)
        page.addStretch(1)

        appearance_page = add_editor_tab(tabs, "Aparência")
        colors_group = QGroupBox("Cores")
        colors_form = QFormLayout(colors_group)
        opacity = QDoubleSpinBox()
        opacity.setRange(0.10, 1.00)
        opacity.setSingleStep(0.05)
        opacity.setDecimals(2)
        opacity.setValue(float(self.config.get("opacity", 0.96)))
        opacity.valueChanged.connect(lambda value: self._set("opacity", value))
        colors_form.addRow("Opacidade:", opacity)
        for key, label in (
            ("background", "Fundo:"),
            ("border", "Borda:"),
            ("text", "Texto:"),
            ("body_ok", "Carroceria sem dano:"),
            ("body_light", "Carroceria dano leve:"),
            ("body_heavy", "Carroceria dano pesado:"),
            ("susp_ok", "Suspensão sem dano:"),
            ("susp_light", "Suspensão dano leve:"),
            ("susp_medium", "Suspensão dano médio:"),
            ("susp_heavy", "Suspensão dano pesado:"),
            ("susp_totaled", "Suspensão destruída:"),
            ("detached", "Roda solta:"),
            ("impact", "Direção do impacto:"),
            ("edit_border", "Borda de edição:"),
        ):
            value = str(
                self.config.get("colors", {}).get(
                    key, DAMAGE_COLOR_DEFAULTS.get(key, "#FFFFFF")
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
        # Mesma linguagem do menu principal (tokens do tema resolvido da
        # config), controles >=32px e rolagem sem corte em janela pequena.
        self._tokens = apply_editor_style(self, self.config)

    def _set(self, key: str, value: Any) -> None:
        self.config[key] = value
        self.config_changed.emit(deepcopy(self.config))

    def _pick_color(self, key: str) -> None:
        current = QColor(
            str(
                self.config.get("colors", {}).get(
                    key, DAMAGE_COLOR_DEFAULTS.get(key, "#FFFFFF")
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
