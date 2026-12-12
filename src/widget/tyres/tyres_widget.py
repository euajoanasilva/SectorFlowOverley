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

from typing import Any

from PySide6.QtCore import (
    QPoint,
    QRectF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QMouseEvent,
    QPaintEvent,
    QPainter,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from src.i18n import tr
from src.widget.base.style import (
    apply_tabular_numbers,
    legible_panel_opacity,
    opaque_enough,
    readable_text_color,
    resolve_tokens,
    rgba_css,
)

from .tyres_logic import TyresLogic
from .tyres_models import (
    TyreWheelViewData,
    TyresViewData,
)
from src.ui.performance import (
    StructuralGate,
    set_stylesheet_if_changed,
    structural_signature,
)
from src.widget.base.config_defaults import config_bool
from src.widget.base.text_fit import (
    clamp_geometry,
    common_fit_factor,
    measure_text_height,
    measure_text_width,
    resize_width_from_delta,
)
from src.widget.base.units import normalize_temperature_unit


def tyres_panel_margin(config: dict[str, Any], scale: float) -> int:
    return max(
        0,
        round(float(config.get("panel_margin", 4.0)) * float(scale)),
    )


def tyres_wear_font_size(
    config: dict[str, Any],
    base_font: int,
    scale: float,
) -> int:
    # Acompanha a escala responsiva: ignorar ``scale`` fazia a fonte
    # do desgaste/composto ficar fixa ao redimensionar (grande demais
    # em painel estreito, pequena em painel largo).
    wear_scale = max(0.50, float(config.get("wear_font_scale", 1.265)))
    return max(1, round(base_font * wear_scale * max(0.05, float(scale))))


# Cada texto do Tyres tem fonte e tamanho próprios no editor
# (``<elemento>_font_name`` / ``<elemento>_font_size``). Sem a chave
# nova, o tamanho deriva da configuração antiga (``font_size`` +
# ``wear_font_scale``) e a família de ``font_name``, então o visual
# de quem já usa não muda até a pessoa ajustar um elemento.
TYRES_FONT_ELEMENTS = (
    "tyre_temp",
    "brake_temp",
    "wear",
    "pressure",
    "surface",
    "position",
    "detail",
    "brake_pressure",
    "compound",
    "status",
)

# Tamanho legado (escala 1) de cada elemento, como fração da fonte
# base antiga; ``None`` = segue o desgaste (``wear_font_scale``).
_TYRES_LEGACY_FONT_RATIO: dict[str, float | None] = {
    "tyre_temp": None,
    "brake_temp": 0.72,
    "wear": None,
    "pressure": 0.55,
    "surface": 0.55,
    "position": 0.55,
    "detail": 0.55,
    "brake_pressure": 0.55,
    "compound": None,
    "status": None,
}


def tyres_font_name(config: dict[str, Any], element: str) -> str:
    """Família do elemento, caindo para a fonte geral antiga."""
    name = str(config.get(f"{element}_font_name") or "").strip()
    if name:
        return name
    return str(config.get("font_name") or "Segoe UI")


def tyres_font_sizes(
    config: dict[str, Any],
    scale: float,
) -> dict[str, int]:
    """Tamanhos de cada texto na escala atual.

    Chave própria (``<elemento>_font_size``, tamanho de desenho na
    escala 1) vence; sem ela vale a derivação antiga, para a
    configuração salva continuar com o mesmo visual.
    """
    try:
        base_font = max(1, int(config.get("font_size", 14)))
    except (TypeError, ValueError):
        base_font = 14
    s = max(0.05, float(scale))
    wear = tyres_wear_font_size(config, base_font, s)
    sizes: dict[str, int] = {"base": base_font}
    for element in TYRES_FONT_ELEMENTS:
        try:
            own = float(config.get(f"{element}_font_size") or 0)
        except (TypeError, ValueError):
            own = 0.0
        if own > 0:
            sizes[element] = max(1, round(own * s))
            continue
        ratio = _TYRES_LEGACY_FONT_RATIO[element]
        sizes[element] = (
            wear if ratio is None
            else max(1, round(base_font * ratio * s))
        )
    # Apelidos antigos para quem já lia estas chaves.
    sizes["main"] = sizes["tyre_temp"]
    sizes["brake"] = sizes["brake_temp"]
    return sizes


def tyres_brake_temperature_models(
    config: dict[str, Any],
) -> tuple[str, str]:
    """Textos-modelo mais largos do freio na unidade escolhida.

    O ajuste antigo media só ``8888``: sem grau/sufixo, sem sinal e
    sem o quarto dígito. Na tela, ``284°`` já encostava nas bordas da
    caixinha verde; ``-888°F``/``8888°F`` cortariam de vez. Medir os
    dois extremos mantém a caixa estável quando a temperatura sobe,
    sem o texto pular de tamanho a cada grau.
    """
    unit = normalize_temperature_unit(config.get("temperature_unit", "C"))
    suffix = {"C": "°", "K": "K", "F": "°F"}[unit]
    return (f"-888{suffix}", f"8888{suffix}")


def tyres_brake_padding(scale: float) -> int:
    return max(1, round(2 * max(0.05, float(scale))))


def tyres_brake_inner_width(brake_width: float, scale: float) -> float:
    """Largura útil do rótulo: caixa menos respiro e borda de 1px."""
    return max(
        1.0,
        float(brake_width) - 2 * tyres_brake_padding(scale) - 2.0,
    )


def _tyres_measured_width(
    font_name: str,
    size: int,
    text: str,
    weight: int,
) -> float:
    font = QFont(font_name)
    # O stylesheet desenha o freio em font-weight 900; medir em
    # negrito comum (700) subestimava a largura e cortava as pontas.
    font.setWeight(QFont.Weight(weight))
    font.setPixelSize(max(1, int(size)))
    return measure_text_width(apply_tabular_numbers(font), text)


def tyres_brake_design_width(config: dict[str, Any]) -> float:
    """Largura de desenho (escala 1) da caixa do freio.

    Nunca menor que a configurada, e grande o bastante para o texto
    modelo medido na fonte/peso reais mais respiro, borda e folga.
    Assim, fonte diferente, fonte maior ou unidade mais larga
    alargam a caixinha em vez de cortar o número.
    """
    try:
        configured = float(config.get("brake_base_width", 38) or 38)
    except (TypeError, ValueError):
        configured = 38.0
    sizes = tyres_font_sizes(config, 1.0)
    need = max(
        _tyres_measured_width(
            tyres_font_name(config, "brake_temp"),
            sizes["brake_temp"], model, 900)
        for model in tyres_brake_temperature_models(config)
    )
    need = max(
        need,
        _tyres_measured_width(
            tyres_font_name(config, "brake_pressure"),
            sizes["brake_pressure"], "100%", 700),
    )
    # Respiro (2px de cada lado na escala 1) + borda (1px de cada
    # lado) + folga para arredondamento em escalas pequenas, onde o
    # respiro mínimo de 1px pesa proporcionalmente mais.
    return max(1.0, configured, need + 10.0)


def tyres_tyre_temperature_models(
    config: dict[str, Any],
) -> tuple[str, str]:
    """Textos-modelo mais largos da temperatura do pneu na unidade.

    Três dígitos com decimal (``888.8°``/``888.8K``/``888.8°F``) e
    negativo de dois dígitos cobrem qualquer leitura real do pneu
    sem o modelo irreal ``-888.8°``, que espremia a fonte de volta
    ao mesmo tamanho mesmo aumentando no editor.
    """
    unit = normalize_temperature_unit(config.get("temperature_unit", "C"))
    suffix = {"C": "°", "K": "K", "F": "°F"}[unit]
    return (f"888.8{suffix}", f"-88.8{suffix}")


def tyres_tyre_design_width(config: dict[str, Any]) -> float:
    """Largura de desenho (escala 1) do cartão do pneu.

    Nunca menor que a configurada, e grande o bastante para a
    temperatura do pneu e o desgaste medidos na fonte/tamanho
    próprios de cada um. Sem isso a largura fixa encolhia a fonte
    de volta no ajuste e aumentar o tamanho no editor não mudava
    nada na tela (relato da Joana: sem opção de editar o tamanho
    da fonte dos pneus com desgaste).
    """
    try:
        configured = float(config.get("tyre_base_width", 70) or 70)
    except (TypeError, ValueError):
        configured = 70.0
    sizes = tyres_font_sizes(config, 1.0)
    need = max(
        _tyres_measured_width(
            tyres_font_name(config, "tyre_temp"),
            sizes["tyre_temp"], model, 900)
        for model in tyres_tyre_temperature_models(config)
    )
    need = max(
        need,
        _tyres_measured_width(
            tyres_font_name(config, "wear"),
            sizes["wear"], "100%", 900),
    )
    # Respiro interno do cartão (2px de cada lado na escala 1) +
    # folga para arredondamento em escalas pequenas.
    return max(36.0, configured, need + 10.0)


def tyres_main_frame_style(
    config: dict[str, Any],
    background: str,
    radius: int,
    border_width: int,
    border: str,
) -> str:
    if not config_bool(config.get("show_background", True), True):
        return "background: transparent; border: none;"
    return (
        f"background-color: {background}; "
        f"border-radius: {radius}px; "
        f"border: {border_width}px solid {border};"
    )


class WheelGroup(QWidget):
    def __init__(
        self,
        index: int,
        is_left: bool,
        is_front: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        self.setObjectName("TyreWheelGroup")
        self.index = index
        self.is_left = is_left
        self.is_front = is_front
        self.scale = 1.0

        self.group_layout = QVBoxLayout(
            self
        )
        self.group_layout.setContentsMargins(
            0,
            0,
            0,
            0,
        )

        self.wear_label = QLabel("100%")
        self.wear_label.setObjectName(
            "WearLabel"
        )
        self.wear_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        self.wear_box = QWidget()
        self.wear_box_layout = QHBoxLayout(
            self.wear_box
        )
        self.wear_box_layout.setContentsMargins(
            0,
            0,
            0,
            0,
        )
        self.wear_box_layout.setSpacing(0)
        self.wear_offset = QWidget()
        if self.is_left:
            self.wear_box_layout.addWidget(
                self.wear_label
            )
            self.wear_box_layout.addWidget(
                self.wear_offset
            )
        else:
            self.wear_box_layout.addWidget(
                self.wear_offset
            )
            self.wear_box_layout.addWidget(
                self.wear_label
            )

        self.wheel_box = QWidget()
        self.wheel_box_layout = QHBoxLayout(
            self.wheel_box
        )
        self.wheel_box_layout.setContentsMargins(
            0,
            0,
            0,
            0,
        )

        self.tyre_frame = QFrame()
        self.tyre_frame.setObjectName(
            "TyreFrame"
        )
        self.tyre_layout = QVBoxLayout(
            self.tyre_frame
        )
        self.tyre_layout.setContentsMargins(
            0,
            0,
            0,
            0,
        )

        self.position_label = QLabel(
            ("FL", "FR", "RL", "RR")[
                index
            ]
        )
        self.position_label.setObjectName(
            "PositionLabel"
        )
        self.position_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        self.main_temp_label = QLabel(
            "--.-"
        )
        self.main_temp_label.setObjectName(
            "MainTempLabel"
        )
        self.main_temp_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        self.surface_label = QLabel(
            "L -- / C -- / R --"
        )
        self.surface_label.setObjectName(
            "SurfaceLabel"
        )
        self.surface_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        self.pressure_label = QLabel(
            "--- kPa"
        )
        self.pressure_label.setObjectName(
            "PressureLabel"
        )
        self.pressure_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        self.carcass_label = QLabel(
            "CAR --°"
        )
        self.carcass_label.setObjectName(
            "DetailLabel"
        )
        self.carcass_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        self.optimal_label = QLabel(
            "OPT --°"
        )
        self.optimal_label.setObjectName(
            "DetailLabel"
        )
        self.optimal_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        self.advanced_label = QLabel("")
        self.advanced_label.setObjectName(
            "AdvancedLabel"
        )
        self.advanced_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        self.advanced_label.setWordWrap(
            True
        )

        self.status_label = QLabel("")
        self.status_label.setObjectName(
            "StatusLabel"
        )
        self.status_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        self.status_label.hide()

        self.tyre_layout.addWidget(
            self.position_label
        )
        self.tyre_layout.addWidget(
            self.main_temp_label,
            1,
        )
        self.tyre_layout.addWidget(
            self.surface_label
        )
        self.tyre_layout.addWidget(
            self.pressure_label
        )
        self.tyre_layout.addWidget(
            self.carcass_label
        )
        self.tyre_layout.addWidget(
            self.optimal_label
        )
        self.tyre_layout.addWidget(
            self.advanced_label
        )
        self.tyre_layout.addWidget(
            self.status_label
        )

        self.brake_frame = QFrame()
        self.brake_frame.setObjectName(
            "BrakeFrame"
        )
        self.brake_layout = QVBoxLayout(
            self.brake_frame
        )
        self.brake_layout.setContentsMargins(
            0,
            0,
            0,
            0,
        )

        self.brake_temp_label = QLabel(
            "---"
        )
        self.brake_temp_label.setObjectName(
            "BrakeTempLabel"
        )
        self.brake_temp_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        self.brake_pressure_label = QLabel(
            ""
        )
        self.brake_pressure_label.setObjectName(
            "BrakePressureLabel"
        )
        self.brake_pressure_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        self.brake_pressure_label.hide()

        self.brake_layout.addWidget(
            self.brake_temp_label
        )
        self.brake_layout.addWidget(
            self.brake_pressure_label
        )

        if self.is_left:
            self.wheel_box_layout.addWidget(
                self.tyre_frame
            )
            self.wheel_box_layout.addWidget(
                self.brake_frame,
                alignment=Qt.AlignmentFlag.AlignVCenter,
            )
            self.wheel_box_layout.setAlignment(
                Qt.AlignmentFlag.AlignRight
                | Qt.AlignmentFlag.AlignVCenter
            )
        else:
            self.wheel_box_layout.addWidget(
                self.brake_frame,
                alignment=Qt.AlignmentFlag.AlignVCenter,
            )
            self.wheel_box_layout.addWidget(
                self.tyre_frame
            )
            self.wheel_box_layout.setAlignment(
                Qt.AlignmentFlag.AlignLeft
                | Qt.AlignmentFlag.AlignVCenter
            )

        self.group_layout.addWidget(
            self.wheel_box
        )
        self.group_layout.addWidget(
            self.wear_box,
            alignment=(
                Qt.AlignmentFlag.AlignRight
                if self.is_left
                else Qt.AlignmentFlag.AlignLeft
            ),
        )

    def apply_visibility(
        self,
        config: dict[str, Any],
    ) -> None:
        self.position_label.setVisible(
            config_bool(config.get(
                    "show_position_labels",
                    True,
                ), True)
        )
        self.surface_label.setVisible(
            config_bool(config.get(
                    "show_surface_temperatures",
                    True,
                ), True)
        )
        self.pressure_label.setVisible(
            config_bool(config.get(
                    "show_pressure",
                    True,
                ), True)
        )
        self.carcass_label.setVisible(
            config_bool(config.get(
                    "show_carcass_temperature",
                    False,
                ), False)
        )
        self.optimal_label.setVisible(
            config_bool(config.get(
                    "show_optimal_temperature",
                    False,
                ), False)
        )
        self.advanced_label.setVisible(
            any(
                config_bool(config.get(
                        key,
                        False,
                    ), False)
                for key in (
                    "show_tire_load",
                    "show_grip_fraction",
                    "show_camber",
                    "show_toe",
                    "show_deflection",
                )
            )
        )
        self.brake_pressure_label.setVisible(
            config_bool(config.get(
                    "show_brake_pressure",
                    False,
                ), False)
        )

    def apply_scale(
        self,
        scale: float,
        config: dict[str, Any],
    ) -> None:
        self.scale = max(
            0.05,
            float(scale),
        )
        s = self.scale
        tyre_width = max(
            1,
            round(tyres_tyre_design_width(config) * s),
        )
        tyre_height = max(
            1,
            round(
                float(
                    config.get(
                        "tyre_base_height",
                        105,
                    )
                )
                * s
            ),
        )
        brake_width = max(
            1,
            round(tyres_brake_design_width(config) * s),
        )
        brake_height = max(
            1,
            round(
                float(
                    config.get(
                        "brake_base_height",
                        40,
                    )
                )
                * s
            ),
        )
        gap = max(
            1,
            round(3 * s),
        )
        wheel_gap = max(
            1,
            round(2 * s),
        )

        self.group_layout.setSpacing(
            gap
        )
        self.wheel_box_layout.setSpacing(
            wheel_gap
        )
        self.tyre_layout.setSpacing(
            max(
                0,
                round(1 * s),
            )
        )
        self.brake_layout.setSpacing(
            max(
                0,
                round(1 * s),
            )
        )

        tyre_padding = max(
            1,
            round(2 * s),
        )
        self.tyre_layout.setContentsMargins(
            tyre_padding,
            tyre_padding,
            tyre_padding,
            tyre_padding,
        )
        brake_padding = tyres_brake_padding(s)
        self.brake_layout.setContentsMargins(
            brake_padding,
            brake_padding,
            brake_padding,
            brake_padding,
        )
        # Linhas empilhadas: a altura fixa cortava detalhe/status
        # quando varias linhas eram ligadas ou a fonte crescia. A
        # altura passa a ser pelo menos a soma das linhas visiveis
        # medidas na fonte real.
        sizes = tyres_font_sizes(config, s)

        def line_height(element: str) -> float:
            font = QFont(tyres_font_name(config, element))
            font.setBold(True)
            font.setPixelSize(max(1, sizes[element]))
            return measure_text_height(apply_tabular_numbers(font))

        tyre_rows = [
            (self.position_label, "position"),
            (self.main_temp_label, "tyre_temp"),
            (self.surface_label, "surface"),
            (self.pressure_label, "pressure"),
            (self.carcass_label, "detail"),
            (self.optimal_label, "detail"),
            (self.advanced_label, "detail"),
            (self.status_label, "status"),
        ]
        visible_rows = [
            element for label, element in tyre_rows
            if not label.isHidden()
        ]
        if visible_rows:
            tyre_height = max(tyre_height, round(
                sum(line_height(element) for element in visible_rows)
                + max(0, round(1 * s)) * (len(visible_rows) - 1)
                + 2 * tyre_padding
            ))
        brake_rows = [
            element for label, element in (
                (self.brake_temp_label, "brake_temp"),
                (self.brake_pressure_label, "brake_pressure"),
            ) if not label.isHidden()
        ]
        if brake_rows:
            brake_height = max(brake_height, round(
                sum(line_height(element) for element in brake_rows)
                + 2 * brake_padding
            ))
        self.tyre_frame.setFixedSize(
            tyre_width,
            tyre_height,
        )
        self.brake_frame.setFixedSize(
            brake_width,
            brake_height,
        )
        self.wear_label.setFixedWidth(
            tyre_width
        )
        self.wear_offset.setFixedWidth(
            brake_width + wheel_gap
        )
        self.wear_box.setFixedWidth(
            tyre_width + brake_width + wheel_gap
        )

    def render(
        self,
        wheel: TyreWheelViewData,
        logic: TyresLogic,
        config: dict[str, Any],
    ) -> None:
        temp_c = logic.main_temperature_c(
            wheel
        )
        compound_symbols = {
            "soft": "S", "medium": "M", "hard": "H",
            "wet": "W", "intermediate": "I",
        }
        compound_key = wheel.compound_name.casefold()
        compound_symbol = next(
            (symbol for name, symbol in compound_symbols.items() if name in compound_key),
            wheel.compound_name[:1].upper() if wheel.compound_name else "?",
        )
        self.position_label.setText(f"{wheel.position}  {compound_symbol}")
        self.main_temp_label.setText(
            logic.temperature_text(
                temp_c,
                decimals=1,
            )
        )
        self.wear_label.setText(
            logic.wear_text(wheel)
        )
        # Desgaste fica fora do bloco do pneu: com o fundo desligado, a
        # cor semantica (branco/cinza/amarelo) ganharia do asfalto claro
        # sem uma pilula escura atras. Com fundo ligado, sem pilula.
        wear_pill = (
            ""
            if config_bool(config.get("show_background", True), True)
            else (
                "background-color: rgba(0, 0, 0, 0.62);"
                f" border-radius: {max(3, round(5 * self.scale))}px;"
            )
        )
        set_stylesheet_if_changed(
            self.wear_label,
            f"color: {logic.wear_color(wheel)}; {wear_pill}",
        )
        self.brake_temp_label.setText(
            logic.temperature_text(
                wheel.brake_temp_c,
                decimals=0,
            )
        )
        self.pressure_label.setText(
            logic.pressure_text(
                wheel.pressure_kpa
            )
        )
        self.surface_label.setText(
            "L "
            + logic.temperature_text(
                wheel.surface_left_c,
                decimals=0,
            )
            + "  C "
            + logic.temperature_text(
                wheel.surface_center_c,
                decimals=0,
            )
            + "  R "
            + logic.temperature_text(
                wheel.surface_right_c,
                decimals=0,
            )
        )
        self.carcass_label.setText(
            "CAR "
            + logic.temperature_text(
                wheel.carcass_temp_c,
                decimals=0,
            )
        )
        self.optimal_label.setText(
            "OPT "
            + logic.temperature_text(
                wheel.optimal_temp_c,
                decimals=0,
            )
        )
        self.brake_pressure_label.setText(
            f"{wheel.brake_pressure * 100:.0f}%"
        )
        advanced = logic.advanced_text(
            wheel
        )
        self.advanced_label.setText(
            advanced
        )
        status = logic.status_text(
            wheel
        )
        self.status_label.setText(
            status
        )
        self.status_label.setVisible(
            bool(status)
        )

        # O fundo representa o estado térmico geral calculado pelo LMU/doX.
        # As temperaturas L/C/R continuam visíveis como números, mas não
        # devem esconder que um pneu Wet inteiro está superaquecido.
        main_thermal_color = logic.temperature_color(wheel, temp_c)
        zone_colors = [main_thermal_color] * 3
        brake_color = logic.brake_color(
            wheel.brake_temp_c
        )
        colors = config.get(
            "colors",
            {},
        )
        compound_borders = {
            "S": "#F4F4F4",
            "M": "#FFD32A",
            "H": "#E53935",
            "W": "#2196F3",
            "I": "#43A047",
        }
        border = compound_borders.get(
            compound_symbol,
            colors.get("tyre_border", "#B9E83B"),
        )
        radius = max(
            3,
            round(7 * self.scale),
        )
        brake_radius = max(
            3,
            round(6 * self.scale),
        )

        if wheel.detached:
            status_color = colors.get(
                "detached",
                "#6D1B1B",
            )
            zone_colors = [status_color] * 3
        elif wheel.flat:
            status_color = colors.get(
                "flat",
                "#7D2222",
            )
            zone_colors = [status_color] * 3

        left_color, center_color, right_color = zone_colors

        # Texto sobre a cor termica semantica: preto no amarelo quente,
        # branco no azul/verde/vermelho (antes era branco fixo e sumia
        # no pneu quente). A cor do pneu/freio nao muda, so a do texto.
        tokens = resolve_tokens(config)
        tyre_text = readable_text_color(center_color, tokens)
        for label in (
            self.position_label,
            self.main_temp_label,
            self.surface_label,
            self.pressure_label,
            self.carcass_label,
            self.optimal_label,
            self.advanced_label,
            self.status_label,
        ):
            set_stylesheet_if_changed(label, f"color: {tyre_text};")
        brake_text = readable_text_color(brake_color, tokens)
        for label in (self.brake_temp_label, self.brake_pressure_label):
            set_stylesheet_if_changed(label, f"color: {brake_text};")

        # Quando as três amostras possuem o mesmo estado, usar cor sólida.
        # Isso torna inequívoco o alerta de um Wet superaquecido; o gradiente
        # do Qt podia parecer apenas uma faixa decorativa em widgets pequenos.
        if len({left_color, center_color, right_color}) == 1:
            tyre_background = f"background-color: {left_color};"
        else:
            tyre_background = f"""
                background: qlineargradient(
                    x1: 0, y1: 0, x2: 1, y2: 0,
                    stop: 0 {left_color},
                    stop: 0.32 {left_color},
                    stop: 0.34 {center_color},
                    stop: 0.65 {center_color},
                    stop: 0.67 {right_color},
                    stop: 1 {right_color}
                );
            """

        set_stylesheet_if_changed(
            self.tyre_frame,
            f"""
            QFrame#TyreFrame {{
                {tyre_background}
                border-radius: {radius}px;
                border: {max(1.0, round(2 * self.scale * 1.265, 1))}px solid {border};
            }}
            """,
        )
        set_stylesheet_if_changed(
            self.brake_frame,
            f"""
            QFrame#BrakeFrame {{
                background-color: {brake_color};
                border-radius: {brake_radius}px;
                border: 1px solid rgba(0, 0, 0, 0.55);
            }}
            """,
        )


class TyresWidget(QWidget):
    geometry_changed = Signal(
        str,
        float,
        float,
        float,
        float,
    )
    selected = Signal(str)

    BASE_WIDTH = 390.0

    def __init__(
        self,
        widget_id: str,
        config: dict[str, Any],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)

        self.widget_id = widget_id
        self.config = config
        self.logic = TyresLogic(config)
        self.view_data = self.logic.preview()
        self.edit_mode = False

        self._dragging = False
        self._resizing = False
        self._drag_offset = QPoint()
        self._resize_start_global = QPoint()
        self._resize_start_width = 0
        self._resize_start_height = 0
        self._responsive_scale = 1.0
        self._metrics_pending = False
        self._metrics_gate = StructuralGate()
        self._fitting = False

        self.setWindowTitle(
            "Sector Flow Drive - Tyres"
        )
        self.setAttribute(
            Qt.WidgetAttribute.WA_TranslucentBackground,
            True,
        )
        self.setMinimumWidth(230)
        self.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Fixed,
        )

        self.root_layout = QVBoxLayout(
            self
        )
        self.root_layout.setContentsMargins(
            0,
            0,
            0,
            0,
        )

        self.main_frame = QFrame()
        self.main_frame.setObjectName(
            "TyresMainFrame"
        )
        self.main_layout = QVBoxLayout(
            self.main_frame
        )
        self.root_layout.addWidget(
            self.main_frame
        )

        self.compound_label = QLabel(
            "FRONT --  |  REAR --"
        )
        self.compound_label.setObjectName(
            "CompoundLabel"
        )
        self.compound_label.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        self.main_layout.addWidget(
            self.compound_label
        )

        self.front_row = QHBoxLayout()
        self.rear_row = QHBoxLayout()

        self.wheel_groups = [
            WheelGroup(
                0,
                is_left=True,
                is_front=True,
            ),
            WheelGroup(
                1,
                is_left=False,
                is_front=True,
            ),
            WheelGroup(
                2,
                is_left=True,
                is_front=False,
            ),
            WheelGroup(
                3,
                is_left=False,
                is_front=False,
            ),
        ]

        self.front_row.addWidget(
            self.wheel_groups[0],
            1,
        )
        self.front_row.addWidget(
            self.wheel_groups[1],
            1,
        )
        self.rear_row.addWidget(
            self.wheel_groups[2],
            1,
        )
        self.rear_row.addWidget(
            self.wheel_groups[3],
            1,
        )

        self.main_layout.addLayout(
            self.front_row
        )
        self.center_gap = QWidget()
        self.center_gap.setFixedHeight(
            14
        )
        self.main_layout.addWidget(
            self.center_gap
        )
        self.main_layout.addLayout(
            self.rear_row
        )

        self.global_warning = QLabel("")
        self.global_warning.setObjectName(
            "GlobalWarning"
        )
        self.global_warning.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        self.global_warning.hide()
        self.main_layout.addWidget(
            self.global_warning
        )

        self.apply_config()
        self._render()

    def apply_config(self) -> None:
        self.logic.update_config(
            self.config
        )
        self.setWindowOpacity(
            max(
                0.10,
                min(
                    1.0,
                    float(
                        self.config.get(
                            "opacity",
                            1.0,
                        )
                    ),
                ),
            )
        )
        self.compound_label.setVisible(
            config_bool(self.config.get(
                    "show_compound",
                    False,
                ), False)
        )

        for group in self.wheel_groups:
            group.apply_visibility(
                self.config
            )

        self._schedule_metrics()
        self._render()

    def update_config(
        self,
        config: dict[str, Any],
    ) -> None:
        self.config = config
        self.apply_config()

    def apply_normalized_geometry(
        self,
        screen_geometry,
    ) -> None:
        position = self.config.get(
            "position",
            {},
        )
        size = self.config.get(
            "size",
            {},
        )
        scale = max(
            0.35,
            float(
                self.config.get(
                    "scale",
                    1.0,
                )
            ),
        )
        width = max(
            self.minimumWidth(),
            int(
                screen_geometry.width()
                * float(
                    size.get(
                        "width",
                        0.20,
                    )
                )
                * scale
            ),
        )
        x = int(
            screen_geometry.left()
            + screen_geometry.width()
            * float(
                position.get(
                    "x",
                    0.05,
                )
            )
        )
        y = int(
            screen_geometry.top()
            + screen_geometry.height()
            * float(
                position.get(
                    "y",
                    0.45,
                )
            )
        )

        self.setGeometry(*clamp_geometry(
            x, y, width, max(100, self.height()),
            screen_geometry.left(), screen_geometry.top(),
            screen_geometry.width(), screen_geometry.height(),
            minimum_width=self.minimumWidth(), minimum_height=1,
        ))
        self._schedule_metrics()

    def update_telemetry(
        self,
        player: Any,
    ) -> None:
        if player is None:
            return

        self.view_data = (
            self.logic.build_view(
                player
            )
        )
        self._render()

    def _render(self) -> None:
        front = (
            self.view_data.front_compound
            or "--"
        )
        rear = (
            self.view_data.rear_compound
            or "--"
        )
        self.compound_label.setText(
            tr(
                "DIANTEIRO {front}  |  TRASEIRO {rear}",
                front=front,
                rear=rear,
            )
        )

        warnings: list[str] = []

        for index, group in enumerate(
            self.wheel_groups
        ):
            wheel = (
                self.view_data.wheels[index]
                if index
                < len(
                    self.view_data.wheels
                )
                else TyreWheelViewData(
                    index=index,
                )
            )
            group.render(
                wheel,
                self.logic,
                self.config,
            )
            status = self.logic.status_text(
                wheel
            )

            if status:
                warnings.append(
                    f"{wheel.position} {status}"
                )

        self.global_warning.setText(
            " | ".join(warnings)
        )
        self.global_warning.setVisible(
            bool(warnings)
        )
        self._schedule_metrics()

    def resizeEvent(
        self,
        event: QResizeEvent,
    ) -> None:
        super().resizeEvent(event)
        self._schedule_metrics()

    def _schedule_metrics(self) -> None:
        if self._metrics_pending:
            return

        self._metrics_pending = True
        QTimer.singleShot(
            0,
            self._apply_responsive_metrics,
        )

    def _apply_responsive_metrics(
        self,
    ) -> None:
        self._metrics_pending = False
        # Fase B: atualizacao comum nao reaplica layout/estilo; as
        # cores semanticas das rodas sao tratadas no render, so
        # quando a cor realmente muda.
        if not self._metrics_gate.should_apply(
            structural_signature(
                self.width(),
                self.config,
                (not self.global_warning.isHidden(),),
            )
        ):
            return
        minimum = max(
            0.35,
            float(
                self.config.get(
                    "responsive_min_scale",
                    0.55,
                )
            ),
        )
        maximum = max(
            minimum,
            float(
                self.config.get(
                    "responsive_max_scale",
                    2.2,
                )
            ),
        )
        internal = max(
            0.50,
            float(
                self.config.get(
                    "internal_scale",
                    1.0,
                )
            ),
        )
        requested_scale = max(
            minimum,
            min(
                maximum,
                self.width()
                / self.BASE_WIDTH
                * internal,
            ),
        )
        # Os cartões do pneu e do freio podem alargar pelo texto
        # medido (fonte, tamanho, unidade, sinal/dígitos); a escala
        # do painel inteiro tem de contar essa largura real, senão
        # o conjunto estoura ou a fonte maior é espremida de volta.
        tyre_base_width = tyres_tyre_design_width(self.config)
        brake_base_width = tyres_brake_design_width(self.config)
        panel_margin_base = max(
            0.0,
            float(self.config.get("panel_margin", 4.0)),
        )
        fit_denominator = (
            2.0 * (tyre_base_width + brake_base_width + 2.0)
            + 5.0
            + 2.0 * panel_margin_base
            + 4.0
        )
        fit_scale = max(
            0.05,
            self.width() / max(1.0, fit_denominator),
        )
        self._responsive_scale = min(
            requested_scale,
            fit_scale,
        )
        s = self._responsive_scale
        margin = tyres_panel_margin(self.config, s)
        row_gap = max(
            3,
            round(5 * s),
        )

        self.main_layout.setContentsMargins(
            margin,
            margin,
            margin,
            margin,
        )
        self.main_layout.setSpacing(
            max(
                1,
                round(2 * s),
            )
        )
        self.front_row.setSpacing(
            row_gap
        )
        self.rear_row.setSpacing(
            row_gap
        )
        self.center_gap.setFixedHeight(
            max(
                4,
                round(9 * s),
            )
        )

        for group in self.wheel_groups:
            group.apply_visibility(
                self.config
            )
            group.apply_scale(
                s,
                self.config,
            )

        self._apply_style(s)
        self._render_without_reschedule()
        QTimer.singleShot(
            0,
            self._fit_content,
        )

    def _render_without_reschedule(
        self,
    ) -> None:
        for index, group in enumerate(
            self.wheel_groups
        ):
            if index < len(
                self.view_data.wheels
            ):
                group.render(
                    self.view_data.wheels[
                        index
                    ],
                    self.logic,
                    self.config,
                )

    def _apply_style(
        self,
        scale: float,
    ) -> None:
        colors = self.config.get(
            "colors",
            {},
        )
        tokens = resolve_tokens(self.config)
        # Fundo com piso de opacidade: config legada com alfa baixo
        # deixava o fundo cru quase transparente sobre o jogo claro.
        background = rgba_css(
            opaque_enough(str(colors.get(
                "background", tokens.background))).name(
                QColor.NameFormat.HexRgb),
            legible_panel_opacity(
                self.config.get("background_opacity", 0.94)),
        )
        # Cartao de cada roda com piso de opacidade da base.
        panel = rgba_css(
            opaque_enough(str(colors.get(
                "panel", tokens.panel))).name(QColor.NameFormat.HexRgb),
            legible_panel_opacity(
                self.config.get("panel_opacity", 0.94)),
        )
        panel_border = colors.get(
            "panel_border",
            "#26303A",
        )
        accent = colors.get(
            "accent",
            "#43BDCA",
        )
        title = colors.get(
            "title",
            "#F4F6F8",
        )
        text = colors.get(
            "text",
            "#F4F6F8",
        )
        muted = colors.get(
            "muted",
            "#A7B0BA",
        )
        border = colors.get(
            "border",
            "#35404A",
        )
        warning = colors.get(
            "warning",
            "#FF5E6B",
        )
        # Fontes separadas por texto: cada elemento mede o próprio
        # modelo na própria família/tamanho e encolhe sozinho até
        # caber na largura dele. Aumentar o freio não encolhe o
        # pneu, e aumentar o pneu não deixa o freio pequeno.
        sizes = tyres_font_sizes(self.config, scale)
        families = {
            element: tyres_font_name(self.config, element)
            for element in TYRES_FONT_ELEMENTS
        }
        tyre_width = max(
            1.0, tyres_tyre_design_width(self.config) * scale)
        unit = normalize_temperature_unit(
            self.config.get("temperature_unit", "C"))
        suffix = {"C": "°", "K": "K", "F": "°F"}[unit]
        compound_text = (
            self.compound_label.text()
            or "DIANTEIRO INTERMEDIATE  |  TRASEIRO INTERMEDIATE"
        )
        panel_width = max(
            1.0,
            self.width()
            - 2 * tyres_panel_margin(self.config, scale),
        )
        models: dict[str, tuple[tuple[str, ...], float, int]] = {
            "wear": (("100%",), tyre_width, 900),
            "tyre_temp": (
                tyres_tyre_temperature_models(self.config),
                tyre_width, 900),
            "surface": (
                (f"L 888{suffix}  C 888{suffix}  R 888{suffix}",),
                tyre_width, 700),
            "pressure": (("8888 kPa",), tyre_width, 700),
            "position": (("FL  W",), tyre_width, 900),
            "detail": (
                (f"CAR -888{suffix}", f"OPT -888{suffix}"),
                tyre_width, 700),
            "compound": ((compound_text,), panel_width, 900),
            "status": (("DETACHED",), tyre_width, 900),
        }

        def fitted_size(
            element: str,
            texts: tuple[str, ...],
            available: float,
            weight: int,
        ) -> int:
            fitted = max(1, int(sizes[element]))
            need = max(
                _tyres_measured_width(
                    families[element], fitted, text, weight)
                for text in texts
            )
            factor = common_fit_factor([need], available)
            if factor < 1.0:
                fitted = max(1, int(fitted * factor))
            while fitted > 1 and max(
                _tyres_measured_width(
                    families[element], fitted, text, weight)
                for text in texts
            ) > available:
                fitted -= 1
            return fitted

        fitted = {
            element: fitted_size(element, texts, available, weight)
            for element, (texts, available, weight) in models.items()
        }

        # Freio: a caixa já alargou pelo texto medido no desenho
        # (fonte/tamanho próprios do freio); esta é a trava final
        # contra arredondamento em escala pequena/extrema, contra
        # a largura útil real (caixa - respiro - borda).
        frame_widths = [
            group.brake_frame.width()
            for group in self.wheel_groups
            if group.brake_frame.width() > 0
        ]
        brake_frame_width = (
            min(frame_widths)
            if frame_widths
            else tyres_brake_design_width(self.config) * scale
        )
        brake_inner = tyres_brake_inner_width(brake_frame_width, scale)
        fitted["brake_temp"] = fitted_size(
            "brake_temp",
            tyres_brake_temperature_models(self.config),
            brake_inner,
            900,
        )
        fitted["brake_pressure"] = fitted_size(
            "brake_pressure", ("100%",), brake_inner, 700)
        radius = max(
            4,
            round(tokens.border_radius * scale),
        )
        border_width = max(
            1,
            round(1 * scale),
        )
        compound_padding = max(
            1,
            round(3 * scale),
        )
        card_radius = max(
            3,
            round((tokens.border_radius - 4) * scale),
        )
        group_background = (
            panel
            if config_bool(self.config.get("show_background", True), True)
            else "transparent"
        )
        group_border = (
            panel_border
            if config_bool(self.config.get("show_background", True), True)
            else "transparent"
        )

        main_frame_style = tyres_main_frame_style(
            self.config,
            background,
            radius,
            border_width,
            border,
        )
        # Composto fora dos blocos: pilula escura quando o fundo esta
        # desligado, para o texto nao sumir sobre o jogo claro.
        compound_pill = (
            ""
            if config_bool(self.config.get("show_background", True), True)
            else (
                "background-color: rgba(0, 0, 0, 0.62);"
                f" border-radius: {card_radius}px;"
            )
        )
        label_elements = {
            "CompoundLabel": "compound",
            "WearLabel": "wear",
            "PositionLabel": "position",
            "MainTempLabel": "tyre_temp",
            "SurfaceLabel": "surface",
            "PressureLabel": "pressure",
            "DetailLabel": "detail",
            "AdvancedLabel": "detail",
            "BrakeTempLabel": "brake_temp",
            "BrakePressureLabel": "brake_pressure",
            "GlobalWarning": "status",
            "StatusLabel": "status",
        }
        for label in self.findChildren(QLabel):
            element = label_elements.get(label.objectName())
            if element is None:
                continue
            font = label.font()
            font.setFamily(families[element])
            label.setFont(apply_tabular_numbers(font))

        self.setStyleSheet(
            f"""
            TyresWidget {{
                background: transparent;
                border: none;
                font-family: "{families['tyre_temp']}";
            }}

            QFrame#TyresMainFrame {{
                {main_frame_style}
            }}

            QWidget#TyreWheelGroup {{
                background-color: {group_background};
                border: {border_width}px solid {group_border};
                border-radius: {card_radius}px;
            }}

            QLabel {{
                background: transparent;
                border: none;
                color: {text};
                font-family: "{families['tyre_temp']}";
            }}

            QLabel#CompoundLabel {{
                {compound_pill}
                color: {title};
                font-family: "{families['compound']}";
                font-size: {fitted['compound']}px;
                font-weight: 900;
                padding: {compound_padding}px;
                border-bottom: {border_width}px solid {accent};
            }}

            QLabel#WearLabel {{
                color: {muted};
                font-family: "{families['wear']}";
                font-size: {fitted['wear']}px;
                font-weight: 900;
            }}

            QLabel#PositionLabel {{
                color: {muted};
                font-family: "{families['position']}";
                font-size: {fitted['position']}px;
                font-weight: 900;
            }}

            QLabel#MainTempLabel {{
                color: {text};
                font-family: "{families['tyre_temp']}";
                font-size: {fitted['tyre_temp']}px;
                font-weight: 900;
            }}

            QLabel#SurfaceLabel {{
                color: {text};
                font-family: "{families['surface']}";
                font-size: {fitted['surface']}px;
                font-weight: bold;
            }}

            QLabel#PressureLabel {{
                color: {text};
                font-family: "{families['pressure']}";
                font-size: {fitted['pressure']}px;
                font-weight: bold;
            }}

            QLabel#DetailLabel,
            QLabel#AdvancedLabel {{
                color: {text};
                font-family: "{families['detail']}";
                font-size: {fitted['detail']}px;
                font-weight: bold;
            }}

            QLabel#BrakeTempLabel {{
                color: {text};
                font-family: "{families['brake_temp']}";
                font-size: {fitted['brake_temp']}px;
                font-weight: 900;
            }}

            QLabel#BrakePressureLabel {{
                color: {text};
                font-family: "{families['brake_pressure']}";
                font-size: {fitted['brake_pressure']}px;
                font-weight: bold;
            }}

            QLabel#GlobalWarning {{
                {compound_pill}
                color: {warning};
                font-family: "{families['status']}";
                font-size: {fitted['status']}px;
                font-weight: 900;
            }}

            QLabel#StatusLabel {{
                color: {warning};
                font-family: "{families['status']}";
                font-size: {fitted['status']}px;
                font-weight: 900;
            }}
            """
        )

    def set_edit_mode(
        self,
        enabled: bool,
    ) -> None:
        self.edit_mode = bool(
            enabled
        )

        if self.edit_mode:
            self.view_data = (
                self.logic.preview()
            )
            self.show()

        self.setCursor(
            Qt.CursorShape.SizeAllCursor
            if self.edit_mode
            else Qt.CursorShape.ArrowCursor
        )
        self._render()
        self.update()

    def paintEvent(
        self,
        event: QPaintEvent,
    ) -> None:
        super().paintEvent(event)

        if not self.edit_mode:
            return

        painter = QPainter(self)
        painter.setRenderHint(
            QPainter.RenderHint.Antialiasing
        )
        edit_color = QColor(
            self.config.get(
                "colors",
                {},
            ).get(
                "edit_border",
                resolve_tokens(self.config).accent,
            )
        )
        pen = QPen(
            edit_color,
            max(
                1.0,
                2.0
                * self._responsive_scale,
            ),
        )
        pen.setStyle(
            Qt.PenStyle.DashLine
        )
        painter.setPen(pen)
        painter.setBrush(
            Qt.BrushStyle.NoBrush
        )
        painter.drawRoundedRect(
            QRectF(self.rect()).adjusted(
                1,
                1,
                -1,
                -1,
            ),
            9,
            9,
        )
        painter.setPen(
            Qt.PenStyle.NoPen
        )
        painter.setBrush(
            QColor("#FFFFFF")
        )
        painter.drawRect(
            self._resize_handle_rect()
        )

    def mousePressEvent(
        self,
        event: QMouseEvent,
    ) -> None:
        if (
            not self.edit_mode
            or event.button()
            != Qt.MouseButton.LeftButton
        ):
            event.ignore()
            return

        self.selected.emit(
            self.widget_id
        )

        if self._resize_handle_rect().contains(
            event.position()
        ):
            self._resizing = True
            self._resize_start_global = (
                event.globalPosition().toPoint()
            )
            self._resize_start_width = (
                self.width()
            )
            self._resize_start_height = (
                self.height()
            )
            self.setCursor(
                Qt.CursorShape.SizeFDiagCursor
            )
        else:
            self._dragging = True
            self._drag_offset = (
                event.globalPosition().toPoint()
                - self.frameGeometry().topLeft()
            )
            self.setCursor(
                Qt.CursorShape.ClosedHandCursor
            )

        event.accept()

    def mouseMoveEvent(
        self,
        event: QMouseEvent,
    ) -> None:
        if not self.edit_mode:
            event.ignore()
            return

        if self._resizing:
            delta = (
                event.globalPosition().toPoint()
                - self._resize_start_global
            )
            # Altura segue o conteudo: arrastar na vertical tambem
            # escala o widget inteiro, sem deformar.
            self.resize(
                max(
                    self.minimumWidth(),
                    round(resize_width_from_delta(
                        self._resize_start_width,
                        self._resize_start_height,
                        delta.x(), delta.y(),
                    )),
                ),
                self.height(),
            )
            self._schedule_metrics()
            event.accept()
            return

        if self._dragging:
            self.move(
                event.globalPosition().toPoint()
                - self._drag_offset
            )
            event.accept()
            return

        self.setCursor(
            Qt.CursorShape.SizeFDiagCursor
            if self._resize_handle_rect().contains(
                event.position()
            )
            else Qt.CursorShape.SizeAllCursor
        )

    def mouseReleaseEvent(
        self,
        event: QMouseEvent,
    ) -> None:
        if (
            event.button()
            != Qt.MouseButton.LeftButton
        ):
            event.ignore()
            return

        changed = (
            self._dragging
            or self._resizing
        )
        self._dragging = False
        self._resizing = False
        self.setCursor(
            Qt.CursorShape.SizeAllCursor
            if self.edit_mode
            else Qt.CursorShape.ArrowCursor
        )

        if changed:
            self._fit_content()
            self._emit_geometry()
            event.accept()
        else:
            event.ignore()

    def _fit_content(self) -> None:
        if self._fitting:
            return

        self._fitting = True
        self.root_layout.activate()
        desired = max(
            90,
            self.root_layout.sizeHint().height(),
        )

        if abs(
            self.height() - desired
        ) > 1:
            self.resize(
                self.width(),
                desired,
            )

        self._fitting = False

    def _resize_handle_rect(
        self,
    ) -> QRectF:
        size = max(
            8,
            round(
                12
                * self._responsive_scale
            ),
        )
        return QRectF(
            self.width() - size - 3,
            self.height() - size - 3,
            size,
            size,
        )

    def _emit_geometry(self) -> None:
        screen = self.screen()

        if screen is None:
            return

        rect = screen.geometry()
        self.geometry_changed.emit(
            self.widget_id,
            (
                self.x()
                - rect.left()
            )
            / rect.width(),
            (
                self.y()
                - rect.top()
            )
            / rect.height(),
            self.width()
            / rect.width(),
            self.height()
            / rect.height(),
        )
