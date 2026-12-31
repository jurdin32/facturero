"""Las pantallas de multitienda y del control monetario.

Dos puertas:

* **Control de la plataforma** (``/panel_usuario/control/``): el dueño ve todas las
  tiendas, todos los movimientos y la ganancia que deja cada venta; fija el
  porcentaje general y el de cada tienda.
* **La tienda** (``/panel_usuario/<tienda>/``): el administrador de una tienda crea y
  edita sus usuarios y ve el movimiento de su propio negocio.
"""

from __future__ import annotations

import logging
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, Iterable, List, Optional

from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import ProtectedError, Q
from django.http import Http404, HttpRequest, HttpResponse, HttpResponsePermanentRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from personalize_options import ajustes
from personalize_options.decoradores import exigir_escritura, exigir_lectura
from personalize_options.models import Nivel, Rol
from personalize_options.permisos import de_la_peticion

from facturero.correos import (
    contenido_a_html,
    destinatario_de_tienda,
    destinatarios_para_correo,
    enviar_bienvenida_a_tiendas,
    enviar_bienvenida_compradores_tienda,
    enviar_bienvenida_tienda,
    enviar_correo_seguro,
    enviar_invitacion_tienda,
    enviar_personalizado,
    enviar_tienda_creada,
    url_absoluta,
)
from facturero.marco import marco

from .forms import (
    FormularioConfiguracionTienda,
    FormularioCorreo,
    FormularioCorreoTienda,
    FormularioInvitacion,
    FormularioMovimiento,
    FormularioPorcentaje,
    FormularioRegistroTienda,
    FormularioRolTienda,
    FormularioTienda,
    FormularioUsuarioTienda,
)
from .models import (
    InvitacionTienda,
    MiembroTienda,
    MovimientoMonetario,
    RolTienda,
    Tienda,
)
from .servicios import (
    AJUSTE_PORCENTAJE,
    asignar_rol_de_tienda,
    calcular_ganancia,
    crear_rol_de_tienda,
    es_administrador_de_tienda,
    etiqueta_de_rol,
    guardar_rol_de_tienda,
    opciones_para_roles_de_tienda,
    porcentaje_de,
    porcentaje_global,
    puede_controlar,
    reputacion_de_tienda,
    generar_invitacion,
    registrar_movimiento,
    revocar_invitacion,
    roles_de_tienda,
    tienda_de_usuario,
    verificar_ruc_en_sri,
)

__all__ = [
    "control",
    "correos",
    "correos_tienda",
    "guardar_porcentaje_global",
    "invitacion_nueva",
    "invitacion_revocar",
    "legado_control",
    "legado_mi_tienda",
    "mi_tienda_config",
    "mi_tienda",
    "movimiento_nuevo",
    "rol_tienda_form",
    "roles_tienda",
    "movimientos",
    "movimientos_tienda",
    "tienda_bienvenida",
    "tienda_correos",
    "tienda_detalle",
    "tienda_eliminar",
    "tienda_form",
    "registro_tienda",
    "tiendas",
    "usuario_tienda_form",
    "usuarios_tienda",
]

logger = logging.getLogger(__name__)

ROLES_POR_OMISION = ("Administrador de tienda", "Facturador")


def _exigir_control(request: HttpRequest) -> None:
    if not puede_controlar(request.user):
        raise PermissionDenied("Esta pantalla es del control de la plataforma.")


def _sin_tienda_de_control(request: HttpRequest) -> bool:
    """El superadministrador sin tienda que entra por una pantalla de tienda."""
    return puede_controlar(request.user) and tienda_de_usuario(request.user) is None


def _volver_al_control(request: HttpRequest) -> Optional[HttpResponse]:
    if not _sin_tienda_de_control(request):
        return None
    messages.info(
        request,
        "Como superadministrador, gestione las tiendas desde Control monetario.",
    )
    return redirect("multitienda:control")


def _tienda_administrada(request: HttpRequest, slug: Optional[str] = None) -> Tienda:
    if not request.user.is_authenticated:
        raise PermissionDenied("Inicie sesión para entrar a su tienda.")
    tienda = tienda_de_usuario(request.user)
    if tienda is None or not es_administrador_de_tienda(request.user, tienda):
        raise PermissionDenied("Esta pantalla es del administrador de la tienda.")
    if slug is not None and tienda.slug != slug:
        raise Http404("Esa tienda no es la suya.")
    return tienda


def _tienda_del_usuario(request: HttpRequest, slug: Optional[str] = None) -> Tienda:
    """La tienda del usuario, sin exigir que sea su administrador."""
    if not request.user.is_authenticated:
        raise PermissionDenied("Inicie sesión para entrar a su tienda.")
    tienda = tienda_de_usuario(request.user)
    if tienda is None:
        raise PermissionDenied("Esta pantalla es de una tienda.")
    if slug is not None and tienda.slug != slug:
        raise Http404("Esa tienda no es la suya.")
    return tienda


def _tienda_con_permiso(
    request: HttpRequest,
    slug: Optional[str],
    clave: str,
    *,
    escritura: bool = False,
) -> Tienda:
    """La tienda del usuario si es su administrador o si su rol se lo permite."""
    tienda = _tienda_del_usuario(request, slug)
    if es_administrador_de_tienda(request.user, tienda):
        return tienda
    if escritura:
        exigir_escritura(request, clave)
    else:
        exigir_lectura(request, clave)
    return tienda


@login_required
def legado_control(request: HttpRequest, resto: str = "") -> HttpResponse:
    """Las direcciones viejas de la plataforma llevan a las nuevas."""
    destino = reverse("multitienda:control") + resto
    consulta = request.META.get("QUERY_STRING") or ""
    if consulta:
        destino = f"{destino}?{consulta}"
    return HttpResponsePermanentRedirect(destino)


