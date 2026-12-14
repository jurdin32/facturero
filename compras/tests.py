"""Pruebas de proveedores y facturas de compra en la aplicación."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from factec.django.compras import FacturaCompra, Proveedor
from factec.django.documentos import Producto

from inventario.models import Existencia, Movimiento
from personalize_options.models import Opcion

__all__ = [
    "PruebasDeProveedores",
    "PruebasDeFacturasDeCompra",
    "PruebasDeConsultaRucDeProveedores",
]


class _BaseCompras(TestCase):
    def setUp(self) -> None:
        self.usuario = User.objects.create_user("comprador", password="x")
        self.client.force_login(self.usuario)


class PruebasDeProveedores(_BaseCompras):
    def test_la_pantalla_de_proveedor_prepara_la_consulta_al_escribir_el_ruc(self) -> None:
        pagina = self.client.get("/panel_usuario/compras/proveedores/nuevo/").content.decode()

        self.assertIn("data-consulta-ruc", pagina)
        self.assertIn("data-consultar-ruc", pagina)
        self.assertIn("data-boton-consultar-ruc", pagina)
        self.assertIn("data-aviso-ruc", pagina)

    def test_se_puede_registrar_un_proveedor_y_despues_editarlo(self) -> None:
        respuesta = self.client.post(
            "/panel_usuario/compras/proveedores/nuevo/",
            {
                "razon_social": "DISTRIBUIDORA ANDINA CÍA. LTDA.",
                "tipo_identificacion": "04",
                "identificacion": "1790012345001",
                "direccion": "Av. Amazonas 123",
                "email": "proveedor@example.com",
                "telefono": "0999999999",
                "contacto": "Ana Pérez",
                "activo": "on",
                "notas": "Entrega los martes",
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        proveedor = Proveedor.objects.get(identificacion="1790012345001")
        self.assertEqual(proveedor.contacto, "Ana Pérez")
        self.assertTrue(proveedor.activo)

    def test_las_opciones_de_compras_y_proveedores_quedan_creadas_al_migrar(self) -> None:
        for clave in ("facturas_compra", "proveedores"):
            self.assertTrue(Opcion.objects.filter(clave=clave, activo=True, en_menu=True).exists())


class PruebasDeConsultaRucDeProveedores(_BaseCompras):
    def test_la_consulta_local_devuelve_los_datos_del_proveedor(self) -> None:
        Proveedor.objects.create(
            razon_social="DISTRIBUIDORA ANDINA CÍA. LTDA.",
            identificacion="1790012345001",
            tipo_identificacion="04",
            direccion="Av. Amazonas 123",
            contacto="Ana Pérez",
            notas="Entrega los martes",
        )

        respuesta = self.client.get(
            "/panel_usuario/catalogos/clientes/consultar/",
            {"identificacion": "1790012345001"},
        )

        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertTrue(datos["encontrado"])
        self.assertEqual(datos["origen"], "local")
        self.assertEqual(datos["cliente"]["razon_social"], "DISTRIBUIDORA ANDINA CÍA. LTDA.")
        self.assertEqual(datos["cliente"]["contacto"], "Ana Pérez")
        self.assertEqual(datos["cliente"]["notas"], "Entrega los martes")

    def test_la_consulta_usa_el_sri_cuando_el_ruc_es_nuevo(self) -> None:
        cache.clear()
        self.addCleanup(cache.clear)
        resultado = SimpleNamespace(
            encontrado=True,
            ruc="1790012340001",
            datos={"Razón social": "PROVEEDOR NUEVO S.A."},
            crudo={
                "razonSocial": "PROVEEDOR NUEVO S.A.",
                "estadoContribuyenteRuc": "ACTIVO",
                "regimen": "GENERAL",
                "actividadEconomicaPrincipal": "COMERCIO",
            },
        )
        with (
            patch("catalogos.views.consultar_ruc_sri", return_value=resultado),
            patch("catalogos.views.direccion_matriz", return_value="Quito, Ecuador"),
        ):
            respuesta = self.client.get(
                "/panel_usuario/catalogos/clientes/consultar/",
                {"identificacion": "1790012340001"},
            )

        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertTrue(datos["encontrado"])
        self.assertEqual(datos["origen"], "sri")
        self.assertEqual(datos["cliente"]["razon_social"], "PROVEEDOR NUEVO S.A.")
        self.assertEqual(datos["cliente"]["direccion"], "Quito, Ecuador")
        self.assertEqual(datos["sri"]["estado"], "ACTIVO")


class PruebasDeFacturasDeCompra(_BaseCompras):
    def setUp(self) -> None:
        super().setUp()
        from conta_ec.django.plan import sembrar

        sembrar()
        self.proveedor = Proveedor.objects.create(
            razon_social="DISTRIBUIDORA ANDINA CÍA. LTDA.",
            identificacion="1790012345001",
            tipo_identificacion="04",
        )
        self.producto = Producto.objects.create(
            tipo="producto", codigo_principal="CAJA-1", descripcion="CAJA DE DOCE",
            unidad_medida="CAJA", precio_costo=Decimal("10.00"),
            codigo_porcentaje_iva="4",
        )

    def test_registrar_la_compra_actualiza_inventario_y_contabilidad(self) -> None:
        from conta_ec.django.models import Compra

        respuesta = self.client.post(
            "/panel_usuario/compras/nueva/",
            {
                "proveedor": self.proveedor.pk,
                "tipo_comprobante": "01",
                "numero": "001001000000123",
                "autorizacion": "",
                "fecha": "2026-12-10",
                "concepto": "Compra de cajas",
                "cod_sustento": "01",
                "forma_pago": "01",
                "propina": "0",
                "detalles-TOTAL_FORMS": "1",
                "detalles-INITIAL_FORMS": "0",
                "detalles-MIN_NUM_FORMS": "0",
                "detalles-MAX_NUM_FORMS": "1000",
                "detalles-0-producto": self.producto.pk,
                "detalles-0-descripcion": "",
                "detalles-0-cantidad": "2",
                "detalles-0-precio_unitario": "10,50",
                "detalles-0-descuento": "0",
                "detalles-0-codigo_porcentaje_iva": "4",
                "detalles-0-ingresa_inventario": "on",
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        compra = FacturaCompra.objects.get()
        self.assertEqual(compra.total, Decimal("24.15"))
        self.assertEqual(compra.detalles.get().descripcion, "CAJA DE DOCE")
        self.assertEqual(Existencia.objects.get(producto=self.producto).cantidad, Decimal("2"))
        self.assertEqual(Movimiento.objects.filter(referencia=f"COMPRA-{compra.pk}").count(), 1)
        compra_contable = Compra.objects.get(numero="001001000000123")
        self.assertTrue(compra_contable.asiento_id)
        self.assertTrue(FacturaCompra.objects.get(pk=compra.pk).contabilizada)

    def test_la_compra_rechaza_un_numero_sin_quince_digitos(self) -> None:
        respuesta = self.client.post(
            "/panel_usuario/compras/nueva/",
            {
                "proveedor": self.proveedor.pk,
                "tipo_comprobante": "01",
                "numero": "123",
                "fecha": "2026-12-10",
                "cod_sustento": "01",
                "forma_pago": "01",
                "propina": "0",
                "detalles-TOTAL_FORMS": "1",
                "detalles-INITIAL_FORMS": "0",
                "detalles-MIN_NUM_FORMS": "0",
                "detalles-MAX_NUM_FORMS": "1000",
                "detalles-0-producto": self.producto.pk,
                "detalles-0-descripcion": "CAJA DE DOCE",
                "detalles-0-cantidad": "1",
                "detalles-0-precio_unitario": "10",
                "detalles-0-descuento": "0",
                "detalles-0-codigo_porcentaje_iva": "4",
                "detalles-0-ingresa_inventario": "on",
            },
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(FacturaCompra.objects.exists())
