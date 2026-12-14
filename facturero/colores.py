"""Utilidades de color para derivar los tonos de la marca."""

from __future__ import annotations

import re

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def es_color(valor: str | None) -> bool:
    return bool(_HEX.match((valor or "").strip()))


def mezclar(color: str, otro: str, cantidad: float) -> str:
    """Mezcla ``color`` con ``otro``: 0 deja el primero, 1 deja el segundo."""
    a = (color or "#1570ef").lstrip("#")
    b = (otro or "#000000").lstrip("#")
    if not _HEX.match(f"#{a}") or not _HEX.match(f"#{b}"):
        return "#1570ef"
    proporción = max(0.0, min(1.0, cantidad))
    salida = []
    for i in (0, 2, 4):
        uno = int(a[i : i + 2], 16)
        dos = int(b[i : i + 2], 16)
        salida.append(round(uno * (1 - proporción) + dos * proporción))
    return "#" + "".join(f"{valor:02x}" for valor in salida)


def _rgba(color: str, alfa: float) -> str:
    base = (color or "#1570ef").lstrip("#")
    if not _HEX.match(f"#{base}"):
        base = "1570ef"
    r, g, b = (int(base[i : i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r}, {g}, {b}, {alfa:g})"


def texto_sobre(color: str) -> str:
    """Un texto legible sobre el color: blanco o casi negro."""
    base = (color or "#1570ef").lstrip("#")
    if not _HEX.match(f"#{base}"):
        base = "1570ef"
    r, g, b = (int(base[i : i + 2], 16) for i in (0, 2, 4))
    luminancia = 0.299 * r + 0.587 * g + 0.114 * b
    return "#ffffff" if luminancia < 155 else "#101828"


def paleta_marca(color: str, por_defecto: str = "#1570ef") -> dict[str, str]:
    """Los tonos que usa la interfaz a partir del color principal."""
    base = color if es_color(color) else por_defecto
    oscuro = mezclar(base, "#000000", 0.18)
    claro = mezclar(base, "#ffffff", 0.55)
    tinte = mezclar(base, "#ffffff", 0.90)
    fondo_uno = mezclar(base, "#0a1f44", 0.62)
    fondo_dos = mezclar(base, "#0a1f44", 0.35)
    texto = texto_sobre(base)
    return {
        "marca": base,
        "marca_osc": oscuro,
        "marca_clara": claro,
        "marca_tinte": tinte,
        "marca_texto": texto,
        "marca_hover": mezclar(base, texto, 0.16),
        "marca_anillo": _rgba(base, 0.16),
        "marca_halo": _rgba(base, 0.25),
        "marca_borde": _rgba(base, 0.8),
        "marca_activo": _rgba(base, 0.20),
        "marca_fondo": (
            f"linear-gradient(160deg, {fondo_uno}, {fondo_dos} 60%, {base})"
        ),
    }


def paleta_lateral(color: str, por_defecto: str = "#101828") -> dict[str, str]:
    """Los tonos del menú lateral a partir de su color de fondo."""
    base = color if es_color(color) else por_defecto
    return {
        "color_lateral": base,
        "lateral_fondo": base,
        "lateral_activo": mezclar(base, "#ffffff", 0.10),
        "lateral_tinta": mezclar(base, "#ffffff", 0.58),
    }


__all__ = ["es_color", "mezclar", "paleta_lateral", "paleta_marca", "texto_sobre"]