@login_required
def legado_mi_tienda(request: HttpRequest, resto: str = "") -> HttpResponse:
    """Las direcciones viejas de la tienda llevan a las de su nombre."""
    tienda = tienda_de_usuario(request.user)
    if tienda is None:
        return redirect("multitienda:control")
    destino = f"/panel_usuario/{tienda.slug}/{resto.lstrip('/')}"
    consulta = request.META.get("QUERY_STRING") or ""
    if consulta:
        destino = f"{destino}?{consulta}"
    return HttpResponsePermanentRedirect(destino)


def _periodo(request: HttpRequest) -> Any:
    from reportes.periodos import PERIODOS, resolver

    return resolver(request.GET), PERIODOS


def _movimientos_filtrados(
    request: HttpRequest,
    base: Any,
    *,
    periodo: Any,
    tienda: Optional[Tienda] = None,
) -> Any:
    consulta = base.filter(fecha__gte=periodo.desde, fecha__lte=periodo.hasta).select_related(
        "tienda", "creado_por"
    )
    if tienda is not None:
        consulta = consulta.filter(tienda=tienda)
    elegida = request.GET.get("tienda")
    if tienda is None and elegida and str(elegida).isdigit():
        consulta = consulta.filter(tienda_id=int(elegida))
    tipo = (request.GET.get("tipo") or "").strip()
    if tipo in dict(MovimientoMonetario.Tipo.choices):
        consulta = consulta.filter(tipo=tipo)
    texto = (request.GET.get("q") or "").strip()
    if texto:
        consulta = consulta.filter(
            Q(descripcion__icontains=texto)
            | Q(numero_referencia__icontains=texto)
            | Q(tienda__nombre__icontains=texto)
        )
    return consulta


def _resumen(movimientos: Iterable[MovimientoMonetario]) -> Dict[str, Decimal]:
    lista = list(movimientos)
    ventas = sum(
        (m.monto for m in lista if m.tipo in (MovimientoMonetario.Tipo.VENTA, MovimientoMonetario.Tipo.INGRESO)),
        Decimal("0"),
    )
    devoluciones = sum(
        (m.monto for m in lista if m.tipo == MovimientoMonetario.Tipo.NOTA_CREDITO),
        Decimal("0"),
    )
    egresos = sum(
        (m.monto for m in lista if m.tipo == MovimientoMonetario.Tipo.EGRESO),
        Decimal("0"),
    )
    ganancia = sum((m.signo_ganancia for m in lista), Decimal("0"))
    neto = sum((m.signo_monto for m in lista), Decimal("0"))
    return {
        "ventas": ventas,
        "devoluciones": devoluciones,
        "egresos": egresos,
        "neto": neto,
        "ganancia": ganancia,
        "cuantos": len(lista),
    }


def _metricas_por_tienda(movimientos: Iterable[MovimientoMonetario]) -> List[Dict[str, Any]]:
    por_tienda: Dict[int, Dict[str, Any]] = {}
    for movimiento in movimientos:
        datos = por_tienda.setdefault(
            movimiento.tienda_id,
            {
                "tienda": movimiento.tienda,
                "ventas": Decimal("0"),
                "ganancia": Decimal("0"),
                "movimientos": 0,
                "porcentaje": porcentaje_de(movimiento.tienda),
                "reputacion": reputacion_de_tienda(movimiento.tienda),
            },
        )
        if movimiento.tipo in (MovimientoMonetario.Tipo.VENTA, MovimientoMonetario.Tipo.INGRESO):
            datos["ventas"] += movimiento.monto
        datos["ganancia"] += movimiento.signo_ganancia
        datos["movimientos"] += 1
    return sorted(por_tienda.values(), key=lambda fila: fila["ganancia"], reverse=True)


# ------------------------------------------------------- control de la plataforma


@login_required
def control(request: HttpRequest) -> HttpResponse:
    """El panel de control de todos los movimientos y ganancias de la plataforma."""
    _exigir_control(request)
    filtro, periodos = _periodo(request)
    todos = MovimientoMonetario.objects.filter(
        fecha__gte=filtro.desde, fecha__lte=filtro.hasta
    ).select_related("tienda", "creado_por")
    tiendas = list(Tienda.objects.select_related("administrador").order_by("nombre"))
    elegida = request.GET.get("tienda") or ""
    if elegida.isdigit():
        todos = todos.filter(tienda_id=int(elegida))

    movimientos = list(todos)
    resumen = _resumen(movimientos)
    por_tienda = _metricas_por_tienda(movimientos)
    tienda_elegida = next((t for t in tiendas if str(t.pk) == str(elegida)), None)
    contexto = {
        **marco(request),
        "titulo_seccion": "Control monetario",
        "filtro": filtro,
        "periodos": periodos,
        "tiendas": tiendas,
        "tienda_elegida": tienda_elegida,
        "elegida": str(elegida or ""),
        "resumen": resumen,
        "por_tienda": por_tienda,
        "ultimos": movimientos[:12],
        "porcentaje_global": porcentaje_global(),
        "formulario_porcentaje": FormularioPorcentaje(
            initial={"porcentaje": porcentaje_global()}
        ),
        "nombre_plataforma": ajustes.texto("multitienda_nombre_plataforma", "Facturero"),
    }
    return render(request, "multitienda/control.html", contexto)


@login_required
@require_POST
def guardar_porcentaje_global(request: HttpRequest) -> HttpResponse:
    """Actualiza el porcentaje general que heredan las tiendas sin uno propio."""
    _exigir_control(request)
    formulario = FormularioPorcentaje(request.POST)
    if formulario.is_valid():
        valor = formulario.cleaned_data["porcentaje"]
        ajustes.poner(AJUSTE_PORCENTAJE, str(valor))
        messages.success(
            request,
            f"El porcentaje general de ganancia quedó en {valor:.2f} %.".replace(".", ","),
        )
    else:
        messages.error(request, "Escriba un porcentaje entre 0 y 100.")
    return redirect("multitienda:control")


