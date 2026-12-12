"""Exportar/importar o layout como padrão para novos usuários.

O layout de um PC (posição, tamanho, fundo, cores, fontes e opções de
cada widget) vive no perfil ativo da config salva
(``%LOCALAPPDATA%\\SectorFlow\\widgets.json`` no Windows). Este módulo
transforma esse perfil num arquivo único, ``padrao_novos_usuarios.json``,
que pode:

- acompanhar o programa/instalador (ao lado do executável ou em
  ``src/config`` antes do build): na **primeira abertura** de um usuário
  novo, sem config salva, o programa nasce com esse layout em vez do
  padrão de fábrica;
- ser importado pelo menu de quem já usa o programa: a importação cria
  um perfil novo e nunca apaga nem sobrescreve os perfis existentes.

Lógica pura, sem Qt, para o runner da primeira abertura e os testes
usarem o mesmo código do menu.

Segurança do arquivo exportado: caminhos locais absolutos (ex.: imagem
de proteção escolhida no PC de quem exportou), chaves sensíveis
(token/senha/chave) e o endereço de rede salvo não viajam. O
compartilhamento de rede (widget ``url``) nasce **desligado** para o
novo usuário, mesmo que estivesse ligado em quem exportou: publicar os
widgets na rede sem senha é escolha de cada um, não herança do layout.
"""
from __future__ import annotations

import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any, Iterable, Mapping

LAYOUT_FORMAT = "sectorflow-layout"
LAYOUT_FORMAT_VERSION = 1
# Nomes aceitos do arquivo que acompanha o programa. O primeiro é o
# nome sugerido ao exportar pelo menu; o segundo, o nome em inglês
# para quem preferir.
DEFAULT_LAYOUT_FILENAMES = (
    "padrao_novos_usuarios.json",
    "default_profile.json",
)

# Fragmentos de nome de chave que nunca viajam num layout exportado.
_SENSITIVE_KEY_FRAGMENTS = (
    "token",
    "password",
    "senha",
    "secret",
    "api_key",
    "apikey",
    "online_key",
    "credential",
)
# Chaves de caminho local: o valor só faz sentido no PC de origem.
_LOCAL_PATH_KEYS = {"privacy_image_path"}
# Caminho absoluto do Windows (C:\... ou \\servidor\...) ou Unix (/...).
_ABSOLUTE_PATH = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|/)")


def _sanitize(value: Any) -> Any:
    """Cópia sem chaves sensíveis nem caminhos absolutos locais."""
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            lowered = key_text.casefold()
            if any(fragment in lowered for fragment in _SENSITIVE_KEY_FRAGMENTS):
                continue
            if key_text in _LOCAL_PATH_KEYS:
                cleaned[key_text] = ""
                continue
            cleaned[key_text] = _sanitize(item)
        return cleaned
    if isinstance(value, list):
        return [_sanitize(item) for item in value]
    if isinstance(value, str) and _ABSOLUTE_PATH.match(value):
        return ""
    return deepcopy(value)


def sanitize_widgets(widgets: Any) -> dict[str, Any]:
    """Widgets prontos para viajar: sem dados locais, rede desligada."""
    if not isinstance(widgets, Mapping):
        return {}
    cleaned = _sanitize(dict(widgets))
    url = cleaned.get("url")
    if isinstance(url, dict):
        # Novo usuário não nasce publicando na rede sem senha, e o
        # endereço salvo era o da rede de quem exportou.
        url["enabled"] = False
        url["bind_host"] = "0.0.0.0"
    return cleaned


def build_layout_export(
    config_data: Mapping[str, Any], profile_name: str = ""
) -> dict[str, Any]:
    """Arquivo de layout a partir da config salva (perfil ativo)."""
    widgets = sanitize_widgets(config_data.get("widgets"))
    if not widgets:
        raise ValueError("Não há layout para exportar.")
    export: dict[str, Any] = {
        "format": LAYOUT_FORMAT,
        "format_version": LAYOUT_FORMAT_VERSION,
        "name": str(profile_name or "").strip() or "Padrão",
        "widgets": widgets,
    }
    theme = config_data.get("theme")
    if isinstance(theme, str) and theme.strip():
        export["theme"] = theme.strip()
    units = config_data.get("units")
    if isinstance(units, dict) and units:
        export["units"] = deepcopy(units)
    baseline = config_data.get("theme_baseline")
    if isinstance(baseline, dict) and baseline:
        # Linha de base do tema viaja junto: sem ela, a primeira troca
        # de tema no PC novo recoloria o que era cor manual do layout.
        export["theme_baseline"] = sanitize_widgets(baseline)
    return export


