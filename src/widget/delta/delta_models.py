from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

try:
    from ..base.config_defaults import config_bool
except ImportError:  # carregado direto do arquivo pelos testes puros
    import importlib.util as _ilu

    _spec = _ilu.spec_from_file_location(
        "sectorflow_config_defaults",
        Path(__file__).resolve().parents[1] / "base" / "config_defaults.py",
    )
    _defaults = _ilu.module_from_spec(_spec)
    _spec.loader.exec_module(_defaults)
    config_bool = _defaults.config_bool


SECTOR_NEUTRAL = "neutral"
SECTOR_BETTER = "better"
SECTOR_WORSE = "worse"
SECTOR_SESSION_BEST = "session_best"


@dataclass(slots=True)
class DeltaSectorData:
    label: str
    delta_s: float | None = None
    time_s: float | None = None
    status: str = SECTOR_NEUTRAL


@dataclass(slots=True)
class FastestLapData:
    driver_name: str = ""
    nationality: str = ""
    country_code: str = ""
    vehicle_name: str = ""
    vehicle_class: str = ""
    manufacturer: str = ""
    logo_path: Path | None = None
    lap_time_s: float = 0.0
    # `position` permanece por compatibilidade e representa a posicao na classe.
    position: int = 0
    class_position: int = 0
    overall_position: int = 0

    @property
    def valid(self) -> bool:
        return self.lap_time_s > 0 and bool(self.driver_name)


@dataclass(slots=True)
class DeltaViewData:
    delta_s: float = 0.0
    # False = sem volta de referencia valida para comparar (mostra
    # "--.---" neutro em vez de um numero errado ou do delta do jogo).
    delta_available: bool = True
    session_time_text: str = "--:--:--"
    session_name: str = "Waiting"
    track_state: str = "Unknown"
    split_label: str = ""
    # Temperaturas/hora do dia da MESMA sessao que o widget ja recebe
    # (ambient_temp_c/track_temp_c/time_of_day); None/0 = sem dado.
    air_temp_c: float | None = None
    track_temp_c: float | None = None
    time_of_day_s: float | None = None

    # Valores de limites de pista, independentes da contagem de punições.
    penalties: int = 0
    penalties_current: float = 0.0
    penalties_limit: float = 0.0
    track_limits_text: str = "--"

    sectors: list[DeltaSectorData] = field(
        default_factory=lambda: [
            DeltaSectorData("S1"),
            DeltaSectorData("S2"),
            DeltaSectorData("S3"),
        ]
    )
    fastest_lap: FastestLapData | None = None
    fastest_laps: list[FastestLapData] = field(default_factory=list)
    fastest_alpha: float = 0.0
    sector_visible: bool = False
    session_key: str = ""
    # Bandeira ativa para a jogadora (mesma identificacao do Flags):
    # "yellow", "blue" ou "green" (nenhuma). Pinta o bloco do tipo
    # de sessao no cabecalho.
    flag_state: str = "green"


# Roxo classico de volta mais rapida: e a cor que o programa ja usava na
# borda da secao fastest_lap (#6036AE) — contraste ~8:1 com texto branco.
FASTEST_LAP_PURPLE = "#6036AE"

# Accents dos temas: colors.fastest ja foi recoloreado para um destes pela
# troca de tema (antes de a cor virar semantica), entao esse valor nao e
# personalizacao do usuario e nao deve pintar a faixa de amarelo/ciano.
_THEME_ACCENTS = {"#FFD21F", "#8B4DFF", "#00C2FF", "#FFFFFF"}


