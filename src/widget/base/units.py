"""Conversões de unidade de exibição (lógica pura, sem Qt).

As fontes de dados continuam intocadas: tudo chega em Celsius,
km/h e metros, e só a apresentação converte. As faixas de cor com
significado (pneu, freio, clima) seguem decididas pela temperatura
real em Celsius, nunca pelo valor convertido.
"""
from __future__ import annotations

TEMPERATURE_UNITS = ("C", "K", "F")
SPEED_UNITS = ("km/h", "mph")
LENGTH_UNITS = ("m", "in")

# Fatores exatos: milha = 1609,344 m; polegada = 25,4 mm.
KMH_TO_MPH = 1000.0 / 1609.344
METERS_TO_INCHES = 1.0 / 0.0254


def normalize_temperature_unit(value: object) -> str:
    unit = str(value or "C").strip().upper()
    return unit if unit in TEMPERATURE_UNITS else "C"


def normalize_speed_unit(value: object) -> str:
    unit = str(value or "km/h").strip().lower()
    return unit if unit in SPEED_UNITS else "km/h"


def normalize_length_unit(value: object) -> str:
    unit = str(value or "m").strip().lower()
    return unit if unit in LENGTH_UNITS else "m"


def convert_temperature_c(value_c: float, unit: object) -> float:
    """Celsius (fonte) -> unidade escolhida. Kelvin não leva grau."""
    normalized = normalize_temperature_unit(unit)
    if normalized == "K":
        return float(value_c) + 273.15
    if normalized == "F":
        return float(value_c) * 9.0 / 5.0 + 32.0
    return float(value_c)


def temperature_suffix(unit: object) -> str:
    normalized = normalize_temperature_unit(unit)
    if normalized == "K":
        return "K"
    return "°F" if normalized == "F" else "°C"


def format_temperature_c(
    value_c: float, unit: object = "C", decimals: int = 0,
    *, bare_degree: bool = False,
) -> str:
    """Formata temperatura da fonte em Celsius na unidade escolhida.

    ``bare_degree`` mantém o visual histórico de alguns widgets
    (``20°`` em Celsius); Kelvin e Fahrenheit sempre levam a letra,
    para o número nunca ficar ambíguo.
    """
    normalized = normalize_temperature_unit(unit)
    value = convert_temperature_c(value_c, normalized)
    if bare_degree and normalized == "C":
        suffix = "°"
    else:
        suffix = temperature_suffix(normalized)
    return f"{value:.{decimals}f}{suffix}"


def convert_speed_kmh(value_kmh: float, unit: object) -> float:
    if normalize_speed_unit(unit) == "mph":
        return float(value_kmh) * KMH_TO_MPH
    return float(value_kmh)


def convert_length_m(value_m: float, unit: object) -> float:
    if normalize_length_unit(unit) == "in":
        return float(value_m) * METERS_TO_INCHES
    return float(value_m)


def length_to_meters(value: float, unit: object) -> float:
    """Valor digitado na unidade escolhida -> metros (armazenado)."""
    if normalize_length_unit(unit) == "in":
        return float(value) * 0.0254
    return float(value)
