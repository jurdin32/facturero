"""Secuenciales del SRI separados por tienda.

El paquete factec numera con una clave (tipo, establecimiento, punto de emisión,
ambiente), que choca entre tiendas que usan la misma serie. Aquí se lleva un
contador por tienda y se conserva el del paquete para el modo sin tiendas.
"""

from __future__ import annotations

import threading
from typing import Any, Optional

from django.db import transaction
from django.db.models import F

from .models import SecuencialDeTienda, Tienda

__all__ = ["filas_de", "guardar", "instalar", "siguiente_de_tienda"]

_original = None
_cerrojo = threading.Lock()


def es_principal(tienda: Any) -> bool:
    try:
        return bool(
            getattr(tienda, "es_principal", False)
            and tienda.pk == Tienda.objects.filter(es_principal=True).values_list("pk", flat=True).first()
        )
    except Exception:  # noqa: BLE001
        return False


def _legado(clave: dict[str, Any]) -> Optional[Any]:
    from factec.django.models import Secuencial

    return Secuencial.objects.filter(**clave).first()


def filas_de(tienda: Any, filtro: dict[str, Any]) -> dict[str, Any]:
    """Las filas de secuenciales que se deben mostrar para esa tienda."""
    if tienda is None:
        from factec.django.models import Secuencial

        return {fila.tipo_comprobante: fila for fila in Secuencial.objects.filter(**filtro)}
    filas = {
        fila.tipo_comprobante: fila
        for fila in SecuencialDeTienda.objects.filter(tienda=tienda, **filtro)
    }
    if not filas and es_principal(tienda):
        from factec.django.models import TipoComprobante

        for tipo, _nombre in TipoComprobante.choices:
            clave = {**filtro, "tipo_comprobante": tipo}
            legado = _legado(clave)
            if legado is not None:
                filas[tipo] = legado
    return filas


def guardar(tienda: Any, datos: dict[str, Any]) -> None:
    """Guarda el último número usado de un tipo de comprobante."""
    clave = {
        "tipo_comprobante": datos["tipo_comprobante"],
        "estab": datos["estab"],
        "pto_emi": datos["pto_emi"],
        "ambiente": datos["ambiente"],
    }
    if tienda is None:
        from factec.django.models import Secuencial

        Secuencial.objects.update_or_create(
            **clave, defaults={"ultimo": datos["ultimo"]}
        )
        return
    SecuencialDeTienda.objects.update_or_create(
        tienda=tienda, **clave, defaults={"ultimo": datos["ultimo"]}
    )


def siguiente_de_tienda(
    tienda: Any,
    tipo_comprobante: str,
    *,
    estab: str,
    pto_emi: str,
    ambiente: int,
) -> str:
    """Reserva y devuelve el siguiente secuencial de la tienda."""
    clave = {
        "tipo_comprobante": tipo_comprobante,
        "estab": estab,
        "pto_emi": pto_emi,
        "ambiente": int(ambiente),
    }
    with transaction.atomic():
        inicial = 0
        if es_principal(tienda):
            legado = _legado(clave)
            if legado is not None:
                inicial = legado.ultimo or 0
        SecuencialDeTienda.objects.get_or_create(
            tienda=tienda, **clave, defaults={"ultimo": inicial}
        )
        fila = SecuencialDeTienda.objects.select_for_update().get(tienda=tienda, **clave)
        fila.ultimo = F("ultimo") + 1
        fila.save(update_fields=["ultimo", "actualizado"])
        fila.refresh_from_db(fields=["ultimo"])
        return str(fila.ultimo)


def instalar() -> None:
    """Hace que la emisión del SRI use el contador de la tienda activa."""
    global _original
    from factec.django import services

    with _cerrojo:
        actual = services.siguiente_secuencial
        if getattr(actual, "_multitienda", False):
            return
        _original = actual

        def siguiente_secuencial(
            tipo_comprobante: str = "01",
            *,
            estab: Optional[str] = None,
            pto_emi: Optional[str] = None,
            ambiente: Optional[int] = None,
        ) -> str:
            from configuracion.tienda_contexto import tienda_actual
            from factec.django import conf

            tienda = tienda_actual()
            if tienda is None or not getattr(tienda, "pk", None):
                return _original(
                    tipo_comprobante,
                    estab=estab,
                    pto_emi=pto_emi,
                    ambiente=ambiente,
                )
            datos_emisor = conf.emisor()
            return siguiente_de_tienda(
                tienda,
                tipo_comprobante,
                estab=estab or datos_emisor.estab,
                pto_emi=pto_emi or datos_emisor.pto_emi,
                ambiente=int(ambiente if ambiente is not None else conf.ambiente()),
            )

        siguiente_secuencial._multitienda = True  # type: ignore[attr-defined]
        services.siguiente_secuencial = siguiente_secuencial
