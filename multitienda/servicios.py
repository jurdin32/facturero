"""Reglas de las tiendas y del control monetario.

Aquí vive lo que comparten las vistas, los ganchos de venta y las plantillas:
qué tienda tiene un usuario, cuál es su porcentaje de ganancia y cómo se registra
una venta concretada para que el panel de control la vea.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from personalize_options import ajustes

from .models import MiembroTienda, MovimientoMonetario, Tienda

__all__ = [
    "calcular_ganancia",
    "crear_administrador_de_tienda",
    "es_administrador_de_tienda",
    "porcentaje_de",
    "porcentaje_global",
    "puede_controlar",
    "registrar_movimiento",
    "registrar_venta",
    "registrar_venta_de_factura",
    "registrar_venta_de_pedido",
    "registrar_anulacion_de_pedido",
    "reputacion_de_tienda",
    "rol_administrador_de_tienda",
    "rol_operativo",
    "tienda_de_usuario",
]

AJUSTE_PORCENTAJE = "multitienda_porcentaje_ganancia"


def _decimal(valor: Any, por_defecto: Decimal = Decimal("0")) -> Decimal:
    try:
        texto = str(valor).strip().replace("%", "").replace(",", ".")
        return Decimal(texto)
    except (InvalidOperation, TypeError, ValueError):
        return por_defecto


def porcentaje_global() -> Decimal:
    """El porcentaje general de ganancia, guardado en los ajustes."""
    valor = _decimal(ajustes.texto(AJUSTE_PORCENTAJE, "10"), Decimal("10"))
    return min(max(valor, Decimal("0")), Decimal("100"))


def porcentaje_de(tienda: Optional[Tienda]) -> Decimal:
    """El porcentaje de una tienda o, si no tiene propio, el general."""
    if tienda is not None and tienda.porcentaje_ganancia is not None:
        return tienda.porcentaje_ganancia
    return porcentaje_global()


def calcular_ganancia(monto: Any, porcentaje: Any) -> Decimal:
    base = _decimal(monto)
    tasa = _decimal(porcentaje)
    return (base * tasa / Decimal("100")).quantize(Decimal("0.01"))


def puede_controlar(usuario: Any) -> bool:
    """¿Ve el panel de control de toda la plataforma?"""
    if not getattr(usuario, "is_authenticated", False):
        return False
    if getattr(usuario, "is_superuser", False):
        return True
    try:
        from personalize_options.permisos import de

        return de(usuario).puede_leer("control_monetario")
    except Exception:  # noqa: BLE001
        return False


def tienda_de_usuario(usuario: Any) -> Optional[Tienda]:
    """La tienda en la que trabaja el usuario (la que administra, si es su caso)."""
    if not getattr(usuario, "is_authenticated", False):
        return None
    administrada = Tienda.objects.filter(administrador=usuario, activa=True).first()
    if administrada is not None:
        return administrada
    miembro = (
        MiembroTienda.objects.filter(usuario=usuario, activo=True, tienda__activa=True)
        .select_related("tienda")
        .order_by("tienda__nombre")
        .first()
    )
    return miembro.tienda if miembro is not None else None


def es_administrador_de_tienda(usuario: Any, tienda: Optional[Tienda] = None) -> bool:
    if not getattr(usuario, "is_authenticated", False):
        return False
    actual = tienda or tienda_de_usuario(usuario)
    if actual is None:
        return False
    if actual.administrador_id == getattr(usuario, "pk", None):
        return True
    return MiembroTienda.objects.filter(
        tienda=actual,
        usuario=usuario,
        activo=True,
        rol=MiembroTienda.Rol.ADMINISTRADOR,
    ).exists()


def _movimiento_unico(tienda: Tienda, tipo: str, referencia_tipo: str, referencia_id: int) -> Optional[MovimientoMonetario]:
    return MovimientoMonetario.objects.filter(
        tienda=tienda,
        tipo=tipo,
        referencia_tipo=referencia_tipo,
        referencia_id=referencia_id,
    ).first()


def registrar_venta(
    *,
    tienda: Optional[Tienda],
    monto: Any,
    descripcion: str = "",
    referencia_tipo: str = "",
    referencia_id: Optional[int] = None,
    numero_referencia: str = "",
    usuario: Any = None,
    fecha: Optional[date] = None,
    tipo: str = MovimientoMonetario.Tipo.VENTA,
) -> Optional[MovimientoMonetario]:
    """Registra una venta concretada con la ganancia calculada al momento.

    Es idempotente por referencia: si la venta ya se había registrado (por ejemplo,
    al reintentar un envío), se devuelve el mismo movimiento y no se duplica.
    """
    tienda = tienda or Tienda.principal()
    if tienda is None:
        return None
    monto_decimal = _decimal(monto)
    if referencia_id is not None and referencia_tipo:
        existente = _movimiento_unico(tienda, tipo, referencia_tipo, referencia_id)
        if existente is not None:
            return existente

    porcentaje = porcentaje_de(tienda)
    ganancia = calcular_ganancia(monto_decimal, porcentaje)
    if tipo == MovimientoMonetario.Tipo.NOTA_CREDITO:
        ganancia = -ganancia

    return MovimientoMonetario.objects.create(
        tienda=tienda,
        tipo=tipo,
        monto=monto_decimal,
        porcentaje_ganancia=porcentaje,
        ganancia=ganancia,
        descripcion=descripcion[:255],
        fecha=fecha or timezone.localdate(),
        referencia_tipo=referencia_tipo[:20],
        referencia_id=referencia_id,
        numero_referencia=numero_referencia[:60],
        creado_por=usuario if getattr(usuario, "pk", None) else None,
    )


def registrar_venta_de_pedido(pedido: Any, usuario: Any = None) -> Optional[MovimientoMonetario]:
    """La venta de un pedido de la tienda, cuando queda confirmado."""
    tienda = getattr(pedido, "tienda", None) or tienda_de_usuario(usuario) or Tienda.principal()
    return registrar_venta(
        tienda=tienda,
        monto=pedido.total,
        descripcion=f"Pedido {pedido.numero}",
        referencia_tipo="pedido",
        referencia_id=pedido.pk,
        numero_referencia=pedido.numero,
        usuario=usuario,
    )


def registrar_anulacion_de_pedido(pedido: Any, usuario: Any = None) -> Optional[MovimientoMonetario]:
    """Revierte la ganancia de un pedido anulado antes de facturarse."""
    tienda = getattr(pedido, "tienda", None) or tienda_de_usuario(usuario) or Tienda.principal()
    return registrar_venta(
        tienda=tienda,
        monto=pedido.total,
        descripcion=f"Anulación del pedido {pedido.numero}",
        referencia_tipo="pedido_anulado",
        referencia_id=pedido.pk,
        numero_referencia=pedido.numero,
        usuario=usuario,
        tipo=MovimientoMonetario.Tipo.NOTA_CREDITO,
    )


def registrar_venta_de_factura(factura: Any, usuario: Any = None) -> Optional[MovimientoMonetario]:
    """La venta de una factura autorizada por el SRI.

    Si la factura salió de un pedido, la venta ya se registró al confirmar el
    pedido: se devuelve el movimiento del pedido para no contar dos veces lo mismo.
    """
    pedido = None
    try:
        pedido = factura.pedido_de_tienda
    except Exception:  # noqa: BLE001 - la relación es opcional
        pedido = None
    if pedido is not None:
        existente = _movimiento_unico(
            getattr(pedido, "tienda", None) or Tienda.principal(),
            MovimientoMonetario.Tipo.VENTA,
            "pedido",
            pedido.pk,
        )
        if existente is not None:
            return existente
        return registrar_venta_de_pedido(pedido, usuario)

    tienda = tienda_de_usuario(usuario) or Tienda.principal()
    comprobante = getattr(factura, "comprobante", None)
    numero = getattr(comprobante, "numero_comprobante", "") if comprobante is not None else ""
    return registrar_venta(
        tienda=tienda,
        monto=getattr(factura, "total", 0),
        descripcion=numero or f"Factura {factura.pk}",
        referencia_tipo="factura",
        referencia_id=factura.pk,
        numero_referencia=numero or "",
        usuario=usuario,
    )


def registrar_movimiento(
    *,
    tienda: Tienda,
    tipo: str,
    monto: Any,
    descripcion: str = "",
    fecha: Optional[date] = None,
    usuario: Any = None,
    porcentaje: Optional[Any] = None,
    referencia_tipo: str = "manual",
    referencia_id: Optional[int] = None,
    numero_referencia: str = "",
) -> MovimientoMonetario:
    """Un ingreso, egreso o ajuste cargado a mano para una tienda."""
    tasa = _decimal(porcentaje) if porcentaje not in (None, "") else porcentaje_de(tienda)
    monto_decimal = _decimal(monto)
    ganancia = Decimal("0")
    if tipo in (MovimientoMonetario.Tipo.VENTA, MovimientoMonetario.Tipo.INGRESO):
        ganancia = calcular_ganancia(monto_decimal, tasa)
    elif tipo == MovimientoMonetario.Tipo.NOTA_CREDITO:
        ganancia = -calcular_ganancia(monto_decimal, tasa)
    return MovimientoMonetario.objects.create(
        tienda=tienda,
        tipo=tipo,
        monto=monto_decimal,
        porcentaje_ganancia=tasa,
        ganancia=ganancia,
        descripcion=descripcion[:255],
        fecha=fecha or timezone.localdate(),
        referencia_tipo=referencia_tipo[:20],
        referencia_id=referencia_id,
        numero_referencia=numero_referencia[:60],
        creado_por=usuario if getattr(usuario, "pk", None) else None,
    )


def crear_administrador_de_tienda(
    *,
    tienda: Tienda,
    username: str,
    email: str = "",
    first_name: str = "",
    last_name: str = "",
    password: Optional[str] = None,
    rol: Optional[Any] = None,
) -> Any:
    """Crea el usuario administrador de una tienda y lo deja como miembro activo."""
    Persona = get_user_model()
    usuario = Persona.objects.create_user(
        username=username,
        email=email,
        password=password,
        first_name=first_name,
        last_name=last_name,
        is_active=True,
    )
    MiembroTienda.objects.update_or_create(
        tienda=tienda,
        usuario=usuario,
        defaults={"rol": MiembroTienda.Rol.ADMINISTRADOR, "activo": True},
    )
    tienda.administrador = usuario
    tienda.save(update_fields=["administrador", "actualizada"])
    if rol is not None:
        try:
            usuario.roles.add(rol)
        except Exception:  # noqa: BLE001
            pass
    return usuario


def reputacion_de_tienda(tienda: Optional[Tienda]) -> dict:
    """Calcula la reputación de una tienda con sus reseñas aprobadas.

    El puntaje va de 0 a 100: el 70 % es la calificación media sobre 5 estrellas y
    el 30 % restante es la confianza que da el volumen de reseñas (a partir de 20
    se completa). Así una tienda nueva no sale «excelente» con una sola opinión.
    """
    from django.db.models import Avg, Q

    from tienda.models import Resena

    vacio = {
        "promedio": 0.0,
        "total_resenas": 0,
        "puntaje": 0,
        "nivel": "Nuevo",
        "descripcion": "Todavía no hay reseñas aprobadas.",
        "distribucion": [
            {"estrellas": nota, "cuantas": 0, "porcentaje": 0} for nota in range(5, 0, -1)
        ],
        "visible": False,
        "estrellas": 0,
    }
    if tienda is None:
        return vacio
    consulta = Resena.objects.filter(aprobada=True)
    if tienda.es_principal:
        consulta = consulta.filter(
            Q(producto__tienda=tienda) | Q(producto__tienda__isnull=True)
        )
    else:
        consulta = consulta.filter(producto__tienda=tienda)
    total = consulta.count()
    promedio = consulta.aggregate(promedio=Avg("calificacion"))["promedio"]
    promedio = round(float(promedio), 1) if promedio is not None else 0.0
    distribucion = []
    for nota in range(5, 0, -1):
        cuantas = consulta.filter(calificacion=nota).count()
        distribucion.append(
            {
                "estrellas": nota,
                "cuantas": cuantas,
                "porcentaje": round(cuantas * 100 / total) if total else 0,
            }
        )
    puntaje = round((promedio / 5 * 70) + (min(total / 20, 1) * 30)) if total else 0
    if total == 0:
        nivel = "Nuevo"
        descripcion = "Todavía no hay reseñas aprobadas."
    elif promedio >= 4.5 and total >= 5:
        nivel = "Excelente"
        descripcion = "Los clientes recomiendan esta tienda."
    elif promedio >= 4:
        nivel = "Muy buena"
        descripcion = "Los clientes quedan satisfechos."
    elif promedio >= 3:
        nivel = "Buena"
        descripcion = "La tienda cumple, con margen de mejora."
    elif promedio >= 2:
        nivel = "Regular"
        descripcion = "Hay oportunidades claras de mejora."
    else:
        nivel = "Baja"
        descripcion = "Los clientes reportan una mala experiencia."

    try:
        mostrarse = ajustes.booleano("reputacion_mostrar_en_vitrina", True)
        minimo = ajustes.entero("reputacion_minimo_resenas", 1)
    except Exception:  # noqa: BLE001
        mostrarse, minimo = True, 1
    visible = bool(mostrarse) and (total >= max(minimo, 0))
    return {
        "promedio": promedio,
        "total_resenas": total,
        "puntaje": puntaje,
        "nivel": nivel,
        "descripcion": descripcion,
        "distribucion": distribucion,
        "visible": visible,
        "estrellas": round(promedio * 2) / 2,
    }


def _crear_rol_con_permisos(nombre: str, descripcion: str, escribir: set[str], leer: set[str]):
    """Crea un rol de permisos con lo que necesita una tienda, si aún no existe."""
    from personalize_options.models import Opcion, Permiso, Rol

    rol, creado = Rol.objects.get_or_create(
        nombre=nombre, defaults={"descripcion": descripcion, "activo": True}
    )
    if creado or not rol.permisos.exists():
        for opcion in Opcion.objects.all():
            nivel = ""
            if opcion.clave in escribir:
                nivel = "escritura"
            elif opcion.clave in leer or opcion.clave.startswith("reporte_"):
                nivel = "lectura"
            if nivel:
                Permiso.objects.update_or_create(
                    rol=rol, opcion=opcion.clave, defaults={"nivel": nivel}
                )
    return rol


_ESCRIBIR_TIENDA = {
    "tablero",
    "caja",
    "facturar",
    "facturas",
    "notas_credito",
    "notas_debito",
    "liquidaciones_compra",
    "guias_remision",
    "retenciones",
    "clientes",
    "productos",
    "inventario",
    "vehiculos",
    "conductores",
    "categorias_tienda",
    "pedidos",
    "preguntas_tienda",
    "resenas_tienda",
    "mi_tienda",
    "usuarios_tienda",
}
_LEER_TIENDA = {
    "movimientos_tienda",
    "reportes",
    "manual",
    "contabilidad",
    "plan_cuentas",
    "asientos",
    "libro_diario",
    "libro_mayor",
    "balance_comprobacion",
    "estados_financieros",
    "cierre_contable",
    "estado_inicial",
    "compras",
    "anexos_sri",
    "empleados",
    "configuracion_contable",
}


def rol_administrador_de_tienda():
    """El rol con el que opera el administrador de una tienda."""
    return _crear_rol_con_permisos(
        "Administrador de tienda",
        "Opera la tienda y crea sus propios usuarios.",
        _ESCRIBIR_TIENDA,
        _LEER_TIENDA,
    )


def rol_operativo(rol_tienda: Optional[str] = None):
    """El rol de permisos de un usuario recién creado en una tienda."""
    if rol_tienda == "administrador":
        return rol_administrador_de_tienda()
    return _crear_rol_con_permisos(
        "Facturador",
        "Factura, cobra y atiende la tienda.",
        _ESCRIBIR_TIENDA,
        _LEER_TIENDA,
    )
