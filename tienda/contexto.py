"""Lo que la tienda necesita en todas sus pantallas: el carrito y su contador."""

from __future__ import annotations

from typing import Any, Dict

from django.http import HttpRequest

from .carrito import Carrito

__all__ = ["carrito_en_la_cabecera"]


def carrito_en_la_cabecera(request: HttpRequest) -> Dict[str, Any]:
    """Deja el carrito y los mensajes sin leer para la cabecera de la tienda."""
    if not hasattr(request, "session"):
        return {"carrito": None, "carrito_unidades": 0, "mensajes_sin_leer": 0}
    carrito = Carrito(request)
    sin_leer = 0
    usuario = getattr(request, "user", None)
    if (
        getattr(usuario, "is_authenticated", False)
        and not (request.path or "").startswith("/panel_usuario/")
    ):
        from .models import Mensaje

        sin_leer = Mensaje.objects.filter(
            conversacion__usuario_id=usuario.pk,
            es_vendedor=True,
            leido_por_cliente=False,
        ).count()
    return {
        "carrito": carrito,
        "carrito_unidades": carrito.unidades,
        "mensajes_sin_leer": sin_leer,
    }
