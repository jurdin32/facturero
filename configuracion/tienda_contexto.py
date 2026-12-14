"""La tienda a la que pertenece la petición que se está atendiendo.

La configuración del SRI se resuelve por tienda. Como el paquete factec no conoce
las tiendas, aquí se guarda el contexto de la petición con un ``ContextVar`` y se
consulta desde el envoltorio de ``factec.django.conf``.
"""

from __future__ import annotations

from contextvars import ContextVar, Token
from typing import Any, Optional

_tienda_actual: ContextVar[Optional[Any]] = ContextVar("tienda_sri_actual", default=None)

__all__ = ["tienda_actual", "fijar_tienda", "soltar_tienda"]


def tienda_actual() -> Optional[Any]:
    return _tienda_actual.get()


def fijar_tienda(tienda: Optional[Any]) -> Token:
    return _tienda_actual.set(tienda)


def soltar_tienda(token: Token) -> None:
    _tienda_actual.reset(token)
