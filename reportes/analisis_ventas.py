"""El análisis de ventas: métricas, series por período y productos que más rotan.

Es la pantalla para mirar el negocio de un vistazo: cuánto se vendió, por día,
semana, mes o año, quién vendió y qué productos salen más. Todo sale de los
comprobantes autorizados del período —las notas de crédito restan y las de débito
suman—, con el mismo filtro de tienda que el resto de los reportes.
"""

from __future__ import annotations

import unicodedata
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Optional

from django.contrib.auth import get_user_model
from facturacion.models import RegistroComprobante

from . import consultas
from .periodos import Filtro, anterior
from .tabla import CERO, dinero, entero, numero, participacion, variacion

__all__ = ["AGRUPACIONES", "ORDENES", "construir", "usuarios_disponibles"]

AGRUPACIONES: tuple[tuple[str, str], ...] = (
    ("dia", "Día"),
    ("semana", "Semana"),
    ("mes", "Mes"),
    ("anio", "Año"),
)

ORDENES: tuple[tuple[str, str], ...] = (
    ("rotacion", "Más rotación (unidades)"),
    ("ingresos", "Mayores ingresos"),
    ("menos", "Menos rotación"),
)

MESES = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
)
MESES_CORTOS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
SIN_USUARIO = "Sin usuario registrado"


def _normalizar(texto: str) -> str:
    """Búsqueda sin distinguir mayúsculas ni tildes."""
    sin_tildes = "".join(
        carácter
        for carácter in unicodedata.normalize("NFD", texto or "")
        if unicodedata.category(carácter) != "Mn"
    )
    return sin_tildes.casefold()


def usuarios_disponibles(tienda: Any = None) -> list[tuple[str, str]]:
    """Los usuarios que alguna vez registraron un comprobante de la tienda."""
    from multitienda.tenencia import TIENDA_NINGUNA

    registros = RegistroComprobante.objects.filter(usuario__isnull=False)
    if tienda is TIENDA_NINGUNA:
        registros = registros.filter(tienda__isnull=True)
    elif tienda is not None:
        registros = registros.filter(tienda=tienda)
    ids = registros.values_list("usuario_id", flat=True).distinct()
    Usuario = get_user_model()
    return [
        (str(usuario.pk), usuario.get_full_name() or usuario.get_username())
        for usuario in Usuario.objects.filter(pk__in=ids).order_by("username")
    ]


def _leer_documentos(filtro: Filtro) -> list[dict[str, Any]]:
    """Los comprobantes de venta del período, con su base, IVA y total firmados."""
    items: list[dict[str, Any]] = []
    for clase, documento, signo, _campo in consultas.documentos_de_venta(filtro):
        bases = consultas._bases(documento)
        base = (
            bases.get("base_0", CERO)
            + bases.get("base_gravada", CERO)
            + bases.get("base_exenta", CERO)
        ) * signo
        items.append(
            {
                "clase": clase,
                "documento": documento,
                "signo": signo,
                "tipo": str(getattr(documento, "TIPO_COMPROBANTE", "") or ""),
                "fecha": documento.fecha_emision,
                "base": base,
                "iva": bases.get("iva", CERO) * signo,
                "total": consultas._total(documento, signo),
            }
        )
    _poner_autores(items)
    return items


def _poner_autores(items: list[dict[str, Any]]) -> None:
    """Anota el usuario que registró cada comprobante, si está en auditoría."""
    por_tipo: dict[str, list[int]] = defaultdict(list)
    for item in items:
        documento = item["documento"]
        if item["tipo"] and documento.pk:
            por_tipo[item["tipo"]].append(documento.pk)

    registros: dict[tuple[str, int], tuple[Optional[int], str]] = {}
    for tipo, ids in por_tipo.items():
        for registro in RegistroComprobante.objects.filter(
            tipo=tipo, objeto_id__in=ids
        ).select_related("usuario"):
            nombre = (registro.usuario_nombre or "").strip()
            if not nombre and registro.usuario is not None:
                nombre = registro.usuario.get_full_name() or registro.usuario.get_username()
            registros[(tipo, registro.objeto_id)] = (
                registro.usuario_id,
                nombre or SIN_USUARIO,
            )

    for item in items:
        documento = item["documento"]
        usuario_id, nombre = registros.get(
            (item["tipo"], documento.pk), (None, SIN_USUARIO)
        )
        item["usuario_id"] = usuario_id
        item["usuario_nombre"] = nombre


