"""Pruebas de las notificaciones por correo de la tienda."""

from __future__ import annotations

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase

from multitienda.models import Tienda

from . import notificaciones
from .envios import cambiar_estado, crear_envio_para_pedido
from .eventos import guardar_mensaje
from .models import Conversacion, Pedido, ProductoTienda, Pregunta, Resena

__all__ = ["PruebasDeNotificacionesPorCorreo"]


class PruebasDeNotificacionesPorCorreo(TestCase):
    def setUp(self):
        self.tienda = Tienda.objects.create(
            nombre="Compuventas", slug="compuventas", activa=True
        )
        self.vendedor = get_user_model().objects.create_user(
            "vendedor-correo",
            email="vendedor@example.com",
            password="Clave-Segura-2026!",
        )
        self.tienda.administrador = self.vendedor
        self.tienda.save(update_fields=["administrador"])
        self.comprador = get_user_model().objects.create_user(
            "comprador-correo",
            email="comprador@example.com",
            password="Clave-Segura-2026!",
            first_name="Ana",
        )
        self.producto = ProductoTienda.objects.create(
            codigo_principal="P-700",
            descripcion="Mouse inalámbrico",
            tienda=self.tienda,
            publicado=True,
            precio_web=Decimal("10.00"),
            precio_unitario=Decimal("10.00"),
        )

    def _html(self, correo):
        return correo.alternatives[0][0] if correo.alternatives else ""

    def test_el_pedido_avisa_al_comprador_y_al_vendedor(self):
        self.client.post(
            f"/{self.tienda.slug}/carrito/agregar/",
            {"producto": self.producto.pk, "cantidad": "1"},
        )
        respuesta = self.client.post(
            f"/{self.tienda.slug}/confirmar/",
            {"nombre": "Ana Pérez", "identificacion": "1710034065", "email": "ana@example.com"},
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(len(mail.outbox), 2)
        destinos = {correo.to[0] for correo in mail.outbox}
        self.assertEqual(destinos, {"ana@example.com", "vendedor@example.com"})
        comprador = next(c for c in mail.outbox if "ana@example.com" in c.to)
        vendedor = next(c for c in mail.outbox if "vendedor@example.com" in c.to)
        self.assertIn("¡Gracias por tu compra!", self._html(comprador))
        self.assertIn("Mouse inalámbrico", self._html(comprador))
        self.assertIn("Tiene un pedido nuevo", self._html(vendedor))
        self.assertIn("P-", vendedor.subject)

    def test_el_estado_del_envio_avisa_al_comprador(self):
        pedido = Pedido.objects.create(
            tienda=self.tienda,
            nombre="Ana Pérez",
            email="ana@example.com",
            total=Decimal("10.00"),
        )
        envio = crear_envio_para_pedido(pedido, self.vendedor)
        mail.outbox.clear()
        cambiar_estado(envio, "en_transito", nota="Salió de la bodega", usuario=self.vendedor)
        self.assertEqual(len(mail.outbox), 1)
        correo = mail.outbox[0]
        self.assertEqual(correo.to, ["ana@example.com"])
        self.assertIn("En tránsito", correo.subject)
        self.assertIn("Actualización de envío", self._html(correo))
        self.assertIn("Salió de la bodega", self._html(correo))

    def test_la_pregunta_avisa_al_comprador_y_al_vendedor(self):
        self.client.force_login(self.comprador)
        respuesta = self.client.post(
            f"/{self.tienda.slug}/p/{self.producto.slug}/preguntar/",
            {"texto": "¿Llega el lunes?"},
        )
        self.assertEqual(respuesta.status_code, 302)
        destinos = {correo.to[0] for correo in mail.outbox}
        self.assertEqual(destinos, {"comprador@example.com", "vendedor@example.com"})
        self.assertTrue(
            any("Nueva pregunta" in self._html(c) for c in mail.outbox if "vendedor@example.com" in c.to)
        )

    def test_el_chat_avisa_a_la_otra_parte(self):
        conversacion = Conversacion.objects.create(
            tienda=self.tienda,
            usuario=self.comprador,
            nombre="Ana",
            email="comprador@example.com",
        )
        mail.outbox.clear()
        guardar_mensaje(conversacion, self.comprador, "Hola, ¿tienen stock?", es_vendedor=False)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["vendedor@example.com"])
        self.assertIn("Un cliente le escribió", self._html(mail.outbox[0]))

        mail.outbox.clear()
        guardar_mensaje(conversacion, self.vendedor, "Sí, hay stock.", es_vendedor=True)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["comprador@example.com"])
        self.assertIn("Tienes un mensaje nuevo", self._html(mail.outbox[0]))

    def test_la_resena_avisa_al_vendedor_y_su_moderacion_al_comprador(self):
        resena = Resena.objects.create(
            producto=self.producto,
            usuario=self.comprador,
            nombre="Ana",
            email="comprador@example.com",
            calificacion=5,
            comentario="Excelente producto",
        )
        mail.outbox.clear()
        notificaciones.notificar_resena_creada(resena)
        destinos = {correo.to[0] for correo in mail.outbox}
        self.assertEqual(destinos, {"comprador@example.com", "vendedor@example.com"})
        mail.outbox.clear()
        resena.aprobada = True
        resena.save(update_fields=["aprobada"])
        notificaciones.notificar_resena_moderada(resena)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["comprador@example.com"])
        self.assertIn("Tu reseña ya está publicada", mail.outbox[0].subject)

    def test_la_cuenta_del_comprador_recibe_bienvenida(self):
        respuesta = self.client.post(
            f"/{self.tienda.slug}/cuenta/registro/",
            {
                "nombre": "Luis Torres",
                "email": "luis@example.com",
                "password1": "Clave-Segura-2026!",
                "password2": "Clave-Segura-2026!",
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["luis@example.com"])
        self.assertIn("¡Bienvenido a Factiz!", mail.outbox[0].subject)
        self.assertIn("Tu cuenta ya está lista", self._html(mail.outbox[0]))
