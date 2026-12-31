"""Los eventos del chat en tiempo real: guardar, avisar y contar sin leer.

Las vistas HTTP y los consumidores WebSocket comparten estas funciones para que un
mensaje enviado por cualquiera de las dos puertas llegue igual a la otra parte y
deje los contadores al día.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from channels.db import database_sync_to_async
from django.core.exceptions import ValidationError
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from .models import Conversacion, Mensaje

__all__ = [
    "acceso_al_chat",
    "acceso_a_tienda",
    "contar_sin_leer",
    "datos_de_mensaje",
    "difundir_contador_async",
    "difundir_contador_sync",
    "difundir_mensaje_async",
    "difundir_mensaje_sync",
    "grupo_conversacion",
    "grupo_tienda",
    "grupo_usuario",
    "guardar_mensaje",
    "marcar_leidos",
    "mensajes_desde",
    "nombre_de",
]


def nombre_de(usuario: Any) -> str:
    return (
        usuario.get_full_name()
        or getattr(usuario, "first_name", "")
        or getattr(usuario, "email", "")
        or usuario.get_username()
    )


def grupo_conversacion(pk: int) -> str:
    return f"chat_{pk}"


def grupo_usuario(pk: int) -> str:
    return f"usuario_{pk}"


def grupo_tienda(pk: int) -> str:
    return f"tienda_{pk}"


def _capa() -> Any:
    return get_channel_layer()


def guardar_mensaje(
    conversacion: Conversacion,
    usuario: Any,
    texto: str,
    *,
    es_vendedor: bool,
    archivos: Any = (),
) -> Mensaje:
    """Guarda el mensaje, sus adjuntos y actualiza la fecha de la conversación."""
    from .adjuntos import guardar_adjuntos, validar_adjuntos

    archivos = validar_adjuntos(archivos)
    texto = (texto or "").strip()
    if not texto and not archivos:
        raise ValidationError("Escriba un mensaje o adjunte un archivo.")
    with transaction.atomic():
        mensaje = Mensaje.objects.create(
            conversacion=conversacion,
            autor=usuario,
            nombre=nombre_de(usuario)[:160],
            texto=texto[:2000],
            es_vendedor=es_vendedor,
            leido_por_vendedor=es_vendedor,
            leido_por_cliente=not es_vendedor,
        )
        guardar_adjuntos(mensaje, archivos)
        Conversacion.objects.filter(pk=conversacion.pk).update(actualizada=timezone.now())
    from . import notificaciones

    notificaciones.notificar_mensaje_chat(mensaje)
    return mensaje


def _html_del_mensaje(
    mensaje: Mensaje,
    *,
    vista_vendedor: bool,
    nombre_vendedor: str = "",
) -> str:
    return render_to_string(
        "tienda/fragmentos/mensaje_chat.html",
        {
            "mensaje": mensaje,
            "vista_vendedor": vista_vendedor,
            "nombre_vendedor": nombre_vendedor,
        },
    )


def datos_de_mensaje(mensaje: Mensaje) -> Dict[str, Any]:
    """El mensaje listo para pintar en el hilo del comprador o del vendedor."""
    nombre_vendedor = mensaje.conversacion.tienda.nombre
    return {
        "id": mensaje.pk,
        "es_vendedor": mensaje.es_vendedor,
        "html_cliente": _html_del_mensaje(
            mensaje,
            vista_vendedor=False,
            nombre_vendedor=nombre_vendedor,
        ),
        "html_vendedor": _html_del_mensaje(mensaje, vista_vendedor=True),
    }


def mensajes_desde(conversacion_id: int, desde: int = 0) -> List[Dict[str, Any]]:
    """Los mensajes nuevos de un hilo, para sincronizar tras conectar o reconectar."""
    consulta = (
        Mensaje.objects.filter(conversacion_id=conversacion_id, pk__gt=desde)
        .select_related("conversacion", "conversacion__tienda")
        .order_by("pk")
    )
    return [datos_de_mensaje(mensaje) for mensaje in consulta]


def _eventos_de_mensaje(mensaje: Mensaje) -> List[Tuple[str, Dict[str, Any]]]:
    conversacion = mensaje.conversacion
    datos = datos_de_mensaje(mensaje)
    eventos: List[Tuple[str, Dict[str, Any]]] = [
        (
            grupo_conversacion(conversacion.pk),
            {
                "type": "chat.mensaje",
                "conversacion": conversacion.pk,
                "mensaje": datos,
            },
        )
    ]
    if mensaje.es_vendedor:
        grupo = grupo_usuario(conversacion.usuario_id)
        total = contar_sin_leer("cliente", usuario_id=conversacion.usuario_id)
        aviso = {
            "vista": "cliente",
            "total": total,
            "mensaje_id": mensaje.pk,
            "conversacion": conversacion.pk,
            "titulo": conversacion.tienda.nombre,
            "texto": mensaje.resumen[:140],
            "url": reverse("tienda:mensaje", kwargs={"pk": conversacion.pk}),
        }
    else:
        grupo = grupo_tienda(conversacion.tienda_id)
        total = contar_sin_leer("vendedor", tienda_id=conversacion.tienda_id)
        aviso = {
            "vista": "vendedor",
            "total": total,
            "mensaje_id": mensaje.pk,
            "conversacion": conversacion.pk,
            "titulo": conversacion.nombre,
            "texto": mensaje.resumen[:140],
            "url": reverse("gestion_tienda:mensaje", kwargs={"pk": conversacion.pk}),
        }
    eventos.append((grupo, {"type": "chat.notificacion", **aviso}))
    return eventos


def _eventos_por_id(mensaje_id: int) -> List[Tuple[str, Dict[str, Any]]]:
    mensaje = (
        Mensaje.objects.select_related("conversacion", "conversacion__tienda")
        .get(pk=mensaje_id)
    )
    return _eventos_de_mensaje(mensaje)


def _enviar_sync(capa: Any, eventos: List[Tuple[str, Dict[str, Any]]]) -> None:
    for grupo, evento in eventos:
        async_to_sync(capa.group_send)(grupo, evento)


def _al_confirmar(funcion: Any) -> None:
    """Con ATOMIC_REQUESTS el aviso sale cuando la transacción ya quedó guardada."""
    if transaction.get_connection().in_atomic_block:
        transaction.on_commit(funcion)
    else:
        funcion()


def difundir_mensaje_sync(mensaje: Mensaje) -> None:
    capa = _capa()
    if capa is None:
        return
    eventos = _eventos_de_mensaje(mensaje)
    _al_confirmar(lambda: _enviar_sync(capa, eventos))


async def difundir_mensaje_async(mensaje_id: int) -> None:
    capa = _capa()
    if capa is None:
        return
    for grupo, evento in await database_sync_to_async(_eventos_por_id)(mensaje_id):
        await capa.group_send(grupo, evento)


def contar_sin_leer(
    vista: str,
    *,
    usuario_id: Optional[int] = None,
    tienda_id: Optional[int] = None,
) -> int:
    if vista == "cliente":
        return Mensaje.objects.filter(
            conversacion__usuario_id=usuario_id,
            es_vendedor=True,
            leido_por_cliente=False,
        ).count()
    return Mensaje.objects.filter(
        conversacion__tienda_id=tienda_id,
        es_vendedor=False,
        leido_por_vendedor=False,
    ).count()


def grupo_de_avisos(conversacion: Conversacion, vista: str) -> str:
    if vista == "cliente":
        return grupo_usuario(conversacion.usuario_id)
    return grupo_tienda(conversacion.tienda_id)


def marcar_leidos(
    conversacion_id: int,
    vista: str,
    hasta: Optional[int] = None,
) -> Tuple[int, str, str]:
    """Marca como leídos los mensajes de la otra parte y devuelve el contador."""
    conversacion = Conversacion.objects.select_related("tienda", "usuario").get(
        pk=conversacion_id
    )
    if vista == "cliente":
        pendientes = Mensaje.objects.filter(
            conversacion=conversacion,
            es_vendedor=True,
            leido_por_cliente=False,
        )
    else:
        pendientes = Mensaje.objects.filter(
            conversacion=conversacion,
            es_vendedor=False,
            leido_por_vendedor=False,
        )
    if hasta is not None:
        pendientes = pendientes.filter(pk__lte=hasta)
    if vista == "cliente":
        pendientes.update(leido_por_cliente=True)
        total = contar_sin_leer("cliente", usuario_id=conversacion.usuario_id)
    else:
        pendientes.update(leido_por_vendedor=True)
        total = contar_sin_leer("vendedor", tienda_id=conversacion.tienda_id)
    return total, grupo_de_avisos(conversacion, vista), vista


def difundir_contador_sync(grupo: str, total: int, vista: str) -> None:
    capa = _capa()
    if capa is None:
        return
    evento = {"type": "chat.contador", "total": total, "vista": vista}
    _al_confirmar(
        lambda: async_to_sync(capa.group_send)(grupo, evento)
    )


async def difundir_contador_async(grupo: str, total: int, vista: str) -> None:
    capa = _capa()
    if capa is None:
        return
    await capa.group_send(
        grupo, {"type": "chat.contador", "total": total, "vista": vista}
    )


def acceso_al_chat(usuario: Any, conversacion_id: int) -> Optional[Dict[str, Any]]:
    """Quién puede abrir el WebSocket de una conversación y con qué nivel."""
    if not getattr(usuario, "is_authenticated", False):
        return None
    conversacion = (
        Conversacion.objects.select_related("tienda", "usuario")
        .filter(pk=conversacion_id)
        .first()
    )
    if conversacion is None:
        return None
    if conversacion.usuario_id == usuario.pk:
        return {
            "conversacion": conversacion,
            "vista": "cliente",
            "puede_escribir": True,
        }
    if not acceso_a_tienda(usuario, conversacion.tienda_id):
        return None
    from personalize_options.permisos import de

    permisos = de(usuario)
    if not permisos.puede_leer("mensajes_tienda"):
        return None
    return {
        "conversacion": conversacion,
        "vista": "vendedor",
        "puede_escribir": permisos.puede_escribir("mensajes_tienda"),
    }


def acceso_a_tienda(usuario: Any, tienda_id: int) -> bool:
    if not getattr(usuario, "is_authenticated", False):
        return False
    from multitienda.servicios import puede_controlar, tienda_de_usuario

    if puede_controlar(usuario):
        return True
    tienda = tienda_de_usuario(usuario)
    return bool(tienda is not None and tienda.pk == tienda_id)
