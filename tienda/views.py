"""Las pantallas de la tienda: la pública y la de los pedidos.

La tienda pública no pide sesión: enseña lo publicado, arma el carrito en la sesión
y deja un pedido. La pantalla de pedidos es de la aplicación, con su permiso: desde
ahí se revisa cada pedido y se arma la factura para emitirla en «Facturar».
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, urlencode

from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError
from django.core.paginator import Paginator
from django.utils.formats import number_format
from django.db.models import Count, Q, Sum
from django.http import FileResponse, Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST
from factec.django import conf
from factec.django.models import EstadoComprobante
from factec.excepciones import ErrorFacturacion, ErrorRevision
from factec.modelos import cuantizar
from personalize_options.decoradores import (
    exigir_escritura,
    requiere_lectura,
)

from facturero.documentos_sri import estado_de
from facturero.marco import marco
from multitienda.models import Tienda

from .carrito import Carrito, LineaDelCarrito
from .eventos import (
    acceso_al_chat,
    datos_de_mensaje,
    difundir_contador_sync,
    difundir_mensaje_sync,
    guardar_mensaje,
    marcar_leidos,
)
from . import envios as envios_servicios
from . import notificaciones
from .mensajerias import ConsultaTransportadoraError, empresas_para_json
from .forms import (
    FormularioCategoria,
    FormularioDireccionEntrega,
    FormularioEntradaComprador,
    FormularioEnvioPedido,
    FormularioEstadoEnvio,
    FormularioPedido,
    FormularioPerfilComprador,
    FormularioPregunta,
    FormularioRegistroComprador,
    FormularioResena,
    siguiente_seguro,
)
from .models import (
    Categoria,
    Conversacion,
    DireccionEntrega,
    Mensaje,
    MensajeAdjunto,
    Pedido,
    Pregunta,
    ProductoTienda,
    Resena,
    RespuestaPregunta,
)
from .servicios import (
    compras_sin_resenar,
    crear_pedido,
    datos_de_comprador,
    factura_del_pedido,
    guardar_datos_de_comprador,
    puede_resenar,
)

__all__ = [
    "enlace_viejo",
    "portada",
    "productos",
    "categoria",
    "producto",
    "carrito",
    "agregar",
    "actualizar_carrito",
    "linea_carrito",
    "buscar",
    "explorar",
    "ofertas",
    "confirmar",
    "gracias",
    "pedidos",
    "pedido",
    "facturar",
    "anular",
    "categorias",
    "categoria_form",
    "preguntar",
    "resenar",
    "seguimiento",
    "cuenta",
    "entrar",
    "registrar",
    "salir",
    "preguntas",
    "adjunto_chat",
    "mensajes",
    "mensajes_pendientes",
    "mensajes_nuevos",
    "mensajes_tienda_pendientes",
    "mensajes_tienda",
    "mensaje_tienda",
    "mensaje_tienda_nuevos",
    "mensaje_desde_pedido",
    "responder_pregunta",
    "responder_pregunta_vendedor",
    "publicar_pregunta",
    "resenas",
    "moderar_resena",
]


# ------------------------------------------------------------------ la tienda


#: Lo que se administra, que ahora vive en la trastienda.
DE_LA_TRASTIENDA = ("categorias", "pedidos", "preguntas", "resenas")


def _tienda(request: HttpRequest, tienda_slug: Optional[str] = None) -> Optional[Tienda]:
    """La tienda de la página: la del prefijo ``/<slug>/`` o la principal en la raíz."""
    if tienda_slug:
        tienda = get_object_or_404(Tienda, slug=tienda_slug, activa=True)
    else:
        tienda = Tienda.principal()
    request.tienda_actual = tienda
    request.prefijo_tienda = bool(tienda_slug)
    request.tienda_slug_actual = tienda.slug if tienda is not None else ""
    return tienda


def _en_tienda(consulta: Any, tienda: Optional[Tienda], campo: str = "tienda") -> Any:
    """Filtra por la tienda; la principal conserva lo que quedó sin tienda de antes."""
    if tienda is None:
        return consulta
    if tienda.es_principal:
        return consulta.filter(Q(**{campo: tienda}) | Q(**{f"{campo}__isnull": True}))
    return consulta.filter(**{campo: tienda})


def _categorias_con_productos(
    tienda: Optional[Tienda] = None, *, mercado: bool = False
) -> List[Categoria]:
    """Las categorías que de verdad tienen productos en este ámbito.

    En la vitrina de una tienda solo salen las categorías usadas por sus
    productos publicados (con sus categorías de arriba para conservar el árbol).
    En el mercado se miran todas las tiendas activas.
    """
    if mercado or tienda is None:
        publicados = _publicados_en_todas_las_tiendas()
    else:
        publicados = _en_tienda(ProductoTienda.objects.publicadas(), tienda)
    ids = set(
        publicados.exclude(categoria__isnull=True)
        .values_list("categoria_id", flat=True)
        .distinct()
    )
    if not ids:
        return []
    categorias = list(
        Categoria.objects.filter(activa=True)
        .select_related("padre")
        .prefetch_related("hijas")
        .order_by("orden", "nombre")
    )
    por_id = {categoria.pk: categoria for categoria in categorias}
    visibles = set()
    for cid in ids:
        actual = por_id.get(cid)
        while actual is not None and actual.pk not in visibles:
            visibles.add(actual.pk)
            actual = por_id.get(actual.padre_id) if actual.padre_id else None
    raices: List[Categoria] = []
    for categoria in categorias:
        if categoria.pk not in visibles:
            continue
        if categoria.padre_id is None or categoria.padre_id not in visibles:
            categoria.hijas_visibles = [
                hija for hija in categoria.hijas.all()
                if hija.activa and hija.pk in visibles
            ]
            raices.append(categoria)
    return raices


def _url(request: HttpRequest, nombre: str, **kwargs: Any) -> str:
    """La dirección de una pantalla pública, conservando el prefijo de la tienda."""
    if getattr(request, "prefijo_tienda", False):
        tienda = getattr(request, "tienda_actual", None)
        if tienda is not None:
            return reverse(f"tienda:{nombre}_tienda", kwargs={"tienda_slug": tienda.slug, **kwargs})
    return reverse(f"tienda:{nombre}", kwargs=kwargs)


def _espacio_de_trabajo(request: HttpRequest) -> Tuple[Optional[Tienda], bool]:
    """La tienda en la que trabaja el usuario y si puede mirar todas.

    El dueño de la plataforma ve todas las tiendas salvo que elija una; el usuario
    de una tienda solo ve la suya.
    """
    from multitienda.servicios import puede_controlar, tienda_de_usuario

    if puede_controlar(request.user):
        elegida = request.GET.get("tienda") or request.POST.get("tienda")
        if elegida and str(elegida).isdigit():
            return Tienda.objects.filter(pk=int(elegida)).first(), False
        return None, True
    return tienda_de_usuario(request.user), False


def enlace_viejo(request: HttpRequest, resto: str = "") -> HttpResponse:
    """Las direcciones de antes —``/tienda/...``— llevan a donde están ahora.

    La tienda se mudó a la raíz del dominio para que cualquiera pueda entrar sin
    escribir una dirección rara. Los enlaces que ya se habían repartido se quedan
    con la de antes, y esto los manda a su sitio en vez de dar un 404.

    ``resto`` viene de la dirección, así que se limpia: ``/tienda//otro-sitio``
    acababa redirigiendo fuera de la casa (``//otro-sitio`` es otro dominio).
    """
    limpio = resto.lstrip("/")
    primero = limpio.split("/")[0]
    destino = "/" + limpio
    if primero in DE_LA_TRASTIENDA:
        destino = "/panel_usuario/tienda/" + limpio
    return redirect(destino, permanent=True)


def portada(request: HttpRequest, tienda_slug: Optional[str] = None) -> HttpResponse:
    """La portada: el mercado (Factiz) en la raíz y la vitrina en cada tienda."""
    if tienda_slug is None:
        return _portada_del_mercado(request)
    tienda = _tienda(request, tienda_slug)
    publicados = list(
        _en_tienda(ProductoTienda.objects.publicadas(), tienda)
        .select_related("categoria")
        .prefetch_related("imagenes")
    )
    ofertas = [producto for producto in publicados if producto.oferta_vigente][:6]
    destacados = [producto for producto in publicados if producto.destacado][:8]
    son_destacados = bool(destacados)
    if not destacados:
        destacados = publicados[:8]

    vendidos = (
        _en_tienda(ProductoTienda.objects.publicadas(), tienda)
        .annotate(ventas=Sum("lineas_de_pedido__cantidad"))
        .filter(ventas__gt=0)
        .select_related("categoria")
        .prefetch_related("imagenes")
        .order_by("-ventas")[:6]
    )

    # El slider de la portada: primero lo destacado, y si no hay bastante, el
    # resto del catálogo. Solo entran los que tienen foto, que es lo que se ve.
    con_foto = [
        producto for producto in destacados + publicados if producto.imagen_principal
    ]
    diapositivas = []
    vistos_en_el_slider = set()
    for producto in con_foto:
        if producto.pk in vistos_en_el_slider:
            continue
        vistos_en_el_slider.add(producto.pk)
        diapositivas.append(producto)
        if len(diapositivas) == 6:
            break

    categorias = list(
        Categoria.objects.filter(activa=True, padre__isnull=True).prefetch_related("hijas")
    )
    for categoria in categorias:
        rama = set(categoria.con_descendientes())
        categoria.total_publicados = sum(
            1 for producto in publicados if producto.categoria_id in rama
        )

    contexto = {
        **_publico(tienda),
        "categorias": categorias,
        "precio_desde": min((producto.precio for producto in publicados), default=None),
        "ofertas": ofertas,
        "destacados": destacados,
        "vendidos": list(vendidos),
        "diapositivas": diapositivas,
        "son_destacados": son_destacados,
        "vistos": _ultimos_vistos(request, tienda),
        "total": len(publicados),
    }
    return render(request, "tienda/portada.html", contexto)


def _portada_del_mercado(request: HttpRequest) -> HttpResponse:
    """La portada de Factiz: lo publicado por todas las tiendas activas."""
    _tienda(request, None)
    publicados = list(
        _publicados_en_todas_las_tiendas()
        .select_related("tienda", "categoria")
        .prefetch_related("imagenes")
    )
    ofertas = [producto for producto in publicados if producto.oferta_vigente][:6]
    destacados = [producto for producto in publicados if producto.destacado][:8]
    son_destacados = bool(destacados)
    if not destacados:
        destacados = publicados[:8]

    vendidos = (
        _publicados_en_todas_las_tiendas()
        .annotate(ventas=Sum("lineas_de_pedido__cantidad"))
        .filter(ventas__gt=0)
        .select_related("tienda", "categoria")
        .prefetch_related("imagenes")
        .order_by("-ventas")[:6]
    )

    con_foto = [
        producto for producto in destacados + publicados if producto.imagen_principal
    ]
    diapositivas = []
    vistos_en_el_slider = set()
    for producto in con_foto:
        if producto.pk in vistos_en_el_slider:
            continue
        vistos_en_el_slider.add(producto.pk)
        diapositivas.append(producto)
        if len(diapositivas) == 6:
            break

    categorias = list(
        Categoria.objects.filter(activa=True, padre__isnull=True).prefetch_related("hijas")
    )
    for categoria in categorias:
        rama = set(categoria.con_descendientes())
        categoria.total_publicados = sum(
            1 for producto in publicados if producto.categoria_id in rama
        )

    contexto = {
        **_publico(None, mercado=True),
        "tiendas": _tiendas_publicas(),
        "categorias": categorias,
        "precio_desde": min((producto.precio for producto in publicados), default=None),
        "ofertas": ofertas,
        "destacados": destacados,
        "vendidos": list(vendidos),
        "diapositivas": diapositivas,
        "son_destacados": son_destacados,
        "vistos": _ultimos_vistos(request, None),
        "total": len(publicados),
    }
    return render(request, "tienda/portada.html", contexto)


def productos(request: HttpRequest, tienda_slug: Optional[str] = None) -> HttpResponse:
    """El catálogo completo de una tienda, o el del mercado si no hay prefijo."""
    tienda = _tienda(request, tienda_slug)
    if tienda_slug is None:
        publicados = (
            _publicados_en_todas_las_tiendas()
            .select_related("tienda", "categoria")
            .prefetch_related("imagenes")
        )
        return _listado(
            request,
            publicados,
            titulo="Todos los productos",
            tienda=None,
            alcance="todas",
            mostrar_tienda=True,
            tiendas_publicas=_tiendas_publicas(),
            mercado=True,
        )
    publicados = (
        _en_tienda(ProductoTienda.objects.publicadas(), tienda)
        .select_related("categoria")
        .prefetch_related("imagenes")
    )
    titulo = f"Productos de {tienda.nombre}" if tienda is not None else "Productos"
    return _listado(request, publicados, titulo=titulo, tienda=tienda)


def categoria(request: HttpRequest, slug: str, tienda_slug: Optional[str] = None) -> HttpResponse:
    """Lo publicado en una categoría o en cualquiera de sus subcategorías."""
    tienda = _tienda(request, tienda_slug)
    la_categoria = get_object_or_404(Categoria, slug=slug, activa=True)
    if tienda_slug is None:
        productos = (
            _publicados_en_todas_las_tiendas()
            .en_categoria(la_categoria)
            .select_related("tienda", "categoria")
            .prefetch_related("imagenes")
        )
        return _listado(
            request,
            productos,
            titulo=la_categoria.nombre,
            categoria=la_categoria,
            tienda=None,
            alcance="todas",
            mostrar_tienda=True,
            tiendas_publicas=_tiendas_publicas(),
            mercado=True,
        )
    productos = (
        _en_tienda(ProductoTienda.objects.en_categoria(la_categoria), tienda)
        .select_related("categoria")
        .prefetch_related("imagenes")
    )
    return _listado(
        request,
        productos,
        titulo=la_categoria.nombre,
        categoria=la_categoria,
        tienda=tienda,
    )


def _publicados_en_todas_las_tiendas() -> Any:
    """Lo publicado por las tiendas activas, sin mezclar tiendas inactivas.

    Los productos históricos sin tienda asignada cuentan como de la tienda
    principal, igual que en el catálogo de la raíz.
    """
    return ProductoTienda.objects.publicadas().filter(
        Q(tienda__activa=True) | Q(tienda__isnull=True)
    )


def _filtrar_por_texto(productos: Any, texto: str) -> Any:
    """Busca el texto en los mismos campos que el buscador de la tienda."""
    return productos.filter(
        Q(titulo__icontains=texto)
        | Q(descripcion__icontains=texto)
        | Q(resumen__icontains=texto)
        | Q(descripcion_larga__icontains=texto)
        | Q(codigo_principal__icontains=texto)
        | Q(codigo_auxiliar__icontains=texto)
    )


def _tiendas_publicas() -> List[Tienda]:
    """Las tiendas activas, con cuántos productos publicados tiene cada una."""
    return list(
        Tienda.objects.filter(activa=True)
        .annotate(
            total_publicados=Count(
                "productos",
                filter=Q(productos__publicado=True, productos__activo=True),
                distinct=True,
            )
        )
        .order_by("nombre", "pk")
    )


def _enlace_busqueda_en_tienda(request: HttpRequest, tienda: Tienda) -> str:
    """La búsqueda actual acotada a una tienda concreta, conservando q y filtros."""
    parametros = request.GET.copy()
    parametros.pop("page", None)
    parametros["alcance"] = "tienda"
    return (
        f"{reverse('tienda:buscar_tienda', kwargs={'tienda_slug': tienda.slug})}"
        f"?{parametros.urlencode()}"
    )


def _enlace_todas(request: HttpRequest) -> str:
    """La pestaña «Todas las tiendas» conserva la búsqueda y los filtros."""
    parametros = request.GET.copy()
    parametros.pop("page", None)
    parametros.pop("alcance", None)
    consulta = parametros.urlencode()
    base = reverse("tienda:buscar")
    return f"{base}?{consulta}" if consulta else base


def _enlace_tienda(request: HttpRequest) -> str:
    """La pestaña de la tienda actual busca solo en su catálogo."""
    parametros = request.GET.copy()
    parametros.pop("page", None)
    parametros["alcance"] = "tienda"
    return f"{_url(request, 'buscar')}?{parametros.urlencode()}"


def _contexto_de_alcance(request: HttpRequest, dentro_de_tienda: bool) -> Dict[str, str]:
    if not dentro_de_tienda:
        return {"enlace_todas": "", "enlace_tienda": ""}
    return {
        "enlace_todas": _enlace_todas(request),
        "enlace_tienda": _enlace_tienda(request),
    }


def buscar(request: HttpRequest, tienda_slug: Optional[str] = None) -> HttpResponse:
    """Los resultados de la barra de búsqueda.

    Como en un mercado en línea, la búsqueda mira todas las tiendas activas aunque
    se haya escrito desde la vitrina de una tienda concreta. La pestaña «Solo en
    esta tienda» permite acotarla cuando se quiere comprar solo ahí.
    """
    tienda = _tienda(request, tienda_slug)
    texto = (request.GET.get("q") or "").strip()
    solo_tienda = request.GET.get("alcance") == "tienda"
    if solo_tienda:
        productos = _en_tienda(ProductoTienda.objects.publicadas(), tienda)
        alcance = "tienda"
        mostrar_tienda = False
        titulo = f"Resultados para «{texto}»" if texto else "Explorar la tienda"
    else:
        productos = _publicados_en_todas_las_tiendas()
        alcance = "todas"
        mostrar_tienda = True
        titulo = (
            f"Resultados para «{texto}»"
            if texto
            else "Explorar todas las tiendas"
        )
    productos = productos.select_related("tienda", "categoria").prefetch_related(
        "imagenes"
    )
    if texto:
        productos = _filtrar_por_texto(productos, texto)
    return _listado(
        request,
        productos,
        titulo=titulo,
        q=texto,
        tienda=tienda,
        alcance=alcance,
        mostrar_tienda=mostrar_tienda,
        tiendas_publicas=_tiendas_publicas() if mostrar_tienda else None,
        mercado=not solo_tienda,
        **_contexto_de_alcance(request, tienda_slug is not None),
    )


def explorar(request: HttpRequest, tienda_slug: Optional[str] = None) -> HttpResponse:
    """El mercado completo: productos publicados por todas las tiendas activas."""
    tienda = _tienda(request, tienda_slug)
    texto = (request.GET.get("q") or "").strip()
    productos = (
        _publicados_en_todas_las_tiendas()
        .select_related("tienda", "categoria")
        .prefetch_related("imagenes")
    )
    if texto:
        productos = _filtrar_por_texto(productos, texto)
    titulo = f"Resultados para «{texto}»" if texto else "Explorar todas las tiendas"
    return _listado(
        request,
        productos,
        titulo=titulo,
        q=texto,
        tienda=tienda,
        alcance="todas",
        mostrar_tienda=True,
        tiendas_publicas=_tiendas_publicas(),
        mercado=True,
        **_contexto_de_alcance(request, tienda_slug is not None),
    )


def ofertas(request: HttpRequest, tienda_slug: Optional[str] = None) -> HttpResponse:
    """Lo que tiene una oferta vigente, en la tienda o en todo el mercado."""
    tienda = _tienda(request, tienda_slug)
    if tienda_slug is None:
        publicados = (
            _publicados_en_todas_las_tiendas()
            .select_related("tienda", "categoria")
            .prefetch_related("imagenes")
        )
        con_oferta = [producto for producto in publicados if producto.oferta_vigente]
        return _listado(
            request,
            con_oferta,
            titulo="Ofertas",
            tienda=None,
            alcance="todas",
            mostrar_tienda=True,
            tiendas_publicas=_tiendas_publicas(),
            mercado=True,
        )
    publicados = (
        _en_tienda(ProductoTienda.objects.publicadas(), tienda)
        .select_related("categoria")
        .prefetch_related("imagenes")
    )
    con_oferta = [producto for producto in publicados if producto.oferta_vigente]
    return _listado(request, con_oferta, titulo="Ofertas", tienda=tienda)


def _mensaje_del_producto(request: HttpRequest, el_producto: ProductoTienda) -> str:
    """El mensaje ya armado para WhatsApp y para el chat con la tienda."""
    foto = el_producto.imagen_principal
    imagen_url = request.build_absolute_uri(foto.imagen.url) if foto and foto.imagen else ""
    enlace = request.build_absolute_uri(el_producto.url_publica)
    lineas = [
        "Hola, quiero información del producto:",
        "",
        f"*{el_producto.nombre}*",
        f"Precio: $ {number_format(el_producto.precio, 2)}",
    ]
    if imagen_url:
        lineas.append(f"Foto: {imagen_url}")
    lineas.append(f"Enlace: {enlace}")
    return "\n".join(lineas)


def producto(request: HttpRequest, slug: str, tienda_slug: Optional[str] = None) -> HttpResponse:
    """La ficha de un producto publicado."""
    tienda = _tienda(request, tienda_slug)
    el_producto = get_object_or_404(
        _en_tienda(ProductoTienda.objects.publicadas(), tienda)
        .select_related("categoria")
        .prefetch_related("imagenes"),
        slug=slug,
    )
    relacionados = (
        _en_tienda(ProductoTienda.objects.en_categoria(el_producto.categoria), tienda)
        .exclude(pk=el_producto.pk)
        .prefetch_related("imagenes")[:5]
        if el_producto.categoria_id
        else []
    )
    resenas = list(el_producto.resenas.filter(aprobada=True))
    mi_resena = None
    if request.user.is_authenticated:
        mi_resena = (
            Resena.objects.filter(producto=el_producto, usuario=request.user)
            .order_by("-creada", "-pk")
            .first()
        )
    promedio = (
        round(sum(resena.calificacion for resena in resenas) / len(resenas), 1)
        if resenas
        else None
    )
    distribucion = [
        {
            "estrellas": nota,
            "cuantas": len([resena for resena in resenas if resena.calificacion == nota]),
            "porcentaje": round(
                len([resena for resena in resenas if resena.calificacion == nota])
                * 100
                / len(resenas)
            )
            if resenas
            else 0,
        }
        for nota in range(5, 0, -1)
    ]
    preguntas = list(
        el_producto.preguntas.filter(publicada=True)
        .exclude(respuesta="")
        .prefetch_related("respuestas")
    )
    _recordar_visto(request, el_producto, tienda)
    foto = el_producto.imagen_principal
    producto_url_absoluta = request.build_absolute_uri(el_producto.url_publica)
    producto_imagen_absoluta = (
        request.build_absolute_uri(foto.imagen.url) if foto and foto.imagen else ""
    )
    tienda_vendedora = el_producto.tienda or tienda
    whatsapp_url = ""
    if tienda_vendedora is not None and tienda_vendedora.whatsapp_digitos:
        mensaje = _mensaje_del_producto(request, el_producto)
        whatsapp_url = (
            f"https://wa.me/{tienda_vendedora.whatsapp_digitos}"
            f"?text={quote(mensaje, safe='')}"
        )
    contexto = {
        **_publico(tienda),
        "producto": el_producto,
        "producto_url_absoluta": producto_url_absoluta,
        "producto_imagen_absoluta": producto_imagen_absoluta,
        "whatsapp_url": whatsapp_url,
        "relacionados": relacionados,
        "resenas": resenas,
        "mi_resena": mi_resena,
        "puede_resenar": puede_resenar(request.user, el_producto),
        "promedio": promedio,
        "distribucion": distribucion,
        "preguntas": preguntas,
        "formulario_resena": FormularioResena(),
        "notas": list(FormularioResena.PALABRAS.items()),
    }
    return render(request, "tienda/producto.html", contexto)


#: Cuántos productos se guardan de lo que se va mirando.
VISTOS = 8


def _clave_vistos(tienda: Optional[Tienda]) -> str:
    if tienda is not None and not tienda.es_principal:
        return f"vistos_tienda_{tienda.slug}"
    return "vistos_tienda"


def _recordar_visto(
    request: HttpRequest, el_producto: ProductoTienda, tienda: Optional[Tienda] = None
) -> None:
    """Deja el producto al principio de lo último que se miró, sin repetirlo."""
    clave_vistos = _clave_vistos(tienda)
    vistos = [clave for clave in request.session.get(clave_vistos, []) if clave != el_producto.pk]
    request.session[clave_vistos] = [el_producto.pk, *vistos][:VISTOS]


def _ultimos_vistos(request: HttpRequest, tienda: Optional[Tienda] = None) -> List[ProductoTienda]:
    """Los productos que se miraron, en ese orden, de los que siguen publicados."""
    claves = request.session.get(_clave_vistos(tienda), [])
    if not claves:
        return []
    encontrados = {
        producto.pk: producto
        for producto in _en_tienda(ProductoTienda.objects.publicadas(), tienda)
        .filter(pk__in=claves)
        .select_related("categoria")
        .prefetch_related("imagenes")
    }
    return [encontrados[clave] for clave in claves if clave in encontrados]


def _listado(
    request: HttpRequest,
    productos: Any,
    *,
    titulo: str,
    categoria: Optional[Categoria] = None,
    q: str = "",
    tienda: Optional[Tienda] = None,
    alcance: str = "tienda",
    mostrar_tienda: bool = False,
    tiendas_publicas: Optional[List[Tienda]] = None,
    enlace_todas: str = "",
    enlace_tienda: str = "",
    mercado: bool = False,
) -> HttpResponse:
    """Pinta un listado con sus filtros, su orden y su paginación.

    Los filtros de precio se aplican sobre el precio con IVA, que es el que se ve;
    por eso se hace aquí y no en la consulta. Con el tamaño de un catálogo de tienda
    no se nota.
    """
    lista = list(productos)
    minimo = _precio_de(request.GET.get("min"))
    maximo = _precio_de(request.GET.get("max"))
    solo_stock = request.GET.get("stock") == "1"
    solo_oferta = request.GET.get("oferta") == "1"
    orden = request.GET.get("orden") or "relevantes"

    filtrados = []
    for producto in lista:
        if solo_stock and not producto.con_stock:
            continue
        if solo_oferta and not producto.oferta_vigente:
            continue
        if minimo is not None and producto.precio < minimo:
            continue
        if maximo is not None and producto.precio > maximo:
            continue
        filtrados.append(producto)

    if orden == "menor":
        filtrados.sort(key=lambda producto: (producto.precio, producto.nombre.lower()))
    elif orden == "mayor":
        filtrados.sort(key=lambda producto: (-producto.precio, producto.nombre.lower()))
    elif orden == "nombre":
        filtrados.sort(key=lambda producto: producto.nombre.lower())

    enlaces_por_tienda: Dict[Any, str] = {}
    if mostrar_tienda:
        for tienda_publica in tiendas_publicas or []:
            enlace = _enlace_busqueda_en_tienda(request, tienda_publica)
            enlaces_por_tienda[tienda_publica.pk] = enlace
            tienda_publica.enlace_busqueda = enlace
        for producto in filtrados:
            tienda_del_producto = getattr(producto, "tienda", None)
            if tienda_del_producto is not None:
                producto.enlace_tienda = enlaces_por_tienda.get(
                    tienda_del_producto.pk
                ) or _enlace_busqueda_en_tienda(request, tienda_del_producto)

    tiendas_resultados: List[Dict[str, Any]] = []
    if mostrar_tienda:
        agrupadas: Dict[Any, Dict[str, Any]] = {}
        for producto in filtrados:
            tienda_del_producto = getattr(producto, "tienda", None)
            clave = tienda_del_producto.pk if tienda_del_producto is not None else None
            if clave not in agrupadas:
                agrupadas[clave] = {
                    "tienda": tienda_del_producto,
                    "total": 0,
                    "enlace": getattr(producto, "enlace_tienda", ""),
                }
            agrupadas[clave]["total"] += 1
        tiendas_resultados = sorted(
            agrupadas.values(),
            key=lambda fila: (
                -fila["total"],
                (fila["tienda"].nombre if fila["tienda"] else "").lower(),
            ),
        )

    pagina = Paginator(filtrados, 24).get_page(request.GET.get("page"))
    parametros = request.GET.copy()
    parametros.pop("page", None)

    categorias_del_menu = (
        _categorias_con_productos(None, mercado=True)
        if (mercado or tienda is None)
        else _categorias_con_productos(tienda)
    )
    contexto = {
        **_publico_de(request, tienda, mercado=mercado),
        "categorias_del_menu": categorias_del_menu,
        "tienda_pagina": tienda,
        "nombre_tienda_pagina": tienda.nombre if tienda is not None else "",
        "titulo": titulo,
        "categoria": categoria,
        "productos": pagina.object_list,
        "pagina": pagina,
        "total": len(filtrados),
        "filtros": {
            "min": request.GET.get("min") or "",
            "max": request.GET.get("max") or "",
            "stock": solo_stock,
            "oferta": solo_oferta,
            "orden": orden,
            "q": q,
        },
        "querystring": parametros.urlencode(),
        "sin_filtros": not (
            minimo is not None
            or maximo is not None
            or solo_stock
            or solo_oferta
        ),
        "alcance": alcance,
        "en_global": mostrar_tienda and alcance == "todas",
        "mostrar_tienda": mostrar_tienda,
        "tiendas_publicas": tiendas_publicas or [],
        "tiendas_resultados": tiendas_resultados,
        "total_tiendas_resultados": len(tiendas_resultados),
        "enlace_todas": enlace_todas,
        "enlace_tienda": enlace_tienda,
        "busqueda_solo_tienda": alcance == "tienda"
        and bool(enlace_todas or enlace_tienda),
    }
    return render(request, "tienda/listado.html", contexto)


def _precio_de(valor: Optional[str]) -> Optional[Decimal]:
    """Un precio escrito a mano («10,50») o ``None`` si no hay."""
    if not valor or not str(valor).strip():
        return None
    try:
        return cuantizar(Decimal(str(valor).strip().replace(",", ".")))
    except (InvalidOperation, TypeError, ValueError):
        return None


def carrito(request: HttpRequest, tienda_slug: Optional[str] = None) -> HttpResponse:
    """Lo que lleva y cuánto suma."""
    tienda = _tienda(request, tienda_slug)
    el_carrito = Carrito(request)
    contexto = {**_publico_de(request, tienda), **_contexto_del_carrito(el_carrito)}
    return render(request, "tienda/carrito.html", contexto)


@require_POST
def agregar(request: HttpRequest, tienda_slug: Optional[str] = None) -> HttpResponse:
    """Suma un producto al carrito.

    Vuelve a la ficha si se pidió desde ella (``seguir``), y si no, al carrito: así
    añadir varias cosas no obliga a salir de la ficha.
    """
    tienda = _tienda(request, tienda_slug)
    el_producto = get_object_or_404(
        _en_tienda(ProductoTienda.objects.publicadas(), tienda),
        pk=request.POST.get("producto") or 0,
    )
    if not el_producto.con_stock:
        messages.error(request, f"«{el_producto.nombre}» está agotado.")
        return redirect(_url(request, "producto", slug=el_producto.slug))

    cantidad = _cantidad(request.POST.get("cantidad"))
    if cantidad <= 0:
        messages.error(request, "Escriba una cantidad mayor que cero.")
    else:
        Carrito(request).agregar(el_producto, cantidad)
        if request.POST.get("comprar"):
            return redirect(_url(request, "confirmar"))
        messages.success(request, f"«{el_producto.nombre}» está en el carrito.")

    if request.POST.get("seguir"):
        return redirect(_url(request, "producto", slug=el_producto.slug))
    return redirect(_url(request, "carrito"))


@require_POST
def actualizar_carrito(request: HttpRequest, tienda_slug: Optional[str] = None) -> HttpResponse:
    """Cambia las cantidades o saca una línea del carrito.

    Es la versión sin JavaScript: el carrito de verdad cambia la cantidad en el
    acto, contra :func:`linea_carrito`.
    """
    tienda = _tienda(request, tienda_slug)
    el_carrito = Carrito(request)
    quitar = request.POST.get("quitar")
    if quitar:
        el_carrito.quitar(quitar)
        messages.info(request, "Se quitó del carrito.")
        return redirect(_url(request, "carrito"))

    productos = _en_tienda(
        ProductoTienda.objects.filter(pk__in=_identificadores(request.POST)), tienda
    ).in_bulk()
    for identificador, el_producto in productos.items():
        el_carrito.fijar(
            el_producto, _cantidad(request.POST.get(f"cantidad_{identificador}"))
        )
    return redirect(_url(request, "carrito"))


@require_POST
def linea_carrito(request: HttpRequest, tienda_slug: Optional[str] = None) -> JsonResponse:
    """Deja una línea en la cantidad pedida y devuelve los totales.

    Lo llama el carrito mientras se escribe, para que el importe cambie sin pulsar
    nada. Con cantidad cero (o menos) la línea sale del carrito. Los importes van ya
    formateados, para que el número se vea igual que el que pinta la plantilla.
    """
    tienda = _tienda(request, tienda_slug)
    el_carrito = Carrito(request)
    try:
        el_producto = _en_tienda(ProductoTienda.objects.publicadas(), tienda).get(
            pk=int(request.POST.get("producto") or 0)
        )
    except (ProductoTienda.DoesNotExist, TypeError, ValueError):
        return JsonResponse(
            {"ok": False, "error": "Ese producto ya no está en la tienda."}, status=404
        )

    cantidad = _cantidad(request.POST.get("cantidad"))
    quitada = cantidad <= 0
    if quitada:
        el_carrito.quitar(el_producto.pk)
    else:
        if not el_producto.con_stock:
            return JsonResponse(
                {"ok": False, "error": f"«{el_producto.nombre}» está agotado."}, status=409
            )
        el_carrito.fijar(el_producto, cantidad)

    lineas = el_carrito.lineas()
    contexto = _contexto_del_carrito(el_carrito, lineas)
    linea = next((una for una in lineas if una.producto.pk == el_producto.pk), None)
    return JsonResponse(
        {
            "ok": True,
            "quitada": quitada,
            "cantidad": _numero(el_carrito.cantidad_de(el_producto)),
            "linea": number_format(linea.total, 2) if linea else None,
            "subtotal": number_format(contexto["subtotal"], 2),
            "iva": number_format(contexto["iva"], 2),
            "total": number_format(contexto["total"], 2),
            "unidades": _numero(el_carrito.unidades),
            "vacia": not lineas,
        }
    )


def confirmar(request: HttpRequest, tienda_slug: Optional[str] = None) -> HttpResponse:
    """Los datos de quien compra y el pedido definitivo."""
    tienda = _tienda(request, tienda_slug)
    el_carrito = Carrito(request)
    lineas = el_carrito.lineas()
    if not lineas:
        messages.info(request, "El carrito está vacío: elija algo primero.")
        return redirect(_url(request, "portada"))

    usuario = request.user if request.user.is_authenticated else None
    if request.method == "POST":
        formulario = FormularioPedido(request.POST, usuario=usuario)
        if formulario.is_valid():
            try:
                pedido = crear_pedido(
                    el_carrito,
                    formulario.cleaned_data,
                    tienda=tienda,
                    usuario=usuario,
                )
            except ValidationError as error:
                messages.error(request, error.messages[0])
            else:
                if usuario is not None:
                    guardar_datos_de_comprador(usuario, formulario.cleaned_data)
                notificaciones.notificar_pedido_creado(pedido, request=request)
                return redirect(_url(request, "gracias", referencia=pedido.referencia))
    else:
        iniciales: Dict[str, Any] = (
            datos_de_comprador(usuario) if usuario is not None else {}
        )
        formulario = FormularioPedido(initial=iniciales, usuario=usuario)

    contexto = {
        **_publico_de(request, tienda),
        **_contexto_del_carrito(el_carrito, lineas),
        "formulario": formulario,
    }
    return render(request, "tienda/confirmar.html", contexto)


def gracias(request: HttpRequest, referencia: Any, tienda_slug: Optional[str] = None) -> HttpResponse:
    """El acuse del pedido, por su referencia (no por el número de la fila)."""
    tienda = _tienda(request, tienda_slug)
    pedido = get_object_or_404(
        _en_tienda(
            Pedido.objects.select_related("cliente", "envio").prefetch_related("lineas"),
            tienda,
        ),
        referencia=referencia,
    )
    return render(request, "tienda/gracias.html", {**_publico_de(request, tienda), "pedido": pedido})


# ---------------------------------------------------------------- la cuenta


def _volver_de_la_cuenta(request: HttpRequest, tienda_slug: Optional[str] = None) -> str:
    """A dónde volver después de entrar o registrarse, dentro de esta tienda."""
    propuesto = request.POST.get("next") or request.GET.get("next")
    return siguiente_seguro(request, propuesto, _url(request, "portada"))


def _contexto_de_la_cuenta(
    request: HttpRequest, tienda: Optional[Tienda], **extra: Any
) -> Dict[str, Any]:
    contexto = {**_publico_de(request, tienda), **extra}
    return contexto


def cuenta(request: HttpRequest, tienda_slug: Optional[str] = None) -> HttpResponse:
    """La pantalla de la cuenta del comprador: sus datos y sus pedidos."""
    tienda = _tienda(request, tienda_slug)
    if not request.user.is_authenticated:
        return redirect(
            f"{_url(request, 'entrar')}?{urlencode({'next': request.get_full_path()})}"
        )
    correo = (request.user.email or "").strip()
    ambito_de_la_cuenta = tienda if tienda_slug is not None else None
    consulta_pedidos = _en_tienda(
        Pedido.objects.select_related("factura", "tienda", "envio").prefetch_related("lineas"),
        ambito_de_la_cuenta,
    )
    filtro_pedidos = Q(usuario=request.user)
    if correo:
        filtro_pedidos |= Q(email__iexact=correo)
    pedidos = consulta_pedidos.filter(filtro_pedidos).order_by("-creado", "-pk")

    direcciones = DireccionEntrega.objects.filter(usuario=request.user).order_by(
        "-predeterminada", "-actualizada", "-pk"
    )
    formulario_perfil = FormularioPerfilComprador(usuario=request.user)
    formulario_direccion = FormularioDireccionEntrega(usuario=request.user)
    direccion_editada = None
    panel_inicial = ""
    if request.method == "POST":
        accion = request.POST.get("accion") or ""
        if accion == "guardar_perfil":
            formulario_perfil = FormularioPerfilComprador(
                request.POST, usuario=request.user
            )
            if formulario_perfil.is_valid():
                formulario_perfil.save()
                messages.success(
                    request,
                    "Sus datos personales quedaron guardados. Se usarán para "
                    "completar sus próximos pedidos.",
                )
                return redirect(f"{_url(request, 'cuenta')}#panel-datos")
            panel_inicial = "panel-datos"
        elif accion == "guardar_direccion":
            direccion_id = request.POST.get("direccion_id") or ""
            if str(direccion_id).isdigit():
                direccion_editada = get_object_or_404(
                    DireccionEntrega, pk=int(direccion_id), usuario=request.user
                )
            formulario_direccion = FormularioDireccionEntrega(
                request.POST, instance=direccion_editada, usuario=request.user
            )
            if formulario_direccion.is_valid():
                direccion = formulario_direccion.save()
                messages.success(
                    request, f"La dirección «{direccion.alias}» quedó guardada."
                )
                return redirect(f"{_url(request, 'cuenta')}#panel-datos")
            panel_inicial = "panel-datos"
        elif accion == "eliminar_direccion":
            direccion = get_object_or_404(
                DireccionEntrega,
                pk=request.POST.get("direccion") or 0,
                usuario=request.user,
            )
            alias = direccion.alias
            era_predeterminada = direccion.predeterminada
            direccion.delete()
            if era_predeterminada:
                siguiente = (
                    DireccionEntrega.objects.filter(usuario=request.user)
                    .order_by("-actualizada", "-pk")
                    .first()
                )
                if siguiente is not None:
                    siguiente.predeterminada = True
                    siguiente.save(update_fields=["predeterminada", "actualizada"])
            messages.success(request, f"La dirección «{alias}» quedó eliminada.")
            return redirect(f"{_url(request, 'cuenta')}#panel-datos")
        elif accion == "predeterminada_direccion":
            direccion = get_object_or_404(
                DireccionEntrega,
                pk=request.POST.get("direccion") or 0,
                usuario=request.user,
            )
            DireccionEntrega.objects.filter(usuario=request.user).update(
                predeterminada=False
            )
            direccion.predeterminada = True
            direccion.save(update_fields=["predeterminada", "actualizada"])
            messages.success(
                request, f"«{direccion.alias}» quedó como dirección principal."
            )
            return redirect(f"{_url(request, 'cuenta')}#panel-datos")
        else:
            messages.error(request, "No se reconoció la acción.")
            panel_inicial = "panel-datos"
    else:
        editar_id = request.GET.get("editar_direccion") or ""
        if str(editar_id).isdigit():
            direccion_editada = direcciones.filter(pk=int(editar_id)).first()
            if direccion_editada is not None:
                formulario_direccion = FormularioDireccionEntrega(
                    instance=direccion_editada, usuario=request.user
                )
                panel_inicial = "panel-datos"
    preguntas = (
        Pregunta.objects.filter(usuario=request.user)
        .select_related("producto")
        .prefetch_related("respuestas")
        .order_by("-creada", "-pk")
    )
    pagina_preguntas = Paginator(preguntas, 5).get_page(
        request.GET.get("preguntas_pagina")
    )
    conversaciones = (
        Conversacion.objects.filter(usuario=request.user)
        .select_related("tienda")
        .prefetch_related("mensajes")
        .order_by("-actualizada", "-pk")
    )
    return render(
        request,
        "tienda/cuenta.html",
        _contexto_de_la_cuenta(
            request,
            tienda,
            pedidos=pedidos,
            preguntas=pagina_preguntas.object_list,
            total_preguntas=pagina_preguntas.paginator.count,
            pagina_preguntas=pagina_preguntas,
            conversaciones=conversaciones,
            direcciones=direcciones,
            formulario_perfil=formulario_perfil,
            formulario_direccion=formulario_direccion,
            direccion_editada=direccion_editada,
            panel_inicial=panel_inicial,
        ),
    )


def entrar(request: HttpRequest, tienda_slug: Optional[str] = None) -> HttpResponse:
    """La entrada a la cuenta del comprador desde la tienda pública."""
    tienda = _tienda(request, tienda_slug)
    siguiente = _volver_de_la_cuenta(request, tienda_slug)
    if request.user.is_authenticated:
        return redirect(siguiente)
    formulario = FormularioEntradaComprador(
        request.POST if request.method == "POST" else None, request=request
    )
    if request.method == "POST" and formulario.is_valid():
        login(request, formulario.cleaned_data["usuario"])
        messages.success(request, f"Bienvenido de nuevo, {_nombre_de(request.user)}.")
        return redirect(_volver_de_la_cuenta(request, tienda_slug))
    return render(
        request,
        "tienda/cuenta_entrar.html",
        _contexto_de_la_cuenta(request, tienda, formulario=formulario, next=siguiente),
    )


def registrar(request: HttpRequest, tienda_slug: Optional[str] = None) -> HttpResponse:
    """Crear una cuenta de comprador desde la tienda pública."""
    tienda = _tienda(request, tienda_slug)
    siguiente = _volver_de_la_cuenta(request, tienda_slug)
    if request.user.is_authenticated:
        return redirect(siguiente)
    formulario = FormularioRegistroComprador(
        request.POST if request.method == "POST" else None
    )
    if request.method == "POST" and formulario.is_valid():
        usuario = formulario.save()
        notificaciones.notificar_cuenta_comprador(usuario, tienda=tienda, request=request)
        login(request, usuario)
        messages.success(
            request,
            "Su cuenta quedó creada. Ya puede comprar más rápido y ver sus pedidos.",
        )
        return redirect(_volver_de_la_cuenta(request, tienda_slug))
    return render(
        request,
        "tienda/cuenta_registro.html",
        _contexto_de_la_cuenta(request, tienda, formulario=formulario, next=siguiente),
    )


def cambiar_clave(request: HttpRequest, tienda_slug: Optional[str] = None) -> HttpResponse:
    """Cambiar la clave de la cuenta de comprador desde la tienda."""
    from django.contrib.auth.forms import PasswordChangeForm

    tienda = _tienda(request, tienda_slug)
    if not request.user.is_authenticated:
        destino = request.get_full_path()
        return redirect(f"{_url(request, 'entrar')}?{urlencode({'next': destino})}")
    formulario = PasswordChangeForm(
        request.user, request.POST if request.method == "POST" else None
    )
    if request.method == "POST" and formulario.is_valid():
        usuario = formulario.save()
        update_session_auth_hash(request, usuario)
        messages.success(request, "Su clave quedó actualizada.")
        return redirect(_url(request, "cuenta"))
    return render(
        request,
        "tienda/cuenta_clave.html",
        _contexto_de_la_cuenta(request, tienda, formulario=formulario),
    )


def _nombre_de(usuario: Any) -> str:
    return (
        usuario.get_full_name()
        or getattr(usuario, "first_name", "")
        or getattr(usuario, "email", "")
        or usuario.get_username()
    )


@require_POST
def salir(request: HttpRequest, tienda_slug: Optional[str] = None) -> HttpResponse:
    """Cerrar la sesión del comprador y volver a la tienda."""
    tienda = _tienda(request, tienda_slug)
    if request.user.is_authenticated:
        logout(request)
        messages.info(request, "Su sesión se cerró. ¡Vuelva pronto!")
    return redirect(_url(request, "portada"))


@require_POST
def preguntar(request: HttpRequest, slug: str, tienda_slug: Optional[str] = None) -> HttpResponse:
    """Deja la pregunta de un comprador en la ficha del producto.

    Solo pregunta quien tiene sesión iniciada: el nombre y el correo salen de su
    cuenta, no se escriben a mano.
    """
    tienda = _tienda(request, tienda_slug)
    el_producto = get_object_or_404(
        _en_tienda(ProductoTienda.objects.publicadas(), tienda), slug=slug
    )
    destino = _url(request, "producto", slug=slug)
    if not request.user.is_authenticated:
        messages.info(
            request, "Inicie sesión o cree una cuenta para hacer su pregunta."
        )
        return redirect(f"{_url(request, 'entrar')}?{urlencode({'next': destino})}")
    formulario = FormularioPregunta(request.POST)
    if formulario.is_valid():
        pregunta = formulario.save(commit=False)
        pregunta.producto = el_producto
        pregunta.usuario = request.user
        pregunta.nombre = _nombre_de(request.user)[:120]
        pregunta.email = request.user.email or ""
        pregunta.save()
        notificaciones.notificar_pregunta_creada(pregunta, request=request)
        messages.success(
            request, "Su pregunta quedó enviada: la respuesta se publica aquí mismo."
        )
    else:
        messages.error(request, "Revise la pregunta: falta el texto o no se pudo enviar.")
    return redirect(destino)


@require_POST
def responder_pregunta(
    request: HttpRequest, slug: str, pk: int, tienda_slug: Optional[str] = None
) -> HttpResponse:
    """El comprador contesta a la respuesta del vendedor en la ficha."""
    tienda = _tienda(request, tienda_slug)
    el_producto = get_object_or_404(
        _en_tienda(ProductoTienda.objects.publicadas(), tienda), slug=slug
    )
    pregunta = get_object_or_404(
        Pregunta, pk=pk, producto=el_producto, publicada=True
    )
    destino = _url(request, "producto", slug=slug)
    if not request.user.is_authenticated:
        messages.info(
            request, "Inicie sesión o cree una cuenta para responder."
        )
        return redirect(f"{_url(request, 'entrar')}?{urlencode({'next': destino})}")
    if pregunta.usuario_id != request.user.pk:
        messages.error(request, "Solo quien hizo la pregunta puede responderla.")
        return redirect(destino)
    volver = siguiente_seguro(request, request.POST.get("next"), destino)
    texto = (request.POST.get("texto") or "").strip()
    if not texto:
        messages.error(request, "Escriba su respuesta.")
    else:
        respuesta = RespuestaPregunta.objects.create(
            pregunta=pregunta,
            usuario=request.user,
            nombre=_nombre_de(request.user)[:120],
            texto=texto[:2000],
            es_vendedor=False,
        )
        notificaciones.notificar_respuesta_comprador(
            pregunta, respuesta, request=request
        )
        messages.success(request, "Su respuesta quedó publicada en la ficha.")
    return redirect(volver)


@require_POST
def resenar(request: HttpRequest, slug: str, tienda_slug: Optional[str] = None) -> HttpResponse:
    """Deja una reseña; se publica cuando se aprueba.

    Cada comprador con sesión puede calificar un producto una sola vez: su cuenta
    es la que identifica la opinión, también si queda pendiente de revisión.
    """
    tienda = _tienda(request, tienda_slug)
    el_producto = get_object_or_404(
        _en_tienda(ProductoTienda.objects.publicadas(), tienda), slug=slug
    )
    destino = _url(request, "producto", slug=slug)
    if not request.user.is_authenticated:
        messages.info(
            request, "Inicie sesión o cree una cuenta para dejar su opinión."
        )
        return redirect(f"{_url(request, 'entrar')}?{urlencode({'next': destino})}")
    if not puede_resenar(request.user, el_producto):
        if Resena.objects.filter(producto=el_producto, usuario=request.user).exists():
            messages.info(
                request,
                "Ya calificó este producto. Podrá comentarlo de nuevo cuando lo compre otra vez.",
            )
        else:
            messages.info(
                request, "Solo puede dejar una opinión si compró este producto."
            )
        return redirect(destino)
    formulario = FormularioResena(request.POST)
    if formulario.is_valid():
        resena = formulario.save(commit=False)
        resena.producto = el_producto
        resena.usuario = request.user
        resena.pedido = compras_sin_resenar(request.user, el_producto).first()
        resena.nombre = _nombre_de(request.user)[:120]
        resena.email = request.user.email or ""
        try:
            resena.save()
        except IntegrityError:
            messages.info(
                request,
                "Ya calificó este producto. Podrá comentarlo de nuevo cuando lo compre otra vez.",
            )
        else:
            notificaciones.notificar_resena_creada(resena, request=request)
            messages.success(
                request, "Gracias por la opinión: se publicará cuando la revisemos."
            )
    else:
        messages.error(request, "Revise la reseña: falta la calificación o el comentario.")
    return redirect(destino)


def seguimiento(request: HttpRequest, tienda_slug: Optional[str] = None) -> HttpResponse:
    """El estado de un pedido, con su número y el correo o la identificación."""
    tienda = _tienda(request, tienda_slug)
    numero = (request.GET.get("numero") or "").strip()
    contacto = (request.GET.get("contacto") or "").strip()
    pedido = None
    buscado = bool(numero or contacto)
    if buscado:
        ambito_del_seguimiento = tienda if tienda_slug is not None else None
        pedido = _pedido_buscado(numero, contacto, ambito_del_seguimiento)
    contexto = {
        **_publico_de(request, tienda),
        "pedido": pedido,
        "buscado": buscado,
        "numero": numero,
        "contacto": contacto,
    }
    return render(request, "tienda/seguimiento.html", contexto)


def _pedido_buscado(
    numero: str, contacto: str, tienda: Optional[Tienda] = None
) -> Optional[Pedido]:
    """El pedido que coincide con el número y el correo o la identificación."""
    if not numero or not contacto:
        return None
    limpio = numero.upper().replace("P-", "").strip().lstrip("0")
    if not limpio.isdigit():
        return None
    return (
        _en_tienda(Pedido.objects.select_related("factura", "envio"), tienda)
        .prefetch_related("lineas")
        .filter(pk=int(limpio))
        .filter(Q(email__iexact=contacto) | Q(identificacion=contacto))
        .first()
    )


# ----------------------------------------------------------- las categorías


def _exigir_categorias_globales(request: HttpRequest) -> None:
    """Las categorías son de la plataforma; una tienda solo las usa al publicar."""
    from multitienda.servicios import puede_controlar

    if not puede_controlar(request.user):
        raise PermissionDenied(
            "Las categorías del mercado las administra la plataforma."
        )


@login_required
def categorias(request: HttpRequest) -> HttpResponse:
    """El árbol global de categorías, compartido por todas las tiendas."""
    _exigir_categorias_globales(request)
    lista = (
        Categoria.objects.select_related("padre")
        .annotate(cuantos=Count("productos"))
        .order_by("orden", "nombre")
    )
    contexto = {
        **marco(request),
        "categorias": lista,
        "cuantas": lista.count(),
        "activas": lista.filter(activa=True).count(),
    }
    return render(request, "tienda/categorias.html", contexto)


@login_required
def categoria_form(request: HttpRequest, pk: Optional[int] = None) -> HttpResponse:
    """Crear o corregir una categoría global del mercado."""
    _exigir_categorias_globales(request)
    objeto = get_object_or_404(Categoria, pk=pk) if pk else Categoria()
    if request.method == "POST":
        formulario = FormularioCategoria(request.POST, request.FILES, instance=objeto)
        if formulario.is_valid():
            guardada = formulario.save()
            messages.success(request, f"«{guardada.nombre}» quedó guardada.")
            return redirect("gestion_tienda:categoria_editar", pk=guardada.pk)
        messages.error(request, "Revise lo que está marcado en rojo.")
    else:
        formulario = FormularioCategoria(instance=objeto)

    contexto = {
        **marco(request),
        "formulario": formulario,
        "categoria": objeto,
        "es_nueva": pk is None,
    }
    return render(request, "tienda/categoria_form.html", contexto)


# --------------------------------------------------------------- los pedidos


@login_required
@requiere_lectura("pedidos")
def pedidos(request: HttpRequest) -> HttpResponse:
    """Los pedidos de la tienda, con lo que falta por facturar delante."""
    tienda, _todas = _espacio_de_trabajo(request)
    lista = _en_tienda(Pedido.objects.select_related("cliente", "factura"), tienda)
    estado = request.GET.get("estado") or ""
    texto = (request.GET.get("q") or "").strip()

    if estado == "pendientes":
        lista = lista.filter(anulado=False, factura__isnull=True)
    elif estado == "en_facturacion":
        lista = lista.filter(
            anulado=False, factura__isnull=False, factura__comprobante__isnull=True
        )
    elif estado == "facturados":
        lista = lista.filter(
            anulado=False, factura__comprobante__estado=EstadoComprobante.AUTORIZADO
        )
    elif estado == "anulados":
        lista = lista.filter(anulado=True)
    if texto:
        lista = lista.filter(
            Q(nombre__icontains=texto) | Q(identificacion__icontains=texto)
        )

    contexto = {
        **marco(request),
        "pedidos": lista,
        "estado": estado,
        "q": texto,
        "cuantos": lista.count(),
        "sin_facturar": _en_tienda(
            Pedido.objects.filter(anulado=False, factura__isnull=True), tienda
        ).count(),
        "tienda_trabajo": tienda,
    }
    return render(request, "tienda/pedidos.html", contexto)


@login_required
@requiere_lectura("pedidos")
def pedido(request: HttpRequest, pk: int) -> HttpResponse:
    """Un pedido, con lo que se pidió, lo que se cobra y su envío."""
    tienda, _todas = _espacio_de_trabajo(request)
    el_pedido = get_object_or_404(
        _en_tienda(
            Pedido.objects.select_related("cliente", "factura", "envio").prefetch_related(
                "lineas__producto"
            ),
            tienda,
        ),
        pk=pk,
    )
    envio = envios_servicios.crear_envio_para_pedido(el_pedido, request.user)
    if el_pedido.factura_id:
        envios_servicios.sincronizar_documento_sustento(el_pedido, request.user)
        envio.refresh_from_db()
    formulario_envio = FormularioEnvioPedido(instance=envio, tienda=tienda)
    formulario_estado = FormularioEstadoEnvio(
        initial={
            "estado": envio.estado,
            "estado_transportadora": envio.estado_transportadora,
        }
    )

    tab_inicial = "panel-pedido"
    if request.method == "POST":
        exigir_escritura(request, "pedidos")
        accion = request.POST.get("accion") or ""
        if accion in {"guardar_envio", "emitir_guia"}:
            tab_inicial = "panel-envio"
            formulario_envio = FormularioEnvioPedido(
                request.POST, instance=envio, tienda=tienda
            )
            if formulario_envio.is_valid():
                envio = formulario_envio.save()
                envios_servicios.sincronizar_guia(envio, request.user)
                if accion == "guardar_envio":
                    messages.success(
                        request,
                        "Datos de envío guardados. La guía de remisión quedó actualizada.",
                    )
                    return redirect(
                        f"{reverse('gestion_tienda:pedido', args=[el_pedido.pk])}#envio"
                    )
                try:
                    registro = envios_servicios.emitir_guia(envio, request.user)
                except ValidationError as error:
                    messages.error(
                        request,
                        error.messages[0] if error.messages else str(error),
                    )
                except ErrorRevision as error:
                    messages.error(request, f"No se emitió la guía: {error}")
                except ErrorFacturacion as error:
                    messages.error(request, f"Falló la emisión de la guía: {error}")
                else:
                    if registro.autorizado:
                        messages.success(
                            request,
                            f"Guía de remisión {registro.secuencial} autorizada por el SRI.",
                        )
                    elif getattr(registro, "mensajes", None):
                        for aviso in registro.mensajes:
                            messages.warning(request, aviso.get("mensaje") or str(aviso))
                    else:
                        messages.warning(
                            request,
                            f"La guía quedó en {estado_de(registro)}. "
                            "Puede reintentar desde aquí.",
                        )
                    return redirect(
                        f"{reverse('gestion_tienda:pedido', args=[el_pedido.pk])}#envio"
                    )
            else:
                messages.error(request, "Revise los datos de envío.")
        elif accion == "cambiar_estado":
            tab_inicial = "panel-seguimiento"
            formulario_estado = FormularioEstadoEnvio(request.POST)
            if formulario_estado.is_valid():
                try:
                    envio = envios_servicios.cambiar_estado(
                        envio,
                        formulario_estado.cleaned_data["estado"],
                        formulario_estado.cleaned_data.get("nota") or "",
                        request.user,
                        estado_transportadora=(
                            formulario_estado.cleaned_data.get("estado_transportadora")
                            or None
                        ),
                    )
                except ValidationError as error:
                    messages.error(request, error.messages[0])
                else:
                    messages.success(
                        request,
                        f"Estado del envío actualizado a «{envio.get_estado_display()}».",
                    )
                    return redirect(
                        f"{reverse('gestion_tienda:pedido', args=[el_pedido.pk])}#seguimiento"
                    )
            else:
                messages.error(request, "Revise el estado del envío.")
        elif accion == "consultar_estado":
            tab_inicial = "panel-envio"
            estado_antes = envio.estado
            try:
                envio, resultado = envios_servicios.consultar_estado_transportadora(
                    envio, request.user
                )
            except ValidationError as error:
                messages.error(
                    request,
                    error.messages[0] if error.messages else str(error),
                )
            except ConsultaTransportadoraError as error:
                messages.error(request, str(error))
            else:
                if envio.estado != estado_antes:
                    messages.success(
                        request,
                        "El estado del envío cambió a «"
                        f"{envio.get_estado_display()}» según "
                        f"{envio.empresa_transporte or 'la transportadora'}.",
                    )
                else:
                    messages.info(
                        request,
                        f"{envio.empresa_transporte or 'La transportadora'} informa: "
                        f"{envio.estado_transportadora or 'sin novedades'}.",
                    )
                return redirect(
                    f"{reverse('gestion_tienda:pedido', args=[el_pedido.pk])}#envio"
                )
        else:
            messages.error(request, "No se reconoció la acción.")

    return render(
        request,
        "tienda/pedido.html",
        {
            **marco(request),
            "pedido": el_pedido,
            "envio": envio,
            "formulario_envio": formulario_envio,
            "formulario_estado": formulario_estado,
            "cambios_envio": envio.cambios.select_related("usuario")[:30],
            "empresas_mensajeria": empresas_para_json(),
            "tab_inicial": tab_inicial,
        },
    )


@login_required
@requiere_lectura("pedidos")
@require_POST
def facturar(request: HttpRequest, pk: int) -> HttpResponse:
    """Arma la factura del pedido y la abre para revisarla y emitirla."""
    exigir_escritura(request, "pedidos")
    tienda, _todas = _espacio_de_trabajo(request)
    el_pedido = get_object_or_404(_en_tienda(Pedido.objects.all(), tienda), pk=pk)
    if el_pedido.factura_id:
        messages.info(request, "Ese pedido ya tiene factura.")
        return redirect("gestion_tienda:pedido", pk=pk)
    try:
        factura = factura_del_pedido(el_pedido, usuario=request.user)
    except ValidationError as error:
        messages.error(request, error.messages[0])
        return redirect("gestion_tienda:pedido", pk=pk)
    messages.info(
        request, "La factura quedó lista: revísela y emítala cuando esté conforme."
    )
    return redirect("facturacion:editar_factura", pk=factura.pk)


@login_required
@requiere_lectura("pedidos")
@require_POST
def anular(request: HttpRequest, pk: int) -> HttpResponse:
    """Deja el pedido sin efecto; el pedido no se borra."""
    exigir_escritura(request, "pedidos")
    tienda, _todas = _espacio_de_trabajo(request)
    el_pedido = get_object_or_404(_en_tienda(Pedido.objects.all(), tienda), pk=pk)
    if el_pedido.factura_id:
        messages.error(request, "No se anula un pedido que ya tiene factura.")
    else:
        el_pedido.anulado = True
        el_pedido.save(update_fields=["anulado"])
        try:
            from multitienda.servicios import registrar_anulacion_de_pedido

            registrar_anulacion_de_pedido(el_pedido, request.user)
        except Exception:  # noqa: BLE001
            pass
        notificaciones.notificar_pedido_anulado(el_pedido, request=request)
        messages.success(request, "El pedido quedó anulado.")
    return redirect("gestion_tienda:pedido", pk=pk)


# ------------------------------------------------------------------ ayudas


def _publico_de(
    request: HttpRequest,
    tienda: Optional[Tienda] = None,
    *,
    mercado: Optional[bool] = None,
) -> Dict[str, Any]:
    """Usa la marca del mercado en las rutas raíz y la de la tienda con prefijo."""
    if mercado is None:
        mercado = not getattr(request, "prefijo_tienda", False)
    return _publico(tienda, mercado=mercado)


def _publico(tienda: Optional[Tienda] = None, *, mercado: bool = False) -> Dict[str, Any]:
    """Lo que lleva la cabecera y el pie de la tienda en todas sus pantallas.

    En las pantallas del mercado —explorar todas las tiendas y la búsqueda que mira
    todas— la marca es la de Factiz, no la del emisor de una tienda concreta.
    """
    if mercado:
        return {
            "emisor": None,
            "logo_empresa": "",
            "tienda_actual": None,
            "nombre_tienda": "Factiz",
            "reputacion_tienda": None,
            "categorias_del_menu": [],
            "mercado": True,
        }
    emisor = conf.configuracion_activa()
    reputacion = None
    if tienda is not None:
        try:
            from multitienda.servicios import reputacion_de_tienda

            reputacion = reputacion_de_tienda(tienda)
        except Exception:  # noqa: BLE001 - la reputación nunca tumba la vitrina
            reputacion = None
    if tienda is not None and not tienda.es_principal:
        nombre_tienda = tienda.nombre
    elif emisor is not None and getattr(emisor, "nombre_comercial", ""):
        nombre_tienda = emisor.nombre_comercial
    elif tienda is not None:
        nombre_tienda = tienda.nombre
    else:
        nombre_tienda = "Tienda en línea"
    return {
        "emisor": emisor,
        "logo_empresa": _logo_de_la_empresa(emisor),
        "tienda_actual": tienda,
        "nombre_tienda": nombre_tienda,
        "reputacion_tienda": reputacion,
        "categorias_del_menu": _categorias_con_productos(tienda),
        "mercado": False,
    }


def _logo_de_la_empresa(emisor: Any) -> str:
    """El logo que la empresa subió en su configuración del SRI, si lo hay.

    La tienda es del negocio, no de la aplicación: cuando hay logo propio se pone
    ese; si no, la plantilla se queda con el de Factiz.
    """
    from configuracion.models import LogoEmisor

    logo = LogoEmisor.de(emisor)
    return logo.url if logo is not None else ""


def _contexto_del_carrito(
    el_carrito: Carrito, lineas: Optional[List[LineaDelCarrito]] = None
) -> Dict[str, Any]:
    """Las líneas y los totales, calculados una sola vez."""
    lineas = el_carrito.lineas() if lineas is None else lineas
    subtotal = cuantizar(sum((linea.subtotal for linea in lineas), Decimal("0")))
    total = cuantizar(sum((linea.total for linea in lineas), Decimal("0")))
    return {
        "lineas": lineas,
        "subtotal": subtotal,
        "iva": cuantizar(total - subtotal),
        "total": total,
        "carrito": el_carrito,
    }


def _numero(valor: Decimal) -> str:
    """Una cantidad sin ceros de más, para el carrito: 3 y no 3.000."""
    return format(valor.normalize(), "f")


def _cantidad(valor: Optional[str]) -> Decimal:
    """Una cantidad escrita a mano: admite coma y no se cae con una letra."""
    if valor is None:
        return Decimal("0")
    try:
        return cuantizar(Decimal(str(valor).strip().replace(",", ".")), 3)
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0")


def _identificadores(datos: Any) -> List[int]:
    """Los ids que trae el carrito en sus campos ``cantidad_<id>``."""
    ids: List[int] = []
    for clave in datos:
        if clave.startswith("cantidad_"):
            try:
                ids.append(int(clave.split("_", 1)[1]))
            except (TypeError, ValueError):
                continue
    return ids


# ------------------------------------------------------------ chat de la tienda


def _archivos_del_mensaje(request: HttpRequest) -> List[Any]:
    for clave in ("archivos", "archivo", "adjuntos", "adjunto"):
        archivos = request.FILES.getlist(clave)
        if archivos:
            return archivos
    return []


def _texto_de_validacion(error: Exception) -> str:
    if isinstance(error, ValidationError):
        mensajes = [str(mensaje) for mensaje in error.messages if str(mensaje).strip()]
        if mensajes:
            return " ".join(mensajes)
    return str(error).strip()


def _conversacion_del_usuario(request: HttpRequest, tienda: Tienda) -> Optional[Conversacion]:
    return (
        Conversacion.objects.filter(tienda=tienda, usuario=request.user)
        .select_related("tienda")
        .first()
    )


def _datos_de_mensaje(
    request: HttpRequest,
    mensaje: Mensaje,
    *,
    vista_vendedor: bool,
    nombre_vendedor: str = "",
) -> Dict[str, Any]:
    datos = datos_de_mensaje(mensaje)
    return {
        "id": mensaje.pk,
        "es_vendedor": mensaje.es_vendedor,
        "html": datos["html_vendedor"] if vista_vendedor else datos["html_cliente"],
    }


def _hilo_json(
    request: HttpRequest,
    conversacion: Conversacion,
    *,
    vista_vendedor: bool,
    nombre_vendedor: str = "",
    desde: int = 0,
) -> List[Dict[str, Any]]:
    mensajes = (
        conversacion.mensajes.filter(pk__gt=desde)
        .select_related("autor")
        .prefetch_related("adjuntos")
    )
    return [
        _datos_de_mensaje(
            request,
            mensaje,
            vista_vendedor=vista_vendedor,
            nombre_vendedor=nombre_vendedor,
        )
        for mensaje in mensajes
    ]


def mensajes(
    request: HttpRequest,
    tienda_slug: Optional[str] = None,
    pk: Optional[int] = None,
) -> HttpResponse:
    """La bandeja del comprador y el chat con una tienda.

    Dentro de una tienda se abre el hilo con esa tienda; en la raíz se listan
    todas las conversaciones de la cuenta. El comprador y el vendedor escriben por
    turnos y cada uno ve cuántos mensajes le quedan sin leer.
    """
    tienda_pagina: Optional[Tienda] = None
    if tienda_slug is not None:
        tienda_pagina = _tienda(request, tienda_slug)
    if not request.user.is_authenticated:
        return redirect(
            f"{_url(request, 'entrar')}?{urlencode({'next': request.get_full_path()})}"
        )

    conversacion: Optional[Conversacion] = None
    tienda_conversacion: Optional[Tienda] = None
    conversaciones: List[Conversacion] = []

    if tienda_slug is not None:
        tienda_conversacion = tienda_pagina
        conversacion = _conversacion_del_usuario(request, tienda_pagina)
        mercado = False
    elif pk is not None:
        conversacion = get_object_or_404(
            Conversacion.objects.select_related("tienda", "usuario"),
            pk=pk,
            usuario=request.user,
        )
        tienda_conversacion = conversacion.tienda
        mercado = True
    else:
        mercado = True

    conversaciones = list(
        Conversacion.objects.filter(usuario=request.user)
        .select_related("tienda")
        .prefetch_related("mensajes")
        .order_by("-actualizada", "-pk")
    )

    producto_consulta: Optional[ProductoTienda] = None
    pedido_consulta: Optional[Pedido] = None
    if tienda_conversacion is not None:
        producto_id = request.GET.get("producto")
        if producto_id:
            try:
                producto_consulta = (
                    _en_tienda(ProductoTienda.objects.publicadas(), tienda_conversacion)
                    .filter(pk=int(producto_id))
                    .first()
                )
            except (TypeError, ValueError):
                producto_consulta = None
        pedido_id = request.GET.get("pedido")
        if pedido_id:
            try:
                pedido_consulta = (
                    _en_tienda(Pedido.objects.all(), tienda_conversacion)
                    .filter(pk=int(pedido_id))
                    .filter(Q(usuario=request.user) | Q(email__iexact=request.user.email or ""))
                    .select_related("factura")
                    .first()
                )
            except (TypeError, ValueError):
                pedido_consulta = None

    if request.method == "POST":
        texto = (request.POST.get("texto") or "").strip()
        archivos = _archivos_del_mensaje(request)
        error_texto = ""
        if tienda_conversacion is None:
            error_texto = "Elija una tienda para enviar su mensaje."
        elif not texto and not archivos:
            error_texto = "Escriba su mensaje antes de enviarlo."

        if error_texto:
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"ok": False, "error": error_texto}, status=400)
            messages.error(request, error_texto)
        else:
            from .adjuntos import validar_adjuntos

            try:
                archivos = validar_adjuntos(archivos)
            except ValidationError as error:
                error_texto = _texto_de_validacion(error)
            if error_texto:
                if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                    return JsonResponse({"ok": False, "error": error_texto}, status=400)
                messages.error(request, error_texto)
            else:
                if conversacion is None:
                    conversacion, _creada = Conversacion.objects.get_or_create(
                        tienda=tienda_conversacion,
                        usuario=request.user,
                        defaults={
                            "nombre": _nombre_de(request.user)[:160],
                            "email": request.user.email or "",
                        },
                    )
                try:
                    mensaje = guardar_mensaje(
                        conversacion,
                        request.user,
                        texto[:2000],
                        es_vendedor=False,
                        archivos=archivos,
                    )
                except ValidationError as error:
                    error_texto = _texto_de_validacion(error)
                else:
                    difundir_mensaje_sync(mensaje)
                    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                        return JsonResponse(
                            {
                                "ok": True,
                                "mensaje": _datos_de_mensaje(
                                    request,
                                    mensaje,
                                    vista_vendedor=False,
                                    nombre_vendedor=tienda_conversacion.nombre,
                                ),
                                "conversacion_id": conversacion.pk,
                                "url_nuevos": reverse(
                                    "tienda:mensajes_nuevos", kwargs={"pk": conversacion.pk}
                                ),
                                "url_conversacion": (
                                    _url(request, "mensajes")
                                    if tienda_slug is not None
                                    else reverse(
                                        "tienda:mensaje", kwargs={"pk": conversacion.pk}
                                    )
                                ),
                                "ws_url": f"/ws/chat/{conversacion.pk}/",
                            }
                        )
                    if tienda_slug is not None:
                        destino = _url(request, "mensajes")
                    else:
                        destino = reverse("tienda:mensaje", kwargs={"pk": conversacion.pk})
                    return redirect(destino)
                if error_texto:
                    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                        return JsonResponse({"ok": False, "error": error_texto}, status=400)
                    messages.error(request, error_texto)

    if conversacion is not None:
        conversacion.mensajes.filter(
            es_vendedor=True, leido_por_cliente=False
        ).update(leido_por_cliente=True)
        hilo = list(
            conversacion.mensajes.select_related("autor").prefetch_related("adjuntos")
        )
    else:
        hilo = []

    texto_inicial = ""
    if not hilo:
        if producto_consulta is not None:
            texto_inicial = _mensaje_del_producto(request, producto_consulta)
        elif pedido_consulta is not None:
            texto_inicial = (
                f"Hola, quiero consultar sobre mi pedido {pedido_consulta.numero}."
            )

    contexto = {
        **_publico(tienda_pagina, mercado=mercado),
        "conversacion": conversacion,
        "conversaciones": conversaciones,
        "tienda_conversacion": tienda_conversacion,
        "hilo": hilo,
        "ultimo_mensaje_id": hilo[-1].pk if hilo else 0,
        "sin_leer": sum(c.no_leidos_para_cliente for c in conversaciones),
        "puede_iniciar": tienda_conversacion is not None,
        "producto_consulta": producto_consulta,
        "pedido_consulta": pedido_consulta,
        "texto_inicial": texto_inicial,
    }
    return render(request, "tienda/mensajes.html", contexto)


@login_required
def adjunto_chat(request: HttpRequest, pk: int) -> HttpResponse:
    """Sirve un archivo adjunto solo a quien participa en su conversación."""
    adjunto = get_object_or_404(
        MensajeAdjunto.objects.select_related("mensaje__conversacion"),
        pk=pk,
    )
    if acceso_al_chat(request.user, adjunto.mensaje.conversacion_id) is None:
        raise Http404("Ese archivo no está disponible.")
    try:
        archivo = adjunto.archivo.open("rb")
    except (FileNotFoundError, OSError, ValueError):
        raise Http404("El archivo ya no está disponible.")
    descargar = request.GET.get("descargar") == "1" or not adjunto.es_imagen
    respuesta = FileResponse(
        archivo,
        as_attachment=descargar,
        filename=adjunto.nombre,
        content_type=adjunto.tipo or "application/octet-stream",
    )
    respuesta["X-Content-Type-Options"] = "nosniff"
    respuesta["Cache-Control"] = "private, max-age=3600"
    return respuesta


@login_required
def mensajes_nuevos(request: HttpRequest, pk: int) -> JsonResponse:
    """Los mensajes que llegaron después de los que ya tiene abiertos el comprador."""
    conversacion = get_object_or_404(
        Conversacion.objects.select_related("tienda"),
        pk=pk,
        usuario=request.user,
    )
    try:
        desde = int(request.GET.get("desde") or 0)
    except (TypeError, ValueError):
        desde = 0
    total, grupo, vista = marcar_leidos(conversacion.pk, "cliente")
    difundir_contador_sync(grupo, total, vista)
    return JsonResponse(
        {
            "ok": True,
            "mensajes": _hilo_json(
                request,
                conversacion,
                vista_vendedor=False,
                nombre_vendedor=conversacion.tienda.nombre,
                desde=desde,
            ),
            "total_sin_leer": total,
        }
    )


@login_required
def mensajes_pendientes(request: HttpRequest) -> JsonResponse:
    """Aviso para la cabecera de la tienda: mensajes nuevos del vendedor."""
    pendientes = Mensaje.objects.filter(
        conversacion__usuario=request.user,
        es_vendedor=True,
        leido_por_cliente=False,
    ).select_related("conversacion", "conversacion__tienda")
    total = pendientes.count()
    ultimo = pendientes.order_by("-pk").first()
    datos: Dict[str, Any] = {"ok": True, "total": total}
    if ultimo is not None:
        datos.update(
            {
                "mensaje_id": ultimo.pk,
                "conversacion": ultimo.conversacion_id,
                "titulo": ultimo.conversacion.tienda.nombre,
                "texto": ultimo.resumen[:140],
                "url": reverse(
                    "tienda:mensaje", kwargs={"pk": ultimo.conversacion_id}
                ),
            }
        )
    return JsonResponse(datos)


@login_required
@requiere_lectura("mensajes_tienda")
def mensajes_tienda(request: HttpRequest) -> HttpResponse:
    """La bandeja del vendedor: todas las conversaciones de su tienda."""
    tienda, _todas = _espacio_de_trabajo(request)
    conversaciones = list(
        _en_tienda(
            Conversacion.objects.select_related("usuario", "tienda").prefetch_related(
                "mensajes"
            ),
            tienda,
            campo="tienda",
        ).order_by("-actualizada", "-pk")
    )
    if conversaciones:
        return mensaje_tienda(request, pk=conversaciones[0].pk)
    contexto = {
        **marco(request),
        "conversaciones": [],
        "cuantas": 0,
        "sin_leer": 0,
    }
    return render(request, "tienda/mensajes_tienda.html", contexto)


@login_required
@requiere_lectura("mensajes_tienda")
def mensaje_tienda(request: HttpRequest, pk: int) -> HttpResponse:
    """La conversación con un cliente, con sus pedidos a la vista."""
    tienda, _todas = _espacio_de_trabajo(request)
    conversacion = get_object_or_404(
        _en_tienda(
            Conversacion.objects.select_related("tienda", "usuario"),
            tienda,
            campo="tienda",
        ),
        pk=pk,
    )
    if request.method == "POST":
        exigir_escritura(request, "mensajes_tienda")
        texto = (request.POST.get("texto") or "").strip()
        archivos = _archivos_del_mensaje(request)
        error_texto = ""
        if not texto and not archivos:
            error_texto = "Escriba su respuesta antes de enviarla."
        else:
            from .adjuntos import validar_adjuntos

            try:
                archivos = validar_adjuntos(archivos)
            except ValidationError as error:
                error_texto = _texto_de_validacion(error)
            if not error_texto:
                try:
                    mensaje = guardar_mensaje(
                        conversacion,
                        request.user,
                        texto[:2000],
                        es_vendedor=True,
                        archivos=archivos,
                    )
                except ValidationError as error:
                    error_texto = _texto_de_validacion(error)
                else:
                    difundir_mensaje_sync(mensaje)
                    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                        return JsonResponse(
                            {
                                "ok": True,
                                "mensaje": _datos_de_mensaje(
                                    request,
                                    mensaje,
                                    vista_vendedor=True,
                                ),
                                "url_nuevos": reverse(
                                    "gestion_tienda:mensajes_nuevos",
                                    kwargs={"pk": conversacion.pk},
                                ),
                                "url_conversacion": reverse(
                                    "gestion_tienda:mensaje",
                                    kwargs={"pk": conversacion.pk},
                                ),
                                "ws_url": f"/ws/chat/{conversacion.pk}/",
                            }
                        )
                    messages.success(request, "El mensaje quedó enviado al cliente.")
                    return redirect("gestion_tienda:mensaje", pk=conversacion.pk)
        if error_texto:
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"ok": False, "error": error_texto}, status=400)
            messages.error(request, error_texto)
        return redirect("gestion_tienda:mensaje", pk=conversacion.pk)

    conversacion.mensajes.filter(
        es_vendedor=False, leido_por_vendedor=False
    ).update(leido_por_vendedor=True)
    hilo = list(
        conversacion.mensajes.select_related("autor").prefetch_related("adjuntos")
    )
    consulta_pedidos = Pedido.objects.filter(
        Q(usuario=conversacion.usuario)
        | Q(email__iexact=conversacion.email or "")
    )
    pedidos_cliente = list(
        _en_tienda(consulta_pedidos, tienda, campo="tienda")
        .select_related("factura")
        .order_by("-creado", "-pk")[:6]
    )
    conversaciones = list(
        _en_tienda(
            Conversacion.objects.select_related("usuario", "tienda").prefetch_related(
                "mensajes"
            ),
            tienda,
            campo="tienda",
        ).order_by("-actualizada", "-pk")
    )
    contexto = {
        **marco(request),
        "conversacion": conversacion,
        "conversaciones": conversaciones,
        "sin_leer": sum(
            c.no_leidos_para_vendedor for c in conversaciones
        ),
        "hilo": hilo,
        "ultimo_mensaje_id": hilo[-1].pk if hilo else 0,
        "pedidos_cliente": pedidos_cliente,
    }
    return render(request, "tienda/mensaje_tienda.html", contexto)


@login_required
@requiere_lectura("mensajes_tienda")
def mensaje_tienda_nuevos(request: HttpRequest, pk: int) -> JsonResponse:
    """Los mensajes nuevos de una conversación para el vendedor."""
    tienda, _todas = _espacio_de_trabajo(request)
    conversacion = get_object_or_404(
        _en_tienda(
            Conversacion.objects.select_related("tienda"),
            tienda,
            campo="tienda",
        ),
        pk=pk,
    )
    try:
        desde = int(request.GET.get("desde") or 0)
    except (TypeError, ValueError):
        desde = 0
    total, grupo, vista = marcar_leidos(conversacion.pk, "vendedor")
    difundir_contador_sync(grupo, total, vista)
    return JsonResponse(
        {
            "ok": True,
            "mensajes": _hilo_json(
                request,
                conversacion,
                vista_vendedor=True,
                desde=desde,
            ),
            "total_sin_leer": total,
        }
    )


@login_required
@requiere_lectura("mensajes_tienda")
def mensajes_tienda_pendientes(request: HttpRequest) -> JsonResponse:
    """Aviso para la trastienda: mensajes nuevos de los clientes de la tienda."""
    tienda, _todas = _espacio_de_trabajo(request)
    pendientes = _en_tienda(
        Mensaje.objects.filter(es_vendedor=False, leido_por_vendedor=False).select_related(
            "conversacion"
        ),
        tienda,
        campo="conversacion__tienda",
    )
    total = pendientes.count()
    ultimo = pendientes.order_by("-pk").first()
    datos: Dict[str, Any] = {"ok": True, "total": total}
    if ultimo is not None:
        datos.update(
            {
                "mensaje_id": ultimo.pk,
                "conversacion": ultimo.conversacion_id,
                "titulo": ultimo.conversacion.nombre,
                "texto": ultimo.resumen[:140],
                "url": reverse(
                    "gestion_tienda:mensaje", kwargs={"pk": ultimo.conversacion_id}
                ),
            }
        )
    return JsonResponse(datos)


@login_required
@requiere_lectura("mensajes_tienda")
def mensaje_desde_pedido(request: HttpRequest, pk: int) -> HttpResponse:
    """Abre el chat con quien hizo un pedido que sí tiene cuenta de comprador."""
    tienda, _todas = _espacio_de_trabajo(request)
    pedido = get_object_or_404(
        _en_tienda(Pedido.objects.all(), tienda, campo="tienda"), pk=pk
    )
    if not pedido.usuario_id:
        messages.error(
            request,
            "Ese pedido no tiene una cuenta de comprador con la que chatear.",
        )
        return redirect("gestion_tienda:pedido", pk=pedido.pk)
    exigir_escritura(request, "mensajes_tienda")
    tienda_conversacion = pedido.tienda or tienda or Tienda.principal()
    conversacion, _creada = Conversacion.objects.get_or_create(
        tienda=tienda_conversacion,
        usuario=pedido.usuario,
        defaults={
            "nombre": pedido.nombre or _nombre_de(pedido.usuario)[:160],
            "email": pedido.email or pedido.usuario.email or "",
        },
    )
    return redirect("gestion_tienda:mensaje", pk=conversacion.pk)


# ------------------------------------------------------ preguntas y reseñas


@login_required
@requiere_lectura("preguntas_tienda")
def preguntas(request: HttpRequest) -> HttpResponse:
    """Las preguntas de la tienda, con lo que falta por responder delante."""
    tienda, _todas = _espacio_de_trabajo(request)
    consulta = _en_tienda(
        Pregunta.objects.select_related("producto", "respondida_por").prefetch_related(
            "respuestas"
        ),
        tienda,
        campo="producto__tienda",
    )
    estado = request.GET.get("estado") or "sin_responder"
    if estado == "ocultas":
        lista = list(consulta.filter(publicada=False))
    elif estado == "respondidas":
        lista = [pregunta for pregunta in consulta if not pregunta.espera_vendedor]
    elif estado == "sin_responder":
        lista = [pregunta for pregunta in consulta if pregunta.espera_vendedor]
    else:
        lista = list(consulta)

    todas = list(
        _en_tienda(
            Pregunta.objects.all().prefetch_related("respuestas"),
            tienda,
            campo="producto__tienda",
        )
    )
    contexto = {
        **marco(request),
        "preguntas": lista,
        "estado": estado,
        "cuantas": len(lista),
        "sin_responder": len(
            [pregunta for pregunta in todas if pregunta.espera_vendedor]
        ),
    }
    return render(request, "tienda/preguntas.html", contexto)


@login_required
@requiere_lectura("preguntas_tienda")
@require_POST
def responder_pregunta_vendedor(request: HttpRequest, pk: int) -> HttpResponse:
    """Añade una respuesta del vendedor a la conversación de una pregunta."""
    exigir_escritura(request, "preguntas_tienda")
    tienda, _todas = _espacio_de_trabajo(request)
    pregunta = get_object_or_404(
        _en_tienda(Pregunta.objects.all(), tienda, campo="producto__tienda"), pk=pk
    )
    texto = (request.POST.get("respuesta") or "").strip()
    if not texto:
        messages.error(request, "Escriba la respuesta.")
    else:
        respuesta = pregunta.responder(texto, request.user)
        if respuesta is not None:
            notificaciones.notificar_respuesta_vendedor(
                pregunta, respuesta, request=request
            )
        messages.success(request, "La respuesta quedó publicada en la ficha.")
    return redirect("gestion_tienda:preguntas")


@login_required
@requiere_lectura("preguntas_tienda")
@require_POST
def publicar_pregunta(request: HttpRequest, pk: int) -> HttpResponse:
    """Muestra u oculta la pregunta sin borrarla."""
    exigir_escritura(request, "preguntas_tienda")
    tienda, _todas = _espacio_de_trabajo(request)
    pregunta = get_object_or_404(
        _en_tienda(Pregunta.objects.all(), tienda, campo="producto__tienda"), pk=pk
    )
    pregunta.publicada = not pregunta.publicada
    pregunta.save(update_fields=["publicada"])
    messages.success(
        request,
        "La pregunta quedó oculta." if not pregunta.publicada else "La pregunta quedó visible.",
    )
    return redirect("gestion_tienda:preguntas")


@login_required
@requiere_lectura("resenas_tienda")
def resenas(request: HttpRequest) -> HttpResponse:
    """Las reseñas, para aprobarlas o dejarlas fuera."""
    tienda, _todas = _espacio_de_trabajo(request)
    lista = _en_tienda(
        Resena.objects.select_related("producto"),
        tienda,
        campo="producto__tienda",
    )
    estado = request.GET.get("estado") or "pendientes"
    if estado == "pendientes":
        lista = lista.filter(aprobada=False)
    elif estado == "aprobadas":
        lista = lista.filter(aprobada=True)

    contexto = {
        **marco(request),
        "resenas": lista,
        "estado": estado,
        "cuantas": lista.count(),
        "pendientes": _en_tienda(
            Resena.objects.filter(aprobada=False), tienda, campo="producto__tienda"
        ).count(),
    }
    return render(request, "tienda/resenas.html", contexto)


@login_required
@requiere_lectura("resenas_tienda")
@require_POST
def moderar_resena(request: HttpRequest, pk: int) -> HttpResponse:
    """Aprueba o retira una reseña de la ficha."""
    exigir_escritura(request, "resenas_tienda")
    tienda, _todas = _espacio_de_trabajo(request)
    resena = get_object_or_404(
        _en_tienda(Resena.objects.all(), tienda, campo="producto__tienda"), pk=pk
    )
    resena.aprobada = request.POST.get("accion") == "aprobar"
    resena.save(update_fields=["aprobada"])
    notificaciones.notificar_resena_moderada(resena, request=request)
    messages.success(
        request,
        "La reseña quedó publicada." if resena.aprobada else "La reseña quedó retirada.",
    )
    return redirect("gestion_tienda:resenas")
