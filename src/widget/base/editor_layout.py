from __future__ import annotations

from collections.abc import Callable, Iterable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from src.widget.base.style import SPACING_MD


def add_editor_tab(tabs: QTabWidget, title: str) -> QVBoxLayout:
    """Create one scrollable settings page, matching the Telemetry editor."""
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    # Em janela pequena o conteúdo rola em vez de ser cortado.
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    page = QWidget()
    layout = QVBoxLayout(page)
    margin = int(SPACING_MD)
    layout.setContentsMargins(margin, margin, margin, margin)
    layout.setSpacing(margin)
    scroll.setWidget(page)
    tabs.addTab(scroll, title)
    return layout


def build_editor_tabs(
    root: QVBoxLayout,
    owner: object,
    sections: Iterable[tuple[str, Iterable[Callable[[], None]]]],
) -> QTabWidget:
    """Build consistently spaced, scrollable tabs for an overlay editor."""
    tabs = QTabWidget()
    root.addWidget(tabs, 1)
    for title, builders in sections:
        layout = add_editor_tab(tabs, title)
        # Legacy editors use either of these layout attribute names.
        setattr(owner, "content_layout", layout)
        setattr(owner, "layout_content", layout)
        for builder in builders:
            builder()
        layout.addStretch(1)
    return tabs


def fit_window_to_screen(widget, desired_width: int, desired_height: int) -> None:
    """Menu/editor nunca maior que a area util; centraliza nela.

    Tamanho fixo estourava tela pequena/escala alta e o rodape com
    Fechar ficava fora. Minimo tambem e limitado a area util.
    """
    from PySide6.QtGui import QGuiApplication

    from src.widget.base.text_fit import centered_position, clamp_window_size

    screen = widget.screen() or QGuiApplication.primaryScreen()
    if screen is None:
        widget.resize(desired_width, desired_height)
        return
    available = screen.availableGeometry()
    width, height = clamp_window_size(
        desired_width, desired_height,
        available.width(), available.height())
    minimum = widget.minimumSize()
    if minimum.width() > width or minimum.height() > height:
        widget.setMinimumSize(
            min(minimum.width(), width), min(minimum.height(), height))
    widget.resize(width, height)
    x, y = centered_position(
        width, height,
        available.x(), available.y(),
        available.width(), available.height())
    widget.move(x, y)


def prepare_font_combo(combo: QComboBox, saved: object) -> None:
    """Combo de fonte exibe a fonte salva mesmo fora da lista.

    Sem isso, fonte salva nao instalada/nao listada sumia do combo
    e abrir o editor trocava a fonte sem a usuaria pedir. Editavel
    com item temporario: o valor salvo continua visivel/selecionado.
    """
    name = str(saved or "").strip()
    combo.setEditable(True)
    if name and combo.findText(name) < 0:
        combo.insertItem(0, name)
    if name:
        combo.setCurrentText(name)
