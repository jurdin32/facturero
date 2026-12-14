"""Lo que la plantilla base necesita saber de la apariencia configurada.

Todo lo que se ve como «marca» de la instalación —el color de acento, el del
lateral, los radios, el ancho del contenido, la densidad y el nombre— se lee de
los ajustes. Así se cambia desde «Ajustes de la aplicación» sin tocar CSS ni
reiniciar el servidor.
"""

from __future__ import annotations

import re
from typing import Any, Dict

from personalize_options import ajustes

from .colores import paleta_lateral, paleta_marca

__all__ = ["apariencia"]

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_DENSIDADES = {"comoda", "compacta"}


def _color(valor: str, por_defecto: str) -> str:
    texto = (valor or "").strip()
    return texto.lower() if _HEX.match(texto) else por_defecto


def _entero(valor: str, por_defecto: int, minimo: int, maximo: int) -> int:
    try:
        numero = int(str(valor).strip())
    except (TypeError, ValueError):
        return por_defecto
    return min(max(numero, minimo), maximo)


def apariencia(request: Any) -> Dict[str, Any]:
    """La apariencia vigente, ya saneada para inyectarla como variables CSS."""
    densidad = (ajustes.texto("interfaz_densidad", "comoda") or "comoda").lower()
    if densidad not in _DENSIDADES:
        densidad = "comoda"
    color_marca = _color(ajustes.texto("interfaz_color_marca", "#1570ef"), "#1570ef")
    color_lateral = _color(ajustes.texto("interfaz_color_lateral", "#101828"), "#101828")
    paleta = paleta_marca(color_marca)
    lateral = paleta_lateral(color_lateral)
    return {
        "apariencia": {
            "nombre": ajustes.texto("interfaz_nombre", "Facturación electrónica") or "Facturación electrónica",
            "color_marca": color_marca,
            "color_lateral": color_lateral,
            "radio": _entero(ajustes.texto("interfaz_radio", "8"), 8, 0, 20),
            "ancho": _entero(ajustes.texto("interfaz_ancho", "1560"), 1560, 960, 2400),
            "densidad": densidad,
            **paleta,
            **lateral,
        }
    }
