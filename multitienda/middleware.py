"""Middleware que sabe en qué tienda se está trabajando durante la petición.

Lo usa la resolución de la configuración del SRI: cada tienda tiene su emisor y no
ve el de otra. Para las pantallas privadas se toma la tienda del usuario; para la
vitrina pública, la del slug del dominio (o la principal en la raíz).
"""

from __future__ import annotations

from typing import Any, Optional

from configuracion.tienda_contexto import fijar_tienda, soltar_tienda

__all__ = ["SuperadminGlobalMiddleware", "TiendaActivaMiddleware"]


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
            if autenticado:
                try:
                    from multitienda.servicios import tienda_de_usuario

                    tienda_usuario = tienda_de_usuario(usuario)
                    if tienda_usuario is not None:
                        return tienda_usuario
                except Exception:  # noqa: BLE001
                    pass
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


class SuperadminGlobalMiddleware:
    """El superadministrador no es un comercio: solo entra a las acciones globales.

    Las pantallas del negocio (facturar, catálogo, caja, contabilidad, reportes…) y
    las de una tienda no son suyas; si intenta abrirlas se le lleva al control
    monetario. El admin de Django, la seguridad global, los ajustes y las opciones
    siguen abiertos para él.
    """

    PREFIJOS_GLOBALES = (
        "/panel_usuario/control",
        "/panel_usuario/seguridad",
        "/panel_usuario/admin",
        "/panel_usuario/multitienda",
        "/panel_usuario/tienda/categorias",
        "/panel_usuario/reportes/manual",
        "/panel_usuario/entrar",
        "/panel_usuario/salir",
        "/panel_usuario/cambiar-clave",
        "/panel_usuario/bloquear",
        "/panel_usuario/bloqueado",
        "/panel_usuario/desbloquear",
    )

    def __init__(self, get_response: Any) -> None:
        self.get_response = get_response

    def __call__(self, request: Any) -> Any:
        if self._restringir(request):
            from django.shortcuts import redirect

            return redirect("multitienda:control")
        return self.get_response(request)

    def _restringir(self, request: Any) -> bool:
        from .servicios import es_superadmin_global

        usuario = getattr(request, "user", None)
        if not es_superadmin_global(usuario):
            return False
        ruta = request.path or ""
        if not ruta.startswith("/panel_usuario/"):
            return False
        return not any(
            ruta == prefijo or ruta.startswith(prefijo + "/")
            for prefijo in self.PREFIJOS_GLOBALES
        )
