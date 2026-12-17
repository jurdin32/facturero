"""Aísla la contabilidad del paquete conta_ec por tienda.

El paquete de contabilidad no conoce las tiendas. Aquí se le instalan sus
enganches: las cuentas, asientos, periodos, compras, empleados y documentos del
SRI que se consultan quedan acotados a la tienda activa, y cada objeto nuevo se
anota como dato de esa tienda en :class:`RecursoDeTienda`.
"""

from __future__ import annotations

from contextlib import contextmanager, nullcontext
from typing import Any, Optional

from django.apps import apps
from django.db.models import Q
from django.db.models.signals import post_delete, post_save

from .models import RecursoDeTienda, Tienda
from .tenencia import (
    asignar,
    filtrar,
    filtrar_clientes,
    filtrar_documento,
    ids_de_tienda,
    olvidar,
    pertenece,
    tiene_tienda,
)

__all__ = ["instalar", "preparar_contabilidad", "tipos_contables"]

#: Cómo se guarda la propiedad de cada modelo de conta_ec.
_MODELOS = (
    ("conta_ec", "Cuenta", "cuenta"),
    ("conta_ec", "PeriodoContable", "periodo_contable"),
    ("conta_ec", "Asiento", "asiento"),
    ("conta_ec", "ConfiguracionContable", "configuracion_contable"),
    ("conta_ec", "Compra", "compra"),
    ("conta_ec", "Empleado", "empleado"),
)

_TIPO_POR_MODELO = {modelo: tipo for _app, modelo, tipo in _MODELOS}

_CODIGOS_SRI = {
    "Factura": "01",
    "LiquidacionCompra": "03",
    "NotaCredito": "04",
    "NotaDebito": "05",
    "GuiaRemision": "06",
    "Retencion": "07",
}


def tipos_contables() -> tuple[str, ...]:
    return tuple(tipo for _app, _modelo, tipo in _MODELOS)


def _tienda_del_contexto() -> Optional[Any]:
    from configuracion.tienda_contexto import tienda_actual

    return tienda_actual()


def _principal_heredada() -> Optional[Tienda]:
    """La tienda principal histórica que usaba la configuración global."""
    try:
        principal = Tienda.principal()
    except Exception:  # noqa: BLE001
        return None
    if principal is None or not getattr(principal, "es_principal", False):
        return None
    if (getattr(principal, "ruc", None) or "").strip():
        return None
    return principal


def _tienda_de_registro(tipo: str, objeto_id: Any) -> Optional[Tienda]:
    if not tipo or not objeto_id:
        return None
    try:
        from facturacion.models import RegistroComprobante

        registro = (
            RegistroComprobante.objects.filter(tipo=str(tipo), objeto_id=objeto_id)
            .select_related("tienda")
            .first()
        )
    except Exception:  # noqa: BLE001
        return None
    return registro.tienda if registro is not None and registro.tienda_id else None


def _tienda_de_configuracion(configuracion: Any) -> Optional[Tienda]:
    if configuracion is None:
        return None
    try:
        from configuracion.models import EmisorDeTienda

        relacion = EmisorDeTienda.de_configuracion(configuracion)
    except Exception:  # noqa: BLE001
        return None
    if relacion is not None:
        return relacion.tienda
    return _principal_heredada()


def _tienda_de_comprobante(comprobante: Any) -> Optional[Tienda]:
    tienda = _tienda_de_registro(
        getattr(comprobante, "tipo_comprobante", ""),
        getattr(comprobante, "object_id", None),
    )
    if tienda is not None:
        return tienda
    return _tienda_de_configuracion(getattr(comprobante, "configuracion", None))


def _codigo_de_documento(documento: Any) -> str:
    codigo = str(getattr(documento, "TIPO_COMPROBANTE", "") or "")
    if codigo:
        return codigo
    return _CODIGOS_SRI.get(type(documento).__name__, "")