@login_required
def movimientos(request: HttpRequest) -> HttpResponse:
    """Todos los movimientos monetarios, con filtros de período, tienda y tipo."""
    _exigir_control(request)
    filtro, periodos = _periodo(request)
    consulta = _movimientos_filtrados(
        request, MovimientoMonetario.objects.all(), periodo=filtro
    )
    lista = list(consulta)
    resumen = _resumen(lista)
    paginador = Paginator(lista, 50)
    pagina = paginador.get_page(request.GET.get("page"))
    consulta_parametros = request.GET.copy()
    consulta_parametros.pop("page", None)
    contexto = {
        **marco(request),
        "titulo_seccion": "Movimientos monetarios",
        "filtro": filtro,
        "periodos": periodos,
        "tiendas": Tienda.objects.order_by("nombre"),
        "movimientos": pagina.object_list,
        "pagina": pagina,
        "resumen": resumen,
        "tipos": MovimientoMonetario.Tipo.choices,
        "elegida": request.GET.get("tienda") or "",
        "tipo_elegido": request.GET.get("tipo") or "",
        "q": request.GET.get("q") or "",
        "querystring": consulta_parametros.urlencode(),
    }
    return render(request, "multitienda/movimientos.html", contexto)


@login_required
def movimiento_nuevo(request: HttpRequest) -> HttpResponse:
    """Carga manual de un ingreso, egreso o ajuste."""
    _exigir_control(request)
    if request.method == "POST":
        formulario = FormularioMovimiento(request.POST)
        formulario.usuario = request.user
        if formulario.is_valid():
            movimiento = formulario.save()
            messages.success(
                request,
                f"Movimiento registrado: {movimiento.get_tipo_display()} por "
                f"$ {movimiento.monto:.2f} en {movimiento.tienda}.",
            )
            return redirect("multitienda:movimiento_nuevo")
        messages.error(request, "Revise lo que está marcado en rojo.")
    else:
        inicial = {}
        tienda_elegida = request.GET.get("tienda")
        if tienda_elegida and str(tienda_elegida).isdigit():
            inicial["tienda"] = int(tienda_elegida)
        formulario = FormularioMovimiento(initial=inicial)
    return render(
        request,
        "multitienda/movimiento_form.html",
        {**marco(request), "formulario": formulario, "titulo_seccion": "Nuevo movimiento"},
    )


@login_required
def tiendas(request: HttpRequest) -> HttpResponse:
    """Todas las tiendas de la plataforma, con su administrador y su ganancia."""
    _exigir_control(request)
    lista = list(
        Tienda.objects.select_related("administrador")
        .prefetch_related("miembros")
        .order_by("nombre")
    )
    for tienda in lista:
        movs = list(tienda.movimientos.filter(estado=MovimientoMonetario.Estado.CONFIRMADO))
        tienda.total_movimientos = len(movs)
        tienda.total_ganancia = sum((m.signo_ganancia for m in movs), Decimal("0"))
        tienda.total_ventas = sum(
            (
                m.monto
                for m in movs
                if m.tipo in (MovimientoMonetario.Tipo.VENTA, MovimientoMonetario.Tipo.INGRESO)
            ),
            Decimal("0"),
        )
        tienda.usuarios_cantidad = tienda.miembros.filter(activo=True).count()
        tienda.reputacion_datos = reputacion_de_tienda(tienda)
    invitaciones = list(
        InvitacionTienda.objects.select_related("tienda", "usuario", "creada_por").all()[:30]
    )
    for invitacion in invitaciones:
        invitacion.url_completa = request.build_absolute_uri(invitacion.url_registro)
    return render(
        request,
        "multitienda/tiendas.html",
        {
            **marco(request),
            "tiendas": lista,
            "invitaciones": invitaciones,
            "porcentaje_global": porcentaje_global(),
            "titulo_seccion": "Tiendas",
        },
    )


@login_required
def tienda_form(request: HttpRequest, pk: Optional[int] = None) -> HttpResponse:
    """Alta o edición de una tienda; al crear, de una vez con su administrador."""
    _exigir_control(request)
    objeto = get_object_or_404(Tienda, pk=pk) if pk else Tienda()
    if request.method == "POST":
        formulario = FormularioTienda(request.POST, instance=objeto)
        if formulario.is_valid():
            with transaction.atomic():
                tienda = formulario.save()
                if pk is None:
                    from .contabilidad import preparar_contabilidad

                    preparar_contabilidad(tienda)
                if formulario.cleaned_data.get("admin_username"):
                    from .servicios import rol_administrador_de_tienda

                    rol = formulario.cleaned_data.get("admin_role") or rol_administrador_de_tienda()
                    administrador = _crear_administrador(
                        tienda=tienda,
                        datos=formulario.cleaned_data,
                        rol=rol,
                    )
                    if administrador is not None:
                        enviar_correo_seguro(
                            enviar_tienda_creada, tienda, administrador, request
                        )
            messages.success(request, f"Tienda «{tienda.nombre}» guardada.")
            return redirect("multitienda:tienda_editar", pk=tienda.pk)
        messages.error(request, "Revise lo que está marcado en rojo.")
    else:
        formulario = FormularioTienda(instance=objeto)
    return render(
        request,
        "multitienda/tienda_form.html",
        {
            **marco(request),
            "formulario": formulario,
            "tienda": objeto,
            "es_nueva": pk is None,
            "titulo_seccion": "Nueva tienda" if pk is None else f"Editar {objeto.nombre}",
        },
    )