def fastest_strip_color(colors: object, section_style: object = None) -> str:
    """Cor da faixa do anuncio de volta mais rapida.

    Personalizacao explicita vence: ``colors.fastest`` fora dos accents
    de tema, ou o fundo da secao alterado do padrao antigo (#0E1319).
    Valor igual ao accent de um tema e resto da recoloreacao antiga e
    cai no roxo semantico (borda configurada da secao ou o padrao).
    """
    palette = colors if isinstance(colors, dict) else {}
    custom = str(palette.get("fastest", "") or "").strip()
    if custom and custom.upper() not in _THEME_ACCENTS:
        return custom
    style = section_style if isinstance(section_style, dict) else {}
    background = str(style.get("background", "") or "").strip()
    if background and background.upper() not in ("#0E1319", "#000000"):
        return background
    border = str(style.get("border", "") or "").strip()
    if border and border.upper() not in _THEME_ACCENTS:
        return border
    return FASTEST_LAP_PURPLE


def format_temperature_c(value: float | None, unit: object = "C") -> str:
    """Temperatura do cabecalho na unidade escolhida; sem dado vira ``--°``."""
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return "--°"
    if number == 0.0:
        return "--°"
    from src.widget.base.units import format_temperature_c as _fmt
    return _fmt(number, unit, 0, bare_degree=True)


def format_day_time(seconds: float | None) -> str:
    """Hora do dia da sessao: ``12:04``; sem dado vira ``--:--``."""
    try:
        number = float(seconds)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return "--:--"
    if number <= 0:
        return "--:--"
    total = int(number) % 86400
    return f"{total // 3600:02d}:{(total % 3600) // 60:02d}"


_SESSION_TYPE_ABBREVIATIONS = {
    "PRACTICE": "PRACT",
    "QUALIFYING": "QUALI",
    "QUALIFICATION": "QUALI",
    "RACE": "RACE",
    "WARMUP": "WARMU",
    "WARM-UP": "WARMU",
    "TEST DAY": "TEST",
    "TEST": "TEST",
    "WAITING": "WAIT",
}


def session_type_abbreviation(session_name: object) -> str:
    """Tipo de sessao em no maximo 5 letras, sem numero.

    Pedido da Joana: sozinho no bloco em destaque, o tipo fica curto
    (PRACT/QUALI/RACE/WARMU) para a fonte poder crescer. Nome com
    numero ("Practice 1") perde o numero; desconhecido usa as 5
    primeiras letras.
    """
    text = " ".join(str(session_name or "").strip().upper().split())
    if not text or text == "--":
        return "--"
    if text in _SESSION_TYPE_ABBREVIATIONS:
        return _SESSION_TYPE_ABBREVIATIONS[text]
    words = [word for word in text.split() if not word.isdigit()]
    cleaned = " ".join(words)
    if cleaned in _SESSION_TYPE_ABBREVIATIONS:
        return _SESSION_TYPE_ABBREVIATIONS[cleaned]
    letters = "".join(ch for ch in cleaned if ch.isalpha())
    return letters[:5] or "--"


def session_type_font_size(value_size: float) -> float:
    """Fonte do tipo de sessao: bem maior que os outros valores.

    Ele fica sozinho no bloco em destaque (sem titulo), entao cresce
    75% sobre o tamanho dos valores do cabecalho, em negrito, como
    no print de referencia da Joana (RACE verde em destaque); o
    ajuste ao retangulo da celula continua garantindo que nao corta.
    """
    return max(7.0, float(value_size) * 1.75)


# Cores semanticas de bandeira, as mesmas do widget Flags
# (yellow_bg/blue_bg/green_bg de fabrica): nao seguem o tema, como
# as demais cores com significado do programa.
SESSION_FLAG_COLORS = {
    "yellow": "#FFEA00",
    "blue": "#1E88E5",
    "green": "#00AA00",
}


def session_flag_state(yellow_active: bool, blue_active: bool) -> str:
    """Estado de bandeira do bloco de sessao do cabecalho.

    Regra da Joana: bandeira amarela ativa = amarelo; bandeira azul
    ativa para ela (sinal oficial do jogo, via Flags) = azul;
    nenhuma bandeira = verde. Amarela e azul juntas: a amarela
    vence, por ser o perigo na pista.
    """
    if yellow_active:
        return "yellow"
    if blue_active:
        return "blue"
    return "green"


