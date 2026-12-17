"""Qué datos pertenecen a cada tienda.

Los paquetes de facturación y contabilidad guardan catálogos y comprobantes sin
columna de tienda. :class:`multitienda.models.RecursoDeTienda` lleva esa propiedad
y aquí están las ayudas para consultar y asignar. Un usuario de tienda solo ve lo
suyo; el superadministrador de la plataforma no se mezcla con los datos de las
tiendas: ve solo lo global y gobierna las tiendas desde su panel.
"""

from __future__ import annotations

from typing import Any, Optional

from django.db.models import QuerySet

from .models import MiembroTienda, RecursoDeTienda, Tienda

__all__ = [
    "TIENDA_NINGUNA",
    "asignar",
    "asignar_id",
    "filtrar",
    "filtrar_clientes",
    "filtrar_documento",
    "filtrar_productos",
    "olvidar",
    "pertenece",
    "producto_de_tienda",
    "productos_de_tienda",
    "tienda_de_trabajo",
    "tiene_tienda",
    "usuarios_con_tienda",
    "usuarios_de_tienda",
]


class _TiendaNinguna:
    """Marca para el superadministrador sin tienda: solo ve lo que no es de nadie."""

    def __bool__(self) -> bool:
        return False


#: El superadministrador de la plataforma no opera la tienda de otro: lo global es suyo.
TIENDA_NINGUNA = _TiendaNinguna()


def tiene_tienda(tienda: Any) -> bool:
    """¿Es una tienda de verdad, no el control global ni el «sin tienda»?"""
    return tienda is not None and tienda is not TIENDA_NINGUNA


def tienda_de_trabajo(request: Any) -> Optional[Tienda]:
    """La tienda del usuario que hace la petición.

    Un usuario de tienda ve la suya; el superadministrador sin tienda no se mezcla
    con los datos de las tiendas (ve solo lo global); un usuario sin tienda de los
    de antes sigue con la mirada abierta para no romper el modo de pruebas.
    """
    usuario = getattr(request, "user", None)
    if usuario is None or not getattr(usuario, "is_authenticated", False):
        return None
    from .servicios import puede_controlar, tienda_de_usuario

    tienda = tienda_de_usuario(usuario)
    if tienda is not None:
        return tienda
    if puede_controlar(usuario):
        return TIENDA_NINGUNA
    return None


def ids_de_tienda(tipo: str, tienda: Optional[Tienda]) -> Any:
    if tienda is None or tienda is TIENDA_NINGUNA:
        return []
    return RecursoDeTienda.objects.filter(tipo=tipo, tienda=tienda).values_list(
        "objeto_id", flat=True
    )


def filtrar(consulta: QuerySet, tipo: str, tienda: Optional[Tienda]) -> QuerySet:
    """Deja en la consulta solo los datos que pertenecen a la tienda."""
    if tienda is None:
        return consulta
    if tienda is TIENDA_NINGUNA:
        con_dueño = RecursoDeTienda.objects.filter(tipo=tipo).values_list(
            "objeto_id", flat=True
        )
        return consulta.exclude(pk__in=con_dueño)
    return consulta.filter(pk__in=ids_de_tienda(tipo, tienda))


def asignar_id(tipo: str, objeto_id: Any, tienda: Optional[Tienda]) -> None:
    if not tiene_tienda(tienda) or not objeto_id:
        return
    RecursoDeTienda.objects.get_or_create(
        tipo=tipo, objeto_id=objeto_id, defaults={"tienda": tienda}
    )


def asignar(objeto: Any, tipo: str, tienda: Optional[Tienda]) -> None:
    if objeto is None or not tiene_tienda(tienda) or not getattr(objeto, "pk", None):
        return
    asignar_id(tipo, objeto.pk, tienda)


def olvidar(tipo: str, objeto_id: Any) -> None:
    """Quita la propiedad de un dato cuando el objeto se elimina."""
    if objeto_id:
        RecursoDeTienda.objects.filter(tipo=tipo, objeto_id=objeto_id).delete()