def _periodo_de(fecha: date, agrupacion: str) -> tuple[date, str, str]:
    """La clave para ordenar, la etiqueta de la tabla y la del gráfico."""
    if agrupacion == "semana":
        lunes = fecha - timedelta(days=fecha.weekday())
        domingo = lunes + timedelta(days=6)
        semana = fecha.isocalendar().week
        return (
            lunes,
            f"Semana {semana} ({lunes:%d/%m}–{domingo:%d/%m/%Y})",
            f"{lunes:%d/%m}",
        )
    if agrupacion == "mes":
        primero = date(fecha.year, fecha.month, 1)
        return (
            primero,
            f"{MESES[fecha.month - 1].capitalize()} {fecha.year}",
            f"{MESES_CORTOS[fecha.month - 1]} {str(fecha.year)[2:]}",
        )
    if agrupacion == "anio":
        primero = date(fecha.year, 1, 1)
        return primero, str(fecha.year), str(fecha.year)
    return fecha, fecha.strftime("%d/%m/%Y"), fecha.strftime("%d/%m")


def _armar_periodos(items: list[dict[str, Any]], agrupacion: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    grupos: dict[date, dict[str, Any]] = {}
    for item in items:
        clave, etiqueta, abreviatura = _periodo_de(item["fecha"], agrupacion)
        datos = grupos.setdefault(
            clave,
            {
                "etiqueta": etiqueta,
                "abreviatura": abreviatura,
                "comprobantes": 0,
                "base": CERO,
                "iva": CERO,
                "total": CERO,
            },
        )
        datos["comprobantes"] += 1
        datos["base"] += item["base"]
        datos["iva"] += item["iva"]
        datos["total"] += item["total"]

    ordenados = [grupos[clave] for clave in sorted(grupos)]
    gran_total = sum((fila["total"] for fila in ordenados), CERO)
    filas = [
        {
            "etiqueta": fila["etiqueta"],
            "abreviatura": fila["abreviatura"],
            "comprobantes": entero(fila["comprobantes"]),
            "base": dinero(fila["base"]),
            "iva": dinero(fila["iva"]),
            "total": dinero(fila["total"]),
            "total_valor": fila["total"],
            "participacion": participacion(fila["total"], gran_total),
        }
        for fila in ordenados
    ]
    totales = {
        "comprobantes": entero(sum(fila["comprobantes"] for fila in ordenados)),
        "base": dinero(sum((fila["base"] for fila in ordenados), CERO)),
        "iva": dinero(sum((fila["iva"] for fila in ordenados), CERO)),
        "total": dinero(gran_total),
        "participacion": participacion(gran_total, gran_total),
    }
    return filas, totales


def _armar_productos(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    por_producto: dict[str, dict[str, Any]] = {}
    for item in items:
        if item["clase"] == "Nota de débito":
            continue
        documento = item["documento"]
        signo = item["signo"]
        clave_doc = (item["tipo"], documento.pk)
        for detalle in documento.detalles.all():
            codigo = (detalle.codigo_principal or "").strip()
            descripcion = (detalle.descripcion or "").strip()
            clave = codigo or descripcion or f"linea-{detalle.pk}"
            datos = por_producto.setdefault(
                clave,
                {
                    "codigo": codigo,
                    "descripcion": descripcion,
                    "unidades": CERO,
                    "base": CERO,
                    "iva": CERO,
                    "total": CERO,
                    "comprobantes": set(),
                },
            )
            if descripcion and not datos["descripcion"]:
                datos["descripcion"] = descripcion
            datos["unidades"] += (detalle.cantidad or CERO) * signo
            datos["base"] += (detalle.precio_total_sin_impuesto or CERO) * signo
            datos["iva"] += (detalle.valor_iva or CERO) * signo
            datos["total"] += (detalle.total or CERO) * signo
            datos["comprobantes"].add(clave_doc)
    return [
        datos
        for datos in por_producto.values()
        if datos["unidades"] != 0 or datos["total"] != 0
    ]


def _armar_usuarios(todos: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any], dict[Any, dict[str, Any]]]:
    grupos: dict[Any, dict[str, Any]] = {}
    for item in todos:
        uid = item["usuario_id"]
        clave = uid if uid is not None else 0
        datos = grupos.setdefault(
            clave,
            {
                "id": uid,
                "nombre": item["usuario_nombre"],
                "comprobantes": 0,
                "base": CERO,
                "iva": CERO,
                "total": CERO,
            },
        )
        if uid is not None:
            datos["nombre"] = item["usuario_nombre"]
        datos["comprobantes"] += 1
        datos["base"] += item["base"]
        datos["iva"] += item["iva"]
        datos["total"] += item["total"]

    ordenados = sorted(
        grupos.values(), key=lambda fila: (-fila["total"], fila["nombre"].casefold())
    )
    gran_total = sum((fila["total"] for fila in ordenados), CERO)
    filas = [
        {
            "id": fila["id"],
            "nombre": fila["nombre"],
            "comprobantes": entero(fila["comprobantes"]),
            "base": dinero(fila["base"]),
            "iva": dinero(fila["iva"]),
            "total": dinero(fila["total"]),
            "total_valor": fila["total"],
            "participacion": participacion(fila["total"], gran_total),
        }
        for fila in ordenados
    ]
    totales = {
        "comprobantes": entero(sum(fila["comprobantes"] for fila in ordenados)),
        "base": dinero(sum((fila["base"] for fila in ordenados), CERO)),
        "iva": dinero(sum((fila["iva"] for fila in ordenados), CERO)),
        "total": dinero(gran_total),
        "participacion": participacion(gran_total, gran_total),
    }
    return filas, totales, grupos


def construir(
    filtro: Filtro,
    *,
    agrupacion: str = "dia",
    usuario_id: Optional[int] = None,
    busqueda: str = "",
    orden: str = "rotacion",
) -> dict[str, Any]:
    """Arma todas las piezas de la pantalla de análisis de ventas."""
    agrupaciones = dict(AGRUPACIONES)
    if agrupacion not in agrupaciones:
        agrupacion = "dia"
    ordenes = dict(ORDENES)
    if orden not in ordenes:
        orden = "rotacion"
    agrupacion_nombre = agrupaciones[agrupacion]

    todos = _leer_documentos(filtro)
    items = (
        [item for item in todos if item["usuario_id"] == usuario_id]
        if usuario_id is not None
        else todos
    )

    periodos_filas, periodos_totales = _armar_periodos(items, agrupacion)
    productos_raw = _armar_productos(items)
    usuarios_filas, usuarios_totales, _grupos = _armar_usuarios(todos)

    total = sum((item["total"] for item in items), CERO)
    base = sum((item["base"] for item in items), CERO)
    iva = sum((item["iva"] for item in items), CERO)
    unidades = sum((fila["unidades"] for fila in productos_raw), CERO)
    comprobantes = len(items)
    ticket = total / comprobantes if comprobantes else CERO
    promedio = total / len(periodos_filas) if periodos_filas else CERO

    por_rotacion = sorted(
        productos_raw,
        key=lambda fila: (-fila["unidades"], -fila["total"], fila["descripcion"].casefold()),
    )
    por_ingresos = sorted(
        productos_raw,
        key=lambda fila: (-fila["total"], -fila["unidades"], fila["descripcion"].casefold()),
    )
    top_rotacion = por_rotacion[0] if por_rotacion else None
    top_ingresos = por_ingresos[0] if por_ingresos else None

    if orden == "ingresos":
        productos_ordenados = por_ingresos
    elif orden == "menos":
        productos_ordenados = sorted(
            productos_raw,
            key=lambda fila: (fila["unidades"], fila["total"], fila["descripcion"].casefold()),
        )
    else:
        productos_ordenados = por_rotacion

    consulta = _normalizar(busqueda)
    if consulta:
        productos_filtrados = [
            fila
            for fila in productos_ordenados
            if consulta in _normalizar(fila["codigo"])
            or consulta in _normalizar(fila["descripcion"])
        ]
    else:
        productos_filtrados = productos_ordenados

    total_productos = sum((fila["total"] for fila in productos_filtrados), CERO)
    productos_filas = []
    for indice, fila in enumerate(productos_filtrados, start=1):
        productos_filas.append(
            {
                "puesto": indice,
                "codigo": fila["codigo"],
                "descripcion": fila["descripcion"],
                "unidades": numero(fila["unidades"]),
                "total": dinero(fila["total"]),
                "base": dinero(fila["base"]),
                "iva": dinero(fila["iva"]),
                "participacion": participacion(fila["total"], total_productos),
                "comprobantes": entero(len(fila["comprobantes"])),
                "es_mas_rota": top_rotacion is not None
                and fila["codigo"] == top_rotacion["codigo"]
                and fila["descripcion"] == top_rotacion["descripcion"],
            }
        )
    productos_totales = {
        "unidades": numero(sum((fila["unidades"] for fila in productos_filtrados), CERO)),
        "total": dinero(total_productos),
        "participacion": participacion(total_productos, total_productos),
    }

    for fila in usuarios_filas:
        fila["actual"] = usuario_id is not None and fila["id"] == usuario_id

    antes = None
    if filtro.clave != "todo":
        previos = _leer_documentos(anterior(filtro))
        if usuario_id is not None:
            previos = [item for item in previos if item["usuario_id"] == usuario_id]
        antes = sum((item["total"] for item in previos), CERO)

    ahora = dinero(total)
    metricas = [
        {"etiqueta": "Total vendido", "valor": f"$ {ahora}", "fuerte": True},
        {"etiqueta": "Comprobantes", "valor": entero(comprobantes)},
        {"etiqueta": "Ticket promedio", "valor": f"$ {dinero(ticket)}"},
        {"etiqueta": "Unidades vendidas", "valor": numero(unidades)},
        {
            "etiqueta": "Producto que más rota",
            "valor": (
                f"{top_rotacion['descripcion']} · {numero(top_rotacion['unidades'])} unid."
                if top_rotacion
                else "—"
            ),
            "texto": True,
        },
        {
            "etiqueta": "Producto con más ingresos",
            "valor": (
                f"{top_ingresos['descripcion']} · $ {dinero(top_ingresos['total'])}"
                if top_ingresos
                else "—"
            ),
            "texto": True,
        },
        {
            "etiqueta": f"Promedio por {agrupacion_nombre.lower()}",
            "valor": f"$ {dinero(promedio)}",
        },
        {
            "etiqueta": "Frente al período anterior",
            "valor": variacion(total, antes) if antes is not None else "—",
        },
    ]

    mayor = max((fila["total_valor"] for fila in periodos_filas), default=CERO)
    serie = [
        {
            "etiqueta": fila["abreviatura"],
            "texto": f"$ {fila['total']}",
            "alto": float(fila["total_valor"] / mayor * 100) if mayor > 0 else 0.0,
        }
        for fila in periodos_filas
    ]

    totales_generales = {
        "base": dinero(base),
        "iva": dinero(iva),
        "total": dinero(total),
        "comprobantes": entero(comprobantes),
    }

    return {
        "filtro": filtro,
        "agrupacion": agrupacion,
        "agrupacion_nombre": agrupacion_nombre,
        "agrupaciones": AGRUPACIONES,
        "usuario_id": usuario_id,
        "busqueda": busqueda,
        "orden": orden,
        "ordenes": ORDENES,
        "metricas": metricas,
        "serie": serie,
        "periodos_filas": periodos_filas,
        "periodos_totales": periodos_totales,
        "productos_filas": productos_filas,
        "productos_totales": productos_totales,
        "productos_cuantos": len(productos_filas),
        "productos_todos": len(productos_raw),
        "usuarios_filas": usuarios_filas,
        "usuarios_totales": usuarios_totales,
        "totales": totales_generales,
    }
