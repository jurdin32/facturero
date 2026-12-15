"""Los WebSocket del chat: el hilo de una conversación y los avisos del usuario."""

from __future__ import annotations

from typing import Any, Optional
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from .models import Conversacion
from .eventos import (
    acceso_a_tienda,
    acceso_al_chat,
    contar_sin_leer,
    difundir_contador_async,
    difundir_mensaje_async,
    grupo_conversacion,
    grupo_tienda,
    grupo_usuario,
    guardar_mensaje,
    marcar_leidos,
    mensajes_desde,
)

__all__ = ["ChatConsumer", "NotificacionConsumer"]


class ChatConsumer(AsyncJsonWebsocketConsumer):
    """El hilo abierto: recibe y envía mensajes sin recargar ni preguntar."""

    async def connect(self) -> None:
        usuario = self.scope.get("user")
        self.conversacion_id = int(self.scope["url_route"]["kwargs"]["pk"])
        acceso = await database_sync_to_async(acceso_al_chat)(
            usuario, self.conversacion_id
        )
        if acceso is None:
            await self.close(code=4403)
            return
        self.usuario = usuario
        self.vista = acceso["vista"]
        self.puede_escribir = acceso["puede_escribir"]
        self.grupo = grupo_conversacion(self.conversacion_id)
        await self.channel_layer.group_add(self.grupo, self.channel_name)
        await self.accept()
        await self.send_json(
            {
                "tipo": "conectado",
                "vista": self.vista,
                "puede_escribir": self.puede_escribir,
            }
        )

    async def disconnect(self, codigo: int) -> None:
        grupo = getattr(self, "grupo", None)
        if grupo:
            await self.channel_layer.group_discard(grupo, self.channel_name)

    async def receive_json(self, content: Any, **kwargs: Any) -> None:
        if not isinstance(content, dict):
            return
        tipo = content.get("tipo")
        if tipo == "mensaje":
            await self._recibir_mensaje(content)
        elif tipo == "leido":
            await self._marcar_leido(content)
        elif tipo == "sincronizar":
            await self._sincronizar(content)

    async def _recibir_mensaje(self, content: dict) -> None:
        if not getattr(self, "puede_escribir", False):
            await self.send_json(
                {"tipo": "error", "texto": "Su rol solo permite leer esta conversación."}
            )
            return
        texto = str(content.get("texto") or "").strip()
        if not texto:
            return
        mensaje_id = await database_sync_to_async(self._guardar)(texto[:2000])
        if mensaje_id is None:
            await self.send_json(
                {"tipo": "error", "texto": "No se pudo guardar el mensaje."}
            )
            return
        await difundir_mensaje_async(mensaje_id)

    def _guardar(self, texto: str) -> Optional[int]:
        conversacion = Conversacion.objects.filter(pk=self.conversacion_id).first()
        if conversacion is None:
            return None
        mensaje = guardar_mensaje(
            conversacion,
            self.usuario,
            texto,
            es_vendedor=self.vista == "vendedor",
        )
        return mensaje.pk

    async def _sincronizar(self, content: dict) -> None:
        try:
            desde = int(content.get("desde") or 0)
        except (TypeError, ValueError):
            desde = 0
        datos = await database_sync_to_async(mensajes_desde)(
            self.conversacion_id, desde
        )
        for mensaje in datos:
            html = (
                mensaje["html_vendedor"]
                if self.vista == "vendedor"
                else mensaje["html_cliente"]
            )
            await self.send_json(
                {
                    "tipo": "mensaje",
                    "conversacion": self.conversacion_id,
                    "mensaje": {
                        "id": mensaje["id"],
                        "es_vendedor": mensaje["es_vendedor"],
                        "html": html,
                    },
                }
            )

    async def _marcar_leido(self, content: dict) -> None:
        try:
            hasta = int(content.get("hasta") or 0) or None
        except (TypeError, ValueError):
            hasta = None
        total, grupo, vista = await database_sync_to_async(marcar_leidos)(
            self.conversacion_id, self.vista, hasta
        )
        await self.send_json({"tipo": "contadores", "total": total, "vista": vista})
        await difundir_contador_async(grupo, total, vista)

    async def chat_mensaje(self, evento: dict) -> None:
        datos = evento.get("mensaje") or {}
        html = (
            datos.get("html_vendedor")
            if self.vista == "vendedor"
            else datos.get("html_cliente")
        )
        await self.send_json(
            {
                "tipo": "mensaje",
                "conversacion": evento.get("conversacion"),
                "mensaje": {
                    "id": datos.get("id"),
                    "es_vendedor": datos.get("es_vendedor"),
                    "html": html,
                },
            }
        )


class NotificacionConsumer(AsyncJsonWebsocketConsumer):
    """Los avisos de mensajes nuevos: del comprador o de la tienda que atiende."""

    async def connect(self) -> None:
        usuario = self.scope.get("user")
        if not getattr(usuario, "is_authenticated", False):
            await self.close(code=4401)
            return
        parametros = parse_qs((self.scope.get("query_string") or b"").decode())
        self.tienda_id: Optional[int] = None
        if parametros.get("tienda"):
            try:
                tienda_id = int(parametros["tienda"][0])
            except (TypeError, ValueError):
                await self.close(code=4403)
                return
            permitido = await database_sync_to_async(self._puede_tienda)(
                usuario, tienda_id
            )
            if not permitido:
                await self.close(code=4403)
                return
            self.tienda_id = tienda_id
            self.vista = "vendedor"
            self.grupo = grupo_tienda(tienda_id)
        else:
            self.vista = "cliente"
            self.grupo = grupo_usuario(usuario.pk)
        self.usuario = usuario
        await self.channel_layer.group_add(self.grupo, self.channel_name)
        await self.accept()
        total = await database_sync_to_async(self._contar)()
        await self.send_json({"tipo": "contadores", "total": total, "vista": self.vista})

    def _puede_tienda(self, usuario: Any, tienda_id: int) -> bool:
        if not acceso_a_tienda(usuario, tienda_id):
            return False
        from personalize_options.permisos import de

        return de(usuario).puede_leer("mensajes_tienda")

    def _contar(self) -> int:
        if self.vista == "vendedor":
            return contar_sin_leer("vendedor", tienda_id=self.tienda_id)
        return contar_sin_leer("cliente", usuario_id=self.usuario.pk)

    async def disconnect(self, codigo: int) -> None:
        grupo = getattr(self, "grupo", None)
        if grupo:
            await self.channel_layer.group_discard(grupo, self.channel_name)

    async def chat_notificacion(self, evento: dict) -> None:
        await self.send_json(
            {
                "tipo": "notificacion",
                "vista": evento.get("vista", self.vista),
                "total": evento.get("total", 0),
                "mensaje_id": evento.get("mensaje_id"),
                "conversacion": evento.get("conversacion"),
                "titulo": evento.get("titulo", ""),
                "texto": evento.get("texto", ""),
                "url": evento.get("url", ""),
            }
        )

    async def chat_contador(self, evento: dict) -> None:
        await self.send_json(
            {
                "tipo": "contadores",
                "total": evento.get("total", 0),
                "vista": evento.get("vista", self.vista),
            }
        )
