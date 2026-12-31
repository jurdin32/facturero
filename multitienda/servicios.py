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

from .models import (
    InvitacionTienda,
    MiembroTienda,
    MovimientoMonetario,
    Tienda,
    normalizar_ruc,
    validar_ruc,
)

__all__ = [
    "calcular_ganancia",
    "asignar_rol_de_tienda",
    "crear_administrador_de_tienda",
    "clonar_rol_para_tienda",
    "crear_rol_de_tienda",
    "es_administrador_de_tienda",
    "es_superadmin_global",
    "etiqueta_de_rol",
    "guardar_rol_de_tienda",
    "opciones_para_roles_de_tienda",
    "roles_de_tienda",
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
    "generar_invitacion",
    "registrar_tienda_desde_invitacion",
    "revocar_invitacion",
    "verificar_ruc_en_sri",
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
    """¿Ve el panel de control de toda la plataforma?

    Es exclusivo del superadministrador: el administrador de una tienda tiene
    control de su negocio, pero no de las métricas ni de las ventas de la
    plataforma.
    """
    return bool(
        getattr(usuario, "is_authenticated", False)
        and getattr(usuario, "is_superuser", False)
    )


def es_superadmin_global(usuario: Any) -> bool:
    """El superadministrador que no es un comercio: solo gestiona la plataforma."""
    return bool(
        getattr(usuario, "is_authenticated", False)
        and getattr(usuario, "is_superuser", False)
        and tienda_de_usuario(usuario) is None
    )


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
            asignar_rol_de_tienda(tienda, usuario, rol)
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
        "mostrar": False,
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
        "mostrar": bool(mostrarse),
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
    """Crea o actualiza un rol de permisos con lo que necesita una tienda."""
    from personalize_options.models import Opcion, Permiso, Rol

    rol, _ = Rol.objects.get_or_create(
        nombre=nombre, defaults={"descripcion": descripcion, "activo": True}
    )
    if not rol.descripcion:
        rol.descripcion = descripcion
    rol.activo = True
    rol.save(update_fields=["descripcion", "activo"])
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
        else:
            Permiso.objects.filter(rol=rol, opcion=opcion.clave).delete()
    return rol


#: Lo que no se le da al administrador de una tienda: el monitoreo de la
#: plataforma, la creación de tiendas y la seguridad global del sistema.
_SOLO_PLATAFORMA = {
    "control_monetario",
    "tiendas",
    "enlaces_registro",
    "categorias_tienda",
    "roles",
    "usuarios",
    "opciones",
    "ordenar_menu",
    "ajustes",
}


def _permisos_de_tienda() -> tuple[set[str], set[str]]:
    from personalize_options.models import Opcion

    escribir: set[str] = set()
    leer: set[str] = set()
    for clave, grupo in Opcion.objects.values_list("clave", "grupo"):
        if clave in _SOLO_PLATAFORMA or grupo == "Plataforma":
            continue
        if grupo in ("Reportes", "Ayuda") or clave in ("reportes", "manual"):
            leer.add(clave)
        else:
            escribir.add(clave)
    return escribir, leer


# ------------------------------------------------------- roles de cada tienda


def opciones_para_roles_de_tienda():
    """Las opciones que un rol de tienda puede tener: todo menos la plataforma."""
    from personalize_options import opciones as registro

    return [
        opcion
        for opcion in registro.todas(solo_activas=True)
        if opcion.clave not in _SOLO_PLATAFORMA
        and (opcion.grupo or "") != "Plataforma"
    ]


def roles_de_tienda(tienda: Optional[Tienda]) -> Any:
    """Los roles de permisos que pertenecen a una tienda."""
    from personalize_options.models import Rol

    if tienda is None:
        return Rol.objects.none()
    return (
        Rol.objects.filter(de_tienda__tienda=tienda)
        .select_related("de_tienda")
        .order_by("de_tienda__nombre")
    )


def etiqueta_de_rol(rol: Any) -> str:
    """El nombre que ve la tienda del rol (o el del paquete, si es global)."""
    if rol is None:
        return ""
    try:
        return rol.de_tienda.nombre
    except Exception:  # noqa: BLE001 - un rol global no tiene ficha de tienda
        return rol.nombre


def _nombre_interno_unico(tienda: Tienda, nombre: str) -> str:
    """Nombre único para el rol del paquete, con la tienda para no chocar."""
    from personalize_options.models import Rol

    base = f"{nombre} · {tienda.nombre}"[:80].strip()
    candidato = base
    numero = 2
    while Rol.objects.filter(nombre__iexact=candidato).exists():
        sufijo = f" ({numero})"
        candidato = (base[: 80 - len(sufijo)] + sufijo).strip()
        numero += 1
    return candidato


def crear_rol_de_tienda(
    tienda: Tienda, nombre: str, descripcion: str = "", activo: bool = True
) -> Any:
    """Crea un rol de permisos que pertenece a la tienda."""
    from django.core.exceptions import ValidationError
    from personalize_options.models import Rol

    from .models import RolTienda

    nombre = (nombre or "").strip()
    if not nombre:
        raise ValidationError("Escriba el nombre del rol.")
    if len(nombre) > 80:
        raise ValidationError("El nombre del rol no puede pasar de 80 caracteres.")
    if RolTienda.objects.filter(tienda=tienda, nombre__iexact=nombre).exists():
        raise ValidationError("Ya hay un rol con ese nombre en esta tienda.")
    rol = Rol.objects.create(
        nombre=_nombre_interno_unico(tienda, nombre),
        descripcion=(descripcion or "")[:200],
        activo=bool(activo),
    )
    return RolTienda.objects.create(tienda=tienda, rol=rol, nombre=nombre)


def guardar_rol_de_tienda(
    rol_tienda: Any, nombre: str, descripcion: str = "", activo: bool = True
) -> Any:
    """Cambia el nombre visible y los datos del rol de una tienda."""
    from django.core.exceptions import ValidationError

    from .models import RolTienda

    nombre = (nombre or "").strip()
    if not nombre:
        raise ValidationError("Escriba el nombre del rol.")
    if len(nombre) > 80:
        raise ValidationError("El nombre del rol no puede pasar de 80 caracteres.")
    repetido = RolTienda.objects.filter(
        tienda_id=rol_tienda.tienda_id, nombre__iexact=nombre
    ).exclude(pk=rol_tienda.pk)
    if repetido.exists():
        raise ValidationError("Ya hay un rol con ese nombre en esta tienda.")
    rol_tienda.nombre = nombre
    rol_tienda.save(update_fields=["nombre", "actualizado"])
    rol_tienda.rol.descripcion = (descripcion or "")[:200]
    rol_tienda.rol.activo = bool(activo)
    rol_tienda.rol.save(update_fields=["descripcion", "activo", "actualizado"])
    return rol_tienda


def clonar_rol_para_tienda(
    tienda: Tienda, rol_origen: Any, nombre: Optional[str] = None
) -> Any:
    """Crea (o devuelve) en la tienda un rol con los permisos de una plantilla."""
    from personalize_options.models import Permiso, Rol

    from .models import RolTienda

    visible = (nombre or etiqueta_de_rol(rol_origen))[:80].strip()
    existente = (
        RolTienda.objects.filter(tienda=tienda, nombre__iexact=visible)
        .select_related("rol")
        .first()
    )
    if existente is not None:
        return existente
    nuevo = Rol.objects.create(
        nombre=_nombre_interno_unico(tienda, visible),
        descripcion=rol_origen.descripcion,
        activo=rol_origen.activo,
    )
    claves = {opcion.clave for opcion in opciones_para_roles_de_tienda()}
    for permiso in Permiso.objects.filter(rol=rol_origen, opcion__in=claves):
        Permiso.objects.update_or_create(
            rol=nuevo, opcion=permiso.opcion, defaults={"nivel": permiso.nivel}
        )
    return RolTienda.objects.create(tienda=tienda, rol=nuevo, nombre=visible)


def asignar_rol_de_tienda(tienda: Tienda, usuario: Any, rol_plantilla: Any) -> Any:
    """Pone al usuario en un rol propio de la tienda, clonando la plantilla."""
    if tienda is None or usuario is None or rol_plantilla is None:
        return None
    if hasattr(rol_plantilla, "de_tienda"):
        rol_tienda = rol_plantilla.de_tienda
    else:
        rol_tienda = clonar_rol_para_tienda(
            tienda, rol_plantilla, nombre=etiqueta_de_rol(rol_plantilla)
        )
    usuario.roles.set([rol_tienda.rol])
    return rol_tienda


def rol_administrador_de_tienda():
    """El rol con el que opera el administrador de una tienda.

    Tiene control de todo lo del negocio y de su configuración, salvo el monitoreo
    de la plataforma, la creación de tiendas y la seguridad global.
    """
    escribir, leer = _permisos_de_tienda()
    return _crear_rol_con_permisos(
        "Administrador de tienda",
        "Administra su tienda: factura, cobra, contabiliza y crea sus usuarios.",
        escribir,
        leer,
    )


def rol_operativo(rol_tienda: Optional[str] = None):
    """El rol de permisos de un usuario recién creado en una tienda."""
    if rol_tienda == "administrador":
        return rol_administrador_de_tienda()
    from personalize_options.models import Opcion, Permiso, Rol

    rol, _ = Rol.objects.get_or_create(
        nombre="Facturador",
        defaults={
            "descripcion": "Factura, cobra y atiende la tienda.",
            "activo": True,
        },
    )
    permitidas = {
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
        "pedidos",
        "preguntas_tienda",
        "resenas_tienda",
        "mensajes_tienda",
        "mi_tienda",
        "reportes",
        "manual",
    }
    for opcion in Opcion.objects.all():
        if opcion.clave in permitidas or opcion.clave.startswith("reporte_"):
            Permiso.objects.update_or_create(
                rol=rol, opcion=opcion.clave, defaults={"nivel": "escritura"}
            )
        else:
            Permiso.objects.filter(rol=rol, opcion=opcion.clave).delete()
    return rol


# ---------------------------------------------- enlaces de registro de tienda


def verificar_ruc_en_sri(ruc: Any) -> Tuple[Any, str]:
    """Verifica en el SRI que el RUC exista y esté activo antes de generar el enlace.

    Devuelve ``(resultado, problema)``: si ``problema`` está vacío, el RUC está
    activo y se puede generar el enlace; el resultado trae los datos para
    enseñarlos. Si el SRI no responde o el RUC no está activo, ``problema`` dice
    el motivo exacto y no se debe generar el enlace.
    """
    from django.core.exceptions import ValidationError
    from factec.django import sri_datos
    from factec.excepciones import ErrorFacturacion

    try:
        ruc_limpio = validar_ruc(ruc)
    except ValidationError as error:
        return None, error.messages[0]

    try:
        resultado = sri_datos.consultar_datos(ruc_limpio, timeout=5)
    except ErrorFacturacion as exc:
        return None, f"No se pudo consultar el RUC en el SRI: {exc}"

    if not resultado.encontrado:
        return None, f"El SRI no devolvió datos para el RUC {ruc_limpio}."

    estado = (resultado.datos.estado or "").strip() or "sin estado"
    if not resultado.datos.activo:
        return resultado, (
            f"El RUC {ruc_limpio} figura con estado «{estado}» en el SRI. "
            "Solo se puede generar el enlace para un RUC activo y no cerrado."
        )
    return resultado, ""


def _campos_sri(resultado: Any) -> dict[str, Any]:
    """Los datos del catastro que se trasladan al enlace y a su registro."""
    if resultado is None or not getattr(resultado, "encontrado", False):
        return {}
    datos = resultado.datos
    campos = {
        "razon_social": (getattr(datos, "razon_social", "") or "").strip(),
        "nombre_comercial": (getattr(datos, "nombre_comercial", "") or "").strip(),
        "dir_matriz": (getattr(datos, "dir_matriz", "") or "").strip(),
        "estado_ruc": (getattr(datos, "estado", "") or "").strip(),
        "regimen": (getattr(datos, "regimen", "") or "").strip(),
        "categoria": (getattr(datos, "categoria", "") or "").strip(),
        "tipo_contribuyente": (getattr(datos, "tipo_contribuyente", "") or "").strip(),
        "actividad_economica": (getattr(datos, "actividad_economica", "") or "").strip(),
        "fecha_inicio_actividades": (
            getattr(datos, "fecha_inicio_actividades", "") or ""
        ).strip(),
        "obligado_contabilidad": bool(
            getattr(datos, "obligado_contabilidad", False)
        ),
        "verificado_en": timezone.now(),
    }
    # El catastro del SRI puede traer textos más largos que las columnas del enlace.
    for campo, valor in list(campos.items()):
        if isinstance(valor, str):
            largo = InvitacionTienda._meta.get_field(campo).max_length
            if largo is not None and len(valor) > largo:
                campos[campo] = valor[:largo]
    return campos


def generar_invitacion(
    ruc: Any, usuario: Any = None, resultado: Any = None, email: str = ""
) -> InvitacionTienda:
    """Genera (o devuelve) el enlace único de registro para ese RUC.

    Si se pasa el resultado de la verificación del SRI, sus datos quedan
    guardados en el enlace para que el registro público los muestre y el
    vendedor solo tenga que confirmarlos.
    """
    from django.core.exceptions import ValidationError

    ruc_limpio = validar_ruc(ruc)
    correo = (email or "").strip().lower()
    if Tienda.objects.filter(ruc=ruc_limpio).exists():
        raise ValidationError("Ya hay una tienda registrada con ese RUC.")

    datos_sri = _campos_sri(resultado)

    pendiente = InvitacionTienda.objects.filter(
        ruc=ruc_limpio, estado=InvitacionTienda.Estado.PENDIENTE
    ).first()
    if pendiente is not None:
        for campo, valor in datos_sri.items():
            setattr(pendiente, campo, valor)
        campos = list(datos_sri)
        if correo:
            pendiente.email = correo
            campos.append("email")
        if campos:
            pendiente.save(update_fields=campos)
        return pendiente

    revocada = (
        InvitacionTienda.objects.filter(
            ruc=ruc_limpio, estado=InvitacionTienda.Estado.REVOCADO
        )
        .order_by("-pk")
        .first()
    )
    if revocada is not None:
        import uuid

        revocada.token = uuid.uuid4()
        revocada.estado = InvitacionTienda.Estado.PENDIENTE
        revocada.creada_por = usuario if getattr(usuario, "pk", None) else None
        revocada.usada = None
        if correo:
            revocada.email = correo
        for campo, valor in datos_sri.items():
            setattr(revocada, campo, valor)
        revocada.save(
            update_fields=[
                "token",
                "estado",
                "creada_por",
                "usada",
                "email",
                *datos_sri,
            ]
        )
        return revocada

    return InvitacionTienda.objects.create(
        ruc=ruc_limpio,
        email=correo,
        creada_por=usuario if getattr(usuario, "pk", None) else None,
        **datos_sri,
    )


def revocar_invitacion(invitacion: InvitacionTienda) -> InvitacionTienda:
    if invitacion.estado == InvitacionTienda.Estado.PENDIENTE:
        invitacion.estado = InvitacionTienda.Estado.REVOCADO
        invitacion.save(update_fields=["estado"])
    return invitacion


def registrar_tienda_desde_invitacion(
    invitacion: InvitacionTienda, datos: dict
) -> tuple[Tienda, Any]:
    """Crea la tienda y su primer usuario administrador desde el enlace público.

    El RUC del formulario tiene que ser el del enlace. El primer usuario queda como
    administrador de su tienda, no como superusuario de la plataforma.
    """
    from django.contrib.auth import get_user_model
    from django.core.exceptions import ValidationError
    from django.utils import timezone as dj_timezone

    ruc = validar_ruc(datos.get("ruc") or invitacion.ruc)
    if ruc != invitacion.ruc:
        raise ValidationError("El RUC no coincide con el del enlace de registro.")
    if Tienda.objects.filter(ruc=ruc).exists():
        raise ValidationError("Ya hay una tienda registrada con ese RUC.")
    if invitacion.estado != InvitacionTienda.Estado.PENDIENTE:
        raise ValidationError("Este enlace de registro ya no está disponible.")
    if get_user_model().objects.filter(username__iexact=datos.get("username") or "").exists():
        raise ValidationError("Ese nombre de usuario ya existe.")

    with transaction.atomic():
        tienda = Tienda.objects.create(
            nombre=(datos.get("nombre") or "").strip(),
            ruc=ruc,
            slug=(datos.get("slug") or "").strip().lower(),
            descripcion=(datos.get("descripcion") or "").strip(),
            color_primario=datos.get("color_primario") or "#1570ef",
            whatsapp=(datos.get("whatsapp") or "").strip(),
            activa=True,
        )
        tienda.full_clean()
        tienda.save()

        Persona = get_user_model()
        clave = datos.get("clave") or datos.get("password") or ""
        if not clave:
            raise ValidationError("Escriba la clave del usuario administrador.")
        usuario = Persona.objects.create_user(
            username=(datos.get("username") or "").strip(),
            email=(datos.get("email") or "").strip(),
            password=clave,
            first_name=(datos.get("first_name") or "").strip(),
            last_name=(datos.get("last_name") or "").strip(),
            is_active=True,
        )
        usuario.is_staff = False
        usuario.is_superuser = False
        usuario.save(update_fields=["is_staff", "is_superuser"])
        MiembroTienda.objects.update_or_create(
            tienda=tienda,
            usuario=usuario,
            defaults={"rol": MiembroTienda.Rol.ADMINISTRADOR, "activo": True},
        )
        tienda.administrador = usuario
        tienda.save(update_fields=["administrador", "actualizada"])
        from .contabilidad import preparar_contabilidad

        preparar_contabilidad(tienda)
        asignar_rol_de_tienda(tienda, usuario, rol_administrador_de_tienda())

        invitacion.estado = InvitacionTienda.Estado.USADO
        invitacion.tienda = tienda
        invitacion.usuario = usuario
        invitacion.usada = dj_timezone.now()
        invitacion.save(update_fields=["estado", "tienda", "usuario", "usada"])
    return tienda, usuario