@login_required
def tienda_detalle(request: HttpRequest, pk: int) -> HttpResponse:
    """Una tienda: sus datos, su porcentaje, sus usuarios y sus últimos movimientos."""
    _exigir_control(request)
    tienda = get_object_or_404(
        Tienda.objects.select_related("administrador"), pk=pk
    )
    if request.method == "POST":
        accion = request.POST.get("accion")
        if accion == "porcentaje":
            valor = (request.POST.get("porcentaje_ganancia") or "").strip().replace(",", ".")
            if not valor:
                tienda.porcentaje_ganancia = None
                tienda.save(update_fields=["porcentaje_ganancia", "actualizada"])
                messages.success(request, "La tienda usará el porcentaje general.")
            else:
                try:
                    numero_valor = Decimal(valor)
                    if numero_valor < 0 or numero_valor > 100:
                        raise InvalidOperation
                except InvalidOperation:
                    messages.error(request, "El porcentaje debe estar entre 0 y 100.")
                else:
                    tienda.porcentaje_ganancia = numero_valor
                    tienda.save(update_fields=["porcentaje_ganancia", "actualizada"])
                    messages.success(request, "Porcentaje de la tienda guardado.")
            return redirect("multitienda:tienda_detalle", pk=tienda.pk)
        if accion == "estado":
            tienda.activa = not tienda.activa
            tienda.save(update_fields=["activa", "actualizada"])
            messages.info(
                request,
                f"«{tienda.nombre}» quedó {'activa' if tienda.activa else 'inactiva'}.",
            )
            return redirect("multitienda:tienda_detalle", pk=tienda.pk)

    movimientos = list(tienda.movimientos.select_related("creado_por")[:25])
    resumen = _resumen(tienda.movimientos.all())
    return render(
        request,
        "multitienda/tienda_detalle.html",
        {
            **marco(request),
            "tienda": tienda,
            "movimientos": movimientos,
            "resumen": resumen,
            "porcentaje_aplicado": porcentaje_de(tienda),
            "porcentaje_global": porcentaje_global(),
            "miembros": tienda.miembros.select_related("usuario").order_by("usuario__username"),
            "reputacion": reputacion_de_tienda(tienda),
            "titulo_seccion": tienda.nombre,
        },
    )


@login_required
@require_POST
def tienda_eliminar(request: HttpRequest, pk: int) -> HttpResponse:
    """Elimina una tienda si no tiene movimientos monetarios que la respalden."""
    _exigir_control(request)
    tienda = get_object_or_404(Tienda, pk=pk)
    nombre = tienda.nombre
    try:
        tienda.delete()
    except ProtectedError:
        messages.error(
            request,
            f"«{nombre}» no se puede eliminar porque tiene movimientos monetarios "
            "registrados. Desactívela en su lugar.",
        )
        return redirect("multitienda:tienda_detalle", pk=pk)
    messages.success(request, f"Tienda «{nombre}» eliminada.")
    return redirect("multitienda:tiendas")


@login_required
@require_POST
def tienda_bienvenida(request: HttpRequest) -> HttpResponse:
    """Envía el correo de bienvenida a todas las tiendas que tienen contacto."""
    _exigir_control(request)
    resultado = enviar_bienvenida_a_tiendas(request=request)
    enviados = resultado["enviados"]
    if enviados:
        messages.success(
            request,
            f"Correo de bienvenida enviado a {enviados} "
            f"{'tienda' if enviados == 1 else 'tiendas'}.",
        )
    errores = resultado["errores"]
    if errores:
        messages.error(
            request,
            f"No se pudo enviar la bienvenida a {len(errores)} "
            f"{'tienda' if len(errores) == 1 else 'tiendas'}.",
        )
    if not enviados and not errores:
        messages.info(
            request,
            "No hay tiendas con un correo de contacto para enviar la bienvenida.",
        )
    return redirect("multitienda:tiendas")


@login_required
def correos(request: HttpRequest) -> HttpResponse:
    """Correos personalizados del administrador con la plantilla base de Factiz."""
    _exigir_control(request)
    if request.method == "POST":
        formulario = FormularioCorreo(request.POST, request.FILES)
        if formulario.is_valid():
            datos = formulario.cleaned_data
            tienda_elegida = datos.get("tienda")
            destinos = destinatarios_para_correo(
                datos["destinatarios"],
                tienda=tienda_elegida,
                correo=datos.get("correo") or "",
            )
            if not destinos:
                messages.error(
                    request,
                    "No hay destinatarios con correo para la selección elegida.",
                )
            else:
                imagen_url = _guardar_imagen_correo(datos.get("imagen"), request)
                html = contenido_a_html(datos.get("mensaje") or "")
                enviados, errores = enviar_personalizado(
                    datos["asunto"],
                    destinos,
                    html,
                    imagen_url=imagen_url,
                    tienda=tienda_elegida,
                    request=request,
                )
                if enviados:
                    messages.success(
                        request,
                        f"Correo enviado a {enviados} "
                        f"{'destinatario' if enviados == 1 else 'destinatarios'}.",
                    )
                if errores:
                    messages.error(
                        request,
                        f"No se pudo enviar el correo a {len(errores)} "
                        f"{'destinatario' if len(errores) == 1 else 'destinatarios'}.",
                    )
                return redirect("multitienda:correos")
        else:
            messages.error(request, "Revise lo que está marcado en rojo.")
    else:
        formulario = FormularioCorreo()
    return render(
        request,
        "multitienda/correos.html",
        {
            **marco(request),
            "formulario": formulario,
            "titulo_seccion": "Correos",
        },
    )


