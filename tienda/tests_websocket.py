"""Pruebas del chat en tiempo real por WebSocket."""

from __future__ import annotations

from asgiref.sync import async_to_sync
from channels.testing import WebsocketCommunicator
from django.contrib.auth.models import User
from django.test import Client, TransactionTestCase

from facturero.asgi import application
from multitienda.models import MiembroTienda, Tienda
from tienda.models import Conversacion, Mensaje


class PruebasDelChatPorWebSocket(TransactionTestCase):
    reset_sequences = True
    serialized_rollback = True

    def setUp(self):
        Tienda.objects.all().delete()
        self.tienda = Tienda.objects.create(nombre="Compuventas", slug="compuventas")
        self.otra = Tienda.objects.create(nombre="Otra tienda", slug="otra")
        self.cliente = User.objects.create_user(
            "ana", email="ana@example.com", password="Clave-Segura-2026!",
            first_name="Ana Pérez",
        )
        self.vendedor = User.objects.create_user(
            "vendedor", email="vendedor@example.com", password="Clave-Segura-2026!",
            first_name="Luis Vendedor",
        )
        MiembroTienda.objects.create(
            tienda=self.tienda,
            usuario=self.vendedor,
            rol=MiembroTienda.Rol.ADMINISTRADOR,
        )
        self.conversacion = Conversacion.objects.create(
            tienda=self.tienda,
            usuario=self.cliente,
            nombre="Ana Pérez",
            email="ana@example.com",
        )

    def _cabeceras(self, usuario):
        navegador = Client()
        navegador.force_login(usuario)
        galleta = navegador.cookies["sessionid"].value
        return [
            (b"origin", b"http://testserver"),
            (b"cookie", f"sessionid={galleta}".encode()),
        ]

    def _comunicador(self, ruta, usuario):
        return WebsocketCommunicator(
            application, ruta, headers=self._cabeceras(usuario)
        )

    def test_el_mensaje_del_vendedor_llega_al_comprador_por_websocket(self):
        ruta = f"/ws/chat/{self.conversacion.pk}/"
        buyer = self._comunicador(ruta, self.cliente)
        seller = self._comunicador(ruta, self.vendedor)

        async def flujo():
            try:
                conectado, _ = await buyer.connect()
                self.assertTrue(conectado)
                conectado, _ = await seller.connect()
                self.assertTrue(conectado)
                self.assertEqual((await buyer.receive_json_from())["tipo"], "conectado")
                self.assertEqual((await seller.receive_json_from())["tipo"], "conectado")
                await seller.send_json_to(
                    {"tipo": "mensaje", "texto": "Respuesta por WebSocket"}
                )
                recibido = await buyer.receive_json_from()
                self.assertEqual(recibido["tipo"], "mensaje")
                self.assertEqual(recibido["mensaje"]["es_vendedor"], True)
                self.assertIn("Respuesta por WebSocket", recibido["mensaje"]["html"])
                self.assertIn("chat-ajeno", recibido["mensaje"]["html"])
            finally:
                await buyer.disconnect()
                await seller.disconnect()

        async_to_sync(flujo)()
        self.assertEqual(Mensaje.objects.get().texto, "Respuesta por WebSocket")

    def test_el_comprador_envia_y_la_tienda_recibe_el_aviso(self):
        avisos = self._comunicador(
            "/ws/notificaciones/?tienda=" + str(self.tienda.pk), self.vendedor
        )
        buyer = self._comunicador(f"/ws/chat/{self.conversacion.pk}/", self.cliente)

        async def flujo():
            try:
                conectado, _ = await avisos.connect()
                self.assertTrue(conectado)
                conectado, _ = await buyer.connect()
                self.assertTrue(conectado)
                self.assertEqual((await avisos.receive_json_from())["tipo"], "contadores")
                await buyer.receive_json_from()
                await buyer.send_json_to(
                    {"tipo": "mensaje", "texto": "Consulta por WebSocket"}
                )
                aviso = await avisos.receive_json_from()
                self.assertEqual(aviso["tipo"], "notificacion")
                self.assertEqual(aviso["vista"], "vendedor")
                self.assertEqual(aviso["total"], 1)
                self.assertIn("Consulta por WebSocket", aviso["texto"])
                self.assertIn(f"/mensajes/{self.conversacion.pk}/", aviso["url"])
            finally:
                await buyer.disconnect()
                await avisos.disconnect()

        async_to_sync(flujo)()
        self.assertEqual(Mensaje.objects.get().texto, "Consulta por WebSocket")

    def test_un_extrano_no_puede_entrar_al_chat_por_websocket(self):
        otro = User.objects.create_user(
            "beto", email="beto@example.com", password="Clave-Segura-2026!"
        )
        comunicador = self._comunicador(
            f"/ws/chat/{self.conversacion.pk}/", otro
        )

        async def flujo():
            conectado, _ = await comunicador.connect()
            self.assertFalse(conectado)

        async_to_sync(flujo)()

    def test_el_comprador_marca_leido_por_websocket(self):
        Mensaje.objects.create(
            conversacion=self.conversacion,
            autor=self.vendedor,
            nombre="Luis Vendedor",
            texto="Hola",
            es_vendedor=True,
            leido_por_cliente=False,
        )
        buyer = self._comunicador(
            f"/ws/chat/{self.conversacion.pk}/", self.cliente
        )

        async def flujo():
            try:
                conectado, _ = await buyer.connect()
                self.assertTrue(conectado)
                await buyer.receive_json_from()
                await buyer.send_json_to({"tipo": "leido", "hasta": 999999})
                contador = await buyer.receive_json_from()
                self.assertEqual(contador["tipo"], "contadores")
                self.assertEqual(contador["total"], 0)
            finally:
                await buyer.disconnect()

        async_to_sync(flujo)()
        self.assertTrue(Mensaje.objects.get().leido_por_cliente)
