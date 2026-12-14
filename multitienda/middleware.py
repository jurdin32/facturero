"""Middleware que sabe en qué tienda se está trabajando durante la petición.

Lo usa la resolución de la configuración del SRI: cada tienda tiene su emisor y no
ve el de otra. Para las pantallas privadas se toma la tienda del usuario; para la
vitrina pública, la del slug del dominio (o la principal en la raíz).
"""

from __future__ import annotations

from typing import Any, Optional

from configuracion.tienda_contexto import fijar_tienda, soltar_tienda

__all__ = ["TiendaActivaMiddleware"]


class TiendaActivaMiddleware:
    def __init__(self, get_response: Any) -> None:
        self.get_response = get_response

    def __call__(self, request: Any) -> Any:
        tienda = self._resolver(request)
        token = fijar_tienda(tienda)
        if tienda is not None:
            try:
                from factec.django import conf

                conf.limpiar_cache()
            except Exception:  # noqa: BLE001
                pass
        try:
            return self.get_response(request)
        finally:
            soltar_tienda(token)

    def _resolver(self, request: Any) -> Optional[Any]:
        from multitienda.models import SLUGS_RESERVADOS, Tienda

        ruta = request.path or "/"
        usuario = getattr(request, "user", None)
        autenticado = bool(getattr(usuario, "is_authenticated", False))

        if ruta.startswith("/panel_usuario/") or ruta.startswith("/registro/"):
            if autenticado and not getattr(usuario, "is_superuser", False):
                try:
                    from multitienda.servicios import tienda_de_usuario

                    return tienda_de_usuario(usuario)
                except Exception:  # noqa: BLE001
                    return None
            return None

        if ruta == "/":
            try:
                return Tienda.principal()
            except Exception:  # noqa: BLE001
                return None
        partes = [parte for parte in ruta.split("/") if parte]
        if not partes:
            return None
        primero = partes[0]
        if primero in SLUGS_RESERVADOS or primero in {"static", "media"}:
            return None
        try:
            return Tienda.objects.filter(slug=primero, activa=True).first()
        except Exception:  # noqa: BLE001
            return None
