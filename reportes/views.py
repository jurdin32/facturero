"""Las pantallas de los reportes: el índice, cada reporte y el manual.

Un reporte se pide con su clave en la dirección y el período en la query. La misma
dirección sirve las tres salidas: sin ``formato`` se ve en el navegador, con
``formato=pdf`` se abre el PDF y con ``formato=xlsx`` se descarga el Excel. Así el
botón de cada salida es el mismo enlace con otro parámetro, y el período elegido no
se pierde al cambiar de salida.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render
from personalize_options.decoradores import requiere_lectura
from personalize_options.permisos import de_la_peticion
from personalize_options import ajustes

from conta_ec.django.models import Cuenta
from factec.django import conf

from facturero.marco import marco
from multitienda.tenencia import filtrar, tienda_de_trabajo

from . import analisis_ventas as analisis, catalogo, manual, salidas
from .periodos import PERIODOS, Filtro, resolver
from .tabla import Tabla

__all__ = ["analisis_ventas", "indice", "manual_del_sistema", "reporte"]


def _emisor() -> tuple[str, str]:
    """La razón social y el RUC del emisor activo, para el encabezado."""
    configuracion = conf.configuracion_activa()
    if configuracion is None:
        return "", ""
    return configuracion.razon_social or "", configuracion.ruc or ""


def _la_cuenta(request: HttpRequest) -> Any:
    """La cuenta del libro mayor, si el reporte la pide."""
    try:
        numero = int(request.GET.get("cuenta") or 0)
    except ValueError:
        numero = 0
    if not numero:
        return None
    tienda = tienda_de_trabajo(request)
    return filtrar(Cuenta.objects.filter(pk=numero), "cuenta", tienda).first()


def _clave_de_permiso(clave: str) -> str:
    """La opción que gobierna un reporte suelto (``reporte_ventas``)."""
    return f"reporte_{clave}"


@login_required
@requiere_lectura("reportes")
def indice(request: HttpRequest) -> HttpResponse:
    """Todos los reportes, por apartado, con búsqueda y filtros."""
    permisos = de_la_peticion(request)
    texto = (request.GET.get("q") or "").strip()
    grupo_elegido = (request.GET.get("grupo") or "").strip()
    grupos = [
        (
            grupo,
            [
                reporte
                for reporte in reportes
                if permisos.puede_leer(_clave_de_permiso(reporte.clave))
            ],
        )
        for grupo, reportes in catalogo.por_grupo()
    ]
    if texto:
        buscado = texto.casefold()
        grupos = [
            (
                grupo,
                [
                    reporte
                    for reporte in reportes
                    if buscado in reporte.nombre.casefold()
                    or buscado in reporte.descripcion.casefold()
                    or buscado in reporte.base.casefold()
                    or buscado in grupo.casefold()
                ],
            )
            for grupo, reportes in grupos
        ]
    if grupo_elegido:
        grupos = [(grupo, reportes) for grupo, reportes in grupos if grupo == grupo_elegido]
    visibles = [(grupo, reportes) for grupo, reportes in grupos if reportes]
    todos = [
        (grupo, [reporte for reporte in reportes if permisos.puede_leer(_clave_de_permiso(reporte.clave))])
        for grupo, reportes in catalogo.por_grupo()
    ]
    return render(
        request,
        "reportes/indice.html",
        {
            **marco(request),
            "grupos": visibles,
            "grupos_nav": [(grupo, reportes) for grupo, reportes in todos if reportes],
            "cuantos": sum(len(reportes) for _grupo, reportes in visibles),
            "cuantos_totales": sum(len(reportes) for _grupo, reportes in todos),
            "cuantos_grupos": len([g for g, r in todos if r]),
            "periodos": PERIODOS,
            "filtro": resolver(request.GET, tienda=tienda_de_trabajo(request)),
            "q": texto,
            "grupo_elegido": grupo_elegido,
        },
    )


@login_required
@requiere_lectura("reportes")
def reporte(request: HttpRequest, clave: str) -> HttpResponse:
    """Un reporte, en la pantalla o en el archivo que se pida."""
    definicion = catalogo.de(clave)
    if definicion is None:
        raise Http404(f"No hay un reporte llamado «{clave}».")

    permisos = de_la_peticion(request)
    if not permisos.puede_leer(_clave_de_permiso(clave)):
        raise PermissionDenied(f"No tiene permiso para el reporte «{definicion.nombre}».")

    tienda = tienda_de_trabajo(request)
    cuenta = _la_cuenta(request) if definicion.pide_cuenta else None
    filtro = resolver(
        request.GET,
        cuenta=cuenta.pk if cuenta else None,
        tienda=tienda,
    )
    tabla = catalogo.construir(definicion, filtro, cuenta=cuenta)

    empresa, ruc = _emisor()
    ficha = salidas.Ficha(
        empresa=empresa,
        ruc=ruc,
        titulo=tabla.titulo,
        subtitulo=tabla.subtitulo,
        periodo=filtro.etiqueta,
        usuario=request.user.get_username(),
        generado=datetime.now(),
        resumen=tabla.resumen,
        notas=tabla.notas,
        archivo=definicion.clave,
    )

    formato = (request.GET.get("formato") or "html").lower()
    if formato in ("pdf", "xlsx"):
        return _archivo(tabla, ficha, formato, descargar=bool(request.GET.get("descargar")))

    permisos = de_la_peticion(request)
    relacionados = [
        reporte
        for reporte in catalogo.REPORTES
        if reporte.grupo == definicion.grupo
        and reporte.clave != definicion.clave
        and permisos.puede_leer(_clave_de_permiso(reporte.clave))
    ]
    atajos = ("hoy", "semana", "mes", "trimestre", "anio")
    nombres = dict(PERIODOS)
    enlaces_periodo = []
    for clave in atajos:
        parametros = {"periodo": clave}
        if cuenta is not None:
            parametros["cuenta"] = cuenta.pk
        enlaces_periodo.append(
            {
                "clave": clave,
                "nombre": nombres.get(clave, clave),
                "activo": filtro.clave == clave,
                "consulta": "&".join(f"{k}={v}" for k, v in parametros.items()),
            }
        )

    return render(
        request,
        "reportes/reporte.html",
        {
            **marco(request),
            "definicion": definicion,
            "tabla": tabla,
            "renglones": tabla.renglones(),
            "totales": tabla.renglon_de_totales(),
            "filtro": filtro,
            "periodos": PERIODOS,
            "enlaces_periodo": enlaces_periodo,
            "relacionados": relacionados,
            "cuentas": (
                filtrar(Cuenta.objects.order_by("codigo"), "cuenta", tienda)
                if definicion.pide_cuenta
                else []
            ),
            "cuenta_actual": cuenta.pk if cuenta else None,
            "ficha": ficha,
            "mostrar_resumen": ajustes.booleano("reportes_mostrar_resumen", True),
            "mostrar_grafico": ajustes.booleano("reportes_mostrar_grafico", True),
        },
    )


def _consulta_cambiada(request: HttpRequest, **cambios: Any) -> str:
    """Los parámetros de la dirección actual con los cambios pedidos."""
    parametros = request.GET.copy()
    for clave, valor in cambios.items():
        if valor in (None, ""):
            parametros.pop(clave, None)
        else:
            parametros[clave] = str(valor)
    return parametros.urlencode()


@login_required
@requiere_lectura("reportes")
def analisis_ventas(request: HttpRequest) -> HttpResponse:
    """El panel de análisis: métricas, serie por período y productos que más rotan."""
    from django.contrib.auth import get_user_model

    tienda = tienda_de_trabajo(request)
    filtro = resolver(request.GET, tienda=tienda)
    agrupacion = (request.GET.get("agrupacion") or "dia").strip()
    if agrupacion not in dict(analisis.AGRUPACIONES):
        agrupacion = "dia"
    orden = (request.GET.get("orden") or "rotacion").strip()
    if orden not in dict(analisis.ORDENES):
        orden = "rotacion"
    busqueda = (request.GET.get("q") or "").strip()[:120]

    usuario_texto = (request.GET.get("usuario") or "").strip()
    disponibles = analisis.usuarios_disponibles(tienda)
    permitidos = {int(pk) for pk, _nombre in disponibles}
    usuario_id: Optional[int] = None
    if usuario_texto.isdigit() and int(usuario_texto) in permitidos:
        usuario_id = int(usuario_texto)
    usuario = None
    if usuario_id is not None:
        usuario = get_user_model().objects.filter(pk=usuario_id).first()
        if usuario is None:
            usuario_id = None

    datos = analisis.construir(
        filtro,
        agrupacion=agrupacion,
        usuario_id=usuario_id,
        busqueda=busqueda,
        orden=orden,
    )
    usuario_nombre = (
        (usuario.get_full_name() or usuario.get_username())
        if usuario is not None
        else "Todos los usuarios (global)"
    )

    nombres = dict(PERIODOS)
    enlaces_periodo = []
    for clave in ("hoy", "semana", "mes", "trimestre", "anio"):
        parametros = request.GET.copy()
        parametros["periodo"] = clave
        parametros.pop("desde", None)
        parametros.pop("hasta", None)
        enlaces_periodo.append(
            {
                "clave": clave,
                "nombre": nombres.get(clave, clave),
                "activo": filtro.clave == clave,
                "consulta": parametros.urlencode(),
            }
        )

    for fila in datos["usuarios_filas"]:
        if fila["id"] is not None:
            fila["consulta"] = _consulta_cambiada(request, usuario=fila["id"])
        else:
            fila["consulta"] = ""

    return render(
        request,
        "reportes/analisis_ventas.html",
        {
            **marco(request),
            **datos,
            "periodos": PERIODOS,
            "enlaces_periodo": enlaces_periodo,
            "usuarios": disponibles,
            "usuario_actual": str(usuario_id) if usuario_id is not None else "",
            "usuario_nombre": usuario_nombre,
            "consulta_global": _consulta_cambiada(request, usuario=""),
            "consulta_sin_busqueda": _consulta_cambiada(request, q=""),
            "consulta_limpiar": _consulta_cambiada(
                request, agrupacion="", usuario="", q="", orden=""
            ),
            "mostrar_resumen": ajustes.booleano("reportes_mostrar_resumen", True),
            "mostrar_grafico": ajustes.booleano("reportes_mostrar_grafico", True),
        },
    )


def _archivo(tabla: Tabla, ficha: salidas.Ficha, formato: str, descargar: bool) -> HttpResponse:
    """El PDF o el Excel del reporte, listo para el navegador."""
    if formato == "pdf":
        contenido = salidas.pdf(tabla, ficha)
        tipo = "application/pdf"
    else:
        contenido = salidas.excel(tabla, ficha)
        tipo = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    respuesta = HttpResponse(contenido, content_type=tipo)
    nombre = salidas.nombre_de_archivo(ficha, tabla, formato)
    como = "attachment" if descargar or formato == "xlsx" else "inline"
    respuesta["Content-Disposition"] = f'{como}; filename="{nombre}"'
    respuesta["Cache-Control"] = "no-store"
    return respuesta


@login_required
def manual_del_sistema(request: HttpRequest) -> HttpResponse:
    """El manual de uso, con las capturas de cada pantalla."""
    return render(
        request,
        "reportes/manual.html",
        {
            **marco(request),
            "secciones": manual.secciones(),
            "grupos": manual.grupos(),
            "indice": manual.INDICE,
            "mapa": manual.mapa_de_opciones(),
        },
    )
