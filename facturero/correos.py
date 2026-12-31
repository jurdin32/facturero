"""Envío de los correos HTML de Factiz.

Los correos se construyen con plantillas en ``templates/correos/`` y se envían
con una versión en texto sin formato como alternativa. Las direcciones absolutas
se arman con la petición cuando existe; si no —por ejemplo desde un comando—, se
usa ``SITIO_URL``.
"""

from __future__ import annotations

import logging
import os
from email.mime.image import MIMEImage
from typing import Any, Dict, Iterable, List, Optional

from django.conf import settings
from django.contrib.staticfiles import finders
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

logger = logging.getLogger(__name__)


def url_absoluta(url: str, request: Any = None) -> str:
    if url.startswith(("http://", "https://")):
        return url
    if request is not None:
        return request.build_absolute_uri(url)
    base = getattr(settings, "SITIO_URL", "http://127.0.0.1:8000").rstrip("/")
    if not url.startswith("/"):
        url = f"/{url}"
    return f"{base}{url}"


def logo_de_tienda_url(tienda: Any, request: Any = None) -> str:
    logo = (getattr(tienda, "logo_url", "") or "").strip() if tienda is not None else ""
    return url_absoluta(logo, request) if logo else ""


def contexto_base(**extra: Any) -> Dict[str, Any]:
    datos: Dict[str, Any] = {
        "anio": timezone.localdate().year,
        "sitio_url": url_absoluta("/"),
        "marca": "Factiz",
        "logo_url": "cid:logo-factiz",
        "logo_oscuro_url": "cid:logo-factiz-oscuro",
        "tienda": None,
        "tienda_logo_url": "",
    }
    datos.update(extra)
    return datos


def enviar_correo_html(
    asunto: str,
    destinatarios: Iterable[str],
    plantilla: str,
    texto_plantilla: Optional[str],
    contexto: Dict[str, Any],
) -> int:
    destinos = []
    for destinatario in destinatarios:
        correo = (destinatario or "").strip()
        if correo and correo not in destinos:
            destinos.append(correo)
    if not destinos:
        return 0
    html = render_to_string(f"correos/{plantilla}.html", contexto)
    texto = (
        render_to_string(f"correos/{texto_plantilla}.txt", contexto)
        if texto_plantilla
        else ""
    )
    mensaje = EmailMultiAlternatives(
        asunto,
        texto,
        getattr(settings, "DEFAULT_FROM_EMAIL", None),
        destinos,
    )
    mensaje.attach_alternative(html, "text/html")
    _adjuntar_logo(mensaje, "logo-factiz", "logo-correo.png")
    _adjuntar_logo(mensaje, "logo-factiz-oscuro", "logo-correo-oscuro.png")
    return mensaje.send(fail_silently=False)


def _adjuntar_logo(mensaje: Any, cid: str, nombre: str) -> None:
    """Adjunta un logo incrustado para que se vea aunque el cliente bloquee imágenes."""
    ruta = finders.find(f"img/{nombre}")
    if not ruta or not os.path.isfile(ruta):
        return
    with open(ruta, "rb") as archivo:
        imagen = MIMEImage(archivo.read())
    imagen.add_header("Content-ID", f"<{cid}>")
    imagen.add_header("Content-Disposition", "inline", filename=nombre)
    mensaje.attach(imagen)


def enviar_correo_seguro(func: Any, *args: Any, **kwargs: Any) -> int:
    """Envía sin dejar que un fallo de correo entorpezca la operación principal."""
    try:
        return func(*args, **kwargs)
    except Exception:  # noqa: BLE001 - el fallo queda en el registro
        logger.exception("No se pudo enviar el correo")
        return 0


def _url_panel_tienda(tienda: Any, request: Any = None) -> str:
    return url_absoluta(
        reverse("multitienda:mi_tienda", args=[tienda.slug]), request
    )


def _url_vitrina(tienda: Any, request: Any = None) -> str:
    return url_absoluta(
        reverse("tienda:portada_tienda", args=[tienda.slug]), request
    )


def enviar_invitacion_tienda(invitacion: Any, request: Any = None) -> int:
    destino = (getattr(invitacion, "email", "") or "").strip()
    if not destino:
        return 0
    url_registro = url_absoluta(invitacion.url_registro, request)
    nombre = invitacion.nombre_sugerido or "su tienda"
    contexto = contexto_base(
        invitacion=invitacion,
        nombre_tienda=nombre,
        url_registro=url_registro,
    )
    return enviar_correo_html(
        "Tu tienda está lista para activarse · Factiz",
        [destino],
        "invitacion_tienda",
        "invitacion_tienda",
        contexto,
    )