def _guardar_imagen_correo(archivo: Any, request: HttpRequest) -> str:
    if not archivo:
        return ""
    import os
    import uuid

    from django.core.files.storage import default_storage

    extension = os.path.splitext(archivo.name)[1].lower() or ".jpg"
    ruta = default_storage.save(f"correos/{uuid.uuid4().hex}{extension}", archivo)
    return url_absoluta(default_storage.url(ruta), request)


def _gestionar_correos_de_tienda(
    request: HttpRequest, tienda: Tienda, volver_url: str, *, es_control: bool = False
) -> HttpResponse:
    if request.method == "POST":
        accion = (request.POST.get("accion") or "").strip()
        if accion == "bienvenida_tienda":
            contacto = destinatario_de_tienda(tienda)
            enviados = enviar_correo_seguro(
                enviar_bienvenida_tienda, tienda, request
            )
            if enviados:
                messages.success(
                    request,
                    f"Bienvenida enviada a {contacto or 'el contacto de la tienda'}.",
                )
            else:
                messages.error(
                    request,
                    "No se pudo enviar la bienvenida: la tienda no tiene un correo "
                    "de contacto o falló el envío.",
                )
            return redirect(volver_url)
        if accion == "bienvenida":
            enviados, errores = enviar_bienvenida_compradores_tienda(
                tienda, request=request
            )
            if enviados:
                messages.success(
                    request,
                    f"Bienvenida enviada a {enviados} "
                    f"{'comprador' if enviados == 1 else 'compradores'} de "
                    f"{tienda.nombre}.",
                )
            if errores:
                messages.error(
                    request,
                    f"No se pudo enviar la bienvenida a {len(errores)} "
                    f"{'comprador' if len(errores) == 1 else 'compradores'}.",
                )
            if not enviados and not errores:
                messages.info(
                    request,
                    "Todavía no hay compradores con correo en esta tienda.",
                )
            return redirect(volver_url)
        formulario = FormularioCorreoTienda(request.POST, request.FILES)
        if formulario.is_valid():
            datos = formulario.cleaned_data
            destinos = destinatarios_para_correo(
                datos["destinatarios"],
                tienda=tienda,
                correo=datos.get("correo") or "",
            )
            if not destinos:
                messages.error(
                    request,
                    "No hay destinatarios con correo para la selección elegida.",
                )
            else:
                imagen_url = _guardar_imagen_correo(datos.get("imagen"), request)
                html = contenido_a_html(datos.get("mensaje") or "")
                enviados, errores = enviar_personalizado(
                    datos["asunto"],
                    destinos,
                    html,
                    imagen_url=imagen_url,
                    tienda=tienda,
                    request=request,
                )
                if enviados:
                    messages.success(
                        request,
                        f"Correo enviado a {enviados} "
                        f"{'destinatario' if enviados == 1 else 'destinatarios'}.",
                    )
                if errores:
                    messages.error(
                        request,
                        f"No se pudo enviar el correo a {len(errores)} "
                        f"{'destinatario' if len(errores) == 1 else 'destinatarios'}.",
                    )
                return redirect(volver_url)
        else:
            messages.error(request, "Revise lo que está marcado en rojo.")
    else:
        formulario = FormularioCorreoTienda(
            initial={"destinatarios": "tienda"} if es_control else None
        )
    compradores = destinatarios_para_correo("compradores_tienda", tienda=tienda)
    return render(
        request,
        "multitienda/correos_tienda.html",
        {
            **marco(request),
            "tienda": tienda,
            "formulario": formulario,
            "volver_url": volver_url,
            "es_control": es_control,
            "contacto_tienda": destinatario_de_tienda(tienda),
            "compradores_cantidad": len(compradores),
            "titulo_seccion": f"Correos · {tienda.nombre}",
        },
    )


@login_required
def correos_tienda(request: HttpRequest, slug: Optional[str] = None) -> HttpResponse:
    """Correos de la tienda: bienvenida a sus compradores y mensajes propios."""
    redireccion = _volver_al_control(request)
    if redireccion is not None:
        return redireccion
    tienda = _tienda_con_permiso(
        request, slug, "mi_tienda", escritura=request.method == "POST"
    )
    return _gestionar_correos_de_tienda(
        request,
        tienda,
        reverse("multitienda:correos_tienda", args=[tienda.slug]),
    )


@login_required
def tienda_correos(request: HttpRequest, pk: int) -> HttpResponse:
    """Correos personalizados a una tienda concreta desde Control monetario."""
    _exigir_control(request)
    tienda = get_object_or_404(Tienda, pk=pk)
    return _gestionar_correos_de_tienda(
        request,
        tienda,
        reverse("multitienda:tienda_correos", args=[tienda.pk]),
        es_control=True,
    )


# --------------------------------------------------------- el administrador de tienda


@login_required
def mi_tienda(request: HttpRequest, slug: Optional[str] = None) -> HttpResponse:
    """Lo que ve el administrador de una tienda: su vitrina, sus usuarios y su dinero."""
    redireccion = _volver_al_control(request)
    if redireccion is not None:
        return redireccion
    tienda = _tienda_con_permiso(request, slug, "mi_tienda")
    permisos = de_la_peticion(request)
    es_admin = es_administrador_de_tienda(request.user, tienda)
    filtro, periodos = _periodo(request)
    movs = list(
        tienda.movimientos.filter(
            fecha__gte=filtro.desde, fecha__lte=filtro.hasta
        ).select_related("creado_por")
    )
    contexto = {
        **marco(request),
        "tienda": tienda,
        "filtro": filtro,
        "periodos": periodos,
        "resumen": _resumen(movs),
        "movimientos": movs[:10],
        "usuarios_cantidad": tienda.miembros.filter(activo=True).count(),
        "porcentaje_aplicado": porcentaje_de(tienda),
        "reputacion": reputacion_de_tienda(tienda),
        "titulo_seccion": tienda.nombre,
        "puede_configurar": es_admin or permisos.puede_leer("configuracion_tienda"),
        "puede_ver_usuarios": es_admin or permisos.puede_leer("usuarios_tienda"),
        "puede_editar_usuarios": es_admin or permisos.puede_escribir("usuarios_tienda"),
        "puede_ver_movimientos": es_admin or permisos.puede_leer("movimientos_tienda"),
    }
    return render(request, "multitienda/mi_tienda.html", contexto)


