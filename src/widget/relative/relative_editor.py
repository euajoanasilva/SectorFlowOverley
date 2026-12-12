from __future__ import annotations
from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox, QLabel,
    QSpinBox,
)
from src.ui.animated_toggle import AnimatedToggle as QCheckBox
from src.widget.base.default_flag_controls import add_default_flag_rows
from src.widget.base.style import section_label
from src.widget.standings.standings_editor import StandingsEditor


class RelativeEditor(StandingsEditor):
    IS_RELATIVE = True
    COLUMN_WIDTHS = (
        ("position", "Posição", 46.0),
        ("change", "Mudança de posição", 60.0),
        ("flag", "Bandeira", 62.5),
        ("badge", "Badge", 60.0),
        ("driver", "Nome do piloto", 180.0),
        ("brand", "Marca", 72.0),
        ("number", "Número do carro", 58.0),
        ("pit", "Tempo do pit", 90.0),
        ("interval", "Intervalo da categoria", 100.0),
        ("delta", "Delta acumulado", 90.0),
        ("gap", "Gap", 100.0),
        ("tyre", "Pneus", 76.0),
        ("energy", "Energia", 105.0),
        ("damage", "Danos", 80.0),
        ("track_limits", "Punição", 88.0),
        ("penalty", "Informação", 90.0),
    )

    def __init__(self, config, parent=None):
        config = dict(config)
        config["relative_mode"] = True
        super().__init__(config, parent)
        self.setWindowTitle("Editar Relative")

    def _build_rules(self) -> None:
        group = QGroupBox("Carros ao redor do jogador")
        form = QFormLayout(group)
        note = QLabel(
            "A ordem usa a posição física circular na pista. O jogador fica "
            "no centro; carros à frente aparecem acima e carros atrás abaixo."
        )
        note.setObjectName("mutedNote")
        note.setWordWrap(True)
        form.addRow(note)
        for key, label, default in (
            ("relative_cars_ahead", "Carros à frente:", 5),
            ("relative_cars_behind", "Carros atrás:", 5),
        ):
            control = QSpinBox(); control.setRange(1, 20)
            control.setValue(int(self.config.get(key, default)))
            control.valueChanged.connect(lambda value, current=key: self._set(current, value))
            form.addRow(label, control)
        for key, label in (
            ("show_global_header", "Cabeçalho global:"),
            ("show_column_legend", "Legenda das colunas:"),
            ("position_change_in_class", "Mudança na categoria:"),
        ):
            check = QCheckBox(); check.setChecked(self._checked(key))
            check.toggled.connect(lambda value, current=key: self._set(current, value))
            form.addRow(label, check)
        header_label = section_label("INFORMAÇÕES DO CABEÇALHO")
        form.addRow(header_label)
        for key, label in (
            ("show_header_session_type", "Tipo da sessão:"),
            ("show_header_session_time", "Tempo da sessão:"),
            ("show_header_server_time", "Horário do jogo:"),
            ("show_header_local_time", "Horário do computador:"),
            ("show_header_grip", "Estado da pista:"),
            ("show_header_track_limits", "Limites de pista:"),
            ("show_header_split", "Split da sessão:"),
        ):
            check = QCheckBox()
            check.setChecked(self._checked(key, True))
            check.toggled.connect(
                lambda value, current=key: self._set(current, value)
            )
            form.addRow(label, check)
        self.layout_content.addWidget(group)

    def _build_columns(self) -> None:
        group = QGroupBox("Colunas")
        form = QFormLayout(group)
        note = QLabel("Posição, piloto e gap relativo são obrigatórios.")
        note.setObjectName("mutedNote")
        note.setWordWrap(True)
        form.addRow(note)
        options = (
            ("show_position_change", "Mudança de posição:", True),
            ("show_country_flag", "Bandeira do piloto:", True),
            ("use_flag_images", "Usar imagem da bandeira:", True),
            ("show_badge", "Badge do piloto:", True),
            ("use_badge_images", "Usar imagem do badge:", True),
            ("show_brand_logo", "Logo da marca:", True),
            ("show_car_number", "Número do carro:", True),
            ("show_tyre", "Pneu:", True),
            ("show_invalid_lap_status", "Volta inválida:", True),
            ("show_track_limits_column", "Punição:", True),
            ("show_penalty_column", "Informação:", True),
            ("detach_penalty_column", "Informação fora do bloco:", True),
            ("show_energy", "Bateria/Energia:", True),
            ("show_damage", "Dano:", True),
        )
        for key, label, default in options:
            check = QCheckBox(); check.setChecked(self._checked(key, default))
            check.toggled.connect(lambda value, current=key: self._set(current, value))
            form.addRow(label, check)
        add_default_flag_rows(form, self.config, self._set, self)
        name_format = QComboBox()
        name_format.addItem("Nome completo (Romario Santos)", "full")
        name_format.addItem(
            "Nome + sobrenome abreviado (Romario S.)", "first_last_initial"
        )
        name_format.addItem(
            "Nome abreviado + sobrenome (R. Santos)", "first_initial_last"
        )
        selected_index = name_format.findData(str(self._value("driver_name_format")))
        name_format.setCurrentIndex(max(0, selected_index))
        name_format.currentIndexChanged.connect(
            lambda _index: self._set(
                "driver_name_format", str(name_format.currentData())
            )
        )
        form.addRow("Formato do nome do piloto:", name_format)
        widths = self.config.setdefault("column_widths", {})
        form.addRow(section_label("LARGURA INDIVIDUAL DAS COLUNAS"))
        note_width = QLabel(
            "Cada largura vale em px na escala do widget e o painel acompanha "
            "a soma das colunas. As outras acompanham automaticamente o "
            "texto e a altura da linha."
        )
        note_width.setObjectName("mutedNote")
        note_width.setWordWrap(True)
        form.addRow(note_width)
        for key, label, default in self.COLUMN_WIDTHS:
            if key not in {"driver", "flag", "tyre", "badge", "brand"}:
                continue
            control = QDoubleSpinBox(); control.setRange(24.0, 600.0)
            control.setSingleStep(2.0); control.setSuffix(" px")
            control.setValue(float(widths.get(key, default)))
            control.valueChanged.connect(lambda value, current=key: self._set_column_width(current, value))
            form.addRow(label + ":", control)
        self.layout_content.addWidget(group)


    def _build_local_source(self) -> None:
        # Fonte única: o pipeline compartilhado Standings/Relative é
        # alimentado pela config do Standings. Mostrar os mesmos
        # controles aqui fazia um editor sobrescrever o outro.
        group = QGroupBox("Fontes de dados do LMU")
        form = QFormLayout(group)
        note = QLabel(
            "Standings e Relative usam o mesmo pipeline de dados. "
            "REST local, consulta externa e split são configurados "
            "no editor do Standings e valem para os dois."
        )
        note.setObjectName("mutedNote")
        note.setWordWrap(True)
        form.addRow(note)
        self.layout_content.addWidget(group)
