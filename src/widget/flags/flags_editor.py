from __future__ import annotations

from copy import deepcopy
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor, QFontDatabase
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
from src.widget.base.config_defaults import FLAGS_COLOR_DEFAULTS
from src.widget.base.config_defaults import config_bool


class FlagsEditor(QDialog):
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

        self.setWindowTitle(
            "Editar Flags V3"
        )
        fit_window_to_screen(self, 570, 760)

        root = QVBoxLayout(self)
        build_editor_tabs(root, self, (
            ("Geral", (self._build_behavior, self._build_detection,)),
            ("Layout", (self._build_responsive,)),
            ("Aparência", (self._build_visual,)),
        ))

        actions = QHBoxLayout()
        restore = QPushButton(
            "Restaurar padrão"
        )
        close = QPushButton("Fechar")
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
        self._tokens = apply_editor_style(self, self.config)

    def _build_behavior(self) -> None:
        group = QGroupBox(
            "Bandeiras e comportamento"
        )
        form = QFormLayout(group)

        for key, label, default in (
            (
                "show_yellow_flag",
                "Bandeira amarela:",
                True,
            ),
            (
                "show_blue_flag",
                "Bandeira azul:",
                True,
            ),
            (
                "show_startlights",
                "Bandeira verde:",
                True,
            ),
            (
                "auto_hide_when_clear",
                "Ocultar sem bandeira:",
                True,
            ),
            (
                "show_sector_info",
                "Mostrar setor da bandeira:",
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
            form.addRow(label, check)

        duration = QDoubleSpinBox()
        duration.setRange(0.0, 10.0)
        duration.setSingleStep(0.25)
        duration.setSuffix(" s")
        duration.setValue(
            float(
                self.config.get(
                    "duracao_minima_visivel",
                    1.0,
                )
            )
        )
        duration.valueChanged.connect(
            lambda value:
            self._set(
                "duracao_minima_visivel",
                value,
            )
        )

        green_duration = QDoubleSpinBox()
        green_duration.setRange(0.5, 15.0)
        green_duration.setSingleStep(0.5)
        green_duration.setSuffix(" s")
        green_duration.setValue(
            float(
                self.config.get(
                    "green_flag_duration_seconds",
                    3.0,
                )
            )
        )
        green_duration.valueChanged.connect(
            lambda value:
            self._set(
                "green_flag_duration_seconds",
                value,
            )
        )

        preview = QComboBox()
        preview.addItem(
            "Amarela",
            "yellow",
        )
        preview.addItem(
            "Azul",
            "blue",
        )
        preview.addItem(
            "Amarela + azul",
            "yellow_blue",
        )
        preview.addItem(
            "Verde",
            "green",
        )
        index = preview.findData(
            self.config.get(
                "preview_mode",
                "yellow",
            )
        )
        preview.setCurrentIndex(
            max(0, index)
        )
        preview.currentIndexChanged.connect(
            lambda:
            self._set(
                "preview_mode",
                preview.currentData(),
            )
        )

        form.addRow(
            "Tempo mínimo visível:",
            duration,
        )
        form.addRow(
            "Duração da verde:",
            green_duration,
        )
        form.addRow(
            "Prévia no F11:",
            preview,
        )

        self.content_layout.addWidget(
            group
        )

    def _build_detection(self) -> None:
        group = QGroupBox(
            "Captura das informações"
        )
        form = QFormLayout(group)

        settings = [
            (
                "blue_lookahead_seconds",
                "Janela bandeira azul:",
                1.0,
                20.0,
                1.0,
                3.0,
                " s",
            ),
            (
                "yellow_hazard_speed_kmh",
                # Nao controla quem e o causador (regra central de
                # 28,8 km/h do standings/flags/mapa): so o limiar
                # para o alerta "voce e o perigo" quando voce esta
                # praticamente parado no setor amarelo sem causador
                # identificado.
                "Você parado no setor amarelo abaixo de:",
                1.0,
                80.0,
                1.0,
                15.12,
                " km/h",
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
            spin.setSingleStep(step)
            spin.setSuffix(suffix)
            try:
                saved_value = float(self.config.get(key, default))
            except (TypeError, ValueError):
                saved_value = default
            # Janela azul salva no padrao de fabrica anterior
            # (10 s) migra para o padrao novo da Joana (3 s), mas
            # 10 s escolhido por ela (marcador user_set) e
            # respeitado e pode ser escolhido de novo.
            if (
                key == "blue_lookahead_seconds"
                and saved_value == 10.0
                and not config_bool(
                    self.config.get("blue_lookahead_user_set", False),
                    False,
                )
            ):
                saved_value = 3.0
            spin.setValue(saved_value)
            if key == "yellow_hazard_speed_kmh":
                spin.setToolTip(
                    "Só o alerta de você parado no setor amarelo. "
                    "Quem é o causador da amarela segue a regra "
                    "central (28,8 km/h), igual ao standings e mapa."
                )
            if key == "blue_lookahead_seconds":
                spin.valueChanged.connect(
                    lambda value: (
                        self.config.__setitem__(
                            "blue_lookahead_user_set", True),
                        self._set("blue_lookahead_seconds", value),
                    )
                )
            else:
                spin.valueChanged.connect(
                    lambda value, current=key:
                    self._set(
                        current,
                        value,
                    )
                )
            form.addRow(label, spin)

        self.content_layout.addWidget(
            group
        )

    def _build_responsive(self) -> None:
        group = QGroupBox(
            "Redimensionamento responsivo"
        )
        form = QFormLayout(group)

        internal = QDoubleSpinBox()
        internal.setRange(0.25, 2.00)
        internal.setSingleStep(0.05)
        internal.setValue(
            float(
                self.config.get(
                    "internal_scale",
                    1.0,
                )
            )
        )
        internal.valueChanged.connect(
            lambda value:
            self._set(
                "internal_scale",
                value,
            )
        )

        min_scale = QDoubleSpinBox()
        min_scale.setRange(0.20, 1.00)
        min_scale.setSingleStep(0.05)
        min_scale.setValue(
            float(
                self.config.get(
                    "responsive_min_scale",
                    0.21,
                )
            )
        )
        min_scale.valueChanged.connect(
            lambda value:
            self._set(
                "responsive_min_scale",
                value,
            )
        )

        max_scale = QDoubleSpinBox()
        max_scale.setRange(1.00, 3.00)
        max_scale.setSingleStep(0.10)
        max_scale.setValue(
            float(
                self.config.get(
                    "responsive_max_scale",
                    2.20,
                )
            )
        )
        max_scale.valueChanged.connect(
            lambda value:
            self._set(
                "responsive_max_scale",
                value,
            )
        )

        form.addRow(
            "Escala interna:",
            internal,
        )
        form.addRow(
            "Escala mínima:",
            min_scale,
        )
        form.addRow(
            "Escala máxima:",
            max_scale,
        )

        self.content_layout.addWidget(
            group
        )

    def _build_visual(self) -> None:
        group = QGroupBox(
            "Mesmo desenho da referência"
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
        form.addRow(
            "Fonte:",
            font_name,
        )

        font_size = QSpinBox()
        font_size.setRange(8, 40)
        font_size.setValue(
            int(
                self.config.get(
                    "font_size",
                    16,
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
        form.addRow(
            "Fonte base:",
            font_size,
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
            "Opacidade:",
            opacity,
        )

        labels = {
            "yellow_bg": "Fundo amarelo",
            "yellow_light": "Cápsulas amarelas",
            "blue_bg": "Fundo azul",
            "blue_light": "Cápsulas azuis",
            "green_bg": "Fundo verde",
            "green_fg": "Texto verde",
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
                    self._color_default(key),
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

    @staticmethod
    def _color_default(key: str) -> str:
        # edit_border nao esta na tabela de fabrica das flags: sem
        # a chave, o widget cai no destaque do tema (amarelo padrao
        # dos demais widgets), nao em branco.
        if key == "edit_border":
            return "#FFD21F"
        return FLAGS_COLOR_DEFAULTS.get(key, "#FFFFFF")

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
                self._color_default(key),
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