def session_flag_color(flag_state: object) -> str:
    """Cor do bloco de sessao; estado desconhecido cai no verde."""
    return SESSION_FLAG_COLORS.get(
        str(flag_state or "").strip().lower(), SESSION_FLAG_COLORS["green"]
    )


def themed_header_section_styles(
    config: object,
    colors: object,
    *,
    background: str,
    panel: str,
    border: str,
    factory_defaults: object,
) -> dict:
    """Estilos de secao (cabecalho, barra e historico) seguindo o tema.

    Os estilos ``header``/``header_cells`` nasciam com fundo/borda
    fixos de fabrica e venciam o tema (standings/relative seguiam o
    tema, o cabecalho do Delta nao). Valor ainda igual ao de fabrica
    nao e personalizacao: troca pela cor do tema (chaves ``header_*``
    da config, que a troca de tema recolore, ou o token). Valor
    diferente do de fabrica e escolha do usuario no editor e fica.
    """
    cfg = config if isinstance(config, dict) else {}
    palette = colors if isinstance(colors, dict) else {}
    factory_all = factory_defaults if isinstance(factory_defaults, dict) else {}
    styles = cfg.get("section_styles")
    styles = dict(styles) if isinstance(styles, dict) else {}
    themed = {
        "header": (
            palette.get("header_background", background),
            palette.get("header_separator", border),
        ),
        "header_cells": (
            palette.get("header_cell_background", panel),
            palette.get("header_separator", border),
        ),
        # Barra de ganho/perda e historico tambem: o fundo/borda de
        # fabrica dessas secoes vencia o tema escolhido. As secoes
        # semanticas (destaque, volta rapida, setores roxos) ficam.
        "delta_bar": (
            palette.get("panel", panel),
            palette.get("border", border),
        ),
        "history": (
            palette.get("history_background", panel),
            palette.get("history_border", border),
        ),
    }
    for section, (themed_background, themed_border) in themed.items():
        factory = factory_all.get(section, {})
        factory = factory if isinstance(factory, dict) else {}
        current = styles.get(section)
        current = dict(current) if isinstance(current, dict) else {}
        for key, themed_value in (
            ("background", themed_background),
            ("border", themed_border),
        ):
            saved = str(current.get(key, factory.get(key, "")) or "")
            if saved.strip().upper() == str(
                factory.get(key, "")
            ).strip().upper():
                current[key] = themed_value
        styles[section] = current
    return styles