def parse_layout_export(data: Any) -> dict[str, Any]:
    """Valida e normaliza um layout lido de arquivo.

    Aceita o formato exportado pelo menu e também uma config salva
    inteira (``widgets.json`` copiado à mão), usando os widgets dela.
    Levanta ``ValueError`` com mensagem simples se não for um layout.
    """
    if not isinstance(data, Mapping):
        raise ValueError("O arquivo não é um layout do SectorFlow.")
    widgets = sanitize_widgets(data.get("widgets"))
    if not widgets or not any(
        isinstance(config, dict) for config in widgets.values()
    ):
        raise ValueError("O arquivo não é um layout do SectorFlow.")
    layout: dict[str, Any] = {
        "name": str(data.get("name") or "").strip() or "Importado",
        "widgets": widgets,
    }
    theme = data.get("theme")
    if isinstance(theme, str) and theme.strip():
        layout["theme"] = theme.strip()
    units = data.get("units")
    if isinstance(units, dict) and units:
        layout["units"] = deepcopy(units)
    baseline = data.get("theme_baseline")
    if isinstance(baseline, dict) and baseline:
        layout["theme_baseline"] = sanitize_widgets(baseline)
    return layout


def merge_widgets(
    base: Any, overlay: Any
) -> dict[str, Any]:
    """Mescla profunda: o layout vence, o que faltar vem da base.

    Importar um layout antigo (sem um widget novo) não pode apagar o
    widget: ele nasce com a configuração da base (fábrica/defaults).
    """
    merged = deepcopy(base) if isinstance(base, Mapping) else {}
    if not isinstance(overlay, Mapping):
        return merged
    for key, value in overlay.items():
        current = merged.get(key)
        if isinstance(current, dict) and isinstance(value, Mapping):
            merged[key] = merge_widgets(current, value)
        else:
            merged[key] = deepcopy(value)
    return merged


def apply_layout_to_factory(
    factory: Mapping[str, Any], layout: Mapping[str, Any]
) -> dict[str, Any]:
    """Config de primeira abertura: fábrica com o layout por cima.

    Os ``defaults`` continuam sendo os de fábrica (é para eles que o
    "restaurar padrão" de cada widget volta) e os perfis Padrão e
    Engenheiro nascem com o layout importado.
    """
    config = deepcopy(dict(factory))
    widgets = merge_widgets(
        config.get("widgets"), layout.get("widgets")
    )
    config["widgets"] = widgets
    profiles = config.get("profiles")
    if not isinstance(profiles, dict):
        profiles = {}
    for profile_id, name, mode in (
        ("standard", "Padrão", "standard"),
        ("engineer", "Engenheiro", "engineer"),
    ):
        profile = profiles.get(profile_id)
        if not isinstance(profile, dict):
            profile = {"name": name, "mode": mode}
        profile["widgets"] = deepcopy(widgets)
        baseline = layout.get("theme_baseline")
        if isinstance(baseline, dict) and baseline:
            profile["theme_baseline"] = deepcopy(baseline)
        profiles[profile_id] = profile
    config["profiles"] = profiles
    config["active_profile"] = "standard"
    if layout.get("theme"):
        config["theme"] = layout["theme"]
    if isinstance(layout.get("units"), dict) and layout["units"]:
        config["units"] = deepcopy(layout["units"])
    baseline = layout.get("theme_baseline")
    if isinstance(baseline, dict) and baseline:
        config["theme_baseline"] = deepcopy(baseline)
    return config


def find_default_layout_file(
    search_dirs: Iterable[str | Path],
) -> Path | None:
    """Arquivo padrão que acompanha o programa, se existir."""
    for directory in search_dirs:
        base = Path(directory)
        for filename in DEFAULT_LAYOUT_FILENAMES:
            candidate = base / filename
            if candidate.is_file():
                return candidate
    return None


def load_default_layout(
    search_dirs: Iterable[str | Path],
) -> dict[str, Any] | None:
    """Layout padrão empacotado, ou ``None`` (ausente/inválido).

    Arquivo inválido nunca impede a abertura: o novo usuário cai no
    padrão de fábrica, como se o arquivo não estivesse lá.
    """
    path = find_default_layout_file(search_dirs)
    if path is None:
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return parse_layout_export(data)
    except (OSError, ValueError):
        return None
