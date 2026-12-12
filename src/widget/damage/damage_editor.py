from __future__ import annotations

from copy import deepcopy
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QDialog, QFormLayout, QGroupBox, QHBoxLayout,
    QPushButton, QVBoxLayout, QWidget, QTabWidget,
)

from src.ui.animated_toggle import AnimatedToggle as QCheckBox
from src.widget.base.editor_layout import (
    add_editor_tab,
    fit_window_to_screen,
)
from src.widget.base.style import apply_editor_style
from src.widget.base.config_defaults import config_bool


class DamageEditor(QDialog):
    config_changed = Signal(dict)
    restore_requested = Signal()

    def __init__(self, config: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = deepcopy(config)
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
        page.addStretch(1)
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
