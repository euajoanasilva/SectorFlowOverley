"""Controles da bandeira padrao, compartilhados pelos editores.

Standings, Relative e Delta (anuncio de volta mais rapida) mostram
a mesma bandeira padrao quando o pais do piloto nao e identificado
ou a bandeira nao baixa. O usuario escolhe: a imagem rosa/preta do
programa, uma imagem propria ou o globinho terrestre. As chaves
(``default_flag_mode``/``default_flag_image``) sao as que o
``CountryFlagStore`` le; cada editor grava na config do seu widget.
"""

from __future__ import annotations

from typing import Any, Callable, Mapping

from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QWidget,
)

from src.widget.base.config_defaults import default_flag_mode


def add_default_flag_rows(
    form: QFormLayout,
    config: Mapping[str, Any],
    set_value: Callable[[str, Any], None],
    parent: QWidget,
) -> None:
    """Combo do modo + seletor de imagem, salvando a cada mudanca."""
    mode_combo = QComboBox()
    mode_combo.addItem("Padrão do programa", "program")
    mode_combo.addItem("Imagem própria", "custom")
    mode_combo.addItem("Globinho terrestre", "globe")
    mode_index = mode_combo.findData(default_flag_mode(config))
    mode_combo.setCurrentIndex(max(0, mode_index))

    image_line = QLineEdit(
        str(config.get("default_flag_image", "") or "")
    )
    image_line.setReadOnly(True)
    image_line.setPlaceholderText(
        "Sem imagem escolhida: usa a padrão do programa"
    )
    choose = QPushButton("Escolher imagem…")

    def _refresh_enabled() -> None:
        custom = mode_combo.currentData() == "custom"
        image_line.setEnabled(custom)
        choose.setEnabled(custom)

    def _mode_changed(_index: int) -> None:
        _refresh_enabled()
        set_value("default_flag_mode", str(mode_combo.currentData()))

    def _choose_image() -> None:
        path, _filter = QFileDialog.getOpenFileName(
            parent,
            "Escolher imagem da bandeira padrão",
            image_line.text(),
            "Imagens (*.png *.jpg *.jpeg *.webp *.gif *.bmp)",
        )
        if path:
            image_line.setText(path)
            set_value("default_flag_image", path)

    mode_combo.currentIndexChanged.connect(_mode_changed)
    choose.clicked.connect(_choose_image)
    _refresh_enabled()

    image_row = QWidget()
    image_layout = QHBoxLayout(image_row)
    image_layout.setContentsMargins(0, 0, 0, 0)
    image_layout.addWidget(image_line, 1)
    image_layout.addWidget(choose)

    form.addRow("Bandeira padrão (sem país):", mode_combo)
    form.addRow("Imagem da bandeira padrão:", image_row)
