"""Etiquetas para las direcciones de la tienda pública.

La vitrina vive en la raíz para la tienda principal y en ``/<slug>/`` para
cualquier tienda. Con ``{% url_tienda "producto" producto.slug %}`` la plantilla
no se entera: el prefijo se conserva si la página se abrió con su tienda.
"""

from __future__ import annotations

from typing import Any

from django import template
from django.urls import reverse
from django.utils.html import format_html
from django.utils.safestring import mark_safe

register = template.Library()

__all__ = ["categorias_en_menu", "icono_categoria", "icono_por_clave", "url_tienda"]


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


@register.simple_tag(takes_context=True)
def categorias_en_menu(context: Any) -> Any:
    """Las categorías con productos en la tienda (o en el mercado) para el menú."""
    from tienda.views import _categorias_con_productos

    request = context.get("request")
    tienda = context.get("tienda_actual") or getattr(request, "tienda_actual", None)
    if context.get("mercado"):
        return _categorias_con_productos(None, mercado=True)
    return _categorias_con_productos(tienda)


def _svg_icono(clave: str) -> Any:
    from tienda.iconos import ICONO_POR_DEFECTO, TRAZOS_ICONO

    if clave not in TRAZOS_ICONO:
        clave = ICONO_POR_DEFECTO
    trazos = TRAZOS_ICONO[clave]
    return format_html(
        '<svg class="icono-categoria" data-icono="{}" viewBox="0 0 24 24" width="22" '
        'height="22" fill="none" stroke="currentColor" stroke-width="1.8" '
        'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{}</svg>',
        clave,
        mark_safe(trazos),
    )


@register.simple_tag
def icono_por_clave(clave: str) -> Any:
    """Pinta un icono del catálogo por su clave."""
    from tienda.iconos import ICONO_POR_DEFECTO

    return _svg_icono(clave or ICONO_POR_DEFECTO)


@register.simple_tag
def icono_categoria(categoria: Any) -> Any:
    """El icono de una categoría: su imagen si la tiene, o el icono elegido."""
    from tienda.iconos import icono_sugerido

    imagen = getattr(categoria, "imagen_icono", None)
    if imagen:
        return format_html(
            '<img class="icono-categoria icono-categoria-imagen" src="{}" alt="" '
            'width="22" height="22" loading="lazy">',
            imagen.url,
        )
    clave = getattr(categoria, "icono", "") or icono_sugerido(categoria)
    return _svg_icono(clave)