def enviar_tienda_creada(
    tienda: Any, usuario: Any, request: Any = None
) -> int:
    destino = (getattr(usuario, "email", "") or "").strip()
    if not destino:
        return 0
    contexto = contexto_base(
        tienda=tienda,
        tienda_logo_url=logo_de_tienda_url(tienda, request),
        usuario=usuario,
        url_panel=_url_panel_tienda(tienda, request),
        url_vitrina=_url_vitrina(tienda, request),
        url_entrar=url_absoluta(reverse("entrar"), request),
    )
    return enviar_correo_html(
        f"¡Bienvenido a Factiz, {tienda.nombre}!",
        [destino],
        "tienda_creada",
        "tienda_creada",
        contexto,
    )


def destinatario_de_tienda(tienda: Any) -> str:
    administrador = getattr(tienda, "administrador", None)
    if administrador is not None and getattr(administrador, "email", ""):
        return administrador.email.strip()
    try:
        miembros = tienda.miembros.filter(activo=True).select_related("usuario")
    except Exception:  # noqa: BLE001
        return ""
    for miembro in miembros:
        usuario = miembro.usuario
        if getattr(usuario, "is_active", False) and getattr(usuario, "email", ""):
            return usuario.email.strip()
    return ""


def enviar_bienvenida_tienda(tienda: Any, request: Any = None) -> int:
    destino = destinatario_de_tienda(tienda)
    if not destino:
        return 0
    contexto = contexto_base(
        tienda=tienda,
        tienda_logo_url=logo_de_tienda_url(tienda, request),
        usuario=tienda.administrador,
        url_panel=_url_panel_tienda(tienda, request),
        url_vitrina=_url_vitrina(tienda, request),
        url_entrar=url_absoluta(reverse("entrar"), request),
    )
    return enviar_correo_html(
        f"¡Bienvenido a Factiz, {tienda.nombre}!",
        [destino],
        "bienvenida_tienda",
        "bienvenida_tienda",
        contexto,
    )


def enviar_bienvenida_compradores_tienda(
    tienda: Any, request: Any = None
) -> tuple[int, List[str]]:
    """Envía la bienvenida de la tienda a todos sus compradores."""
    destinos = destinatarios_para_correo("compradores_tienda", tienda=tienda)
    if not destinos:
        return 0, []
    contexto = contexto_base(
        tienda=tienda,
        tienda_logo_url=logo_de_tienda_url(tienda, request),
        url_vitrina=_url_vitrina(tienda, request),
        url_cuenta=url_absoluta(
            reverse("tienda:cuenta"), request
        ),
    )
    enviados = 0
    errores: List[str] = []
    for destino in destinos:
        try:
            enviados += enviar_correo_html(
                f"¡Bienvenido a {tienda.nombre}!",
                [destino],
                "bienvenida_comprador",
                "bienvenida_comprador",
                contexto,
            )
        except Exception as error:  # noqa: BLE001
            logger.exception("No se pudo enviar la bienvenida a %s", destino)
            errores.append(f"{destino}: {error}")
    return enviados, errores


def enviar_bienvenida_a_tiendas(request: Any = None) -> Dict[str, Any]:
    """Envía la bienvenida a todas las tiendas que tienen un correo de contacto."""
    from multitienda.models import Tienda

    resultado: Dict[str, Any] = {"enviados": 0, "omitidas": [], "errores": []}
    for tienda in Tienda.objects.select_related("administrador").order_by("nombre"):
        try:
            enviados = enviar_bienvenida_tienda(tienda, request=request)
        except Exception as error:  # noqa: BLE001
            logger.exception("No se pudo enviar la bienvenida a %s", tienda)
            resultado["errores"].append((tienda, str(error)))
            continue
        if enviados:
            resultado["enviados"] += 1
        else:
            resultado["omitidas"].append(tienda)
    return resultado


# ------------------------------------------------- correos personalizados


def _correos_de_tienda(tienda: Any) -> List[str]:
    from django.contrib.auth import get_user_model

    correos: List[str] = []
    administrador = getattr(tienda, "administrador", None)
    if administrador is not None and getattr(administrador, "email", ""):
        correos.append(administrador.email.strip())
    try:
        miembros = tienda.miembros.filter(
            activo=True, usuario__is_active=True
        ).select_related("usuario")
    except Exception:  # noqa: BLE001
        miembros = []
    for miembro in miembros:
        email = getattr(miembro.usuario, "email", "")
        if email:
            correos.append(email.strip())
    return _unicos(correos)


def _unicos(correos: Iterable[str]) -> List[str]:
    vistos = set()
    salida: List[str] = []
    for correo in correos:
        limpio = (correo or "").strip()
        if not limpio or limpio.lower() in vistos:
            continue
        vistos.add(limpio.lower())
        salida.append(limpio)
    return salida


