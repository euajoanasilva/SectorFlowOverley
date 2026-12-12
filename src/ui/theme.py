"""Catálogo central de temas visuais do SectorFlow.

Módulo puro (sem Qt): carrega ``src/config/themes.json``, valida os tokens,
resolve o tema escolhido pelo usuário (com fallback para o tema padrão,
Alto contraste), aplica os tokens sobre dicionários de configuração de
widget e gera as stylesheets do menu principal e dos editores.

Regra de personalização: só são alteradas as chaves genéricas conhecidas
(ver ``COLOR_KEY_TOKENS``), além de fonte e raio de borda quando presentes.
Cores semânticas específicas de cada widget (bandeiras, compostos e
temperaturas de pneu/freio/pista, badges, cores de mapa etc.) não fazem
parte do mapeamento e permanecem intactas em qualquer tema, assim como
geometria, opções e perfis.

Há dois modos de aplicação:

- **Explícito** (``explicit=True``): o usuário escolheu o tema no menu.
  (Preset aplica com ``explicit=False``, preservando cores manuais.)
  As chaves genéricas são recoloridas para os tokens do tema
  mesmo que difiram da linha de base ou tenham sido personalizadas
  manualmente — escolher um tema é, por definição, pedir essa recoloração.
  Sem isso, uma config antiga cujas cores diferem dos padrões salvos fazia
  a troca de tema não mudar nada visível.
- **Conservador** (padrão): quando uma linha de base (``baseline``) é
  informada, só mudam as chaves cujo valor atual ainda é igual ao da linha
  de base, e chaves em ``user_overrides`` nunca são alteradas. Serve para
  reaplicações silenciosas que não devem apagar personalizações.
"""

from __future__ import annotations

import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any, Iterable, Mapping

DEFAULT_THEME_ID = "alto_contraste"

_CATALOG_PATH = Path(__file__).resolve().parents[1] / "config" / "themes.json"
_HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")

REQUIRED_COLOR_TOKENS = (
    "background",
    "panel",
    "border",
    "text",
    "muted",
    "accent",
    "success",
    "warning",
    "danger",
    "class_hypercar",
    "class_lmp2",
    "class_gt3",
)