@login_required
def usuarios_tienda(request: HttpRequest, slug: Optional[str] = None) -> HttpResponse:
    """Los usuarios de la tienda, con su alta y edición en la misma ventana."""
    redireccion = _volver_al_control(request)
    if redireccion is not None:
        return redireccion
    tienda = _tienda_con_permiso(request, slug, "usuarios_tienda")
    permisos = de_la_peticion(request)
    es_admin = es_administrador_de_tienda(request.user, tienda)
    puede_escribir = es_admin or permisos.puede_escribir("usuarios_tienda")
    pueden_roles = es_admin or permisos.puede_leer("roles_tienda")
    persona = None
    abrir_modal = False

    if request.method == "POST":
        if not puede_escribir:
            exigir_escritura(request, "usuarios_tienda")
        usuario_id = (request.POST.get("usuario_id") or "").strip()
        if usuario_id:
            membresia = get_object_or_404(
                MiembroTienda.objects.select_related("usuario"),
                tienda=tienda,
                usuario_id=usuario_id,
            )
            persona = membresia.usuario
        formulario_usuario = FormularioUsuarioTienda(
            request.POST,
            tienda=tienda,
            persona=persona,
            instance=persona,
        )
        if formulario_usuario.is_valid():
            guardada = formulario_usuario.save()
            messages.success(
                request, f"Usuario «{guardada.username}» guardado en {tienda.nombre}."
            )
            return redirect("multitienda:usuarios_tienda", slug=tienda.slug)
        messages.error(request, "Revise lo que está marcado en rojo.")
        abrir_modal = True
    else:
        formulario_usuario = FormularioUsuarioTienda(tienda=tienda)
        abrir_modal = request.GET.get("nuevo") == "1"

    lista = (
        MiembroTienda.objects.filter(tienda=tienda)
        .select_related("usuario")
        .prefetch_related("usuario__roles")
        .order_by("usuario__username")
    )
    return render(
        request,
        "multitienda/usuarios_tienda.html",
        {
            **marco(request),
            "tienda": tienda,
            "miembros": lista,
            "formulario_usuario": formulario_usuario,
            "usuario_editado": persona,
            "abrir_modal_usuario": abrir_modal and puede_escribir,
            "puede_escribir_usuarios": puede_escribir,
            "puede_ver_roles": pueden_roles,
            "titulo_seccion": f"Usuarios de {tienda.nombre}",
        },
    )


@login_required
def roles_tienda(request: HttpRequest, slug: Optional[str] = None) -> HttpResponse:
    """Los roles de permisos propios de la tienda."""
    redireccion = _volver_al_control(request)
    if redireccion is not None:
        return redireccion
    tienda = _tienda_con_permiso(request, slug, "roles_tienda")
    permisos = de_la_peticion(request)
    es_admin = es_administrador_de_tienda(request.user, tienda)
    roles = list(roles_de_tienda(tienda))
    for rol in roles:
        rol.etiqueta = etiqueta_de_rol(rol)
        rol.cuantos_usuarios = rol.usuarios.count()
        rol.cuantas_opciones = rol.permisos.count()
        rol.con_escritura = rol.permisos.filter(nivel=Nivel.ESCRITURA.value).count()
    return render(
        request,
        "multitienda/roles_tienda.html",
        {
            **marco(request),
            "tienda": tienda,
            "roles": roles,
            "puede_escribir_roles": es_admin or permisos.puede_escribir("roles_tienda"),
            "puede_ver_usuarios": es_admin or permisos.puede_leer("usuarios_tienda"),
            "titulo_seccion": f"Roles de {tienda.nombre}",
        },
    )


@login_required
def rol_tienda_form(
    request: HttpRequest, slug: Optional[str] = None, pk: Optional[int] = None
) -> HttpResponse:
    """Alta o edición de un rol de la tienda, con sus permisos."""
    from seguridad.forms import FormularioPermisos, casillas_del_formulario

    redireccion = _volver_al_control(request)
    if redireccion is not None:
        return redireccion
    tienda = _tienda_con_permiso(request, slug, "roles_tienda", escritura=True)
    objeto = (
        get_object_or_404(
            RolTienda.objects.select_related("rol", "tienda"),
            pk=pk,
            tienda=tienda,
        )
        if pk
        else None
    )
    es_nuevo = objeto is None
    opciones = opciones_para_roles_de_tienda()

    if request.method == "POST":
        formulario_rol = FormularioRolTienda(request.POST)
        formulario_permisos = FormularioPermisos(
            request.POST, rol=objeto.rol if objeto else None, opciones=opciones
        )
        if formulario_rol.is_valid() and formulario_permisos.is_valid():
            datos = formulario_rol.cleaned_data
            try:
                with transaction.atomic():
                    if es_nuevo:
                        objeto = crear_rol_de_tienda(
                            tienda,
                            datos["nombre"],
                            datos.get("descripcion") or "",
                            datos.get("activo", True),
                        )
                    else:
                        guardar_rol_de_tienda(
                            objeto,
                            datos["nombre"],
                            datos.get("descripcion") or "",
                            datos.get("activo", True),
                        )
                    cuantas = formulario_permisos.guardar_en(objeto.rol)
            except Exception as error:  # noqa: BLE001
                messages.error(request, str(error))
            else:
                messages.success(
                    request,
                    f"Rol «{objeto.nombre}» guardado con {cuantas} permiso(s).",
                )
                return redirect(
                    "multitienda:rol_tienda_editar", slug=tienda.slug, pk=objeto.pk
                )
        else:
            for lista in formulario_rol.errors.values():
                for texto in lista:
                    messages.error(request, texto)
    else:
        formulario_rol = FormularioRolTienda(
            initial={
                "nombre": objeto.nombre if objeto else "",
                "descripcion": objeto.rol.descripcion if objeto else "",
                "activo": objeto.rol.activo if objeto else True,
            }
        )
        formulario_permisos = FormularioPermisos(
            rol=objeto.rol if objeto else None, opciones=opciones
        )

    return render(
        request,
        "multitienda/rol_tienda.html",
        {
            **marco(request),
            "tienda": tienda,
            "objeto": objeto,
            "es_nuevo": es_nuevo,
            "formulario_rol": formulario_rol,
            "formulario_permisos": formulario_permisos,
            "grupos": casillas_del_formulario(formulario_permisos),
            "titulo_seccion": "Nuevo rol" if es_nuevo else f"Editar {objeto.nombre}",
        },
    )


