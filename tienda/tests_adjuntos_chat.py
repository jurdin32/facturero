"""Pruebas de los archivos adjuntos en el chat."""

from __future__ import annotations

import shutil
import tempfile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from multitienda.models import MiembroTienda, Tienda
from .models import Conversacion, Mensaje, MensajeAdjunto


class PruebasDeAdjuntosEnElChat(TestCase):
    def setUp(self):
        self.carpeta = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=self.carpeta)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.addCleanup(shutil.rmtree, self.carpeta, True)

        Tienda.objects.all().delete()
        self.tienda = Tienda.objects.create(nombre="Compuventas", slug="compuventas")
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

    def _foto(self, nombre="foto.png"):
        return SimpleUploadedFile(
            nombre, b"\x89PNG\r\n\x1a\n" + b"0" * 20, content_type="image/png"
        )

    def _pdf(self, nombre="factura.pdf"):
        return SimpleUploadedFile(
            nombre, b"%PDF-1.4\ncontenido de prueba", content_type="application/pdf"
        )

    def test_el_comprador_adjunta_archivos_y_el_vendedor_los_ve_y_descarga(self):
        self.client.force_login(self.cliente)
        respuesta = self.client.post(
            "/compuventas/mensajes/",
            {
                "texto": "Le envío la foto y la factura.",
                "archivos": [self._foto(), self._pdf()],
            },
        )
        self.assertRedirects(respuesta, "/compuventas/mensajes/")
        conversacion = Conversacion.objects.get(tienda=self.tienda, usuario=self.cliente)
        mensaje = conversacion.mensajes.get()
        self.assertEqual(mensaje.texto, "Le envío la foto y la factura.")
        adjuntos = list(mensaje.adjuntos.all())
        self.assertEqual(len(adjuntos), 2)
        self.assertEqual({a.nombre for a in adjuntos}, {"foto.png", "factura.pdf"})
        for adjunto in adjuntos:
            self.assertTrue(adjunto.archivo.name.startswith("adjuntos_chat/"))
            self.assertTrue(adjunto.archivo.storage.exists(adjunto.archivo.name))

        self.client.force_login(self.vendedor)
        hilo = self.client.get(f"/panel_usuario/tienda/mensajes/{conversacion.pk}/")
        self.assertContains(hilo, "chat-adjunto-imagen")
        self.assertContains(hilo, "factura.pdf")
        self.assertContains(hilo, "Le envío la foto y la factura.")

        foto = next(a for a in adjuntos if a.nombre == "foto.png")
        pdf = next(a for a in adjuntos if a.nombre == "factura.pdf")
        respuesta_foto = self.client.get(foto.url)
        self.assertEqual(respuesta_foto.status_code, 200)
        self.assertEqual(respuesta_foto["Content-Type"], "image/png")
        self.assertIn(b"PNG", b"".join(respuesta_foto.streaming_content))

        respuesta_pdf = self.client.get(pdf.url_descarga)
        self.assertEqual(respuesta_pdf.status_code, 200)
        self.assertEqual(respuesta_pdf["Content-Type"], "application/pdf")
        self.assertIn("attachment", respuesta_pdf["Content-Disposition"])
        self.assertIn("factura.pdf", respuesta_pdf["Content-Disposition"])

    def test_un_mensaje_puede_llevar_solo_adjuntos(self):
        self.client.force_login(self.vendedor)
        self.client.force_login(self.cliente)
        self.client.post(
            "/compuventas/mensajes/",
            {"texto": "Hola", "archivos": [self._pdf()]},
        )
        conversacion = Conversacion.objects.get(tienda=self.tienda, usuario=self.cliente)

        self.client.force_login(self.vendedor)
        respuesta = self.client.post(
            f"/panel_usuario/tienda/mensajes/{conversacion.pk}/",
            {"texto": "", "archivos": [self._foto("comprobante.png")]},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertTrue(datos["ok"])
        self.assertIn("comprobante.png", datos["mensaje"]["html"])
        mensaje = Mensaje.objects.get(es_vendedor=True)
        self.assertEqual(mensaje.texto, "")
        self.assertEqual(mensaje.adjuntos.count(), 1)
        self.assertIn("comprobante.png", mensaje.resumen)

        aviso = self.client.get(
            "/panel_usuario/tienda/mensajes/pendientes/",
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(aviso.status_code, 200)

    def test_un_archivo_no_permitido_no_se_guarda(self):
        self.client.force_login(self.cliente)
        respuesta = self.client.post(
            "/compuventas/mensajes/",
            {
                "texto": "Archivo peligroso",
                "archivos": [SimpleUploadedFile("virus.exe", b"MZ", content_type="application/octet-stream")],
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(respuesta.status_code, 400)
        datos = respuesta.json()
        self.assertFalse(datos["ok"])
        self.assertIn("no es un tipo de archivo permitido", datos["error"])
        self.assertEqual(Mensaje.objects.count(), 0)
        self.assertEqual(MensajeAdjunto.objects.count(), 0)

    def test_solo_los_participantes_pueden_descargar_el_adjunto(self):
        self.client.force_login(self.cliente)
        self.client.post(
            "/compuventas/mensajes/",
            {"texto": "Privado", "archivos": [self._pdf()]},
        )
        adjunto = MensajeAdjunto.objects.get()
        otro = User.objects.create_user("beto", email="beto@example.com", password="clave")

        self.client.force_login(otro)
        self.assertEqual(self.client.get(adjunto.url).status_code, 404)

        self.client.force_login(self.cliente)
        self.assertEqual(self.client.get(adjunto.url).status_code, 200)

        self.client.force_login(self.vendedor)
        self.assertEqual(self.client.get(adjunto.url).status_code, 200)