# Chave genérica de cor nos widgets -> token do tema. Somente chaves com
# significado visual genérico entram aqui; cores semânticas de cada widget
# ficam fora de propósito (ver docstring do módulo e docs/THEMES.md).
COLOR_KEY_TOKENS: dict[str, str] = {
    # Fundo
    "background": "background",
    "header_background": "background",
    "legend_background": "background",
    # fastest/fastest_panel ficam fora: roxo de volta mais rapida e cor
    # semantica (como bandeiras/setores), nao destaque generico do tema.
    "graph_background": "background",
    "pedals_background": "background",
    "rpm_background": "background",
    "steering_background": "background",
    "map_background": "background",
    # Painel / superfícies
    "panel": "panel",
    "alternate_row_background": "panel",
    "category_header_background": "panel",
    "row_background": "panel",
    "header_cell_background": "panel",
    "bar_background": "panel",
    "pedal_track": "panel",
    "rpm_value_background": "panel",
    "wheel": "panel",
    # Bordas e separadores
    "border": "border",
    "panel_border": "border",
    "grid": "border",
    "header_separator": "border",
    "column_separator": "border",
    "row_separator": "border",
    "gauge_border": "border",
    "tyre_border": "border",
    "graph_border": "border",
    "pedals_border": "border",
    "rpm_border": "border",
    "rpm_value_border": "border",
    "steering_border": "border",
    "radar_lane": "border",
    # Texto
    "text": "text",
    "title": "text",
    "header_value": "text",
    "header_highlight_text": "text",
    "brand_text": "text",
    "forecast_text": "text",
    "air_temp": "text",
    "current": "text",
    "last_lap": "text",
    "speed": "text",
    "same_lap": "text",
    "radar_player": "text",
    "start_line": "text",
    "vehicle_text": "text",
    "vehicle_text_player": "text",
    "vehicle_outline_player": "text",
    # Texto secundário / neutro
    "muted": "muted",
    "header_label": "muted",
    "gauge_terminal": "muted",
    "graph_reference": "muted",
    "neutral": "muted",
    "sector_neutral": "muted",
    "in_pit": "muted",
    "outline": "muted",
    "mode_idle": "muted",
    # Destaque
    "accent": "accent",
    "edit_border": "accent",
    "header_accent": "accent",
    "header_line": "accent",
    "player_accent": "accent",
    "current_accent": "accent",
    "vehicle_player": "accent",
    "vehicle_player_marker": "accent",
    "bar_center": "accent",
    "predicted": "accent",
    "best": "accent",
    "best_lap": "accent",
    "sector_session_best": "accent",
    "rpm_flash": "accent",
    "steering_graph": "accent",
    # Sucesso / ganho
    "gain": "success",
    "delta_gain": "success",
    "position_gain": "success",
    "sector_better": "success",
    "better": "success",
    "good": "success",
    "personal_best": "success",
    "status_ready": "success",
    "mode_regen": "success",
    "regen": "success",
    # Alerta
    "warning": "warning",
    "sector_worse": "warning",
    "theoretical": "warning",
    "energy_mid": "warning",
    "damage_mid": "warning",
    "wear_warning": "warning",
    "nearby": "warning",
    "vehicle_yellow": "warning",
    "sector_line": "warning",
    "rpm_shift": "warning",
    "rpm_yellow": "warning",
    "graph_marker": "warning",
    "steering_marker": "warning",
    "gear": "warning",
    "rpm_graph": "warning",
    "status_recording": "warning",
    # Perigo / perda
    "loss": "danger",
    "delta_loss": "danger",
    "position_loss": "danger",
    "invalid": "danger",
    "invalid_lap": "danger",
    "header_limit_danger": "danger",
    "energy_low": "danger",
    "damage_high": "danger",
    "critical": "danger",
    "wear_critical": "danger",
    "worse": "danger",
    "brake": "danger",
    "impact": "danger",
    "rpm_high": "danger",
    "body_heavy": "danger",
    # Classes (somente as que têm token no tema)
    "HYPERCAR": "class_hypercar",
    "LMP2": "class_lmp2",
    "LMGT3": "class_gt3",
    "GTE": "class_gt3",
}

_FONT_KEYS = ("font_name", "font_family")


def validate_catalog(catalog: Any) -> dict[str, Any]:
    """Valida a estrutura do catálogo; levanta ``ValueError`` se inválido."""
    if not isinstance(catalog, dict):
        raise ValueError("Catálogo de temas deve ser um objeto JSON.")
    themes = catalog.get("themes")
    if not isinstance(themes, dict) or not themes:
        raise ValueError("Catálogo de temas sem nenhum tema.")
    default = catalog.get("default_theme")
    if default not in themes:
        raise ValueError("Tema padrão do catálogo não existe na lista de temas.")
    for theme_id, theme in themes.items():
        if not isinstance(theme, dict):
            raise ValueError(f"Tema {theme_id!r} deve ser um objeto.")
        if not str(theme.get("name", "")).strip():
            raise ValueError(f"Tema {theme_id!r} sem nome.")
        if not str(theme.get("font_family", "")).strip():
            raise ValueError(f"Tema {theme_id!r} sem font_family.")
        radius = theme.get("border_radius")
        if not isinstance(radius, (int, float)) or isinstance(radius, bool) or radius < 0:
            raise ValueError(f"Tema {theme_id!r} com border_radius inválido.")
        spacing = theme.get("spacing")
        if not isinstance(spacing, dict) or not spacing:
            raise ValueError(f"Tema {theme_id!r} sem escala de espaçamento.")
        for step, value in spacing.items():
            if not isinstance(value, (int, float)) or isinstance(value, bool) or value < 0:
                raise ValueError(
                    f"Tema {theme_id!r} com espaçamento {step!r} inválido."
                )
        colors = theme.get("colors")
        if not isinstance(colors, dict):
            raise ValueError(f"Tema {theme_id!r} sem cores.")
        for token in REQUIRED_COLOR_TOKENS:
            value = colors.get(token)
            if not isinstance(value, str) or not _HEX_COLOR.match(value):
                raise ValueError(
                    f"Tema {theme_id!r} com token de cor {token!r} inválido: {value!r}."
                )
    return catalog


