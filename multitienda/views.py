"""Las pantallas de multitienda y del control monetario.

Dos puertas:

* **Control de la plataforma** (``/panel_usuario/multitienda/``): el dueño ve todas las
  tiendas, todos los movimientos y la ganancia que deja cada venta; fija el
  porcentaje general y el de cada tienda.
* **Mi tienda** (``/panel_usuario/mi-tienda/``): el administrador de una tienda crea y
  edita sus usuarios y ve el movimiento de su propio negocio.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Dict, Iterable, List, Optional

from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from personalize_options import ajustes
from personalize_options.models import Rol

from facturero.marco import marco

from .forms import (
    FormularioConfiguracionTienda,
    FormularioInvitacion,
    FormularioMovimiento,
    FormularioPorcentaje,
    FormularioRegistroTienda,
    FormularioTienda,
    FormularioUsuarioTienda,
)
from .models import (
    InvitacionTienda,
    MiembroTienda,
    MovimientoMonetario,
    Tienda,
)
from .servicios import (
    AJUSTE_PORCENTAJE,
    calcular_ganancia,
    es_administrador_de_tienda,
    porcentaje_de,
    porcentaje_global,
    puede_controlar,
    reputacion_de_tienda,
    generar_invitacion,
    registrar_movimiento,
    revocar_invitacion,
    tienda_de_usuario,
    verificar_ruc_en_sri,
)

__all__ = [
    "control",
    "guardar_porcentaje_global",
    "invitacion_nueva",
    "invitacion_revocar",
    "mi_tienda_config",
    "mi_tienda",
    "movimiento_nuevo",
    "movimientos",
    "movimientos_tienda",
    "tienda_detalle",
    "tienda_form",
    "registro_tienda",
    "tiendas",
    "usuario_tienda_form",
    "usuarios_tienda",
]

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


def _tienda_administrada(request: HttpRequest) -> Tienda:
    if not request.user.is_authenticated:
        raise PermissionDenied("Inicie sesión para entrar a su tienda.")
    tienda = tienda_de_usuario(request.user)
    if tienda is None or not es_administrador_de_tienda(request.user, tienda):
        raise PermissionDenied("Esta pantalla es del administrador de la tienda.")
    return tienda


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
            return redirect("multitienda:movimientos")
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
                if formulario.cleaned_data.get("admin_username"):
                    from .servicios import rol_administrador_de_tienda

                    rol = formulario.cleaned_data.get("admin_role") or rol_administrador_de_tienda()
                    _crear_administrador(
                        tienda=tienda,
                        datos=formulario.cleaned_data,
                        rol=rol,
                    )
            messages.success(request, f"Tienda «{tienda.nombre}» guardada.")
            return redirect("multitienda:tienda_detalle", pk=tienda.pk)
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


# --------------------------------------------------------- el administrador de tienda


@login_required
def mi_tienda(request: HttpRequest) -> HttpResponse:
    """Lo que ve el administrador de una tienda: su vitrina, sus usuarios y su dinero."""
    redireccion = _volver_al_control(request)
    if redireccion is not None:
        return redireccion
    tienda = _tienda_administrada(request)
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
    }
    return render(request, "multitienda/mi_tienda.html", contexto)


@login_required
def usuarios_tienda(request: HttpRequest) -> HttpResponse:
    """Los usuarios de la tienda, con su alta y edición en la misma ventana."""
    redireccion = _volver_al_control(request)
    if redireccion is not None:
        return redireccion
    tienda = _tienda_administrada(request)
    persona = None
    abrir_modal = False

    if request.method == "POST":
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
            return redirect("multitienda:usuarios_tienda")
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
            "abrir_modal_usuario": abrir_modal,
            "titulo_seccion": f"Usuarios de {tienda.nombre}",
        },
    )


@login_required
def usuario_tienda_form(request: HttpRequest, pk: Optional[int] = None) -> HttpResponse:
    """Crea o corrige un usuario de la tienda; nunca toca cuentas de otra tienda."""
    redireccion = _volver_al_control(request)
    if redireccion is not None:
        return redireccion
    tienda = _tienda_administrada(request)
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
            return redirect("multitienda:usuarios_tienda")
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
def movimientos_tienda(request: HttpRequest) -> HttpResponse:
    """El dinero de la propia tienda, solo para leer."""
    redireccion = _volver_al_control(request)
    if redireccion is not None:
        return redireccion
    tienda = _tienda_administrada(request)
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
                        generar_invitacion(ruc, request.user, resultado=resultado)
                    except Exception as error:  # noqa: BLE001 - se le enseña el motivo al dueño
                        problema = str(error)
                    else:
                        messages.success(
                            request,
                            "Enlace de registro listo para compartir con el vendedor. "
                            "Es único y exclusivo para ese RUC.",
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
            return redirect("multitienda:mi_tienda")
        messages.error(request, "Revise lo que está marcado en rojo.")
    else:
        formulario = FormularioRegistroTienda(invitacion=invitacion)

    return render(
        request,
        "multitienda/registro.html",
        {"invitacion": invitacion, "disponible": True, "formulario": formulario},
    )


@login_required
def mi_tienda_config(request: HttpRequest) -> HttpResponse:
    """Configuración de la vitrina de la propia tienda, por su administrador."""
    redireccion = _volver_al_control(request)
    if redireccion is not None:
        return redireccion
    tienda = _tienda_administrada(request)
    if request.method == "POST":
        formulario = FormularioConfiguracionTienda(request.POST, instance=tienda)
        if formulario.is_valid():
            guardada = formulario.save()
            messages.success(
                request, f"La configuración de «{guardada.nombre}» quedó guardada."
            )
            return redirect("multitienda:mi_tienda")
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
            "titulo_seccion": "Configuración de la tienda",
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
        usuario.roles.add(rol)
    return usuario