@login_required
def usuario_tienda_form(
    request: HttpRequest, slug: Optional[str] = None, pk: Optional[int] = None
) -> HttpResponse:
    """Crea o corrige un usuario de la tienda; nunca toca cuentas de otra tienda."""
    redireccion = _volver_al_control(request)
    if redireccion is not None:
        return redireccion
    tienda = _tienda_con_permiso(request, slug, "usuarios_tienda", escritura=True)
    persona = None
    if pk is not None:
        membresia = get_object_or_404(
            MiembroTienda.objects.select_related("usuario"), tienda=tienda, usuario_id=pk
        )
        persona = membresia.usuario
    if request.method == "POST":
        formulario = FormularioUsuarioTienda(
            request.POST,
            tienda=tienda,
            persona=persona,
            instance=persona,
        )
        if formulario.is_valid():
            guardada = formulario.save()
            messages.success(request, f"Usuario «{guardada.username}» guardado en {tienda.nombre}.")
            return redirect(
                "multitienda:usuario_tienda_editar", slug=tienda.slug, pk=guardada.pk
            )
        messages.error(request, "Revise lo que está marcado en rojo.")
    else:
        formulario = FormularioUsuarioTienda(tienda=tienda, persona=persona, instance=persona)
    return render(
        request,
        "multitienda/usuario_tienda_form.html",
        {
            **marco(request),
            "formulario": formulario,
            "tienda": tienda,
            "persona": persona,
            "es_nuevo": pk is None,
            "titulo_seccion": "Nuevo usuario" if pk is None else f"Editar {persona.username}",
        },
    )


@login_required
def movimientos_tienda(request: HttpRequest, slug: Optional[str] = None) -> HttpResponse:
    """El dinero de la propia tienda, solo para leer."""
    redireccion = _volver_al_control(request)
    if redireccion is not None:
        return redireccion
    tienda = _tienda_con_permiso(request, slug, "movimientos_tienda")
    filtro, periodos = _periodo(request)
    lista = list(
        _movimientos_filtrados(
            request, MovimientoMonetario.objects.filter(tienda=tienda), periodo=filtro, tienda=tienda
        )
    )
    paginador = Paginator(lista, 50)
    pagina = paginador.get_page(request.GET.get("page"))
    parametros = request.GET.copy()
    parametros.pop("page", None)
    return render(
        request,
        "multitienda/movimientos_tienda.html",
        {
            **marco(request),
            "tienda": tienda,
            "filtro": filtro,
            "periodos": periodos,
            "movimientos": pagina.object_list,
            "pagina": pagina,
            "resumen": _resumen(lista),
            "tipo_elegido": request.GET.get("tipo") or "",
            "tipos": MovimientoMonetario.Tipo.choices,
            "querystring": parametros.urlencode(),
            "titulo_seccion": f"Movimientos de {tienda.nombre}",
        },
    )


@login_required
def invitacion_nueva(request: HttpRequest) -> HttpResponse:
    """Verifica el RUC en el SRI y, si está activo, genera el enlace de registro."""
    _exigir_control(request)
    accion = (request.POST.get("accion") or "").strip()
    formulario = FormularioInvitacion(request.POST if request.method == "POST" else None)
    resultado = None
    problema = ""

    if request.method == "POST":
        if not formulario.is_valid():
            problema = "Escriba un RUC de 13 dígitos."
        else:
            ruc = formulario.cleaned_data["ruc"]
            if Tienda.objects.filter(ruc=ruc).exists():
                problema = "Ya hay una tienda registrada con ese RUC."
            else:
                resultado, problema = verificar_ruc_en_sri(ruc)
                if not problema and accion == "generar":
                    try:
                        invitacion = generar_invitacion(
                            ruc,
                            request.user,
                            resultado=resultado,
                            email=formulario.cleaned_data.get("email") or "",
                        )
                    except Exception as error:  # noqa: BLE001 - se le enseña el motivo al dueño
                        problema = str(error)
                    else:
                        try:
                            enviados = enviar_invitacion_tienda(
                                invitacion, request=request
                            )
                        except Exception:  # noqa: BLE001
                            logger.exception(
                                "No se pudo enviar el enlace de registro a %s",
                                invitacion.email,
                            )
                            enviados = 0
                        if enviados:
                            messages.success(
                                request,
                                "Enlace de registro creado y enviado por correo a "
                                f"{invitacion.email}. Es único y exclusivo para ese RUC.",
                            )
                        else:
                            messages.warning(
                                request,
                                "El enlace de registro quedó creado, pero no se pudo "
                                "enviar el correo. Cópielo y compártalo manualmente.",
                            )
                        return redirect("multitienda:tiendas")

    contribuyente = (
        resultado.datos if resultado is not None and resultado.encontrado else None
    )
    activo = bool(
        resultado is not None
        and resultado.encontrado
        and resultado.datos.activo
    )
    return render(
        request,
        "multitienda/invitacion_verificar.html",
        {
            **marco(request),
            "titulo_seccion": "Generar enlace de registro",
            "formulario": formulario,
            "contribuyente": contribuyente,
            "contribuyente_activo": activo,
            "avisos_sri": list(resultado.avisos) if resultado is not None else [],
            "problema": problema,
            "puede_generar": bool(activo and not problema),
        },
    )


