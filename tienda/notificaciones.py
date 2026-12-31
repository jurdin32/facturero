"""Avisos por correo de lo que pasa en la tienda, al comprador y al vendedor."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, Iterable, List, Optional

from django.urls import NoReverseMatch, reverse

from facturero.correos import (
    contexto_base,
    destinatario_de_tienda,
    enviar_correo_html,
    enviar_correo_seguro,
    logo_de_tienda_url,
    url_absoluta,
)

__all__ = [
    "notificar_cuenta_comprador",
    "notificar_estado_envio",
    "notificar_mensaje_chat",
    "notificar_pedido_anulado",
    "notificar_pedido_creado",
    "notificar_pedido_facturado",
    "notificar_pregunta_creada",
    "notificar_resena_creada",
    "notificar_resena_moderada",
    "notificar_respuesta_comprador",
    "notificar_respuesta_vendedor",
]


def _dinero(valor: Any) -> str:
    try:
        return f"$ {Decimal(str(valor)):.2f}"
    except Exception:  # noqa: BLE001
        return f"$ {valor}"


def _detalles(*pares: tuple[str, Any]) -> List[Dict[str, str]]:
    return [
        {"etiqueta": etiqueta, "valor": str(valor)}
        for etiqueta, valor in pares
        if valor not in (None, "")
    ]


def _url_de_tienda(tienda: Any, nombre: str, *args: Any) -> str:
    if tienda is not None and getattr(tienda, "slug", ""):
        try:
            return reverse(f"tienda:{nombre}_tienda", args=[tienda.slug, *args])
        except NoReverseMatch:
            pass
    return reverse(f"tienda:{nombre}", args=list(args))


def _aviso(
    asunto: str,
    destinatarios: Iterable[str],
    *,
    eyebrow: str,
    titulo: str,
    intro: str,
    detalles: Optional[List[Dict[str, str]]] = None,
    lineas: Optional[List[Dict[str, str]]] = None,
    mensaje: str = "",
    url: str = "",
    boton: str = "",
    nota: str = "",
    tienda: Any = None,
    request: Any = None,
) -> int:
    contexto = contexto_base(
        eyebrow=eyebrow,
        titulo=titulo,
        intro=intro,
        detalles=detalles or [],
        lineas=lineas or [],
        mensaje=mensaje,
        url=url_absoluta(url, request) if url else "",
        boton=boton,
        nota=nota,
        tienda=tienda,
        tienda_logo_url=logo_de_tienda_url(tienda, request),
    )
    return enviar_correo_seguro(
        enviar_correo_html, asunto, list(destinatarios), "aviso", "aviso", contexto
    )


def _correos(valores: Iterable[Any]) -> List[str]:
    salida: List[str] = []
    for valor in valores:
        correo = (valor or "").strip()
        if correo and correo not in salida:
            salida.append(correo)
    return salida


def _email_del_pedido(pedido: Any) -> str:
    usuario = getattr(pedido, "usuario", None)
    return (
        (getattr(pedido, "email", "") or "").strip()
        or (getattr(pedido, "facturacion_email", "") or "").strip()
        or ((getattr(usuario, "email", "") or "").strip() if usuario else "")
    )


def _lineas_del_pedido(pedido: Any) -> List[Dict[str, str]]:
    return [
        {
            "descripcion": linea.descripcion,
            "cantidad": f"{linea.cantidad.normalize():f}",
            "total": _dinero(linea.total),
        }
        for linea in pedido.lineas.all()
    ]


def notificar_pedido_creado(pedido: Any, request: Any = None) -> None:
    """Avisa al comprador de su pedido y al vendedor de la venta nueva."""
    tienda = pedido.tienda
    lineas = _lineas_del_pedido(pedido)
    nombre_tienda = tienda.nombre if tienda is not None else "Factiz"
    detalles = _detalles(
        ("Pedido", pedido.numero),
        ("Tienda", nombre_tienda),
        ("Total", _dinero(pedido.total)),
        ("Estado", pedido.estado),
    )
    comprador = _email_del_pedido(pedido)
    if comprador:
        _aviso(
            f"Recibimos tu pedido {pedido.numero} · {nombre_tienda}",
            [comprador],
            eyebrow="Pedido confirmado",
            titulo="¡Gracias por tu compra!",
            intro=(
                f"Hola {pedido.nombre}, recibimos tu pedido y ya estamos "
                "preparando todo para que llegue a tus manos."
            ),
            detalles=detalles,
            lineas=lineas,
            url=_url_de_tienda(tienda, "gracias", pedido.referencia),
            boton="Ver mi pedido",
            nota="Le avisaremos por correo cuando el estado del envío cambie.",
            tienda=tienda, request=request,
        )
    if tienda is not None:
        vendedor = destinatario_de_tienda(tienda)
        if vendedor:
            _aviso(
                f"Nuevo pedido {pedido.numero} · {tienda.nombre}",
                [vendedor],
                eyebrow="Nuevo pedido",
                titulo="Tiene un pedido nuevo",
                intro=(
                    f"{pedido.nombre} acaba de confirmar un pedido en {tienda.nombre}. "
                    "Revise los datos y prepárelo para la entrega."
                ),
                detalles=_detalles(
                    ("Pedido", pedido.numero),
                    ("Comprador", pedido.nombre),
                    ("Correo", comprador),
                    ("Teléfono", pedido.telefono),
                    ("Entrega", pedido.direccion_completa),
                    ("Total", _dinero(pedido.total)),
                ),
                lineas=lineas,
                url=reverse("gestion_tienda:pedido", args=[pedido.pk]),
                boton="Ver el pedido",
                tienda=tienda, request=request,
            )


def notificar_pedido_anulado(pedido: Any, request: Any = None) -> None:
    comprador = _email_del_pedido(pedido)
    if not comprador:
        return
    tienda = pedido.tienda
    _aviso(
        f"Tu pedido {pedido.numero} fue anulado",
        [comprador],
        eyebrow="Pedido anulado",
        titulo="Tu pedido fue anulado",
        intro=(
            f"El pedido {pedido.numero} de {tienda.nombre if tienda else 'Factiz'} "
            "quedó anulado. Si tiene dudas, escríbale a la tienda desde la vitrina."
        ),
        detalles=_detalles(
            ("Pedido", pedido.numero),
            ("Total", _dinero(pedido.total)),
            ("Estado", pedido.estado),
        ),
        url=_url_de_tienda(tienda, "gracias", pedido.referencia),
        boton="Ver el pedido",
        tienda=tienda, request=request,
    )


def notificar_pedido_facturado(
    pedido: Any, secuencial: str = "", request: Any = None
) -> None:
    comprador = _email_del_pedido(pedido)
    if not comprador:
        return
    tienda = pedido.tienda
    nombre_tienda = tienda.nombre if tienda is not None else "Factiz"
    _aviso(
        f"Tu pedido {pedido.numero} ya tiene factura autorizada · {nombre_tienda}",
        [comprador],
        eyebrow="Pedido facturado",
        titulo="Tu factura ya está autorizada",
        intro=(
            f"La factura de tu pedido {pedido.numero} fue autorizada por el SRI. "
            "Ya puede consultarla en el detalle de su pedido."
        ),
        detalles=_detalles(
            ("Pedido", pedido.numero),
            ("Factura", secuencial),
            ("Tienda", nombre_tienda),
            ("Total", _dinero(pedido.total)),
            ("Estado", pedido.estado),
        ),
        url=_url_de_tienda(tienda, "gracias", pedido.referencia),
        boton="Ver mi pedido",
        tienda=tienda, request=request,
    )


def notificar_estado_envio(envio: Any, nota: str = "", request: Any = None) -> None:
    pedido = envio.pedido
    comprador = _email_del_pedido(pedido)
    if not comprador:
        return
    tienda = pedido.tienda
    detalles = _detalles(
        ("Pedido", pedido.numero),
        ("Estado de la entrega", envio.get_estado_display()),
        ("Transportadora", envio.empresa_transporte or envio.via_de_entrega),
        ("Código de seguimiento", envio.codigo_seguimiento),
        ("Estado en la transportadora", envio.estado_transportadora),
    )
    url = envio.url_seguimiento or _url_de_tienda(tienda, "seguimiento")
    _aviso(
        f"Tu pedido {pedido.numero} está «{envio.get_estado_display()}»",
        [comprador],
        eyebrow="Actualización de envío",
        titulo="Tu pedido tiene novedades",
        intro=(
            f"El envío de tu pedido {pedido.numero} pasó a "
            f"«{envio.get_estado_display()}»."
        ),
        detalles=detalles,
        mensaje=nota,
        url=url,
        boton="Ver el seguimiento",
        tienda=tienda, request=request,
    )


def notificar_pregunta_creada(pregunta: Any, request: Any = None) -> None:
    producto = pregunta.producto
    tienda = producto.tienda
    url_producto = _url_de_tienda(tienda, "producto", producto.slug)
    comprador = _correos([pregunta.email, getattr(pregunta.usuario, "email", "")])
    if comprador:
        _aviso(
            f"Recibimos tu pregunta sobre {producto.nombre}",
            comprador[:1],
            eyebrow="Pregunta enviada",
            titulo="Tu pregunta quedó registrada",
            intro=(
                f"Recibimos tu pregunta sobre «{producto.nombre}». "
                "El vendedor la responderá en la ficha del producto."
            ),
            detalles=_detalles(("Producto", producto.nombre), ("Pregunta", pregunta.texto)),
            url=url_producto,
            boton="Ver la pregunta",
            nota="Le avisaremos por correo cuando el vendedor responda.",
            tienda=tienda, request=request,
        )
    if tienda is not None:
        vendedor = destinatario_de_tienda(tienda)
        if vendedor:
            _aviso(
                f"Nueva pregunta sobre {producto.nombre}",
                [vendedor],
                eyebrow="Nueva pregunta",
                titulo="Un comprador hizo una pregunta",
                intro=(
                    f"{pregunta.nombre} preguntó por «{producto.nombre}». "
                    "Responda desde la trastienda para publicarla en la ficha."
                ),
                detalles=_detalles(
                    ("Producto", producto.nombre),
                    ("Comprador", pregunta.nombre),
                    ("Pregunta", pregunta.texto),
                ),
                url=reverse("gestion_tienda:preguntas"),
                boton="Responder la pregunta",
                tienda=tienda, request=request,
            )


def notificar_respuesta_vendedor(
    pregunta: Any, respuesta: Any, request: Any = None
) -> None:
    producto = pregunta.producto
    tienda = producto.tienda
    comprador = _correos([pregunta.email, getattr(pregunta.usuario, "email", "")])
    if not comprador:
        return
    _aviso(
        f"El vendedor respondió tu pregunta sobre {producto.nombre}",
        comprador[:1],
        eyebrow="Respuesta del vendedor",
        titulo="Ya respondieron tu pregunta",
        intro=f"El vendedor respondió tu pregunta sobre «{producto.nombre}».",
        detalles=_detalles(
            ("Producto", producto.nombre),
            ("Pregunta", pregunta.texto),
            ("Respuesta", respuesta.texto if respuesta is not None else pregunta.respuesta),
        ),
        url=_url_de_tienda(tienda, "producto", producto.slug),
        boton="Ver la respuesta",
        tienda=tienda, request=request,
    )


def notificar_respuesta_comprador(
    pregunta: Any, respuesta: Any, request: Any = None
) -> None:
    producto = pregunta.producto
    tienda = producto.tienda
    if tienda is None:
        return
    vendedor = destinatario_de_tienda(tienda)
    if not vendedor:
        return
    _aviso(
        f"El comprador respondió una pregunta · {producto.nombre}",
        [vendedor],
        eyebrow="Nueva réplica",
        titulo="El comprador respondió la pregunta",
        intro=(
            f"{respuesta.nombre} volvió a escribir en la conversación de "
            f"«{producto.nombre}». La pregunta espera su respuesta."
        ),
        detalles=_detalles(
            ("Producto", producto.nombre),
            ("Comprador", respuesta.nombre),
            ("Respuesta", respuesta.texto),
        ),
        url=reverse("gestion_tienda:preguntas"),
        boton="Ver la conversación",
        tienda=tienda, request=request,
    )


def notificar_resena_creada(resena: Any, request: Any = None) -> None:
    producto = resena.producto
    tienda = producto.tienda
    comprador = _correos([resena.email, getattr(resena.usuario, "email", "")])
    if comprador:
        _aviso(
            f"Gracias por tu opinión sobre {producto.nombre}",
            comprador[:1],
            eyebrow="Reseña recibida",
            titulo="Gracias por calificar este producto",
            intro=(
                f"Recibimos tu reseña de «{producto.nombre}». "
                "La revisaremos para publicarla en la ficha."
            ),
            detalles=_detalles(
                ("Producto", producto.nombre),
                ("Calificación", resena.estrellas),
                ("Comentario", resena.comentario),
            ),
            url=_url_de_tienda(tienda, "producto", producto.slug),
            boton="Ver el producto",
            tienda=tienda, request=request,
        )
    if tienda is not None:
        vendedor = destinatario_de_tienda(tienda)
        if vendedor:
            _aviso(
                f"Nueva reseña pendiente · {producto.nombre}",
                [vendedor],
                eyebrow="Nueva reseña",
                titulo="Hay una reseña por revisar",
                intro=(
                    f"{resena.nombre} dejó una reseña de «{producto.nombre}». "
                    "Apruébela o retírela desde la trastienda."
                ),
                detalles=_detalles(
                    ("Producto", producto.nombre),
                    ("Comprador", resena.nombre),
                    ("Calificación", resena.estrellas),
                    ("Comentario", resena.comentario),
                ),
                url=reverse("gestion_tienda:resenas"),
                boton="Moderar la reseña",
                tienda=tienda, request=request,
            )


def notificar_resena_moderada(resena: Any, request: Any = None) -> None:
    producto = resena.producto
    tienda = producto.tienda
    comprador = _correos([resena.email, getattr(resena.usuario, "email", "")])
    if not comprador:
        return
    aprobada = bool(resena.aprobada)
    _aviso(
        ("Tu reseña ya está publicada" if aprobada else "Tu reseña no fue publicada")
        + f" · {producto.nombre}",
        comprador[:1],
        eyebrow="Moderación de reseña",
        titulo=("Tu reseña ya está publicada" if aprobada else "Tu reseña no fue publicada"),
        intro=(
            f"Tu opinión sobre «{producto.nombre}» ya se muestra en la ficha."
            if aprobada
            else f"Tu opinión sobre «{producto.nombre}» no se publicó después de revisarla."
        ),
        detalles=_detalles(
            ("Producto", producto.nombre),
            ("Calificación", resena.estrellas),
            ("Comentario", resena.comentario),
        ),
        url=_url_de_tienda(tienda, "producto", producto.slug),
        boton="Ver el producto",
        tienda=tienda, request=request,
    )


def notificar_mensaje_chat(mensaje: Any, request: Any = None) -> None:
    conversacion = mensaje.conversacion
    tienda = conversacion.tienda
    texto = (mensaje.texto or "").strip() or "Le envió un archivo adjunto."
    if mensaje.es_vendedor:
        comprador = _correos(
            [
                getattr(conversacion.usuario, "email", ""),
                getattr(conversacion, "email", ""),
            ]
        )
        if not comprador:
            return
        _aviso(
            f"Nuevo mensaje de {tienda.nombre}",
            comprador[:1],
            eyebrow="Mensaje nuevo",
            titulo="Tienes un mensaje nuevo",
            intro=f"{mensaje.nombre} te escribió desde {tienda.nombre}:",
            mensaje=texto,
            url=reverse("tienda:mensaje", args=[conversacion.pk]),
            boton="Responder",
            tienda=tienda, request=request,
        )
        return
    vendedor = destinatario_de_tienda(tienda)
    if not vendedor:
        return
    _aviso(
        f"Nuevo mensaje de {conversacion.nombre}",
        [vendedor],
        eyebrow="Mensaje nuevo",
        titulo="Un cliente le escribió",
        intro=f"{conversacion.nombre} envió un mensaje a {tienda.nombre}:",
        mensaje=texto,
        url=reverse("gestion_tienda:mensaje", args=[conversacion.pk]),
        boton="Ver la conversación",
        tienda=tienda, request=request,
    )


def notificar_cuenta_comprador(
    usuario: Any, tienda: Any = None, request: Any = None
) -> None:
    correo = (getattr(usuario, "email", "") or "").strip()
    if not correo:
        return
    nombre = (
        getattr(usuario, "first_name", "")
        or getattr(usuario, "get_username", lambda: "")()
    )
    url = (
        _url_de_tienda(tienda, "cuenta")
        if tienda is not None
        else reverse("tienda:cuenta")
    )
    _aviso(
        "¡Bienvenido a Factiz!",
        [correo],
        eyebrow="Cuenta creada",
        titulo="Tu cuenta ya está lista",
        intro=(
            f"Hola {nombre}, tu cuenta de comprador quedó creada. "
            "Ya puede guardar direcciones, ver sus pedidos y escribir a las tiendas."
        ),
        detalles=_detalles(("Usuario", usuario.get_username()), ("Correo", correo)),
        url=url,
        boton="Ir a mi cuenta",
        tienda=tienda, request=request,
    )
