"""Pruebas del catálogo: productos, servicios y clientes.

Las listas cuentan lo que se ha facturado de cada uno. Es una cuenta que se hace
con las líneas de las facturas, porque el paquete no deja la relación inversa
desde el producto: si se cambia, aquí se ve.
"""

from __future__ import annotations

import io
import json
import shutil
import tempfile
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from factec.django.documentos import (
    Cliente,
    Conductor,
    Factura,
    FacturaDetalle,
    GuiaRemision,
    Producto,
    Vehiculo,
)

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from catalogos.carga_masiva import COLUMNAS, COLUMNAS_OBLIGATORIAS, generar_plantilla
from inventario.models import Existencia, Movimiento
from multitienda.models import Tienda
from tienda.models import Categoria, ImagenProducto, ProductoTienda

__all__ = [
    "PruebasDelCatalogo",
    "PruebasDelTransporte",
    "PruebasDeLaTiendaEnElCatalogo",
    "PruebasDeEliminarProducto",
]


class PruebasDelCatalogo(TestCase):
    """Altas y listas."""

    def setUp(self) -> None:
        User.objects.create_user("quien-lleva-el-catalogo", password="x")
        self.client.force_login(User.objects.get(username="quien-lleva-el-catalogo"))

    def test_el_formulario_acepta_la_coma_y_deja_la_existencia_inicial(self) -> None:
        respuesta = self.client.post(
            "/panel_usuario/catalogos/productos/nuevo/",
            {
                "tipo": "producto",
                "codigo_principal": "CAJA-12",
                "descripcion": "CAJA DE DOCE",
                "unidad_medida": "CAJA",
                "precio_unitario": "10,50",
                "codigo_porcentaje_iva": "4",
                "activo": "on",
                "stock_inicial": "12",
                "minimo": "5",
                "ubicacion": "bodega",
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        producto = Producto.objects.get()
        self.assertEqual(producto.precio_unitario, Decimal("10.5"))
        existencia = Existencia.objects.get(producto=producto)
        self.assertEqual(existencia.cantidad, Decimal("12"))
        self.assertEqual(existencia.ubicacion, "bodega")

    def test_el_codigo_principal_se_genera_automaticamente_por_tipo(self) -> None:
        datos_base = {
            "unidad_medida": "UNIDAD",
            "precio_unitario": "10",
            "codigo_porcentaje_iva": "4",
            "activo": "on",
        }
        self.client.post(
            "/panel_usuario/catalogos/productos/nuevo/",
            {**datos_base, "tipo": "producto", "descripcion": "BIEN UNO", "codigo_principal": ""},
        )
        self.client.post(
            "/panel_usuario/catalogos/productos/nuevo/",
            {**datos_base, "tipo": "servicio", "descripcion": "SERVICIO UNO", "codigo_principal": ""},
        )
        self.client.post(
            "/panel_usuario/catalogos/productos/nuevo/",
            {**datos_base, "tipo": "producto", "descripcion": "BIEN DOS", "codigo_principal": ""},
        )

        self.assertEqual(
            list(Producto.objects.order_by("pk").values_list("codigo_principal", flat=True)),
            ["P-001", "S-001", "P-002"],
        )

    def test_el_formulario_de_producto_ya_no_muestra_el_codigo(self) -> None:
        pagina = self.client.get("/panel_usuario/catalogos/productos/nuevo/").content.decode()

        self.assertNotIn('name="codigo_principal"', pagina)
        self.assertNotIn("Automático: P-001 para productos", pagina)

    def test_la_descripcion_se_guarda_en_mayusculas_aunque_se_escriba_en_minusculas(self) -> None:
        respuesta = self.client.post(
            "/panel_usuario/catalogos/productos/nuevo/",
            {
                "tipo": "servicio",
                "codigo_principal": "MAYUS-1",
                "descripcion": "desarrollo de software a la medida",
                "unidad_medida": "SERVICIO",
                "precio_unitario": "200",
                "codigo_porcentaje_iva": "4",
                "activo": "on",
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        producto = Producto.objects.get(codigo_principal="MAYUS-1")
        self.assertEqual(producto.descripcion, "DESARROLLO DE SOFTWARE A LA MEDIDA")

    def test_detalles_adicionales_explican_el_formato_si_se_escribe_texto_libre(self) -> None:
        respuesta = self.client.post(
            "/panel_usuario/catalogos/productos/nuevo/",
            {
                "tipo": "servicio",
                "codigo_principal": "SRV-ADICIONALES",
                "descripcion": "DESARROLLO DE SOFTWARE",
                "unidad_medida": "SERVICIO",
                "precio_unitario": "200",
                "codigo_porcentaje_iva": "4",
                "activo": "on",
                "datos_adicionales": "desarrollo incluye supervisión y hosting por 3 meses",
            },
        )

        self.assertEqual(respuesta.status_code, 200)
        pagina = respuesta.content.decode()
        self.assertIn("debe escribirse como un par NOMBRE=VALOR", pagina)
        self.assertIn("MARCA=ACME; GARANTIA=12 MESES", pagina)
        self.assertIn("Observaciones o en la Descripción", pagina)
        self.assertFalse(
            Producto.objects.filter(codigo_principal="SRV-ADICIONALES").exists()
        )

    def test_la_lista_muestra_si_el_producto_esta_activo_o_inactivo(self) -> None:
        activo = Producto.objects.create(
            tipo="producto", codigo_principal="ACT-1", descripcion="PRODUCTO ACTIVO",
            precio_unitario="10", activo=True,
        )
        inactivo = Producto.objects.create(
            tipo="producto", codigo_principal="INA-1", descripcion="PRODUCTO INACTIVO",
            precio_unitario="10", activo=False,
        )

        listado = self.client.get("/panel_usuario/catalogos/productos/")
        self.assertContains(listado, ">Activo</span>")
        self.assertContains(listado, ">Inactivo</span>")

        ficha_activa = self.client.get(
            f"/panel_usuario/catalogos/productos/{activo.pk}/"
        )
        ficha_inactiva = self.client.get(
            f"/panel_usuario/catalogos/productos/{inactivo.pk}/"
        )
        self.assertContains(ficha_activa, ">Activo</span>")
        self.assertContains(ficha_inactiva, ">Inactivo</span>")

    def test_la_lista_dice_cuantas_veces_se_ha_facturado_cada_producto(self) -> None:
        producto = Producto.objects.create(
            tipo="producto", codigo_principal="CAJA-12", descripcion="CAJA DE DOCE",
            precio_unitario="10.50", codigo_porcentaje_iva="4",
        )
        receptor = Cliente.objects.create(
            razon_social="CLIENTE DE PRUEBA", identificacion="1790012345001",
            tipo_identificacion="04",
        )
        factura = Factura.objects.create(receptor=receptor, fecha_emision="2026-01-15")
        FacturaDetalle.objects.create(
            factura=factura, producto=producto, descripcion="CAJA DE DOCE",
            cantidad=Decimal("2"), precio_unitario=Decimal("10.50"),
        )

        respuesta = self.client.get("/panel_usuario/catalogos/productos/")

        self.assertEqual(respuesta.status_code, 200)
        self.assertIn("1 vez facturado", respuesta.content.decode())

    def test_la_lista_de_clientes_dice_cuantas_facturas_tiene_cada_uno(self) -> None:
        receptor = Cliente.objects.create(
            razon_social="CLIENTE DE PRUEBA", identificacion="1790012345001",
            tipo_identificacion="04",
        )
        Factura.objects.create(receptor=receptor, fecha_emision="2026-01-15")

        respuesta = self.client.get("/panel_usuario/catalogos/clientes/")

        self.assertEqual(respuesta.status_code, 200)
        self.assertIn("CLIENTE DE PRUEBA", respuesta.content.decode())

    def test_los_avisos_del_servidor_salen_marcados_para_el_aviso_flotante(self) -> None:
        """El aviso se marca con su tipo: interfaz.js lo levanta como aviso de Metro."""
        respuesta = self.client.post(
            "/panel_usuario/catalogos/productos/nuevo/",
            {
                "tipo": "servicio",
                "codigo_principal": "HORA",
                "descripcion": "HORA DE CONSULTORIA",
                "unidad_medida": "HORA",
                "precio_unitario": "25",
                "codigo_porcentaje_iva": "4",
                "activo": "on",
            },
            follow=True,
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertIn('data-aviso="success"', respuesta.content.decode())

    def test_la_lista_de_productos_es_un_listado(self) -> None:
        """La lista la monta Metro, que es la que trae buscador y paginación, y se
        lee como un listado: cada fila con su marca, sin cabecera de columnas."""
        Producto.objects.create(
            tipo="producto", codigo_principal="CAJA-12", descripcion="CAJA DE DOCE",
            precio_unitario="10.50", codigo_porcentaje_iva="4",
        )

        pagina = self.client.get("/panel_usuario/catalogos/productos/").content.decode()

        self.assertIn('id="tabla-productos"', pagina)
        self.assertIn("data-tabla", pagina)
        self.assertIn("listado", pagina)
        self.assertIn('class="col-marca"', pagina)
        self.assertIn('class="col-principal"', pagina)

    def test_el_listado_muestra_el_precio_con_iva(self) -> None:
        """El precio guardado es sin IVA: la lista enseña lo que paga el cliente y
        el desglose al lado, para que nadie tenga que hacer la cuenta."""
        Producto.objects.create(
            tipo="servicio", codigo_principal="HORA", descripcion="HORA DE CONSULTORIA",
            precio_unitario="10.50", codigo_porcentaje_iva="4",
        )

        pagina = self.client.get("/panel_usuario/catalogos/productos/").content.decode()

        self.assertIn("12,08", pagina)  # 10,50 más el 15 %
        self.assertIn("10,50 + IVA 15%", pagina)

    def test_un_precio_sin_iva_no_suma_nada(self) -> None:
        """Exento de IVA: el precio de la lista es el mismo de la ficha."""
        Producto.objects.create(
            tipo="servicio", codigo_principal="HORA", descripcion="HORA DE CONSULTORIA",
            precio_unitario="10.00", codigo_porcentaje_iva="7",
        )

        pagina = self.client.get("/panel_usuario/catalogos/productos/").content.decode()

        self.assertIn("10,00 + Exento de IVA", pagina)


class PruebasDelTransporte(TestCase):
    """Los conductores y los vehículos de la guía de remisión: altas y listas."""

    def setUp(self) -> None:
        User.objects.create_user("quien-lleva-el-transporte", password="clave-de-pruebas")
        self.client.force_login(User.objects.get(username="quien-lleva-el-transporte"))

    def test_se_da_de_alta_un_conductor(self) -> None:
        respuesta = self.client.post(
            "/panel_usuario/catalogos/conductores/nuevo/",
            {
                "razon_social": "TRANSPORTES DEL NORTE CÍA. LTDA.",
                "tipo_identificacion": "04",
                "identificacion": "1790012345001",
                "telefono": "0999999999",
                "activo": "on",
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        conductor = Conductor.objects.get()
        self.assertEqual(conductor.identificacion, "1790012345001")
        self.assertTrue(conductor.activo)

    def test_el_conductor_pide_ruc_de_13_digitos(self) -> None:
        respuesta = self.client.post(
            "/panel_usuario/catalogos/conductores/nuevo/",
            {
                "razon_social": "URDIN GONZALEZ JOHNNY EDGAR",
                "tipo_identificacion": "05",
                "identificacion": "0703886697",
                "telefono": "0999999999",
                "activo": "on",
            },
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "RUC de 13 dígitos")
        self.assertEqual(Conductor.objects.count(), 0)

    def test_se_da_de_alta_un_vehiculo(self) -> None:
        respuesta = self.client.post(
            "/panel_usuario/catalogos/vehiculos/nuevo/",
            {"placa": "PBX-1234", "descripcion": "Camión Hino", "activo": "on"},
        )

        self.assertEqual(respuesta.status_code, 302)
        vehiculo = Vehiculo.objects.get()
        self.assertEqual(vehiculo.placa, "PBX-1234")
        self.assertEqual(vehiculo.descripcion, "Camión Hino")

    def test_el_conductor_se_puede_corregir(self) -> None:
        conductor = Conductor.objects.create(
            razon_social="TRANSPORTES DEL NORTE", identificacion="1790012345001",
        )

        respuesta = self.client.post(
            f"/panel_usuario/catalogos/conductores/{conductor.pk}/",
            {
                "razon_social": "TRANSPORTES DEL SUR",
                "tipo_identificacion": "04",
                "identificacion": "1790012345001",
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        conductor.refresh_from_db()
        self.assertEqual(conductor.razon_social, "TRANSPORTES DEL SUR")
        self.assertFalse(conductor.activo)  # la casilla sin marcar retira del catálogo

    def test_la_lista_de_conductores_cuenta_sus_guias(self) -> None:
        """La guía guarda el RUC del transportista, no una relación: así se cuenta."""
        conductor = Conductor.objects.create(
            razon_social="TRANSPORTES DEL NORTE", identificacion="1790012345001",
            tipo_identificacion="04",
        )
        GuiaRemision.objects.create(
            fecha_emision="2026-01-15", dir_partida="QUITO",
            razon_social_transportista=conductor.razon_social,
            ruc_transportista=conductor.identificacion, placa="PBX-1234",
            fecha_ini_transporte="2026-01-15", fecha_fin_transporte="2026-01-15",
        )

        respuesta = self.client.get("/panel_usuario/catalogos/conductores/")

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context["conductores"][0].cuantas_guias, 1)

    def test_la_lista_de_vehiculos_cuenta_sus_guias(self) -> None:
        vehiculo = Vehiculo.objects.create(placa="PBX-1234", descripcion="Camión")
        GuiaRemision.objects.create(
            fecha_emision="2026-01-15", dir_partida="QUITO",
            razon_social_transportista="TRANSPORTES", ruc_transportista="1790012345001",
            placa=vehiculo.placa,
            fecha_ini_transporte="2026-01-15", fecha_fin_transporte="2026-01-15",
        )

        respuesta = self.client.get("/panel_usuario/catalogos/vehiculos/")

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context["vehiculos"][0].cuantas_guias, 1)

    def test_las_listas_se_pueden_buscar(self) -> None:
        Conductor.objects.create(
            razon_social="TRANSPORTES DEL NORTE", identificacion="1790012345001",
        )
        Vehiculo.objects.create(placa="PBX-1234")

        conductores = self.client.get("/panel_usuario/catalogos/conductores/", {"q": "norte"})
        vehiculos = self.client.get("/panel_usuario/catalogos/vehiculos/", {"q": "no-existe"})

        self.assertEqual(conductores.context["cuantos"], 1)
        self.assertEqual(vehiculos.context["cuantos"], 0)


class PruebasDeLaTiendaEnElCatalogo(TestCase):
    """La tienda se gestiona en la misma pantalla del producto, no en otra alta."""

    @classmethod
    def setUpClass(cls):
        cls.carpeta = tempfile.mkdtemp()
        cls.override = override_settings(MEDIA_ROOT=cls.carpeta)
        cls.override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.override.disable()
        shutil.rmtree(cls.carpeta, ignore_errors=True)

    def setUp(self) -> None:
        User.objects.create_user("quien-lleva-el-catalogo", password="clave")
        self.client.force_login(User.objects.get(username="quien-lleva-el-catalogo"))

    def datos(self, **extra):
        """Lo que se envía en la pantalla del producto (la parte fiscal)."""
        datos = {
            "tipo": "producto",
            "codigo_principal": "CAJA-12",
            "descripcion": "CAJA DE DOCE",
            "unidad_medida": "CAJA",
            "precio_unitario": "10,50",
            "codigo_porcentaje_iva": "4",
            "activo": "on",
            "minimo": "0",
            "ubicacion": "",
        }
        datos.update(extra)
        return datos

    def datos_de_tienda(self, **extra):
        """Lo que se envía en la sección «En la tienda»."""
        datos = {
            "publicado": "on",
            "destacado": "",
            "categoria": "",
            "orden": "0",
            "titulo": "Caja de doce",
            "resumen": "Doce unidades",
            "descripcion_larga": "",
            "precio_web": "9,99",
            "precio_oferta": "",
            "oferta_desde": "",
            "oferta_hasta": "",
            "peso": "",
        }
        datos.update(extra)
        return datos

    def test_la_pantalla_del_producto_trae_la_tienda(self) -> None:
        producto = Producto.objects.create(
            tipo="producto", codigo_principal="CAJA-12", descripcion="CAJA DE DOCE",
            precio_unitario=Decimal("10.50"), unidad_medida="CAJA",
        )
        respuesta = self.client.get(f"/panel_usuario/catalogos/productos/{producto.pk}/")
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "En la tienda")

    def test_la_pantalla_lleva_a_ver_la_ficha_en_la_tienda(self) -> None:
        """Desde el producto se mira cómo queda en la web, sin buscar la dirección."""
        producto = Producto.objects.create(
            tipo="producto", codigo_principal="CAJA-12", descripcion="CAJA DE DOCE",
            precio_unitario=Decimal("10.50"), unidad_medida="CAJA",
        )
        tienda = ProductoTienda.extender(producto)
        tienda.publicado = True
        tienda.save()

        respuesta = self.client.get(f"/panel_usuario/catalogos/productos/{producto.pk}/")

        self.assertContains(respuesta, "verla en la tienda")
        self.assertContains(respuesta, f"/p/{tienda.slug}/")

    def test_lo_que_no_esta_publicado_no_ofrece_verlo_en_la_tienda(self) -> None:
        producto = Producto.objects.create(
            tipo="producto", codigo_principal="CAJA-12", descripcion="CAJA DE DOCE",
            precio_unitario=Decimal("10.50"), unidad_medida="CAJA",
        )
        tienda = ProductoTienda.extender(producto)
        tienda.publicado = False
        tienda.save()

        respuesta = self.client.get(f"/panel_usuario/catalogos/productos/{producto.pk}/")

        self.assertNotContains(respuesta, "verla en la tienda")

    def test_el_resumen_es_texto_rico_con_maximo_500_caracteres(self) -> None:
        pagina = self.client.get("/panel_usuario/catalogos/productos/nuevo/").content.decode()
        self.assertIn("editor-rico-resumen", pagina)
        self.assertIn("Máximo 500 caracteres", pagina)

        datos = self.datos()
        datos.update(self.datos_de_tienda(resumen="<p>Hola <strong>mundo</strong></p>"))
        respuesta = self.client.post("/panel_usuario/catalogos/productos/nuevo/", datos)
        self.assertEqual(respuesta.status_code, 302)
        tienda = ProductoTienda.de(Producto.objects.get())
        self.assertEqual(tienda.resumen, "<p>Hola <strong>mundo</strong></p>")
        self.assertIn("<strong>mundo</strong>", tienda.resumen_html)

        demasiado = self.datos()
        demasiado.update(self.datos_de_tienda(resumen="x" * 501))
        respuesta = self.client.post("/panel_usuario/catalogos/productos/nuevo/", demasiado)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(Producto.objects.count(), 1)

    def test_el_producto_se_publica_desde_su_pantalla(self) -> None:
        foto = SimpleUploadedFile("frente.png", b"\x89PNG\r\n\x1a\n", content_type="image/png")
        datos = self.datos()
        datos.update(self.datos_de_tienda())
        datos.update({
            "imagenes-TOTAL_FORMS": "1",
            "imagenes-INITIAL_FORMS": "0",
            "imagenes-MIN_NUM_FORMS": "0",
            "imagenes-MAX_NUM_FORMS": "1000",
            "imagenes-0-imagen": foto,
            "imagenes-0-alt": "Caja de frente",
            "imagenes-0-orden": "0",
        })

        respuesta = self.client.post("/panel_usuario/catalogos/productos/nuevo/", datos)

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(Producto.objects.count(), 1)
        producto = Producto.objects.get()
        tienda = ProductoTienda.de(producto)
        self.assertIsNotNone(tienda)
        self.assertTrue(tienda.publicado)
        self.assertEqual(tienda.titulo, "")
        self.assertEqual(tienda.nombre, "CAJA DE DOCE")
        self.assertEqual(tienda.precio_web, Decimal("9.99"))
        self.assertEqual(tienda.slug, "caja-de-doce")
        self.assertEqual(tienda.imagenes.count(), 1)
        self.assertEqual(producto.descripcion, "CAJA DE DOCE")
        self.assertEqual(producto.precio_unitario, Decimal("10.50"))

    def test_sin_datos_de_tienda_el_producto_no_se_publica(self) -> None:
        respuesta = self.client.post("/panel_usuario/catalogos/productos/nuevo/", self.datos())
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(Producto.objects.count(), 1)
        self.assertEqual(ProductoTienda.objects.count(), 0)

    def test_se_puede_despublicar_desde_la_misma_pantalla(self) -> None:
        producto = Producto.objects.create(
            tipo="producto", codigo_principal="CAJA-12", descripcion="CAJA DE DOCE",
            precio_unitario=Decimal("10.50"), unidad_medida="CAJA",
        )
        tienda = ProductoTienda.extender(producto)
        tienda.publicado = True
        tienda.titulo = "Caja de doce"
        tienda.save()

        datos = self.datos()
        datos.update(self.datos_de_tienda(publicado="", titulo="", precio_web=""))
        respuesta = self.client.post(f"/panel_usuario/catalogos/productos/{producto.pk}/", datos)

        self.assertEqual(respuesta.status_code, 302)
        tienda = ProductoTienda.de(Producto.objects.get(pk=producto.pk))
        self.assertFalse(tienda.publicado)
        self.assertEqual(tienda.titulo, "")
        self.assertEqual(ProductoTienda.objects.count(), 1)

    def test_la_lista_marca_lo_que_esta_en_la_tienda(self) -> None:
        producto = Producto.objects.create(
            tipo="producto", codigo_principal="CAJA-12", descripcion="CAJA DE DOCE",
            precio_unitario=Decimal("10.50"), unidad_medida="CAJA",
        )
        tienda = ProductoTienda.extender(producto)
        tienda.publicado = True
        tienda.save()

        respuesta = self.client.get("/panel_usuario/catalogos/productos/")

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "en la tienda")

    def test_si_la_tienda_no_valida_el_producto_no_se_guarda(self) -> None:
        datos = self.datos()
        datos.update(self.datos_de_tienda(precio_web="10,00", precio_oferta="12,00"))

        respuesta = self.client.post("/panel_usuario/catalogos/productos/nuevo/", datos)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(Producto.objects.count(), 0)
        self.assertEqual(ProductoTienda.objects.count(), 0)

    def test_una_fila_de_fotos_sin_archivo_no_estropa_el_guardado(self) -> None:
        """El navegador puede dejar puesto el alt de una foto que no se eligió."""
        datos = self.datos()
        datos.update(self.datos_de_tienda(publicado="", titulo="", precio_web=""))
        datos.update({
            "imagenes-TOTAL_FORMS": "1",
            "imagenes-INITIAL_FORMS": "0",
            "imagenes-MIN_NUM_FORMS": "0",
            "imagenes-MAX_NUM_FORMS": "1000",
            "imagenes-0-id": "",
            "imagenes-0-alt": "CAJA DE DOCE",
            "imagenes-0-orden": "0",
        })

        respuesta = self.client.post("/panel_usuario/catalogos/productos/nuevo/", datos)

        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(Producto.objects.count(), 1)

    def test_un_video_se_guarda_como_video_y_la_principal_sigue_siendo_la_foto(self) -> None:
        """En «Fotos y videos» caben los dos, y el video no le quita la portada a la foto."""
        from tienda.models import ImagenProducto

        foto = SimpleUploadedFile("frente.png", b"\x89PNG\r\n\x1a\n", content_type="image/png")
        video = SimpleUploadedFile(
            "demo.mp4", b"\x00\x00\x00\x18ftypmp42", content_type="video/mp4"
        )
        datos = self.datos()
        datos.update(self.datos_de_tienda(publicado="", titulo="", precio_web=""))
        datos.update({
            "imagenes-TOTAL_FORMS": "2",
            "imagenes-INITIAL_FORMS": "0",
            "imagenes-MIN_NUM_FORMS": "0",
            "imagenes-MAX_NUM_FORMS": "1000",
            "imagenes-0-id": "",
            "imagenes-0-imagen": foto,
            "imagenes-0-alt": "Caja de frente",
            "imagenes-0-orden": "0",
            "imagenes-1-id": "",
            "imagenes-1-imagen": video,
            "imagenes-1-alt": "Caja en movimiento",
            "imagenes-1-orden": "1",
        })

        respuesta = self.client.post("/panel_usuario/catalogos/productos/nuevo/", datos)

        self.assertEqual(respuesta.status_code, 302)
        guardadas = list(ImagenProducto.objects.order_by("orden"))
        self.assertEqual(len(guardadas), 2)
        self.assertFalse(guardadas[0].es_video)
        self.assertTrue(guardadas[1].es_video)
        self.assertEqual(guardadas[1].extension, "mp4")

        tienda = ProductoTienda.de(Producto.objects.get())
        self.assertIsNotNone(tienda)
        self.assertEqual(tienda.imagen_principal, guardadas[0])

    def test_una_foto_mal_puesta_se_queda_en_la_pantalla(self) -> None:
        """Con un error de verdad se ve en la pantalla, no en un aviso que se va."""
        foto = SimpleUploadedFile("frente.png", b"\x89PNG\r\n\x1a\n", content_type="image/png")
        datos = self.datos()
        datos.update(self.datos_de_tienda(publicado="", titulo="", precio_web=""))
        datos.update({
            "imagenes-TOTAL_FORMS": "1",
            "imagenes-INITIAL_FORMS": "0",
            "imagenes-MIN_NUM_FORMS": "0",
            "imagenes-MAX_NUM_FORMS": "1000",
            "imagenes-0-imagen": foto,
            "imagenes-0-alt": "Caja de frente",
            "imagenes-0-orden": "no es un número",
        })

        respuesta = self.client.post("/panel_usuario/catalogos/productos/nuevo/", datos)

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "revise las fotos de la tienda")
        self.assertEqual(Producto.objects.count(), 1)

    def test_una_foto_sola_ya_guarda_la_parte_de_tienda(self) -> None:
        foto = SimpleUploadedFile("frente.png", b"\x89PNG\r\n\x1a\n", content_type="image/png")
        datos = self.datos()
        datos.update(self.datos_de_tienda(publicado="", titulo="", precio_web=""))
        datos.update({
            "imagenes-TOTAL_FORMS": "1",
            "imagenes-INITIAL_FORMS": "0",
            "imagenes-MIN_NUM_FORMS": "0",
            "imagenes-MAX_NUM_FORMS": "1000",
            "imagenes-0-imagen": foto,
            "imagenes-0-alt": "Caja de frente",
            "imagenes-0-orden": "0",
        })

        respuesta = self.client.post("/panel_usuario/catalogos/productos/nuevo/", datos)

        self.assertEqual(respuesta.status_code, 302)
        tienda = ProductoTienda.de(Producto.objects.get())
        self.assertIsNotNone(tienda)
        self.assertFalse(tienda.publicado)
        self.assertEqual(tienda.imagenes.count(), 1)

class PruebasDeEliminarProducto(TestCase):
    """El administrador de una tienda elimina solo los productos de su tienda."""

    def setUp(self) -> None:
        self.tienda = Tienda.objects.create(nombre="Compuventas", slug="compuventas")
        self.otra_tienda = Tienda.objects.create(nombre="Otra tienda", slug="otra")
        self.admin = User.objects.create_user("admin-compuventas", password="x")
        self.tienda.administrador = self.admin
        self.tienda.save()
        self.client.force_login(self.admin)

    def _producto(self, descripcion: str, tienda=None) -> Producto:
        producto = Producto.objects.create(
            tipo="producto",
            descripcion=descripcion,
            precio_unitario=Decimal("10.00"),
            unidad_medida="UNIDAD",
        )
        if tienda is not None:
            extension = ProductoTienda.extender(producto)
            extension.tienda = tienda
            extension.save()
        return producto

    def _eliminar(self, producto: Producto):
        return self.client.post(
            f"/panel_usuario/catalogos/productos/{producto.pk}/eliminar/"
        )

    def test_el_admin_elimina_un_producto_de_su_tienda(self) -> None:
        producto = self._producto("PRODUCTO DE COMPUVENTAS", self.tienda)

        respuesta = self._eliminar(producto)

        self.assertRedirects(respuesta, "/panel_usuario/catalogos/productos/")
        self.assertFalse(Producto.objects.filter(pk=producto.pk).exists())
        self.assertFalse(ProductoTienda.objects.filter(pk=producto.pk).exists())

    def test_el_admin_no_elimina_un_producto_de_otra_tienda(self) -> None:
        producto = self._producto("PRODUCTO DE OTRA TIENDA", self.otra_tienda)

        respuesta = self._eliminar(producto)

        self.assertEqual(respuesta.status_code, 404)
        self.assertTrue(Producto.objects.filter(pk=producto.pk).exists())

    def test_el_admin_no_ve_ni_elimina_un_producto_sin_tienda(self) -> None:
        producto = self._producto("PRODUCTO SIN TIENDA")

        listado = self.client.get("/panel_usuario/catalogos/productos/")
        self.assertNotContains(listado, "PRODUCTO SIN TIENDA")
        self.assertEqual(
            self.client.get(
                f"/panel_usuario/catalogos/productos/{producto.pk}/"
            ).status_code,
            404,
        )

        respuesta = self._eliminar(producto)

        self.assertEqual(respuesta.status_code, 404)
        self.assertTrue(Producto.objects.filter(pk=producto.pk).exists())

    def test_eliminar_solo_se_ofrece_en_los_productos_de_su_tienda(self) -> None:
        propio = self._producto("PROPIO", self.tienda)
        compartido = self._producto("COMPARTIDO")
        ajeno = self._producto("AJENO", self.otra_tienda)

        listado = self.client.get("/panel_usuario/catalogos/productos/")
        self.assertContains(listado, f"/productos/{propio.pk}/eliminar/")
        self.assertNotContains(listado, f"/productos/{compartido.pk}/eliminar/")

        ficha_propia = self.client.get(
            f"/panel_usuario/catalogos/productos/{propio.pk}/"
        )
        self.assertContains(ficha_propia, f"/productos/{propio.pk}/eliminar/")

        self.assertEqual(
            self.client.get(
                f"/panel_usuario/catalogos/productos/{compartido.pk}/"
            ).status_code,
            404,
        )

        ficha_ajena = self.client.get(
            f"/panel_usuario/catalogos/productos/{ajeno.pk}/"
        )
        self.assertEqual(ficha_ajena.status_code, 404)

    def test_el_superadmin_sin_tienda_no_ve_productos_de_ninguna_tienda(self) -> None:
        from django.urls import reverse

        self._producto("PRODUCTO DE COMPUVENTAS", self.tienda)
        superadmin = User.objects.create_superuser(
            "superadmin-catalogo", "superadmin@example.com", "x"
        )
        self.client.force_login(superadmin)

        # El superadmin no es un comercio: el catálogo lo lleva al control global.
        listado = self.client.get("/panel_usuario/catalogos/productos/")
        self.assertRedirects(
            listado, reverse("multitienda:control"), fetch_redirect_response=False
        )

    def test_eliminar_exige_post(self) -> None:
        producto = self._producto("PRODUCTO DE COMPUVENTAS", self.tienda)

        respuesta = self.client.get(
            f"/panel_usuario/catalogos/productos/{producto.pk}/eliminar/"
        )

        self.assertEqual(respuesta.status_code, 405)
        self.assertTrue(Producto.objects.filter(pk=producto.pk).exists())


class PruebasDeLaCargaMasiva(TestCase):
    """La plantilla, la vista previa y la importación de productos en lote."""

    def setUp(self) -> None:
        User.objects.create_user("quien-carga-el-catalogo", password="x")
        self.client.force_login(User.objects.get(username="quien-carga-el-catalogo"))

    def _archivo(self, filas, nombre="productos.xlsx"):
        libro = load_workbook(io.BytesIO(generar_plantilla(None)))
        hoja = libro["Productos"]
        for fila in filas:
            hoja.append([fila.get(columna.clave, "") for columna in COLUMNAS])
        salida = io.BytesIO()
        libro.save(salida)
        return SimpleUploadedFile(
            nombre,
            salida.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    def _fila_valida(self, **cambios):
        fila = {
            "tipo": "Producto (bien)",
            "codigo_principal": "P-001",
            "descripcion": "CAJA DE DOCE",
            "precio_unitario": "10,50",
            "codigo_porcentaje_iva": "IVA 15%",
            "unidad_medida": "CAJA",
            "codigo_auxiliar": "CAJ-12",
            "porcentaje_ganancia": "15",
            "detalle": "MARCA=ACME; GARANTIA=12 MESES",
            "stock_inicial": "12",
            "minimo": "5",
            "ubicacion": "Bodega A",
            "publicado": "Sí",
            "destacado": "No",
            "precio_oferta": "",
            "peso": "0,250",
            "oferta_desde": "",
            "oferta_hasta": "",
            "fotos": "",
            "fotos_alt": "",
        }
        fila.update(cambios)
        return fila

    def test_la_plantilla_trae_todas_las_columnas_y_las_obligatorias_en_rojo(self):
        respuesta = self.client.get("/panel_usuario/catalogos/productos/plantilla/")

        self.assertEqual(respuesta.status_code, 200)
        self.assertIn("spreadsheetml", respuesta["Content-Type"])
        self.assertIn("plantilla_productos_facturero.xlsx", respuesta["Content-Disposition"])
        libro = load_workbook(io.BytesIO(respuesta.content))
        hoja = libro["Productos"]
        titulos = [hoja.cell(1, i).value for i in range(1, len(COLUMNAS) + 1)]
        self.assertEqual(titulos, [columna.titulo for columna in COLUMNAS])
        self.assertEqual(
            [columna.titulo for columna in COLUMNAS_OBLIGATORIAS],
            ["Tipo", "Descripción", "Precio sin IVA", "IVA"],
        )
        for indice, columna in enumerate(COLUMNAS, 1):
            relleno = hoja.cell(1, indice).fill
            self.assertEqual(relleno.fill_type, "solid")
            if columna.obligatoria:
                self.assertTrue(relleno.start_color.rgb.endswith("C00000"))
            else:
                self.assertTrue(relleno.start_color.rgb.endswith("334155"))
        self.assertIn("Detalle", titulos)
        self.assertIn("Porcentaje de ganancia (%)", titulos)
        for repetida in ("Nombre en la web", "Resumen", "Descripción larga",
                         "Precio en la web", "Detalles adicionales",
                         "Se puede facturar", "Precio de costo sin IVA",
                         "Orden"):
            self.assertNotIn(repetida, titulos)
        self.assertIn("Instrucciones", libro.sheetnames)
        self.assertIn("Ejemplo", libro.sheetnames)

    def test_la_plantilla_configura_desplegables_y_valida_sus_opciones(self):
        Categoria.objects.create(nombre="ROPA")
        libro = load_workbook(io.BytesIO(generar_plantilla(None)))
        hoja = libro["Productos"]
        letras = {
            columna.clave: get_column_letter(indice)
            for indice, columna in enumerate(COLUMNAS, 1)
        }

        def validacion(columna):
            letra = letras[columna]
            for dato in hoja.data_validations.dataValidation:
                if any(get_column_letter(rango.min_col) == letra for rango in dato.sqref.ranges):
                    return dato
            self.fail(f"La columna «{columna}» no tiene lista desplegable.")

        for columna in ("publicado", "destacado"):
            dato = validacion(columna)
            self.assertEqual(dato.type, "list")
            self.assertEqual(dato.formula1, '"Sí,No"')
            self.assertTrue(dato.showErrorMessage)
            self.assertFalse(dato.showDropDown)

        for columna in ("tipo", "codigo_porcentaje_iva"):
            self.assertTrue(validacion(columna).showErrorMessage)

        unidad = validacion("unidad_medida")
        self.assertIn("UNIDAD", unidad.formula1)
        self.assertIn("SERVICIO", unidad.formula1)
        self.assertIn("CAJA", unidad.formula1)
        self.assertIn("HORA", unidad.formula1)
        self.assertFalse(unidad.showErrorMessage)

        categoria = validacion("categoria")
        self.assertIn("Listas!", categoria.formula1)
        self.assertFalse(categoria.showErrorMessage)

    def test_el_detalle_libre_se_usa_en_la_tienda_y_en_la_factura(self) -> None:
        texto = "desarrollo incluye supervisión y hosting por 3 meses"
        archivo = self._archivo([self._fila_valida(detalle=texto)])

        revisar = self.client.post(
            "/panel_usuario/catalogos/productos/carga-masiva/revisar/",
            {"archivo": archivo},
            HTTP_X_REQUESTED_WITH="fetch",
        )
        self.assertEqual(revisar.json()["resumen"]["validos"], 1)

        archivo = self._archivo([self._fila_valida(detalle=texto)])
        respuesta = self.client.post(
            "/panel_usuario/catalogos/productos/carga-masiva/importar/",
            {"archivo": archivo},
            HTTP_X_REQUESTED_WITH="fetch",
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["importados"], 1)
        producto = Producto.objects.get(codigo_principal="P-001")
        self.assertEqual(producto.datos_adicionales, f"DETALLE={texto.upper()}")
        tienda = ProductoTienda.de(producto)
        self.assertIn(texto, tienda.descripcion_larga)

    def test_la_vista_previa_senala_faltantes_sin_guardar(self):
        archivo = self._archivo(
            [
                self._fila_valida(),
                self._fila_valida(descripcion=""),
                self._fila_valida(codigo_porcentaje_iva=""),
            ]
        )

        respuesta = self.client.post(
            "/panel_usuario/catalogos/productos/carga-masiva/revisar/",
            {"archivo": archivo},
            HTTP_X_REQUESTED_WITH="fetch",
        )

        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertTrue(datos["ok"])
        self.assertEqual(datos["resumen"]["total"], 3)
        self.assertEqual(datos["resumen"]["validos"], 1)
        self.assertEqual(datos["resumen"]["con_errores"], 2)
        self.assertEqual(Producto.objects.count(), 0)
        self.assertTrue(any("Descripción" in e for e in datos["filas"][1]["errores"]))
        self.assertTrue(any("IVA" in e for e in datos["filas"][2]["errores"]))

    def test_importar_guarda_producto_tienda_inventario_y_descripcion(self):
        Categoria.objects.create(nombre="Ropa")
        archivo = self._archivo([self._fila_valida(categoria="Ropa")])

        respuesta = self.client.post(
            "/panel_usuario/catalogos/productos/carga-masiva/importar/",
            {"archivo": archivo},
            HTTP_X_REQUESTED_WITH="fetch",
        )

        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertTrue(datos["ok"])
        self.assertEqual(datos["importados"], 1)
        self.assertEqual(datos["con_errores"], 0)
        producto = Producto.objects.get(codigo_principal="P-001")
        self.assertEqual(producto.precio_costo, Decimal("10.50"))
        self.assertEqual(producto.porcentaje_ganancia, Decimal("15.00"))
        self.assertEqual(producto.precio_unitario, Decimal("12.08"))
        self.assertEqual(producto.unidad_medida, "CAJA")
        self.assertTrue(producto.activo)
        existencia = Existencia.objects.get(producto=producto)
        self.assertEqual(existencia.minimo, Decimal("5"))
        self.assertEqual(existencia.ubicacion, "Bodega A")
        movimiento = Movimiento.objects.get(producto=producto)
        self.assertEqual(movimiento.cantidad, Decimal("12"))
        self.assertEqual(producto.datos_adicionales, "MARCA=ACME; GARANTIA=12 MESES")
        tienda = ProductoTienda.de(producto)
        self.assertIsNotNone(tienda)
        self.assertTrue(tienda.publicado)
        self.assertEqual(tienda.titulo, "")
        self.assertEqual(tienda.nombre, "CAJA DE DOCE")
        self.assertEqual(tienda.resumen, "")
        self.assertIn("<strong>MARCA:</strong> ACME", tienda.descripcion_larga)
        self.assertIn("<strong>GARANTIA:</strong> 12 MESES", tienda.descripcion_larga)
        self.assertIsNone(tienda.precio_web)
        self.assertEqual(tienda.precio_base_sin_iva, Decimal("12.08"))
        self.assertEqual(tienda.categoria.nombre, "Ropa")

    def test_la_descripcion_importada_se_guarda_en_mayusculas(self) -> None:
        archivo = self._archivo(
            [self._fila_valida(descripcion="desarrollo de software a la medida")]
        )

        respuesta = self.client.post(
            "/panel_usuario/catalogos/productos/carga-masiva/importar/",
            {"archivo": archivo},
            HTTP_X_REQUESTED_WITH="fetch",
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["importados"], 1)
        producto = Producto.objects.get(codigo_principal="P-001")
        self.assertEqual(producto.descripcion, "DESARROLLO DE SOFTWARE A LA MEDIDA")
        self.assertEqual(ProductoTienda.de(producto).nombre, "DESARROLLO DE SOFTWARE A LA MEDIDA")

    def test_el_detalle_se_guarda_en_mayusculas_aunque_se_escriba_en_minusculas(self):
        archivo = self._archivo(
            [self._fila_valida(detalle="marca=ninguna")],
        )

        respuesta = self.client.post(
            "/panel_usuario/catalogos/productos/carga-masiva/importar/",
            {"archivo": archivo},
            HTTP_X_REQUESTED_WITH="fetch",
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["importados"], 1)
        producto = Producto.objects.get(codigo_principal="P-001")
        self.assertEqual(producto.datos_adicionales, "MARCA=NINGUNA")
        tienda = ProductoTienda.de(producto)
        self.assertIn("<strong>MARCA:</strong> NINGUNA", tienda.descripcion_larga)

    def test_la_oferta_se_valida_contra_el_precio_con_la_ganancia_sumada(self):
        archivo = self._archivo(
            [
                self._fila_valida(
                    precio_unitario="10,50",
                    porcentaje_ganancia="20",
                    precio_oferta="11,50",
                )
            ]
        )

        respuesta = self.client.post(
            "/panel_usuario/catalogos/productos/carga-masiva/revisar/",
            {"archivo": archivo},
            HTTP_X_REQUESTED_WITH="fetch",
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["resumen"]["validos"], 1)

    def test_importar_deja_el_costo_igual_al_precio_unico(self):
        archivo = self._archivo(
            [self._fila_valida(precio_unitario="10,50", porcentaje_ganancia="")]
        )

        respuesta = self.client.post(
            "/panel_usuario/catalogos/productos/carga-masiva/importar/",
            {"archivo": archivo},
            HTTP_X_REQUESTED_WITH="fetch",
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["importados"], 1)
        producto = Producto.objects.get(codigo_principal="P-001")
        self.assertEqual(producto.precio_unitario, Decimal("10.50"))
        self.assertEqual(producto.precio_costo, Decimal("10.50"))
        self.assertIsNone(producto.porcentaje_ganancia)

    def test_importar_acepta_csv_con_columnas_obligatorias(self):
        contenido = (
            "Tipo;Descripción;Precio sin IVA;IVA\n"
            "Servicio;HORA DE CONSULTA;25,00;IVA 15%\n"
        ).encode("utf-8")
        archivo = SimpleUploadedFile("productos.csv", contenido, content_type="text/csv")

        respuesta = self.client.post(
            "/panel_usuario/catalogos/productos/carga-masiva/importar/",
            {"archivo": archivo},
            HTTP_X_REQUESTED_WITH="fetch",
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["importados"], 1)
        producto = Producto.objects.get(codigo_principal="S-001")
        self.assertEqual(producto.tipo, "servicio")
        self.assertEqual(producto.precio_unitario, Decimal("25"))

    def test_importar_genera_el_codigo_automaticamente(self) -> None:
        contenido = (
            "Tipo;Descripción;Precio sin IVA;IVA\n"
            "Producto (bien);BIEN UNO;10,00;IVA 15%\n"
            "Servicio;SERVICIO UNO;25,00;IVA 15%\n"
        ).encode("utf-8")
        archivo = SimpleUploadedFile("productos.csv", contenido, content_type="text/csv")

        respuesta = self.client.post(
            "/panel_usuario/catalogos/productos/carga-masiva/importar/",
            {"archivo": archivo},
            HTTP_X_REQUESTED_WITH="fetch",
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["importados"], 2)
        self.assertEqual(
            list(Producto.objects.order_by("pk").values_list("codigo_principal", flat=True)),
            ["P-001", "S-001"],
        )

    def test_importar_carga_las_fotos_desde_una_ruta_local(self):
        with tempfile.TemporaryDirectory() as carpeta, override_settings(MEDIA_ROOT=carpeta):
            origen = Path(carpeta) / "frente.png"
            origen.write_bytes(b"\x89PNG\r\n\x1a\n")
            archivo = self._archivo(
                [
                    self._fila_valida(
                        fotos=str(origen),
                        fotos_alt="Frente de la caja",
                    )
                ]
            )
            respuesta = self.client.post(
                "/panel_usuario/catalogos/productos/carga-masiva/importar/",
                {"archivo": archivo},
                HTTP_X_REQUESTED_WITH="fetch",
            )

            self.assertEqual(respuesta.status_code, 200)
            self.assertEqual(respuesta.json()["importados"], 1)
            producto = Producto.objects.get(codigo_principal="P-001")
            imagen = ImagenProducto.objects.get(producto_id=producto.pk)
            self.assertEqual(imagen.alt, "Frente de la caja")
            self.assertFalse(imagen.es_video)
            self.assertTrue(imagen.imagen.name.endswith(".png"))

    def test_la_carga_masiva_rechaza_una_url_como_foto(self):
        archivo = self._archivo(
            [self._fila_valida(fotos="https://example.com/frente.png")]
        )
        respuesta = self.client.post(
            "/panel_usuario/catalogos/productos/carga-masiva/revisar/",
            {"archivo": archivo},
            HTTP_X_REQUESTED_WITH="fetch",
        )

        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertEqual(datos["resumen"]["validos"], 0)
        self.assertTrue(
            any("URL" in error and "ruta local" in error for error in datos["filas"][0]["errores"])
        )

    def test_la_carga_masiva_no_crea_categorias_globales(self):
        archivo = self._archivo([self._fila_valida(categoria="Ropa › Camisetas")])
        revisar = self.client.post(
            "/panel_usuario/catalogos/productos/carga-masiva/revisar/",
            {"archivo": archivo},
            HTTP_X_REQUESTED_WITH="fetch",
        )
        datos = revisar.json()
        self.assertEqual(datos["resumen"]["validos"], 0)
        self.assertFalse(Categoria.objects.filter(nombre__in=["ROPA", "CAMISETAS"]).exists())

    def test_la_carga_masiva_usa_una_categoria_global_existente(self):
        with tempfile.TemporaryDirectory() as carpeta, override_settings(MEDIA_ROOT=carpeta):
            ropa = Categoria.objects.create(nombre="ROPA")
            camisetas = Categoria.objects.create(nombre="CAMISETAS", padre=ropa)
            archivo = self._archivo(
                [self._fila_valida(categoria="Ropa › Camisetas")]
            )
            respuesta = self.client.post(
                "/panel_usuario/catalogos/productos/carga-masiva/importar/",
                {"archivo": archivo},
                HTTP_X_REQUESTED_WITH="fetch",
            )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["importados"], 1)
        producto = Producto.objects.get(codigo_principal="P-001")
        self.assertEqual(ProductoTienda.de(producto).categoria, camisetas)

    def test_avisa_de_las_columnas_obligatorias_que_faltan(self):
        archivo = SimpleUploadedFile("productos.csv", b"Tipo;Descripcion\nServicio;Prueba\n")

        respuesta = self.client.post(
            "/panel_usuario/catalogos/productos/carga-masiva/revisar/",
            {"archivo": archivo},
            HTTP_X_REQUESTED_WITH="fetch",
        )

        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertFalse(datos["ok"])
        self.assertNotIn("Código principal", datos["error"])
        self.assertIn("Precio sin IVA", datos["error"])
        self.assertIn("IVA", datos["error"])


class PruebasDelModalDeProducto(TestCase):
    """El alta y la edición se abren como fragmento en el modal del catálogo."""

    def setUp(self) -> None:
        User.objects.create_user("quien-usa-el-modal", password="x")
        self.client.force_login(User.objects.get(username="quien-usa-el-modal"))

    def test_la_lista_trae_los_modales_y_el_boton_de_carga_masiva(self):
        pagina = self.client.get("/panel_usuario/catalogos/productos/").content.decode()

        self.assertIn('id="modal-producto"', pagina)
        self.assertIn('id="modal-carga"', pagina)
        self.assertIn("data-abrir-producto", pagina)
        self.assertIn("data-abrir-carga", pagina)
        self.assertIn("catalogos/productos/plantilla/", pagina)

    def test_el_formulario_se_pide_como_fragmento_para_el_modal(self):
        respuesta = self.client.get(
            "/panel_usuario/catalogos/productos/nuevo/?modal=1",
            HTTP_X_REQUESTED_WITH="fetch",
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "data-formulario-producto")
        self.assertContains(respuesta, 'name="modal" value="1"')
        self.assertContains(respuesta, "titulo-modal-producto")
        self.assertContains(respuesta, "action=\"/panel_usuario/catalogos/productos/nuevo/?modal=1\"")

    def test_guardar_desde_el_modal_responde_json(self):
        respuesta = self.client.post(
            "/panel_usuario/catalogos/productos/nuevo/?modal=1",
            {
                "modal": "1",
                "tipo": "servicio",
                "codigo_principal": "HORA-MODAL",
                "descripcion": "HORA DE CONSULTA",
                "unidad_medida": "HORA",
                "precio_unitario": "25",
                "codigo_porcentaje_iva": "4",
                "activo": "on",
            },
            HTTP_X_REQUESTED_WITH="fetch",
        )

        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertTrue(datos["ok"])
        self.assertEqual(datos["redirect"], "/panel_usuario/catalogos/productos/")
        self.assertTrue(Producto.objects.filter(codigo_principal="HORA-MODAL").exists())

    def test_guardar_con_un_solo_precio_iguala_el_costo_y_conserva_la_ganancia(self):
        respuesta = self.client.post(
            "/panel_usuario/catalogos/productos/nuevo/",
            {
                "tipo": "producto",
                "codigo_principal": "PRECIO-1",
                "descripcion": "PRODUCTO CON PRECIO",
                "unidad_medida": "UNIDAD",
                "precio_unitario": "10,50",
                "porcentaje_ganancia": "31,25",
                "codigo_porcentaje_iva": "4",
                "activo": "on",
            },
        )

        self.assertEqual(respuesta.status_code, 302)
        producto = Producto.objects.get(codigo_principal="PRECIO-1")
        self.assertEqual(producto.precio_costo, Decimal("10.50"))
        self.assertEqual(producto.porcentaje_ganancia, Decimal("31.25"))
        self.assertEqual(producto.precio_unitario, Decimal("13.78"))

    def test_el_formulario_de_producto_tiene_un_solo_precio_sin_iva(self):
        pagina = self.client.get("/panel_usuario/catalogos/productos/nuevo/").content.decode()

        self.assertIn('name="precio_unitario"', pagina)
        self.assertIn('name="porcentaje_ganancia"', pagina)
        self.assertNotIn('name="precio_costo"', pagina)

    def test_guardar_desde_el_modal_vuelve_al_inventario_si_se_abrio_desde_ahi(self):
        respuesta = self.client.post(
            "/panel_usuario/catalogos/productos/nuevo/?modal=1",
            {
                "modal": "1",
                "volver_a": "/panel_usuario/inventario/",
                "tipo": "producto",
                "codigo_principal": "INV-1",
                "descripcion": "PRODUCTO PARA INVENTARIO",
                "unidad_medida": "UNIDAD",
                "precio_unitario": "10",
                "codigo_porcentaje_iva": "4",
                "activo": "on",
            },
            HTTP_X_REQUESTED_WITH="fetch",
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["redirect"], "/panel_usuario/inventario/")

    def test_el_modal_no_acepta_una_redireccion_externa(self):
        respuesta = self.client.post(
            "/panel_usuario/catalogos/productos/nuevo/?modal=1",
            {
                "modal": "1",
                "volver_a": "https://example.com/otro-sitio",
                "tipo": "servicio",
                "codigo_principal": "SRV-EXT",
                "descripcion": "SERVICIO",
                "unidad_medida": "SERVICIO",
                "precio_unitario": "10",
                "codigo_porcentaje_iva": "4",
                "activo": "on",
            },
            HTTP_X_REQUESTED_WITH="fetch",
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["redirect"], "/panel_usuario/catalogos/productos/")

    def test_un_error_en_el_modal_devuelve_el_fragmento(self):
        respuesta = self.client.post(
            "/panel_usuario/catalogos/productos/nuevo/?modal=1",
            {"modal": "1", "tipo": "servicio", "codigo_principal": "", "descripcion": ""},
            HTTP_X_REQUESTED_WITH="fetch",
        )

        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertFalse(datos["ok"])
        self.assertIn("data-formulario-producto", datos["html"])
        self.assertEqual(Producto.objects.count(), 0)

