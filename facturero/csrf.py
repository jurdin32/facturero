"""Cómo responder cuando falla la verificación CSRF.

Un formulario que quedó abierto antes de iniciar sesión en otra pestaña —o el
login del admin después de cerrar sesión— puede llevar un token viejo. En vez de
dejar al usuario en un 403 sin salida, se le devuelve al mismo formulario ya con
un token nuevo. El envío no se acepta: solo se recarga la pantalla.
"""

from __future__ import annotations

from typing import Any

from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.views.csrf import csrf_failure as vista_por_defecto

__all__ = ["csrf_failure"]

_RECARGABLES = (
    "/panel_usuario/admin/login/",
    "/panel_usuario/admin/logout/",
    "/panel_usuario/entrar/",
)


def csrf_failure(request: HttpRequest, reason: str = "") -> HttpResponse:
    if request.method == "POST" and any(
        request.path.startswith(ruta) for ruta in _RECARGABLES
    ):
        return redirect(request.get_full_path())
    return vista_por_defecto(request, reason=reason)
