"""Lo que el marco de la aplicación sabe de tiendas y del control monetario."""

from __future__ import annotations

from typing import Any, Dict

from personalize_options.permisos import de_la_peticion

from .servicios import (
    es_administrador_de_tienda,
    es_superadmin_global,
    puede_controlar,
    tienda_de_usuario,
)

__all__ = ["contexto_de_tiendas"]


def _mensajes_sin_leer_de_tienda(request: Any, usuario: Any, tienda: Any) -> int:
    if not getattr(usuario, "is_authenticated", False):
        return 0
    if not de_la_peticion(request).puede_leer("mensajes_tienda"):
        return 0
    from tienda.models import Mensaje

    pendientes = Mensaje.objects.filter(
        es_vendedor=False, leido_por_vendedor=False
    )
    if puede_controlar(usuario) and tienda is None:
        return pendientes.count()
    if tienda is None:
        return 0
    return pendientes.filter(conversacion__tienda=tienda).count()


def contexto_de_tiendas(request: Any) -> Dict[str, Any]:
    usuario = getattr(request, "user", None)
    tienda = tienda_de_usuario(usuario)
    return {
        "tienda_usuario": tienda,
        "es_admin_tienda": bool(tienda and es_administrador_de_tienda(usuario, tienda)),
        "puede_controlar": puede_controlar(usuario),
        "ocultar_tienda": bool(
            getattr(usuario, "is_superuser", False) and tienda is None
        ),
        "solo_globales": es_superadmin_global(usuario),
        "puede_ver_mi_tienda": bool(
            tienda is not None and de_la_peticion(request).puede_leer("mi_tienda")
        ),
        "mensajes_tienda_sin_leer": _mensajes_sin_leer_de_tienda(
            request, usuario, tienda
        ),
    }