def destinatarios_para_correo(
    tipo: str, tienda: Any = None, correo: str = ""
) -> List[str]:
    """Devuelve los correos de un grupo de destinatarios del panel de control."""
    if tipo == "correo":
        return _unicos([correo])
    if tipo == "tienda":
        return _correos_de_tienda(tienda) if tienda is not None else []
    if tipo == "todas_tiendas":
        from multitienda.models import Tienda

        correos: List[str] = []
        for una in Tienda.objects.select_related("administrador").all():
            correos.extend(_correos_de_tienda(una))
        return _unicos(correos)
    if tipo == "compradores_tienda":
        if tienda is None:
            return []
        from tienda.models import Pedido

        pedidos = Pedido.objects.filter(tienda=tienda)
        return _unicos(
            list(pedidos.exclude(email="").values_list("email", flat=True))
            + list(
                pedidos.exclude(usuario__email="").values_list(
                    "usuario__email", flat=True
                )
            )
        )
    if tipo == "todos_compradores":
        from django.contrib.auth import get_user_model

        from multitienda.models import MiembroTienda, Tienda
        from tienda.models import Pedido, PerfilComprador

        correos = []
        correos.extend(Pedido.objects.exclude(email="").values_list("email", flat=True))
        correos.extend(
            Pedido.objects.exclude(usuario__email="").values_list(
                "usuario__email", flat=True
            )
        )
        correos.extend(
            PerfilComprador.objects.exclude(usuario__email="").values_list(
                "usuario__email", flat=True
            )
        )
        personal = set(
            MiembroTienda.objects.filter(usuario__isnull=False).values_list(
                "usuario_id", flat=True
            )
        )
        personal.update(
            Tienda.objects.exclude(administrador_id=None).values_list(
                "administrador_id", flat=True
            )
        )
        compradores = (
            get_user_model()
            .objects.filter(is_active=True, is_staff=False, is_superuser=False)
            .exclude(email="")
            .exclude(pk__in=personal)
        )
        correos.extend(compradores.values_list("email", flat=True))
        return _unicos(correos)
    return []


#: Etiquetas permitidas en un correo personalizado, con sus atributos.
ETIQUETAS_CORREO = (
    "p", "br", "hr",
    "strong", "b", "em", "i", "del", "s", "code", "pre", "blockquote",
    "h2", "h3", "h4", "ul", "ol", "li",
    "table", "thead", "tbody", "tfoot", "tr", "th", "td",
    "a", "img",
)
ATRIBUTOS_CORREO = {
    "a": ["href", "title", "target", "rel"],
    "img": ["src", "alt", "width", "height"],
    "th": ["align", "rowspan", "colspan", "width"],
    "td": ["align", "rowspan", "colspan", "width"],
}


def _atributo_correo(etiqueta: str, nombre: str, valor: str) -> bool:
    limpio = (valor or "").strip()
    if etiqueta == "img":
        if nombre == "src":
            return limpio.startswith(("http://", "https://", "/"))
        if nombre in ("width", "height"):
            return limpio.isdigit()
        return nombre == "alt"
    if nombre in ("rowspan", "colspan"):
        return limpio.isdigit()
    if nombre == "width":
        return limpio.rstrip("%").isdigit()
    return nombre in ATRIBUTOS_CORREO.get(etiqueta, ())


def contenido_a_html(texto: str) -> str:
    """Pasa el texto del administrador por Markdown/HTML y una lista blanca segura."""
    import re

    import bleach
    import markdown
    from django.utils.safestring import mark_safe

    crudo = (texto or "").strip()
    if not crudo:
        return ""
    crudo = re.sub(r"(?is)<(script|style|iframe|object)\b.*?</\1\s*>", "", crudo)
    if re.search(
        r"(?is)<\s*(p|div|br|table|h[2-6]|ul|ol|li|strong|em|blockquote|img|a)\b",
        crudo,
    ):
        html = crudo
    else:
        html = markdown.markdown(
            crudo,
            extensions=["tables", "sane_lists", "nl2br"],
            output_format="html",
        )
    limpio = bleach.clean(
        html,
        tags=ETIQUETAS_CORREO,
        attributes=_atributo_correo,
        protocols=("http", "https", "mailto"),
        strip=True,
    )
    return mark_safe(limpio.strip())


def enviar_personalizado(
    asunto: str,
    destinatarios: Iterable[str],
    contenido_html: str,
    imagen_url: str = "",
    tienda: Any = None,
    request: Any = None,
) -> tuple[int, List[str]]:
    """Envía un correo personalizado a cada destinatario por separado."""
    enviados = 0
    errores: List[str] = []
    for destino in _unicos(destinatarios):
        contexto = contexto_base(
            asunto=asunto,
            contenido=contenido_html,
            imagen_url=imagen_url,
            tienda=tienda,
            tienda_logo_url=logo_de_tienda_url(tienda, request),
        )
        try:
            enviados += enviar_correo_html(
                asunto,
                [destino],
                "personalizado",
                "personalizado",
                contexto,
            )
        except Exception as error:  # noqa: BLE001
            logger.exception("No se pudo enviar el correo personalizado a %s", destino)
            errores.append(f"{destino}: {error}")
    return enviados, errores