def load_catalog(path: str | Path | None = None) -> dict[str, Any]:
    """Carrega e valida o catálogo de temas do disco."""
    catalog_path = Path(path) if path is not None else _CATALOG_PATH
    data = json.loads(catalog_path.read_text(encoding="utf-8"))
    return validate_catalog(data)


_CATALOG_CACHE: dict[str, Any] | None = None


def catalog() -> dict[str, Any]:
    """Catálogo empacotado, carregado uma única vez."""
    global _CATALOG_CACHE
    if _CATALOG_CACHE is None:
        _CATALOG_CACHE = load_catalog()
    return _CATALOG_CACHE


def theme_items(cat: Mapping[str, Any] | None = None) -> list[tuple[str, str]]:
    """Lista ``(id, nome)`` dos temas, com o padrão primeiro."""
    data = cat if cat is not None else catalog()
    themes = data["themes"]
    default = str(data.get("default_theme", DEFAULT_THEME_ID))
    ordered = [default] + [tid for tid in themes if tid != default]
    return [(tid, str(themes[tid].get("name", tid))) for tid in ordered]


def resolve_theme_id(
    theme_id: Any, cat: Mapping[str, Any] | None = None
) -> str:
    """Resolve um id de tema; desconhecido/vazio cai no tema padrão."""
    data = cat if cat is not None else catalog()
    candidate = str(theme_id or "").strip()
    if candidate in data["themes"]:
        return candidate
    return str(data.get("default_theme", DEFAULT_THEME_ID))