def _tienda_de_documento(documento: Any) -> Optional[Tienda]:
    tienda = _tienda_de_registro(
        _codigo_de_documento(documento), getattr(documento, "pk", None)
    )
    if tienda is not None:
        return tienda
    comprobante = getattr(documento, "comprobante", None)
    if comprobante is not None:
        return _tienda_de_comprobante(comprobante)
    return _principal_heredada()


def _tienda_de_recurso(tipo: str, objeto: Any) -> Optional[Tienda]:
    if objeto is None or not getattr(objeto, "pk", None):
        return None
    try:
        relacion = (
            RecursoDeTienda.objects.filter(tipo=tipo, objeto_id=objeto.pk)
            .select_related("tienda")
            .first()
        )
    except Exception:  # noqa: BLE001
        return None
    return relacion.tienda if relacion is not None else None


def _tienda_de_compra(compra: Any) -> Optional[Tienda]:
    tienda = _tienda_de_recurso("compra", compra)
    if tienda is not None:
        return tienda
    retencion = getattr(compra, "retencion", None)
    if retencion is not None:
        tienda = _tienda_de_documento(retencion)
        if tienda is not None:
            return tienda
    proveedor = getattr(compra, "proveedor", None)
    if proveedor is not None:
        tienda = _tienda_de_recurso("cliente", proveedor)
        if tienda is not None:
            return tienda
    return _principal_heredada()


def _tienda_de_objeto(objeto: Any, tipo: str) -> Optional[Tienda]:
    if objeto is None:
        return None
    if tipo == "comprobante":
        return _tienda_de_comprobante(objeto)
    if tipo == "compra":
        return _tienda_de_compra(objeto)
    if tipo == "retencion":
        tienda = _tienda_de_registro("07", getattr(objeto, "pk", None))
        if tienda is not None:
            return tienda
        comprobante = getattr(objeto, "comprobante", None)
        if comprobante is not None:
            return _tienda_de_comprobante(comprobante)
        return _principal_heredada()
    if tipo in {"factura", "nota_credito", "nota_debito", "liquidacion"}:
        return _tienda_de_documento(objeto)
    modelo = type(objeto).__name__
    tipo_recurso = _TIPO_POR_MODELO.get(modelo)
    if tipo_recurso:
        return _tienda_de_recurso(tipo_recurso, objeto)
    return None


@contextmanager
def _en_tienda(tienda: Optional[Any]):
    from configuracion.tienda_contexto import fijar_tienda, soltar_tienda

    token = fijar_tienda(tienda)
    try:
        from factec.django import conf

        conf.limpiar_cache()
    except Exception:  # noqa: BLE001
        pass
    try:
        yield
    finally:
        soltar_tienda(token)
        try:
            from factec.django import conf

            conf.limpiar_cache()
        except Exception:  # noqa: BLE001
            pass


def _pertenece(objeto: Any, modelo: Any = None) -> bool:
    tienda = _tienda_del_contexto()
    if tienda is None or objeto is None:
        return True
    nombre = getattr(modelo or type(objeto), "__name__", "")
    if nombre == "Cliente":
        tipo = "cliente"
    else:
        tipo = _TIPO_POR_MODELO.get(nombre)
    if not tipo:
        return True
    return pertenece(objeto, tipo, tienda)


def _contexto_de(objeto: Any, tipo: str = "") -> Any:
    actual = _tienda_del_contexto()
    if actual is not None:
        return _en_tienda(actual)
    tienda = _tienda_de_objeto(objeto, tipo)
    if tienda is None:
        return nullcontext()
    return _en_tienda(tienda)


def _filtrar_consulta(consulta: Any, modelo: Any) -> Any:
    tienda = _tienda_del_contexto()
    if tienda is None:
        return consulta
    nombre = getattr(modelo, "__name__", "")
    if nombre == "LineaAsiento":
        if tiene_tienda(tienda):
            ids = ids_de_tienda("asiento", tienda)
            return consulta.filter(asiento_id__in=ids)
        con_dueño = RecursoDeTienda.objects.filter(tipo="asiento").values_list(
            "objeto_id", flat=True
        )
        return consulta.exclude(asiento_id__in=con_dueño)
    tipo = _TIPO_POR_MODELO.get(nombre)
    if not tipo:
        return consulta
    return filtrar(consulta, tipo, tienda)