@login_required
@require_POST
def invitacion_revocar(request: HttpRequest, pk: int) -> HttpResponse:
    """Anula un enlace pendiente para que ya no se pueda usar."""
    _exigir_control(request)
    invitacion = get_object_or_404(InvitacionTienda, pk=pk)
    if invitacion.estado == InvitacionTienda.Estado.PENDIENTE:
        revocar_invitacion(invitacion)
        messages.info(request, f"El enlace del RUC {invitacion.ruc} quedó revocado.")
    else:
        messages.warning(request, "Ese enlace ya no estaba pendiente.")
    return redirect("multitienda:tiendas")


def registro_tienda(request: HttpRequest, token: Any) -> HttpResponse:
    """Registro público de una tienda desde su enlace único por RUC."""
    from django.shortcuts import render

    invitacion = get_object_or_404(InvitacionTienda, token=token)
    if not invitacion.disponible:
        return render(
            request,
            "multitienda/registro.html",
            {"invitacion": invitacion, "disponible": False},
            status=410 if invitacion.estado == InvitacionTienda.Estado.USADO else 404,
        )

    if request.method == "POST":
        formulario = FormularioRegistroTienda(request.POST, invitacion=invitacion)
        if formulario.is_valid():
            try:
                tienda, usuario = formulario.guardar()
            except Exception as error:  # noqa: BLE001
                messages.error(request, str(error))
                return render(
                    request,
                    "multitienda/registro.html",
                    {
                        "invitacion": invitacion,
                        "disponible": True,
                        "formulario": formulario,
                    },
                )
            enviar_correo_seguro(
                enviar_tienda_creada, tienda, usuario, request
            )
            login(
                request,
                usuario,
                backend="django.contrib.auth.backends.ModelBackend",
            )
            saludo = (
                f"¡Bienvenido, {usuario.first_name.strip()}!"
                if (usuario.first_name or "").strip()
                else "¡Bienvenido!"
            )
            messages.success(
                request,
                f"{saludo} «{tienda.nombre}» quedó activada con su usuario administrador. "
                "Ya puede configurar su tienda, invitar a su equipo y empezar a vender.",
            )
            return redirect("multitienda:mi_tienda", slug=tienda.slug)
        messages.error(request, "Revise lo que está marcado en rojo.")
    else:
        formulario = FormularioRegistroTienda(invitacion=invitacion)

    return render(
        request,
        "multitienda/registro.html",
        {"invitacion": invitacion, "disponible": True, "formulario": formulario},
    )


@login_required
def mi_tienda_config(request: HttpRequest, slug: Optional[str] = None) -> HttpResponse:
    """Configuración de la vitrina de la propia tienda, por su administrador."""
    redireccion = _volver_al_control(request)
    if redireccion is not None:
        return redireccion
    tienda = _tienda_con_permiso(
        request, slug, "configuracion_tienda", escritura=request.method == "POST"
    )
    permisos = de_la_peticion(request)
    es_admin = es_administrador_de_tienda(request.user, tienda)
    if request.method == "POST":
        formulario = FormularioConfiguracionTienda(request.POST, instance=tienda)
        if formulario.is_valid():
            guardada = formulario.save()
            messages.success(
                request, f"La configuración de «{guardada.nombre}» quedó guardada."
            )
            return redirect("multitienda:mi_tienda_config", slug=guardada.slug)
        messages.error(request, "Revise lo que está marcado en rojo.")
    else:
        formulario = FormularioConfiguracionTienda(instance=tienda)
    return render(
        request,
        "multitienda/mi_tienda_config.html",
        {
            **marco(request),
            "tienda": tienda,
            "formulario": formulario,
            "puede_escribir_configuracion": (
                es_admin or permisos.puede_escribir("configuracion_tienda")
            ),
            "titulo_seccion": "Datos de la tienda",
        },
    )


# ------------------------------------------------------------------ ayudas


def _rol_por_omision(nombre: str) -> Optional[Any]:
    return Rol.objects.filter(nombre=nombre, activo=True).first()


def _crear_administrador(*, tienda: Tienda, datos: Dict[str, Any], rol: Optional[Any]) -> Any:
    Persona = get_user_model()
    anterior = tienda.administrador
    usuario = Persona.objects.create_user(
        username=datos["admin_username"],
        email=datos.get("admin_email") or "",
        password=datos.get("admin_password") or None,
        first_name=datos.get("admin_first_name") or "",
        last_name=datos.get("admin_last_name") or "",
        is_active=True,
    )
    MiembroTienda.objects.update_or_create(
        tienda=tienda,
        usuario=usuario,
        defaults={"rol": MiembroTienda.Rol.ADMINISTRADOR, "activo": True},
    )
    tienda.administrador = usuario
    tienda.save(update_fields=["administrador", "actualizada"])
    if anterior is not None and anterior.pk != usuario.pk:
        MiembroTienda.objects.filter(
            tienda=tienda, usuario=anterior, rol=MiembroTienda.Rol.ADMINISTRADOR
        ).update(rol=MiembroTienda.Rol.VENDEDOR)
    if rol is not None:
        asignar_rol_de_tienda(tienda, usuario, rol)
    return usuario