def get_theme(
    theme_id: Any = None, cat: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """Retorna uma cópia do tema resolvido (fallback: Alto contraste)."""
    data = cat if cat is not None else catalog()
    resolved = resolve_theme_id(theme_id, data)
    theme = deepcopy(data["themes"][resolved])
    theme["id"] = resolved
    return theme


def _same_value(current: Any, baseline: Any) -> bool:
    if isinstance(current, str) and isinstance(baseline, str):
        return current.strip().casefold() == baseline.strip().casefold()
    return current == baseline


def apply_theme_to_widget_config(
    config: Mapping[str, Any],
    theme: Mapping[str, Any],
    *,
    baseline: Mapping[str, Any] | None = None,
    user_overrides: Iterable[str] | None = None,
    explicit: bool = False,
) -> dict[str, Any]:
    """Aplica os tokens do tema a uma configuração de widget.

    Retorna um novo dicionário; o original não é alterado. Só chaves já
    existentes são recoloridas (nenhuma chave nova é inventada).

    Com ``explicit=True`` (escolha manual de tema no menu), as chaves
    genéricas de ``COLOR_KEY_TOKENS`` — e fonte/raio de borda — são sempre
    substituídas pelos tokens do tema, ignorando ``baseline`` e
    ``user_overrides``: a escolha explícita vence a personalização manual
    de cor genérica. Cores semânticas (fora de ``COLOR_KEY_TOKENS``),
    geometria e opções nunca são tocadas, em nenhum modo.

    Sem ``explicit``, com ``baseline`` uma chave só muda se o valor atual
    ainda for igual ao da linha de base — valores alterados manualmente
    pelo usuário são preservados. ``user_overrides`` aceita caminhos como
    ``"colors.text"``, ``"font_name"`` ou ``"font.family"``.
    """
    result = deepcopy(dict(config))
    overrides = set(user_overrides or ())
    colors = theme.get("colors", {})

    def may_change(path: str, current: Any, baseline_value: Any, has_baseline: bool) -> bool:
        if explicit:
            return True
        if path in overrides:
            return False
        if has_baseline and not _same_value(current, baseline_value):
            return False
        return True

    widget_colors = result.get("colors")
    if isinstance(widget_colors, dict):
        baseline_colors = (
            baseline.get("colors") if isinstance(baseline, Mapping) else None
        )
        for key, token in COLOR_KEY_TOKENS.items():
            if key not in widget_colors or token not in colors:
                continue
            has_baseline = isinstance(baseline_colors, Mapping) and key in baseline_colors
            if may_change(
                f"colors.{key}",
                widget_colors[key],
                baseline_colors.get(key) if has_baseline else None,
                has_baseline,
            ):
                widget_colors[key] = colors[token]

    font_family = str(theme.get("font_family", "")).strip()
    if font_family:
        for key in _FONT_KEYS:
            if key in result:
                has_baseline = isinstance(baseline, Mapping) and key in baseline
                if may_change(
                    key,
                    result[key],
                    baseline.get(key) if has_baseline else None,
                    has_baseline,
                ):
                    result[key] = font_family
        for container_key in ("font", "header_font"):
            container = result.get(container_key)
            if isinstance(container, dict) and "family" in container:
                baseline_container = (
                    baseline.get(container_key)
                    if isinstance(baseline, Mapping)
                    else None
                )
                has_baseline = (
                    isinstance(baseline_container, Mapping)
                    and "family" in baseline_container
                )
                if may_change(
                    f"{container_key}.family",
                    container["family"],
                    baseline_container.get("family") if has_baseline else None,
                    has_baseline,
                ):
                    container["family"] = font_family

    radius = theme.get("border_radius")
    if isinstance(radius, (int, float)) and "border_radius" in result:
        has_baseline = isinstance(baseline, Mapping) and "border_radius" in baseline
        if may_change(
            "border_radius",
            result["border_radius"],
            baseline.get("border_radius") if has_baseline else None,
            has_baseline,
        ):
            result["border_radius"] = radius

    return result


def apply_theme_to_widgets(
    widgets: Mapping[str, Any],
    theme: Mapping[str, Any],
    *,
    baselines: Mapping[str, Any] | None = None,
    user_overrides: Mapping[str, Iterable[str]] | None = None,
    explicit: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Aplica o tema a todos os widgets.

    Retorna ``(widgets_tematizados, nova_linha_de_base)``. A nova linha de
    base guarda o resultado aplicado e deve ser persistida junto da escolha
    do tema: numa reaplicação conservadora futura, qualquer chave que o
    usuário tiver alterado manualmente (valor diferente da linha de base)
    é preservada. Com ``explicit=True``, a escolha do usuário recolore as
    chaves genéricas de todos os widgets independentemente da linha de
    base (ver ``apply_theme_to_widget_config``).
    """
    themed: dict[str, Any] = {}
    new_baselines: dict[str, Any] = {}
    for widget_id, config in widgets.items():
        if not isinstance(config, Mapping):
            themed[widget_id] = deepcopy(config)
            continue
        baseline = baselines.get(widget_id) if isinstance(baselines, Mapping) else None
        overrides = (
            user_overrides.get(widget_id)
            if isinstance(user_overrides, Mapping)
            else None
        )
        applied = apply_theme_to_widget_config(
            config,
            theme,
            baseline=baseline if isinstance(baseline, Mapping) else None,
            user_overrides=overrides,
            explicit=explicit,
        )
        themed[widget_id] = applied
        new_baselines[widget_id] = _baseline_without_preserved(
            config,
            applied,
            baseline if isinstance(baseline, Mapping) else None,
            set(overrides or ()),
            explicit=explicit,
        )
    return themed, new_baselines


def _baseline_without_preserved(
    before: Mapping[str, Any],
    applied: Mapping[str, Any],
    baseline: Mapping[str, Any] | None,
    overrides: set[str],
    *,
    explicit: bool,
) -> dict[str, Any]:
    """Nova linha de base sem as chaves preservadas.

    Guardar o resultado aplicado inteiro fazia a personalizacao
    sobreviver a um unico preset: na aplicacao seguinte o valor
    manual era igual a linha de base e era recolorido. Chave
    preservada (manual, diferente da base antiga, ou em
    ``user_overrides``) mantem na nova base o valor antigo -- ou
    ``None``, que nunca iguala o valor atual -- entao continua
    preservada em quantos presets/temas conservadores vierem.
    Aplicacao explicita recolore tudo: a base e o resultado.
    """
    result = deepcopy(dict(applied))
    if explicit:
        return result

    def preserved(path: str, current: Any, baseline_value: Any,
                  has_baseline: bool) -> bool:
        if path in overrides:
            return True
        return has_baseline and not _same_value(current, baseline_value)

    colors = before.get("colors")
    result_colors = result.get("colors")
    baseline_colors = (
        baseline.get("colors") if isinstance(baseline, Mapping) else None
    )
    if isinstance(colors, Mapping) and isinstance(result_colors, dict):
        for key in COLOR_KEY_TOKENS:
            if key not in colors:
                continue
            has = isinstance(baseline_colors, Mapping) and key in baseline_colors
            if preserved(
                f"colors.{key}", colors[key],
                baseline_colors.get(key) if has else None, has,
            ):
                result_colors[key] = (
                    deepcopy(baseline_colors[key]) if has else None
                )
    for key in _FONT_KEYS + ("border_radius",):
        if key not in before:
            continue
        has = isinstance(baseline, Mapping) and key in baseline
        if preserved(
            key, before[key], baseline.get(key) if has else None, has
        ):
            result[key] = deepcopy(baseline[key]) if has else None
    for container_key in ("font", "header_font"):
        container = before.get(container_key)
        result_container = result.get(container_key)
        if not isinstance(container, Mapping) or not isinstance(
            result_container, dict
        ) or "family" not in container:
            continue
        baseline_container = (
            baseline.get(container_key)
            if isinstance(baseline, Mapping) else None
        )
        has = (
            isinstance(baseline_container, Mapping)
            and "family" in baseline_container
        )
        if preserved(
            f"{container_key}.family", container["family"],
            baseline_container.get("family") if has else None, has,
        ):
            result_container["family"] = (
                deepcopy(baseline_container["family"]) if has else None
            )
    return result


# ---------------------------------------------------------------------------
# Stylesheets do menu principal e dos editores
#
# Geradas dos tokens do tema atual (nunca de cores fixas de um tema só), para
# o menu reagir imediatamente à troca de tema. Funções puras: recebem o tema
# resolvido por ``get_theme`` e devolvem texto QSS; quem chama aplica com
# ``setStyleSheet``. Tokens ausentes/inválidos caem nos do Alto contraste,
# para uma config/catálogo defeituoso não deixar a janela sem estilo.
# ---------------------------------------------------------------------------

_FALLBACK_COLORS = {
    "background": "#000000",
    "panel": "#1A1A1A",
    "border": "#FFFFFF",
    "text": "#FFFFFF",
    "muted": "#E8E8E8",
    "accent": "#FFD21F",
    "success": "#00FF88",
    "warning": "#FFD21F",
    "danger": "#FF3B45",
}


def _stylesheet_tokens(theme: Mapping[str, Any] | None) -> dict[str, str]:
    colors = theme.get("colors") if isinstance(theme, Mapping) else None
    tokens: dict[str, str] = {}
    for token, fallback in _FALLBACK_COLORS.items():
        value = colors.get(token) if isinstance(colors, Mapping) else None
        tokens[token] = (
            value if isinstance(value, str) and _HEX_COLOR.match(value) else fallback
        )
    font = theme.get("font_family") if isinstance(theme, Mapping) else None
    # Aspas/quebras de linha numa fonte vinda do catálogo quebrariam o QSS.
    cleaned_font = re.sub(r'[";{}]', "", str(font or "")).strip()
    tokens["font_family"] = cleaned_font or "Segoe UI"
    radius = theme.get("border_radius") if isinstance(theme, Mapping) else None
    if isinstance(radius, (int, float)) and not isinstance(radius, bool):
        tokens["radius"] = str(max(0, min(24, int(radius))))
    else:
        tokens["radius"] = "12"
    tokens["on_accent"] = _readable_on(tokens["accent"], tokens)
    return tokens


def _readable_on(background: str, tokens: Mapping[str, str]) -> str:
    """Cor de texto legível sobre ``background`` (fundo ou texto do tema)."""
    try:
        red, green, blue = (
            int(background[index : index + 2], 16) / 255 for index in (1, 3, 5)
        )
    except (ValueError, IndexError):
        return tokens["background"]
    luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    return tokens["background"] if luminance > 0.45 else tokens["text"]


def build_menu_stylesheet(theme: Mapping[str, Any] | None) -> str:
    """QSS do menu principal gerada dos tokens do tema atual.

    Visual achatado, sem caixa dentro de caixa: um fundo só, com
    separação por espaçamento, títulos e linhas divisórias discretas.
    Rótulos transparentes (antes herdavam o fundo escuro e viravam
    retângulos dentro dos cartões/grupos). Abas no mesmo padrão limpo
    das abas do modo edição (Exibição/Dimensões/Aparência): ativa
    destacada na cor de destaque, inativas discretas, mesmo raio e
    espaçamento. Hover muda só a cor da borda (1px sempre): borda de
    2px no hover deslocava o conteúdo e fazia a grade "pular".
    """
    t = _stylesheet_tokens(theme)
    try:
        radius = int(t["radius"])
    except (TypeError, ValueError):
        radius = 12
    small_radius = max(4, radius - 4)
    return f"""
        QMainWindow, QWidget {{ background: {t["background"]}; color: {t["text"]}; font-family: "{t["font_family"]}"; font-size: 14px; }}
        QLabel {{ background: transparent; }}
        QFrame#headerBox {{ background: transparent; border: none; border-bottom: 1px solid {t["border"]}; }}
        QFrame#toolbarBox {{ background: transparent; border: none; border-bottom: 1px solid {t["border"]}; }}
        QFrame#footerBox {{ background: transparent; border: none; border-top: 1px solid {t["border"]}; }}
        QFrame#headerInfoBox {{ background: transparent; border: none; border-left: 1px solid {t["border"]}; }}
        QLabel#mainTitle {{ font-size: 25px; font-weight: 800; color: {t["text"]}; }}
        QLabel#subtitle {{ color: {t["muted"]}; font-size: 13px; }}
        QLabel#versionLabel {{ color: {t["accent"]}; font-weight: 800; }}
        QFrame#toolbarGroup {{ background: transparent; border: none; }}
        QLabel#toolbarGroupTitle {{ color: {t["accent"]}; font-size: 11px; font-weight: 800; letter-spacing: 2px; }}
        QWidget#toolbarField {{ background: transparent; }}
        QLabel#toolbarFieldLabel {{ color: {t["muted"]}; font-size: 11px; font-weight: 700; }}
        QLabel#categoryHeader {{ color: {t["accent"]}; font-size: 12px; font-weight: 800; letter-spacing: 2px; padding-top: 12px; padding-bottom: 6px; border-bottom: 1px solid {t["border"]}; }}
        QPushButton#updateNotesButton {{ background: {t["accent"]}; border-color: {t["accent"]}; color: {t["on_accent"]}; font-weight: 700; }}
        QLabel#updateDialogTitle {{ color: {t["accent"]}; font-size: 20px; font-weight: 800; }}
        QLabel#updateDialogNote {{ color: {t["text"]}; font-size: 14px; padding: 10px; }}
        QLabel#donationLabel {{ color: {t["accent"]}; font-size: 12px; font-weight: 700; }}
        QPushButton#donationButton {{ background: {t["panel"]}; border-color: {t["accent"]}; color: {t["accent"]}; font-weight: 700; }}
        QLabel#donationDialogTitle {{ font-size: 18px; font-weight: 800; color: {t["accent"]}; }}
        QLabel#pixQrCode {{ background: #FFFFFF; border: 2px solid {t["accent"]}; border-radius: 10px; padding: 14px; }}
        QLabel#pixKeyLabel {{ color: {t["text"]}; font-family: Consolas; font-size: 12px; }}
        QPushButton#paypalButton {{ background: #0070BA; border-color: #169BD7; color: #FFFFFF; }}
        QFrame#menuRow {{ background: {t["panel"]}; border: 1px solid {t["border"]}; border-radius: {small_radius}px; }}
        QFrame#menuRow:hover {{ border: 1px solid {t["accent"]}; }}
        QLabel#rowTitle {{ font-size: 15px; font-weight: 700; }}
        QLabel#rowStatus {{ color: {t["danger"]}; font-size: 11px; font-weight: 800; letter-spacing: 1px; }}
        QPushButton#rowEditButton {{ padding: 4px 10px; min-height: 18px; }}
        QLabel#rowStatus[active="true"] {{ color: {t["success"]}; }}
        QPushButton {{ background: {t["panel"]}; border: 1px solid {t["border"]}; border-radius: {small_radius}px; padding: 6px 12px; min-height: 20px; color: {t["text"]}; }}
        QPushButton:hover {{ border: 1px solid {t["accent"]}; }}
        QPushButton:disabled {{ background: {t["panel"]}; color: {t["muted"]}; border-color: {t["border"]}; }}
        QPushButton:checked {{ background: {t["accent"]}; border-color: {t["accent"]}; color: {t["on_accent"]}; font-weight: 800; }}
        QPushButton#toolbarButton {{ min-height: 20px; }}
        QComboBox {{ background: {t["panel"]}; border: 1px solid {t["border"]}; border-radius: {small_radius}px; padding: 6px 8px; min-height: 20px; color: {t["text"]}; }}
        QComboBox QAbstractItemView {{ background: {t["panel"]}; color: {t["text"]}; selection-background-color: {t["accent"]}; selection-color: {t["on_accent"]}; }}
        QTabWidget::pane {{ border: none; background: transparent; top: 0px; }}
        QTabBar {{ background: transparent; }}
        QTabBar::tab {{ background: {t["panel"]}; color: {t["muted"]}; border: 1px solid {t["border"]}; border-radius: {small_radius}px; padding: 8px 18px; margin-right: 6px; font-weight: 700; }}
        QTabBar::tab:hover {{ border: 1px solid {t["accent"]}; color: {t["text"]}; }}
        QTabBar::tab:selected {{ background: {t["accent"]}; border: 1px solid {t["accent"]}; color: {t["on_accent"]}; }}
        QCheckBox::indicator {{ width: 42px; height: 22px; }}
        QCheckBox::indicator:unchecked {{ image: none; background: {t["border"]}; border-radius: 11px; }}
        QCheckBox::indicator:checked {{ image: none; background: {t["success"]}; border-radius: 11px; }}
        QLabel#connectionLabel {{ color: {t["accent"]}; font-weight: 800; }}
        QLabel#connectionLabel[connected="true"] {{ color: {t["success"]}; }}
        QLabel#connectionLabel[connected="false"] {{ color: {t["danger"]}; }}
        QLabel#diagnosticsLabel, QLabel#footerHint {{ color: {t["muted"]}; font-size: 12px; }}
        QPushButton#communityLinkButton {{ background: {t["panel"]}; border-color: {t["border"]}; color: {t["text"]}; padding: 4px 10px; min-height: 20px; font-size: 12px; }}
        QPushButton#communityLinkButton[updateAvailable="true"] {{ background: {t["success"]}; border-color: {t["success"]}; color: #06130B; font-weight: 800; }}
        QScrollArea {{ border: none; background: transparent; }}
        QScrollBar:vertical {{ background: {t["panel"]}; width: 12px; margin: 0; }}
        QScrollBar::handle:vertical {{ background: {t["muted"]}; border-radius: 6px; min-height: 32px; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    """


def build_editor_stylesheet(theme: Mapping[str, Any] | None) -> str:
    """QSS completa dos editores (QDialog) gerada dos tokens do tema.

    Aplicada pelo menu ao abrir cada editor e reaplicada aos editores
    abertos na troca de tema, SUBSTITUINDO a stylesheet que o editor
    montou da config do widget. Era esse o defeito do editor de
    Compartilhamento de rede: a config do URL nao tem cores nem tema,
    entao a folha base dele nascia no Alto contraste (preto/amarelo)
    e, com seletores ``QDialog#sectorflowEditor ...`` (mais
    especificos que os genericos da folha do tema), vencia a folha do
    tema empilhada depois -- o editor ficava fora do tema escolhido
    enquanto o menu estava em Broadcast. Por isso esta folha e
    completa (mesmas regras da base, tokens do tema) e escopada no
    mesmo ``#sectorflowEditor``: trocar de tema troca o editor
    inteiro, com qualquer config antiga salva. Controles com
    stylesheet propria (ex.: botao de cor mostrando a cor semantica
    escolhida) mantem a sua, pois o estilo do proprio widget tem
    precedencia sobre o herdado do dialogo.
    """
    t = _stylesheet_tokens(theme)
    root = "QDialog#sectorflowEditor"
    try:
        radius = int(t["radius"])
    except (TypeError, ValueError):
        radius = 12
    small_radius = max(4, radius - 4)
    return f"""
        {root} {{ background: {t["background"]}; color: {t["text"]}; font-family: "{t["font_family"]}"; font-size: 14px; }}
        {root} QWidget {{ background: transparent; color: {t["text"]}; }}
        {root} QLabel {{ color: {t["text"]}; }}
        {root} QLabel#sectionTitle {{ color: {t["accent"]}; font-size: 12px; font-weight: 800; letter-spacing: 2px; padding-top: 8px; }}
        {root} QLabel#mutedNote {{ color: {t["muted"]}; }}
        {root} QGroupBox {{ background: {t["panel"]}; border: 1px solid {t["border"]}; border-radius: {radius}px; margin-top: 16px; padding: 12px; font-weight: 700; }}
        {root} QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; color: {t["accent"]}; }}
        {root} QPushButton {{ background: {t["panel"]}; border: 1px solid {t["border"]}; border-radius: {small_radius}px; padding: 7px 12px; min-height: 18px; color: {t["text"]}; }}
        {root} QPushButton:hover {{ border: 2px solid {t["accent"]}; }}
        {root} QPushButton:disabled {{ background: {t["panel"]}; color: {t["muted"]}; border-color: {t["border"]}; }}
        {root} QPushButton:checked {{ background: {t["accent"]}; border-color: {t["accent"]}; color: {t["on_accent"]}; font-weight: 800; }}
        {root} QComboBox, {root} QSpinBox, {root} QDoubleSpinBox, {root} QLineEdit {{ background: {t["background"]}; border: 1px solid {t["border"]}; border-radius: {small_radius}px; padding: 6px 8px; min-height: 20px; color: {t["text"]}; selection-background-color: {t["accent"]}; selection-color: {t["on_accent"]}; }}
        {root} QComboBox QAbstractItemView {{ background: {t["panel"]}; color: {t["text"]}; selection-background-color: {t["accent"]}; selection-color: {t["on_accent"]}; }}
        {root} QCheckBox, {root} QRadioButton {{ color: {t["text"]}; spacing: 8px; min-height: 32px; }}
        {root} QCheckBox::indicator {{ width: 42px; height: 22px; }}
        {root} QCheckBox::indicator:unchecked {{ image: none; background: {t["panel"]}; border: 1px solid {t["border"]}; border-radius: 11px; }}
        {root} QCheckBox::indicator:checked {{ image: none; background: {t["success"]}; border: 1px solid {t["success"]}; border-radius: 11px; }}
        {root} QSlider::groove:horizontal {{ background: {t["panel"]}; border: 1px solid {t["border"]}; height: 6px; border-radius: 3px; }}
        {root} QSlider::handle:horizontal {{ background: {t["accent"]}; border: 1px solid {t["accent"]}; width: 16px; margin: -6px 0; border-radius: 8px; }}
        {root} QTabWidget::pane {{ border: 1px solid {t["border"]}; border-radius: {radius}px; background: {t["background"]}; }}
        {root} QTabBar::tab {{ background: {t["panel"]}; color: {t["muted"]}; border: 1px solid {t["border"]}; border-bottom: none; border-radius: {small_radius}px {small_radius}px 0 0; padding: 8px 16px; font-weight: 700; }}
        {root} QTabBar::tab:selected {{ background: {t["accent"]}; color: {t["on_accent"]}; }}
        {root} QScrollArea {{ border: none; background: transparent; }}
        {root} QScrollBar:vertical {{ background: {t["panel"]}; width: 12px; margin: 0; }}
        {root} QScrollBar::handle:vertical {{ background: {t["muted"]}; border-radius: 6px; min-height: 32px; }}
        {root} QScrollBar::add-line:vertical, {root} QScrollBar::sub-line:vertical {{ height: 0; }}
    """