def pertenece(objeto: Any, tipo: str, tienda: Optional[Tienda]) -> bool:
    if tienda is None:
        return True
    if objeto is None or not getattr(objeto, "pk", None):
        return False
    if tienda is TIENDA_NINGUNA:
        return not RecursoDeTienda.objects.filter(
            tipo=tipo, objeto_id=objeto.pk
        ).exists()
    return RecursoDeTienda.objects.filter(
        tipo=tipo, objeto_id=objeto.pk, tienda=tienda
    ).exists()


def productos_de_tienda(tienda: Optional[Tienda]) -> Any:
    """Los ids de los productos de una tienda (extensión de tienda o registro)."""
    if not tiene_tienda(tienda):
        return None
    from tienda.models import ProductoTienda

    por_extension = ProductoTienda.objects.filter(tienda=tienda).values_list(
        "pk", flat=True
    )
    por_registro = ids_de_tienda("producto", tienda)
    return set(por_extension) | set(por_registro)


def filtrar_productos(consulta: QuerySet, tienda: Optional[Tienda]) -> QuerySet:
    if tienda is None:
        return consulta
    if tienda is TIENDA_NINGUNA:
        from tienda.models import ProductoTienda

        con_dueño = set(ProductoTienda.objects.values_list("pk", flat=True)) | set(
            RecursoDeTienda.objects.filter(tipo="producto").values_list(
                "objeto_id", flat=True
            )
        )
        return consulta.exclude(pk__in=con_dueño)
    return consulta.filter(pk__in=productos_de_tienda(tienda))


def producto_de_tienda(producto: Any, tienda: Optional[Tienda]) -> bool:
    if tienda is None:
        return True
    if producto is None or not getattr(producto, "pk", None):
        return False
    if tienda is TIENDA_NINGUNA:
        from tienda.models import ProductoTienda

        if ProductoTienda.objects.filter(pk=producto.pk).exists():
            return False
        return not RecursoDeTienda.objects.filter(
            tipo="producto", objeto_id=producto.pk
        ).exists()
    return producto.pk in productos_de_tienda(tienda)


def filtrar_clientes(consulta: QuerySet, tienda: Optional[Tienda]) -> QuerySet:
    """Los clientes y proveedores de una tienda (comparten la ficha base)."""
    return filtrar(consulta, "cliente", tienda)


def filtrar_documento(consulta: QuerySet, tipo: str, tienda: Optional[Tienda]) -> QuerySet:
    """Deja los comprobantes fiscales de la tienda.

    Se reconoce por el registro de auditoría (que guarda la tienda) y también por
    la configuración del emisor del comprobante, para no perder los emitidos
    automáticamente desde el worker antes de que exista el registro.
    """
    if tienda is None:
        return consulta
    from django.db.models import Q

    from facturacion.models import RegistroComprobante

    registros = RegistroComprobante.objects.filter(tipo=str(tipo))
    if tienda is TIENDA_NINGUNA:
        condicion = Q(
            pk__in=registros.filter(tienda__isnull=False).values_list("objeto_id", flat=True)
        ) | Q(comprobante__configuracion__tienda_asociada__isnull=False)
        return consulta.exclude(condicion)
    return consulta.filter(
        Q(pk__in=registros.filter(tienda=tienda).values_list("objeto_id", flat=True))
        | Q(comprobante__configuracion__tienda_asociada__tienda=tienda)
    )


def usuarios_de_tienda(tienda: Optional[Tienda]) -> list[int]:
    """Ids de las personas que trabajan en la tienda (administrador y miembros)."""
    if not tiene_tienda(tienda):
        return []
    ids = set(
        MiembroTienda.objects.filter(tienda=tienda, activo=True).values_list(
            "usuario_id", flat=True
        )
    )
    if tienda.administrador_id:
        ids.add(tienda.administrador_id)
    return list(ids)


def usuarios_con_tienda() -> list[int]:
    """Ids de todas las personas que pertenecen a alguna tienda."""
    ids = set(
        MiembroTienda.objects.filter(activo=True).values_list("usuario_id", flat=True)
    )
    ids.update(
        Tienda.objects.exclude(administrador_id=None).values_list(
            "administrador_id", flat=True
        )
    )
    return list(ids)