def fastest_strip_segments(
    inner_width: float,
    gap: float,
    logo_width: float,
    name_width: float,
    position_width: float,
    flag_width: float,
    time_width: float,
) -> dict[str, tuple[float, float]]:
    """Segmentos (x, largura) da faixa de volta mais rapida.

    Ordem da Joana: marca, nome, posicao/categoria, bandeira, tempo.
    Nome, posicao/categoria e tempo usam a MESMA fonte; por isso as
    larguras medidas nessa fonte nao encolhem aqui. Se apertar, o
    layout cede nesta ordem: espacos, celula da marca, bandeira e
    por ultimo a largura do nome (que o desenho abrevia com
    reticencias na mesma fonte) -- nunca a fonte da
    posicao/categoria. Sobrando espaco, a posicao fica centrada
    entre o nome e a bandeira.
    """
    widths = {
        "logo": max(0.0, float(logo_width)),
        "name": max(0.0, float(name_width)),
        "position": max(0.0, float(position_width)),
        "flag": max(0.0, float(flag_width)),
        "time": max(0.0, float(time_width)),
    }
    order = ("logo", "name", "position", "flag", "time")
    present = [key for key in order if widths[key] > 0]
    gap = max(0.0, float(gap))
    inner = max(0.0, float(inner_width))

    def total() -> float:
        return sum(widths.values()) + gap * max(0, len(present) - 1)

    slack_before_position = 0.0
    slack_after_position = 0.0
    if total() <= inner:
        slack = inner - total()
        if widths["position"] > 0:
            slack_before_position = slack / 2.0
            slack_after_position = slack - slack_before_position
        else:
            slack_before_position = slack
    else:
        # 1) Espacos menores.
        gap = max(2.0, gap * 0.5) if gap > 2.0 else gap
        # 2) Marca e bandeira menores (sem sumir).
        if total() > inner and widths["logo"] > 0:
            widths["logo"] = max(
                min(widths["logo"], 24.0), widths["logo"] * 0.55
            )
        if total() > inner and widths["flag"] > 0:
            widths["flag"] = max(
                min(widths["flag"], 18.0), widths["flag"] * 0.6
            )
        # 3) Nome abrevia na mesma fonte; posicao/tempo intactos.
        if total() > inner:
            widths["name"] = max(
                0.0, widths["name"] - (total() - inner)
            )
        # 4) Garantia final (largura extrema): marca/bandeira encolhem
        # proporcionalmente ate a faixa fechar na largura interna;
        # o chamador ja encolheu a fonte comum antes deste degrau
        # (fastest_strip_font_factor), entao posicao/tempo nao cortam.
        if total() > inner:
            excess = total() - inner
            shrinkable = widths["logo"] + widths["flag"]
            if shrinkable > 0:
                cut = min(excess, shrinkable)
                widths["logo"] -= cut * widths["logo"] / shrinkable
                widths["flag"] -= cut * widths["flag"] / shrinkable

    segments: dict[str, tuple[float, float]] = {}
    x = 0.0
    for index, key in enumerate(order):
        if widths[key] <= 0:
            segments[key] = (x, 0.0)
            continue
        if index > 0 and any(widths[prev] > 0 for prev in order[:index]):
            x += gap
            if key == "position":
                x += slack_before_position
            elif key == "flag" and widths["position"] > 0:
                x += slack_after_position
            elif key == "flag":
                x += slack_before_position
        segments[key] = (x, widths[key])
        x += widths[key]
    return segments


def announcement_kind(
    sector_visible: bool,
    fastest_visible: bool,
) -> str | None:
    """Quem ocupa a linha de anúncio do Delta.

    Melhor setor e melhor volta dividem a MESMA linha (sem fundo
    colorido, indicação na cor das letras). Quando os dois apareceriam
    juntos, o setor tem prioridade e a volta espera o setor sair —
    os tempos de exibição/fade de cada um não mudam.
    """
    if sector_visible:
        return "sector"
    if fastest_visible:
        return "fastest"
    return None


def header_font_sizes(config: object) -> tuple[float, float]:
    """Tamanhos (rótulo, valor) do cabeçalho do Delta, sem escala.

    Pedido da Joana: a linha de baixo (valores) com letras um pouco
    maiores que a de cima (rótulos), tudo em negrito (o renderer usa
    peso bold nas duas). Mesmo se a config antiga trouxer valor menor
    ou igual ao rótulo, o valor nasce pelo menos 50% maior; o ajuste
    fino continua nos controles do editor.
    """
    cfg = config if isinstance(config, dict) else {}
    try:
        label = float(cfg.get("header_label_size", 10.0))
    except (TypeError, ValueError):
        label = 10.0
    try:
        value = float(cfg.get("header_value_size", 21.0))
    except (TypeError, ValueError):
        value = 21.0
    label = max(6.0, label)
    value = max(value, label * 1.5)
    return label, value


def gain_loss_enabled(config: object) -> bool:
    """Exibição de ganho/perda do delta (barra, número e histórico).

    Chave ``show_gain_loss``, ligada por padrão: config antiga sem a
    chave mantém o comportamento atual. Desligada, a seção inteira da
    barra (painel, trilho e número) some e o widget encolhe, sem
    buraco vazio; o histórico é parte independente.
    """
    if not isinstance(config, dict):
        return True
    return config_bool(config.get("show_gain_loss", True), True)


def _hex_to_rgb(value: str) -> tuple[int, int, int] | None:
    text = value.strip().lstrip("#")
    if len(text) == 3:
        text = "".join(char * 2 for char in text)
    if len(text) == 8:
        text = text[2:]
    if len(text) != 6:
        return None
    try:
        return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    except ValueError:
        return None


