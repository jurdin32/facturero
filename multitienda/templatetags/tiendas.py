"""Etiquetas para las direcciones de la tienda pública.

La vitrina vive en la raíz para la tienda principal y en ``/<slug>/`` para
cualquier tienda. Con ``{% url_tienda "producto" producto.slug %}`` la plantilla
no se entera: el prefijo se conserva si la página se abrió con su tienda.
"""

from __future__ import annotations

from typing import Any

from django import template
from django.urls import reverse

register = template.Library()

__all__ = ["url_tienda"]


@register.simple_tag(takes_context=True)
def url_tienda(context: Any, nombre: str, *args: Any, **kwargs: Any) -> str:
    request = context.get("request")
    if getattr(request, "prefijo_tienda", False):
        tienda = getattr(request, "tienda_actual", None) or context.get("tienda_actual")
        if tienda is not None:
            return reverse(
                f"tienda:{nombre}_tienda",
                args=[tienda.slug, *args],
                kwargs=kwargs,
            )
    return reverse(f"tienda:{nombre}", args=args, kwargs=kwargs)