def _filtrar_clientes(consulta: Any) -> Any:
    tienda = _tienda_del_contexto()
    if tienda is None:
        return consulta
    return filtrar_clientes(consulta, tienda)


def _filtrar_documentos(consulta: Any) -> Any:
    tienda = _tienda_del_contexto()
    if tienda is None:
        return consulta
    modelo = getattr(consulta, "model", None)
    nombre = getattr(modelo, "__name__", "")
    tipo = _CODIGOS_SRI.get(nombre)
    if not tipo:
        tipo = str(getattr(modelo, "TIPO_COMPROBANTE", "") or "")
    if not tipo:
        return consulta
    return filtrar_documento(consulta, tipo, tienda)


def _filtrar_comprobantes(consulta: Any) -> Any:
    tienda = _tienda_del_contexto()
    if tienda is None:
        return consulta
    from factec.django.models import ConfiguracionEmisor

    from facturacion.models import RegistroComprobante

    condicion = Q()
    registros = RegistroComprobante.objects.all()
    configuraciones = ConfiguracionEmisor.objects.filter(
        tienda_asociada__isnull=False
    )
    if tiene_tienda(tienda):
        registros = registros.filter(tienda=tienda)
        configuraciones = configuraciones.filter(tienda_asociada__tienda=tienda)
    else:
        registros = registros.filter(tienda__isnull=False)

    hay = False
    for tipo, objeto_id in registros.values_list("tipo", "objeto_id"):
        condicion |= Q(tipo_comprobante=tipo, object_id=objeto_id)
        hay = True
    for configuracion_id in configuraciones.values_list("pk", flat=True):
        condicion |= Q(configuracion_id=configuracion_id)
        hay = True

    if tiene_tienda(tienda):
        return consulta.filter(condicion) if hay else consulta.none()
    return consulta.exclude(condicion) if hay else consulta


def _conectar_signales() -> None:
    def asignar_al_guardar(tipo: str):
        def manejador(sender, instance, **kwargs):
            tienda = _tienda_del_contexto()
            if tienda is not None and tiene_tienda(tienda):
                asignar(instance, tipo, tienda)

        return manejador

    def olvidar_al_borrar(tipo: str):
        def manejador(sender, instance, **kwargs):
            olvidar(tipo, getattr(instance, "pk", None))

        return manejador

    for app_label, nombre_modelo, tipo in _MODELOS:
        try:
            modelo = apps.get_model(app_label, nombre_modelo)
        except LookupError:
            continue
        if modelo is None:
            continue
        post_save.connect(
            asignar_al_guardar(tipo),
            sender=modelo,
            weak=False,
            dispatch_uid=f"multitienda-contabilidad-asignar-{tipo}",
        )
        post_delete.connect(
            olvidar_al_borrar(tipo),
            sender=modelo,
            weak=False,
            dispatch_uid=f"multitienda-contabilidad-olvidar-{tipo}",
        )


_instalada = False


def instalar() -> None:
    global _instalada
    if _instalada:
        return
    try:
        from conta_ec.django import tenencia
    except Exception:  # noqa: BLE001
        return
    tenencia.configurar(
        filtrar_consulta=_filtrar_consulta,
        filtrar_documentos=_filtrar_documentos,
        filtrar_comprobantes=_filtrar_comprobantes,
        filtrar_clientes=_filtrar_clientes,
        contexto_de=_contexto_de,
        tienda_de=_tienda_de_objeto,
        pertenece=_pertenece,
    )
    _conectar_signales()
    from .secuenciales import instalar as instalar_secuenciales

    instalar_secuenciales()
    _instalada = True


def preparar_contabilidad(tienda: Any) -> None:
    """Deja a una tienda nueva con su plan de cuentas y su configuración contable."""
    if tienda is None:
        return
    try:
        from conta_ec.django.plan import sembrar
    except Exception:  # noqa: BLE001
        return
    with _en_tienda(tienda):
        sembrar()