def _luminance(rgb: tuple[int, int, int]) -> float:
    channels = []
    for value in rgb:
        channel = value / 255.0
        channels.append(
            channel / 12.92
            if channel <= 0.04045
            else ((channel + 0.055) / 1.055) ** 2.4
        )
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def _contrast(first: str, second: str) -> float:
    rgb_a = _hex_to_rgb(first)
    rgb_b = _hex_to_rgb(second)
    if rgb_a is None or rgb_b is None:
        return 1.0
    lum_a, lum_b = _luminance(rgb_a), _luminance(rgb_b)
    lighter, darker = max(lum_a, lum_b), min(lum_a, lum_b)
    return (lighter + 0.05) / (darker + 0.05)


def fastest_text_color(
    colors: object,
    section_style: object = None,
    background: str = "#000000",
) -> str:
    """Cor das LETRAS do anúncio de melhor volta (sem fundo colorido).

    Parte da cor semântica roxa (:func:`fastest_strip_color`, que já
    resolve personalização) e clareia em direção ao branco até ler
    sobre o fundo — o roxo clássico #6036AE sobre preto tem contraste
    baixo demais para ser a cor do texto. Cor personalizada já legível
    é preservada exatamente.
    """
    base = fastest_strip_color(colors, section_style)
    rgb = _hex_to_rgb(base)
    if rgb is None:
        return FASTEST_LAP_PURPLE
    if _contrast(base, background) >= 4.5:
        return base
    for step in range(1, 21):
        factor = step / 20.0
        mixed = tuple(
            round(channel + (255 - channel) * factor) for channel in rgb
        )
        candidate = "#{:02X}{:02X}{:02X}".format(*mixed)
        if _contrast(candidate, background) >= 4.5:
            return candidate
    return "#FFFFFF"


def fastest_strip_font_factor(
    inner_width: float,
    gap: float,
    logo_width: float,
    name_width: float,
    position_width: float,
    flag_width: float,
    time_width: float,
) -> float:
    """Fator da fonte comum da faixa de volta rapida (ultimo degrau).

    A ordem de ceder e: espacos, marca, bandeira e nome abreviado
    (``fastest_strip_segments``). Se mesmo assim marca + bandeira +
    posicao + tempo estourarem a largura, a fonte comum de nome,
    posicao/categoria e tempo encolhe pelo mesmo fator -- nunca so a
    da posicao/categoria, e nunca cortando o tempo.
    """
    inner = max(0.0, float(inner_width))
    widths = {
        "logo": max(0.0, float(logo_width)),
        "name": max(0.0, float(name_width)),
        "position": max(0.0, float(position_width)),
        "flag": max(0.0, float(flag_width)),
        "time": max(0.0, float(time_width)),
    }
    present = [key for key, value in widths.items() if value > 0]
    gap = max(0.0, float(gap))
    total = sum(widths.values()) + gap * max(0, len(present) - 1)
    if total <= inner:
        return 1.0
    # Degraus anteriores: espacos, marca e bandeira menores, nome zero.
    gap = max(2.0, gap * 0.5) if gap > 2.0 else gap
    if widths["logo"] > 0:
        widths["logo"] = max(min(widths["logo"], 24.0),
                             widths["logo"] * 0.55)
    if widths["flag"] > 0:
        widths["flag"] = max(min(widths["flag"], 18.0),
                             widths["flag"] * 0.6)
    fixed = (
        widths["logo"] + widths["flag"]
        + gap * max(0, len(present) - 1)
    )
    text = widths["position"] + widths["time"]
    if text <= 0:
        return 1.0
    if fixed + text <= inner:
        return 1.0
    available_text = inner - fixed
    if available_text <= 0:
        # Nem as imagens minimas cabem: fonte bem menor e as imagens
        # cedem o resto no degrau final dos segmentos.
        return max(0.05, inner / (fixed + text))
    return max(0.05, min(1.0, available_text / text))
