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
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from src.ui.animated_toggle import AnimatedToggle as QCheckBox
from src.widget.base.default_flag_controls import add_default_flag_rows
from src.widget.base.editor_layout import (
    build_editor_tabs,
    fit_window_to_screen,
)
from src.widget.delta.delta_animation import config_bool
from src.widget.base.config_defaults import (
    DELTA_COLOR_DEFAULTS,
    DELTA_DEFAULTS,
    DELTA_MIN_PANEL_OPACITY,
    DELTA_SECTION_STYLE_DEFAULTS,
    delta_background_mode,
    delta_bar_enabled,
    delta_element_enabled,
)
from src.widget.base.style import apply_editor_style, style_color_button, resolve_tokens

from src.i18n import tr


class DeltaEditor(QDialog):
    config_changed = Signal(dict)
    # Geometria vai por sinal separado (como no DriverPanelEditor):
    # config_changed emite a config inteira e o overlay preserva a
    # geometria atual para não desfazer arraste feito com o editor
    # aberto — o que também descartava X/Y/largura/altura/escala
    # digitados aqui. O sinal de geometria aplica só o campo editado
    # sobre o estado atual.
    geometry_changed = Signal(str, str, object)
    restore_requested = Signal()

    def __init__(
        self,
        config: dict[str, Any],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        self.setWindowTitle(
            "Editar Delta V2.2"
        )
        fit_window_to_screen(self, 590, 830)
        self.config = deepcopy(config)
        self._color_buttons: dict[
            str,
            QPushButton,
        ] = {}
        self._section_style_buttons: dict[tuple[str, str], QPushButton] = {}

        root = QVBoxLayout(self)
        build_editor_tabs(root, self, (
            ("Geral", (self._build_elements, self._build_fastest_lap,)),
            ("Layout e comportamento", (self._build_geometry, self._build_delta_behavior,)),
            ("Penalidades e setores", (self._build_penalties, self._build_sectors,)),
            ("Logos e aparência", (self._build_logos, self._build_appearance,)),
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
        # Mesma linguagem do menu principal (tokens do tema resolvido da
        # config), controles >=32px e rolagem sem corte em janela pequena.
        self._tokens = apply_editor_style(self, self.config)

    def _build_elements(self) -> None:
        group = QGroupBox(
            "Informações exibidas"
        )
        layout = QVBoxLayout(group)

        labels = {
            "header": "Cabeçalho",
            "delta_bar": "Barra de ganho/perda (com o número)",
            "air_temp": "Temperatura do ar (AIR)",
            "track_temp": "Temperatura da pista (TRACK)",
            "day_time": "Hora do dia (DAY TIME)",
            "session_time": "Tempo restante da sessão",
            "session_type": "Tipo da sessão",
            "track_state": "Estado da pista",
            "split": "Split da sessão",
            "penalties": "Limites de pista (PEN) e punições esportivas (INFO)",
            "history": "Histórico do Delta",
            "fastest_lap": "Anúncio de melhor volta da categoria",
            "sectors": "Voltas e tempos (setores S1 / S2 / S3)",
        }

        elements = self.config.setdefault("elements", {})
        for key, label in labels.items():
            item = elements.setdefault(key, {})
            if not isinstance(item, dict):
                item = {"enabled": config_bool(item)}
                elements[key] = item
            check = QCheckBox(label)
            # Tabela única: o marcado aqui é o que layout/renderer
            # fazem sem a chave (o Split nascia marcado e desligado).
            # A barra combina show_gain_loss + elemento, e o "locked"
            # antigo dela não trava mais: ela virou parte opcional.
            if key == "delta_bar":
                item["locked"] = False
                check.setChecked(delta_bar_enabled(self.config))
            else:
                check.setChecked(delta_element_enabled(elements, key))
                check.setEnabled(
                    not config_bool(item.get("locked", False))
                )
            check.toggled.connect(
                lambda enabled, k=key:
                self._set_element(
                    k,
                    enabled,
                )
            )
            layout.addWidget(check)

        temp_row = QHBoxLayout()
        temp_label = QLabel("Unidade de temperatura:")
        temp_unit = QComboBox()
        for label, code in (("Celsius", "C"), ("Kelvin", "K"), ("Fahrenheit", "F")):
            temp_unit.addItem(label, code)
        temp_unit.setCurrentIndex(max(0, temp_unit.findData(
            str(self.config.get("temperature_unit", "C")).upper())))
        temp_unit.currentIndexChanged.connect(
            lambda: self._set_root("temperature_unit", temp_unit.currentData()))
        temp_row.addWidget(temp_label)
        temp_row.addWidget(temp_unit, 1)
        layout.addLayout(temp_row)

        self.content_layout.addWidget(group)

    def _build_fastest_lap(self) -> None:
        group = QGroupBox(
            "Melhor volta da categoria"
        )
        form = QFormLayout(group)

        duration = QDoubleSpinBox()
        duration.setRange(1.0, 60.0)
        duration.setSingleStep(0.5)
        duration.setSuffix(" s")
        duration.setValue(
            float(
                self.config.get(
                    "fastest_lap_show_seconds",
                    5.0,
                )
            )
        )
        duration.valueChanged.connect(
            lambda value:
            self._set_root(
                "fastest_lap_show_seconds",
                value,
            )
        )

        scope = QComboBox()
        scope.addItem(
            "Somente a classe do jogador",
            "player_class",
        )
        scope.addItem(
            "Todas as categorias",
            "all_classes",
        )
        selected_scope = str(
            self.config.get(
                "fastest_lap_scope",
                "all_classes",
            )
        )
        selected_index = scope.findData(selected_scope)
        scope.setCurrentIndex(max(0, selected_index))
        scope.currentIndexChanged.connect(
            lambda _index: self._set_root(
                "fastest_lap_scope",
                str(scope.currentData()),
            )
        )

        fade = QDoubleSpinBox()
        fade.setRange(0.05, 3.0)
        fade.setSingleStep(0.05)
        fade.setSuffix(" s")
        fade.setValue(
            float(
                self.config.get(
                    "fastest_lap_fade_seconds",
                    0.30,
                )
            )
        )
        fade.valueChanged.connect(
            lambda value:
            self._set_root(
                "fastest_lap_fade_seconds",
                value,
            )
        )

        always = QCheckBox()
        always.setChecked(
            config_bool(
                self.config.get(
                    "fastest_lap_always_visible",
                    False,
                )
            )
        )
        def _always_toggled(value: bool) -> None:
            # Com "sempre visível" ligado, tempo e fade não se aplicam;
            # deixar os campos apagados evita a impressão de que o tempo
            # configurado está sendo ignorado.
            duration.setEnabled(not value)
            fade.setEnabled(not value)
            self._set_root(
                "fastest_lap_always_visible",
                value,
            )

        duration.setEnabled(not always.isChecked())
        fade.setEnabled(not always.isChecked())
        always.toggled.connect(_always_toggled)

        initial = QCheckBox()
        initial.setChecked(
            config_bool(
                self.config.get(
                    "announce_initial_fastest",
                    False,
                )
            )
        )
        initial.toggled.connect(
            lambda value:
            self._set_root(
                "announce_initial_fastest",
                value,
            )
        )

        show_logo = QCheckBox()
        show_logo.setChecked(
            config_bool(
                self.config.get("show_manufacturer_logo", True), True
            )
        )
        show_logo.toggled.connect(
            lambda value:
            self._set_root(
                "show_manufacturer_logo",
                value,
            )
        )

        form.addRow(
            "Tempo visível (se não permanente):",
            duration,
        )
        form.addRow(
            "Categorias mostradas:",
            scope,
        )
        form.addRow(
            "Duração do fade:",
            fade,
        )
        form.addRow(
            "Sempre visível:",
            always,
        )
        form.addRow(
            "Anunciar volta já existente:",
            initial,
        )
        form.addRow(
            "Mostrar logo do fabricante:",
            show_logo,
        )
        add_default_flag_rows(form, self.config, self._set_root, self)

        self.content_layout.addWidget(group)

    def _build_geometry(self) -> None:
        group = QGroupBox(
            "Tamanho e posição"
        )
        form = QFormLayout(group)

        for section, key, label, default in (
            ("position", "x", "X:", 0.22),
            ("position", "y", "Y:", 0.18),
            ("size", "width", "Largura:", 0.56),
            ("size", "height", "Altura manual:", 0.36),
        ):
            value = self.config.get(
                section,
                {},
            ).get(key, default)

            spin = QDoubleSpinBox()
            spin.setRange(0.0, 100.0)
            spin.setDecimals(1)
            spin.setSingleStep(0.5)
            spin.setSuffix("%")
            spin.setValue(
                float(value) * 100
            )
            spin.valueChanged.connect(
                lambda number, s=section, k=key:
                self._set_geometry_nested(
                    s,
                    k,
                    number / 100,
                )
            )
            form.addRow(label, spin)

        scale = QDoubleSpinBox()
        scale.setRange(0.30, 2.50)
        scale.setSingleStep(0.05)
        scale.setValue(
            float(
                self.config.get(
                    "scale",
                    1.0,
                )
            )
        )
        scale.valueChanged.connect(
            lambda value:
            self._set_geometry_root(
                "scale",
                value,
            )
        )

        auto_fit = QCheckBox()
        auto_fit.setChecked(
            config_bool(self.config.get("auto_fit_content", True), True)
        )
        auto_fit.toggled.connect(
            lambda value:
            self._set_root(
                "auto_fit_content",
                value,
            )
        )

        form.addRow(
            "Escala geral:",
            scale,
        )
        form.addRow(
            "Altura acompanha conteúdo:",
            auto_fit,
        )

        self.content_layout.addWidget(group)

    def _build_delta_behavior(self) -> None:
        group = QGroupBox(
            "Comportamento do Delta"
        )
        form = QFormLayout(group)

        maximum = QDoubleSpinBox()
        maximum.setRange(0.10, 20.0)
        maximum.setSingleStep(0.10)
        maximum.setSuffix(" s")
        maximum.setValue(
            float(
                self.config.get(
                    "max_delta_seconds",
                    5.0,
                )
            )
        )
        maximum.valueChanged.connect(
            lambda value:
            self._set_root(
                "max_delta_seconds",
                value,
            )
        )

        smoothing = QDoubleSpinBox()
        smoothing.setRange(1.0, 40.0)
        smoothing.setSingleStep(1.0)
        smoothing.setValue(
            float(
                self.config.get(
                    "delta_smoothing",
                    12.0,
                )
            )
        )
        smoothing.valueChanged.connect(
            lambda value:
            self._set_root(
                "delta_smoothing",
                value,
            )
        )

        history = QSpinBox()
        history.setRange(20, 1200)
        history.setSingleStep(20)
        history.setValue(
            int(
                self.config.get(
                    "history_points",
                    240,
                )
            )
        )
        history.valueChanged.connect(
            lambda value:
            self._set_root(
                "history_points",
                value,
            )
        )

        form.addRow(
            "Escala máxima da barra:",
            maximum,
        )
        form.addRow(
            "Suavização da barra:",
            smoothing,
        )
        form.addRow(
            "Pontos do histórico:",
            history,
        )

        self.content_layout.addWidget(group)

        personal = QGroupBox("Comparação com sua melhor volta")
        personal_form = QFormLayout(personal)
        enabled = QCheckBox("Usar a melhor volta pessoal salva como referência")
        enabled.setChecked(config_bool(self.config.get("compare_personal_best", True), True))
        enabled.toggled.connect(
            lambda value: self._set_root("compare_personal_best", value)
        )
        scope = QComboBox()
        scope.addItem("Categoria (qualquer carro)", "category")
        scope.addItem("Mesmo modelo de carro", "model")
        selected_scope = scope.findData(
            str(self.config.get("personal_best_scope", "category"))
        )
        scope.setCurrentIndex(max(0, selected_scope))
        scope.currentIndexChanged.connect(
            lambda index: self._set_root(
                "personal_best_scope", str(scope.itemData(index) or "category")
            )
        )
        personal_form.addRow("Referência DELTA:", enabled)
        personal_form.addRow("Separar por:", scope)
        self.content_layout.addWidget(personal)

    def _build_penalties(self) -> None:
        group = QGroupBox(
            "Limites de pista e punições"
        )
        layout = QVBoxLayout(group)
        note = QLabel(
            "PEN mostra os pontos/limite de pista recebidos da telemetria. "
            "INFO mostra a penalidade esportiva do jogador (DT, SG, tempo, DQ "
            "ou PEN sem tipo informado). O Delta usa os mesmos formatadores "
            "do Standings; uma penalidade não será convertida em pontos de "
            "limite de pista."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        self.content_layout.addWidget(group)

    def _build_sectors(self) -> None:
        group = QGroupBox(
            "Classificação dos setores"
        )
        form = QFormLayout(group)

        duration = QDoubleSpinBox()
        duration.setRange(0.5, 30.0)
        duration.setSingleStep(0.5)
        duration.setSuffix(" s")
        duration.setValue(float(self.config.get("sector_show_seconds", 5.0)))
        duration.valueChanged.connect(
            lambda value: self._set_root("sector_show_seconds", value)
        )
        form.addRow("Tempo do anúncio:", duration)

        background_opacity = QDoubleSpinBox()
        # Piso de legibilidade do desenho: abaixo de 88% o anúncio
        # seria elevado para 88% sem avisar, então a faixa começa aí.
        background_opacity.setRange(DELTA_MIN_PANEL_OPACITY * 100.0, 100.0)
        background_opacity.setDecimals(0)
        background_opacity.setSingleStep(1.0)
        background_opacity.setSuffix(" %")
        background_opacity.setValue(
            float(
                self.config.get(
                    "sector_background_opacity",
                    DELTA_DEFAULTS["sector_background_opacity"],
                )
            ) * 100.0
        )
        background_opacity.valueChanged.connect(
            lambda value: self._set_root(
                "sector_background_opacity", value / 100.0
            )
        )
        form.addRow("Opacidade do anúncio (mín. 88%):", background_opacity)

        tolerance = QDoubleSpinBox()
        tolerance.setRange(0.0001, 0.1000)
        tolerance.setDecimals(4)
        tolerance.setSingleStep(0.0010)
        tolerance.setSuffix(" s")
        tolerance.setValue(
            float(
                self.config.get(
                    "sector_tolerance_seconds",
                    0.001,
                )
            )
        )
        tolerance.valueChanged.connect(
            lambda value:
            self._set_root(
                "sector_tolerance_seconds",
                value,
            )
        )

        form.addRow(
            "Tolerância de comparação:",
            tolerance,
        )

        self.content_layout.addWidget(group)

    def _build_logos(self) -> None:
        group = QGroupBox(
            "Logos de fabricantes"
        )
        form = QFormLayout(group)

        row = QHBoxLayout()
        self.logo_directory = QLineEdit(
            str(
                self.config.get(
                    "logo_directory",
                    "images/logos",
                )
            )
        )
        self.logo_directory.editingFinished.connect(
            lambda:
            self._set_root(
                "logo_directory",
                self.logo_directory.text().strip(),
            )
        )

        browse = QPushButton("Procurar")
        browse.clicked.connect(
            self._choose_logo_directory
        )

        row.addWidget(
            self.logo_directory,
            1,
        )
        row.addWidget(browse)

        wrapper = QWidget()
        wrapper.setLayout(row)
        form.addRow("Pasta:", wrapper)

        self.content_layout.addWidget(group)

    def _build_appearance(self) -> None:
        group = QGroupBox("Aparência")
        form = QFormLayout(group)

        font_cfg = self.config.setdefault(
            "font",
            {},
        )
        font = QComboBox()
        font.setEditable(True)
        font.addItems(sorted(QFontDatabase.families()))
        font.setCurrentText(
            str(
                font_cfg.get(
                    "family",
                    DELTA_DEFAULTS["font_family"],
                )
            )
        )
        font.currentTextChanged.connect(
            lambda value:
            self._set_nested(
                "font",
                "family",
                value.strip(),
            )
        )

        header_group = QGroupBox("Cabeçalho — estilo telemetria")
        header_form = QFormLayout(header_group)
        header_font_cfg = self.config.setdefault("header_font", {})
        header_font = QComboBox()
        header_font.setEditable(True)
        header_font.addItems(sorted(QFontDatabase.families()))
        header_font.setCurrentText(
            str(header_font_cfg.get("family", "Segoe UI") or "Segoe UI")
        )
        header_font.currentTextChanged.connect(
            lambda value: self._set_nested(
                "header_font", "family", value.strip()
            )
        )

        header_label_size = QSpinBox()
        header_label_size.setRange(6, 24)
        header_label_size.setSuffix(" px")
        header_label_size.setValue(int(self.config.get("header_label_size", 10)))
        header_label_size.valueChanged.connect(
            lambda value: self._set_root("header_label_size", value)
        )

        header_value_size = QSpinBox()
        header_value_size.setRange(8, 42)
        header_value_size.setSuffix(" px")
        header_value_size.setValue(int(self.config.get("header_value_size", 21)))
        header_value_size.valueChanged.connect(
            lambda value: self._set_root("header_value_size", value)
        )

        highlight = QComboBox()
        for label, key in (
            ("Tipo da sessão", "session_type"),
            ("Temperatura do ar", "air_temp"),
            ("Temperatura da pista", "track_temp"),
            ("Hora do dia", "day_time"),
            ("Tempo restante", "session_time"),
            ("Estado da pista", "track_state"),
            ("Split", "split"),
            ("Limites de pista", "penalties"),
            ("Sem destaque", "none"),
        ):
            highlight.addItem(label, key)
        highlight_key = str(self.config.get("header_highlight_item", "session_type"))
        highlight_index = highlight.findData(highlight_key)
        highlight.setCurrentIndex(max(0, highlight_index))
        highlight.currentIndexChanged.connect(
            lambda _index: self._set_root(
                "header_highlight_item", highlight.currentData()
            )
        )

        header_form.addRow("Fonte do cabeçalho:", header_font)
        header_form.addRow("Tamanho dos rótulos:", header_label_size)
        header_form.addRow("Tamanho dos valores:", header_value_size)
        header_form.addRow("Bloco em destaque:", highlight)
        # Pisos reais do renderer: filete >= 1 px, raio >= 3 px.
        header_accent_height = QDoubleSpinBox()
        header_accent_height.setRange(1.0, 10.0)
        header_accent_height.setSingleStep(0.5)
        header_accent_height.setSuffix(" px")
        header_accent_height.setValue(
            float(self.config.get("header_accent_height", 2.0))
        )
        header_accent_height.valueChanged.connect(
            lambda value: self._set_root("header_accent_height", value)
        )
        header_cell_gap = QDoubleSpinBox()
        header_cell_gap.setRange(0.0, 20.0)
        header_cell_gap.setSingleStep(1.0)
        header_cell_gap.setSuffix(" px")
        header_cell_gap.setValue(
            float(self.config.get("header_cell_gap", 3.0))
        )
        header_cell_gap.valueChanged.connect(
            lambda value: self._set_root("header_cell_gap", value)
        )
        header_radius = QDoubleSpinBox()
        header_radius.setRange(3.0, 24.0)
        header_radius.setSingleStep(1.0)
        header_radius.setSuffix(" px")
        header_radius.setValue(
            float(self.config.get("header_radius", 6.0))
        )
        header_radius.valueChanged.connect(
            lambda value: self._set_root("header_radius", value)
        )
        header_form.addRow("Altura do filete de destaque:", header_accent_height)
        header_form.addRow("Espaçamento entre blocos:", header_cell_gap)
        header_form.addRow("Arredondamento do cabeçalho:", header_radius)

        header_labels = self.config.setdefault("header_labels", {})
        for key, default_label in (
            ("air_temp", "AIR"),
            ("track_temp", "TRACK"),
            ("session_time", "TIME LEFT"),
            ("day_time", "DAY TIME"),
            ("track_state", "STATE"),
            ("split", "SPLIT"),
            ("penalties", "PEN"),
        ):
            label_edit = QLineEdit(
                str(header_labels.get(key, default_label) or default_label)
            )
            label_edit.setMaxLength(18)
            label_edit.editingFinished.connect(
                lambda k=key, field=label_edit: self._set_nested(
                    "header_labels", k, field.text().strip()
                )
            )
            header_form.addRow(f"Rótulo {default_label}:", label_edit)

        self.content_layout.addWidget(header_group)

        opacity = QDoubleSpinBox()
        opacity.setRange(0.10, 1.00)
        opacity.setSingleStep(0.05)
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
            self._set_root(
                "opacity",
                value,
            )
        )

        # Modo do fundo: "sections" (padrão, cada seção com o seu fundo
        # abaixo) ou "group" (um painel atrás de tudo). Os controles do
        # fundo agrupado só valem no modo group e ficam desabilitados
        # fora dele, em vez de parecerem mortos no modo padrão.
        background_mode = QComboBox()
        background_mode.addItem("Por seção", "sections")
        background_mode.addItem("Agrupado (painel único)", "group")
        mode_index = background_mode.findData(
            delta_background_mode(self.config)
        )
        background_mode.setCurrentIndex(max(0, mode_index))

        background_opacity = QDoubleSpinBox()
        background_opacity.setRange(DELTA_MIN_PANEL_OPACITY, 1.0)
        background_opacity.setDecimals(2)
        background_opacity.setSingleStep(0.01)
        background_opacity.setValue(
            float(
                self.config.get(
                    "background_opacity",
                    DELTA_DEFAULTS["background_opacity"],
                )
            )
        )
        background_opacity.valueChanged.connect(
            lambda value:
            self._set_root(
                "background_opacity",
                value,
            )
        )

        background_enabled = QCheckBox()
        background_enabled.setChecked(
            config_bool(
                self.config.get(
                    "background_enabled",
                    DELTA_DEFAULTS["background_enabled"],
                ),
                DELTA_DEFAULTS["background_enabled"],
            )
        )
        background_enabled.toggled.connect(
            lambda value:
            self._set_root(
                "background_enabled",
                value,
            )
        )

        def _apply_grouped(grouped: bool) -> None:
            background_enabled.setEnabled(grouped)
            background_opacity.setEnabled(grouped)
            # Fundo geral/Borda so desenham no painel agrupado:
            # fora dele eram botoes mortos no modo sections.
            for color_key in ("background", "border"):
                button = self._color_buttons.get(color_key)
                if button is not None:
                    button.setEnabled(grouped)
                    button.setToolTip(
                        "" if grouped else
                        "Só vale no modo Agrupado (painel único).")

        def _background_mode_changed(_index: int) -> None:
            mode = str(background_mode.currentData() or "sections")
            _apply_grouped(mode == "group")
            self._set_root("background_mode", mode)

        grouped = delta_background_mode(self.config) == "group"
        _apply_grouped(grouped)
        background_mode.currentIndexChanged.connect(
            _background_mode_changed
        )


        form.addRow("Fonte:", font)
        form.addRow(
            "Opacidade geral:",
            opacity,
        )
        form.addRow("Modo do fundo:", background_mode)
        form.addRow(
            "Opacidade do fundo agrupado (mín. 88%):",
            background_opacity,
        )
        form.addRow(
            "Fundo agrupado:",
            background_enabled,
        )
        # Raio do painel agrupado e da moldura de edição (piso de
        # 4 px no renderer); vale também fora do modo agrupado.
        border_radius = QDoubleSpinBox()
        border_radius.setRange(4.0, 40.0)
        border_radius.setSingleStep(1.0)
        border_radius.setSuffix(" px")
        border_radius.setValue(
            float(
                self.config.get(
                    "border_radius",
                    DELTA_DEFAULTS["border_radius"],
                )
            )
        )
        border_radius.valueChanged.connect(
            lambda value: self._set_root("border_radius", value)
        )
        form.addRow("Arredondamento das bordas:", border_radius)

        # Interruptor geral dos fundos por seção: desligado, nenhum
        # fundo de seção desenha (os grupos abaixo ficam sem efeito).
        section_backgrounds = QCheckBox()
        section_backgrounds.setChecked(
            config_bool(self.config.get("section_backgrounds", True), True)
        )
        section_backgrounds.toggled.connect(
            lambda value: self._set_root("section_backgrounds", value)
        )
        form.addRow("Fundos das seções:", section_backgrounds)


        for key, label in (
            ("text", "Texto"),
            ("muted", "Texto secundário"),
            ("background", "Fundo geral"),
            ("panel", "Fundo dos painéis"),
            ("header_background", "Fundo do cabeçalho"),
            ("header_cell_background", "Fundo dos blocos do cabeçalho"),
            ("header_separator", "Divisor do cabeçalho"),

            ("header_accent", "Destaque e filete do cabeçalho"),
            ("header_label", "Texto pequeno dos rótulos"),
            ("header_value", "Valores dos blocos"),

            ("header_limit_danger", "Cor ao atingir limite de pista"),

            ("grid", "Grade do histórico"),
            ("gain", "Ganho / lado direito"),
            ("loss", "Perda / lado esquerdo"),
            ("neutral", "Barra neutra"),
            ("fastest", "Volta rápida"),
            ("warning", "Avisos"),
            ("sector_better", "Setor pessoal melhor"),
            ("sector_worse", "Setor pior"),
            ("sector_session_best", "Melhor setor de todos"),
            ("sector_neutral", "Setor sem valor"),
            ("border", "Borda"),
            ("edit_border", "Borda de edição"),
        ):
            # Sem a chave, mostra a cor efetiva: a de fábrica — e no
            # destaque do cabeçalho, o accent do tema atual.
            fallback = (
                resolve_tokens(self.config).accent
                if key == "header_accent"
                else DELTA_COLOR_DEFAULTS.get(key, "#FFFFFF")
            )
            button = QPushButton(
                self.config
                .setdefault("colors", {})
                .get(key, fallback)
            )
            if key in ("panel", "header_background", "header_cell_background"):
                # Alimenta o fundo da seção enquanto ele segue o tema
                # (valor de fábrica); fundo de seção personalizado
                # abaixo tem prioridade sobre esta cor.
                button.setToolTip(
                    "Vale enquanto o fundo da seção não for "
                    "personalizado abaixo."
                )
            style_color_button(button, button.text())
            button.clicked.connect(
                lambda checked=False, color_key=key:
                self._choose_color(color_key)
            )
            form.addRow(
                label + ":",
                button,
            )
            self._color_buttons[key] = (
                button
            )
        _apply_grouped(grouped)

        self.content_layout.addWidget(group)
        self._build_independent_section_styles()
        self.content_layout.addStretch()

    def _build_independent_section_styles(self) -> None:
        styles = self.config.setdefault("section_styles", {})
        # Só seções cujos campos o renderer lê por inteiro. O bloco
        # destacado usa o accent do tema (cor "Destaque e filete do
        # cabeçalho") e os anúncios de melhor volta/setor são só
        # letras, sem fundo colorido — oferecer fundo/opacidade/raio
        # para eles era controle morto.
        sections = tuple(
            (
                key,
                title,
                DELTA_SECTION_STYLE_DEFAULTS[key]["background"],
                DELTA_SECTION_STYLE_DEFAULTS[key]["border"],
                DELTA_SECTION_STYLE_DEFAULTS[key]["opacity"],
                DELTA_SECTION_STYLE_DEFAULTS[key]["radius"],
            )
            for key, title in (
                ("header", "Fundo externo do cabeçalho"),
                ("header_cells", "Blocos normais do cabeçalho"),
                ("delta_bar", "Linha principal do Delta"),
                ("history", "Histórico do Delta"),
            )
        )
        for key, title, background, border, opacity, radius in sections:
            style = styles.setdefault(key, {})
            style.setdefault("enabled", True)
            style.setdefault("background", background)
            style.setdefault("border", border)
            style.setdefault("opacity", opacity)
            style.setdefault("border_enabled", True)
            style.setdefault("border_width", 0.8)
            style.setdefault("radius", radius)

            group = QGroupBox(title)
            form = QFormLayout(group)

            enabled = QCheckBox()
            enabled.setChecked(config_bool(style.get("enabled", True), True))
            enabled.toggled.connect(
                lambda value, section=key: self._set_section_style(
                    section, "enabled", value
                )
            )

            background_button = QPushButton(str(style.get("background", background)))
            background_button.clicked.connect(
                lambda checked=False, section=key, button=background_button:
                    self._choose_section_style_color(section, "background", button)
            )

            opacity_spin = QDoubleSpinBox()
            opacity_spin.setRange(DELTA_MIN_PANEL_OPACITY * 100.0, 100.0)
            opacity_spin.setDecimals(0)
            opacity_spin.setSuffix(" %")
            opacity_spin.setValue(float(style.get("opacity", opacity)) * 100.0)
            opacity_spin.valueChanged.connect(
                lambda value, section=key: self._set_section_style(
                    section, "opacity", value / 100.0
                )
            )

            border_enabled = QCheckBox()
            border_enabled.setChecked(config_bool(style.get("border_enabled", True), True))
            border_enabled.toggled.connect(
                lambda value, section=key: self._set_section_style(
                    section, "border_enabled", value
                )
            )

            border_button = QPushButton(str(style.get("border", border)))
            border_button.clicked.connect(
                lambda checked=False, section=key, button=border_button:
                    self._choose_section_style_color(section, "border", button)
            )

            border_width = QDoubleSpinBox()
            border_width.setRange(0.0, 8.0)
            border_width.setDecimals(1)
            border_width.setSingleStep(0.2)
            border_width.setSuffix(" px")
            border_width.setValue(float(style.get("border_width", 0.8)))
            border_width.valueChanged.connect(
                lambda value, section=key: self._set_section_style(
                    section, "border_width", value
                )
            )

            radius_spin = QDoubleSpinBox()
            radius_spin.setRange(0.0, 24.0)
            radius_spin.setDecimals(1)
            radius_spin.setSingleStep(1.0)
            radius_spin.setSuffix(" px")
            radius_spin.setValue(float(style.get("radius", radius)))
            radius_spin.valueChanged.connect(
                lambda value, section=key: self._set_section_style(
                    section, "radius", value
                )
            )

            form.addRow("Fundo ativado:", enabled)
            form.addRow("Cor do fundo:", background_button)
            form.addRow("Opacidade do fundo (mín. 88%):", opacity_spin)
            form.addRow("Borda ativada:", border_enabled)
            form.addRow("Cor da borda:", border_button)
            form.addRow("Espessura da borda:", border_width)
            form.addRow("Arredondamento:", radius_spin)

            self._section_style_buttons[(key, "background")] = background_button
            self._section_style_buttons[(key, "border")] = border_button
            self.content_layout.addWidget(group)

    def _set_section_style(self, section: str, key: str, value: Any) -> None:
        self.config.setdefault("section_styles", {}).setdefault(section, {})[key] = value
        self._emit()

    def _choose_section_style_color(
        self,
        section: str,
        key: str,
        button: QPushButton,
    ) -> None:
        style = self.config.setdefault("section_styles", {}).setdefault(section, {})
        current = QColor(str(style.get(key, "#FFFFFF")))
        selected = QColorDialog.getColor(current, self)
        if not selected.isValid():
            return
        value = selected.name(QColor.NameFormat.HexRgb)
        style[key] = value
        button.setText(value)
        style_color_button(button, value)
        self._emit()

    def _choose_logo_directory(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self,
            tr("Escolher pasta de logos"),
        )

        if not selected:
            return

        self.logo_directory.setText(
            selected
        )
        self._set_root(
            "logo_directory",
            selected,
        )

    def _set_element(
        self,
        key: str,
        enabled: bool,
    ) -> None:
        elements = self.config.setdefault("elements", {})
        item = elements.setdefault(key, {})
        if not isinstance(item, dict):
            item = {}
            elements[key] = item
        item["enabled"] = enabled
        if key == "delta_bar":
            # Uma parte, duas chaves históricas: grava as duas juntas
            # para editor, layout e renderer nunca divergirem.
            item["locked"] = False
            self.config["show_gain_loss"] = enabled
        self._emit()

    def _set_nested(
        self,
        section: str,
        key: str,
        value: Any,
    ) -> None:
        self.config.setdefault(
            section,
            {},
        )[key] = value
        self._emit()

    def _set_geometry_nested(
        self,
        section: str,
        key: str,
        value: Any,
    ) -> None:
        self.config.setdefault(section, {})[key] = value
        self.geometry_changed.emit(section, key, value)

    def _set_geometry_root(
        self,
        key: str,
        value: Any,
    ) -> None:
        self.config[key] = value
        self.geometry_changed.emit("", key, value)

    def _set_root(
        self,
        key: str,
        value: Any,
    ) -> None:
        self.config[key] = value
        self._emit()

    def _choose_color(
        self,
        key: str,
    ) -> None:
        current = QColor(
            self.config
            .setdefault("colors", {})
            .get(key, DELTA_COLOR_DEFAULTS.get(key, "#FFFFFF"))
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
        self._color_buttons[key].setText(
            value
        )
        style_color_button(self._color_buttons[key], value)
        self._emit()

    def _emit(self) -> None:
        self.config_changed.emit(
            deepcopy(self.config)
        )
