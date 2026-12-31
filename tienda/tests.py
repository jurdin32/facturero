"""Pruebas de la tienda.

Lo que se prueba es la costura con el catálogo fiscal: que extender un producto no
lo duplique ni le cambie nada, que el precio se muestre con IVA y con la oferta
solo cuando toca, y que lo no publicado no salga en las consultas del catálogo.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from factec.django.documentos import Cliente, Factura, Producto

from inventario.models import Existencia

from .carrito import Carrito
from .models import (
    CambioEnvio,
    Categoria,
    DireccionEntrega,
    EnvioPedido,
    ImagenProducto,
    LineaPedido,
    Pedido,
    PerfilComprador,
    Pregunta,
    ProductoTienda,
    Resena,
)

__all__ = [
    "PruebasDeLaCategoria",
    "PruebasDelCatalogo",
    "PruebasDelPrecio",
    "PruebasDelStock",
    "PruebasDeLaExtension",
    "PruebasDeLasImagenes",
    "PruebasDelAdmin",
    "PruebasDelCarrito",
    "PruebasDeLaTiendaPublica",
    "PruebasDeLosPedidos",
    "PruebasDeLasCategorias",
    "PruebasDeCategoriasGlobales",
    "PruebasDelListado",
    "PruebasDeExplorarTodasLasTiendas",
    "PruebasDelChat",
    "PruebasDelTextoEnriquecido",
    "PruebasDeLasPreguntas",
    "PruebasDeLasResenas",
    "PruebasDelSeguimientoDelPedido",
    "PruebasDelEditorDeLaDescripcion",
    "PruebasDeLoQueSeMiro",
]


def crear_producto(codigo: str = "P-001", descripcion: str = "Camiseta azul", **extra) -> Producto:
    """Un producto del catálogo fiscal, que es el que se extiende."""
    extra.setdefault("precio_unitario", Decimal("10.00"))
    return Producto.objects.create(
        codigo_principal=codigo, descripcion=descripcion, **extra
    )


def crear_en_tienda(codigo: str = "P-001", **extra) -> ProductoTienda:
    """Un producto del catálogo, ya extendido para la tienda."""
    extra.setdefault("descripcion", "Camiseta azul")
    extra.setdefault("precio_unitario", Decimal("10.00"))
    return ProductoTienda.objects.create(codigo_principal=codigo, **extra)


class PruebasDeLaCategoria(TestCase):
    """El árbol del catálogo: direcciones, rutas y ramas que no se muerden."""

    def test_el_slug_sale_del_nombre(self):
        categoria = Categoria.objects.create(nombre="Ropa de niño")
        self.assertEqual(categoria.slug, "ropa-de-nino")

    def test_el_slug_repetido_se_numera(self):
        Categoria.objects.create(nombre="Ropa")
        segunda = Categoria.objects.create(nombre="Ropa")
        self.assertEqual(segunda.slug, "ropa-2")

    def test_el_slug_escrito_a_mano_se_respeta(self):
        categoria = Categoria.objects.create(nombre="Ropa", slug="moda")
        self.assertEqual(categoria.slug, "moda")

    def test_la_ruta_sube_por_las_categorias(self):
        ropa = Categoria.objects.create(nombre="Ropa")
        camisetas = Categoria.objects.create(nombre="Camisetas", padre=ropa)
        manga = Categoria.objects.create(nombre="Manga corta", padre=camisetas)
        self.assertEqual(manga.ruta, "Ropa › Camisetas › Manga corta")

    def test_una_categoria_no_cuelga_de_si_misma(self):
        ropa = Categoria.objects.create(nombre="Ropa")
        ropa.padre = ropa
        with self.assertRaises(ValidationError):
            ropa.full_clean()

    def test_una_categoria_no_cuelga_de_su_hija(self):
        ropa = Categoria.objects.create(nombre="Ropa")
        camisetas = Categoria.objects.create(nombre="Camisetas", padre=ropa)
        ropa.padre = camisetas
        with self.assertRaises(ValidationError):
            ropa.full_clean()

    def test_la_rama_trae_a_las_hijas(self):
        ropa = Categoria.objects.create(nombre="Ropa")
        camisetas = Categoria.objects.create(nombre="Camisetas", padre=ropa)
        zapatos = Categoria.objects.create(nombre="Zapatos")
        self.assertCountEqual(ropa.con_descendientes(), [ropa.pk, camisetas.pk])
        self.assertNotIn(zapatos.pk, ropa.con_descendientes())


class PruebasDeLaExtension(TestCase):
    """Extender un producto es sumarle columnas, no crear otro producto."""

    def test_el_producto_extendido_es_el_mismo_producto(self):
        producto = crear_producto()
        extendido = ProductoTienda.extender(producto)
        self.assertEqual(extendido.pk, producto.pk)
        self.assertIsInstance(extendido, Producto)
        self.assertEqual(Producto.objects.count(), 1)
        self.assertEqual(ProductoTienda.objects.count(), 1)

    def test_extender_no_le_cambia_nada_al_producto(self):
        producto = crear_producto(descripcion="Camiseta azul", precio_unitario=Decimal("12.34"))
        ProductoTienda.extender(producto)
        padre = Producto.objects.get(pk=producto.pk)
        self.assertEqual(padre.descripcion, "Camiseta azul")
        self.assertEqual(padre.precio_unitario, Decimal("12.34"))
        self.assertTrue(padre.activo)

    def test_extender_dos_veces_no_duplica(self):
        producto = crear_producto()
        primera = ProductoTienda.extender(producto)
        segunda = ProductoTienda.extender(Producto.objects.get(pk=producto.pk))
        self.assertEqual(primera.pk, segunda.pk)
        self.assertEqual(ProductoTienda.objects.count(), 1)

    def test_la_extension_se_encuentra_desde_el_producto(self):
        producto = crear_producto()
        self.assertIsNone(ProductoTienda.de(producto))
        extendido = ProductoTienda.extender(producto)
        self.assertEqual(ProductoTienda.de(producto), extendido)
        self.assertIsNone(ProductoTienda.de(None))

    def test_lo_no_extendido_no_esta_en_la_tienda(self):
        producto = crear_producto()
        self.assertEqual(ProductoTienda.objects.publicadas().count(), 0)
        self.assertEqual(Producto.objects.count(), 1)
        self.assertTrue(producto.activo)


class PruebasDelPrecio(TestCase):
    """El precio se guarda sin impuestos y se muestra con IVA, como en la tienda."""

    def test_sin_precio_de_web_se_usa_el_del_producto(self):
        producto = crear_en_tienda()
        self.assertEqual(producto.precio_sin_iva, Decimal("10.00"))
        self.assertEqual(producto.precio, Decimal("11.50"))     # 15 % de IVA
        self.assertIsNone(producto.precio_anterior)
        self.assertEqual(producto.descuento, 0)

    def test_el_precio_de_la_web_manda(self):
        producto = crear_en_tienda(precio_web=Decimal("20.00"))
        self.assertEqual(producto.precio, Decimal("23.00"))

    def test_la_oferta_vigente_manda_y_deja_el_precio_anterior(self):
        producto = crear_en_tienda(
            precio_web=Decimal("20.00"), precio_oferta=Decimal("15.00")
        )
        self.assertTrue(producto.oferta_vigente)
        self.assertEqual(producto.precio_sin_iva, Decimal("15.00"))
        self.assertEqual(producto.precio, Decimal("17.25"))
        self.assertEqual(producto.precio_anterior, Decimal("23.00"))
        self.assertEqual(producto.descuento, 25)

    def test_una_oferta_vencida_no_se_aplica(self):
        ayer = timezone.localdate() - timedelta(days=1)
        producto = crear_en_tienda(
            precio_web=Decimal("20.00"),
            precio_oferta=Decimal("15.00"),
            oferta_hasta=ayer,
        )
        self.assertFalse(producto.oferta_vigente)
        self.assertEqual(producto.precio, Decimal("23.00"))
        self.assertIsNone(producto.precio_anterior)

    def test_una_oferta_que_empieza_manana_todavia_no_se_aplica(self):
        manana = timezone.localdate() + timedelta(days=1)
        producto = crear_en_tienda(
            precio_web=Decimal("20.00"),
            precio_oferta=Decimal("15.00"),
            oferta_desde=manana,
        )
        self.assertFalse(producto.oferta_vigente)
        self.assertEqual(producto.precio, Decimal("23.00"))

    def test_la_oferta_del_dia_limite_si_cuenta(self):
        hoy = timezone.localdate()
        producto = crear_en_tienda(
            precio_web=Decimal("20.00"),
            precio_oferta=Decimal("15.00"),
            oferta_desde=hoy,
            oferta_hasta=hoy,
        )
        self.assertTrue(producto.oferta_vigente)

    def test_una_oferta_que_no_descuenta_no_vale(self):
        producto = crear_en_tienda(
            precio_web=Decimal("20.00"), precio_oferta=Decimal("20.00")
        )
        self.assertFalse(producto.oferta_vigente)

    def test_el_iva_del_producto_es_el_que_se_suma(self):
        producto = crear_en_tienda(codigo_porcentaje_iva="0", precio_web=Decimal("10.00"))
        self.assertEqual(producto.precio, Decimal("10.00"))

    def test_la_oferta_tiene_que_ser_menor(self):
        producto = ProductoTienda(
            codigo_principal="P-001",
            descripcion="Camiseta",
            precio_unitario=Decimal("10.00"),
            precio_web=Decimal("10.00"),
            precio_oferta=Decimal("12.00"),
        )
        with self.assertRaises(ValidationError):
            producto.full_clean()

    def test_la_oferta_no_puede_terminar_antes_de_empezar(self):
        hoy = timezone.localdate()
        producto = ProductoTienda(
            codigo_principal="P-001",
            descripcion="Camiseta",
            precio_unitario=Decimal("10.00"),
            precio_oferta=Decimal("5.00"),
            oferta_desde=hoy,
            oferta_hasta=hoy - timedelta(days=1),
        )
        with self.assertRaises(ValidationError):
            producto.full_clean()

    def test_una_oferta_que_empieza_mas_adelante_se_anuncia(self):
        manana = timezone.localdate() + timedelta(days=1)
        producto = crear_en_tienda(
            precio_web=Decimal("20.00"),
            precio_oferta=Decimal("15.00"),
            oferta_desde=manana,
        )
        self.assertFalse(producto.oferta_vigente)
        self.assertTrue(producto.oferta_programada)

    def test_una_oferta_vencida_no_se_anuncia(self):
        ayer = timezone.localdate() - timedelta(days=1)
        producto = crear_en_tienda(
            precio_web=Decimal("20.00"),
            precio_oferta=Decimal("15.00"),
            oferta_hasta=ayer,
        )
        self.assertFalse(producto.oferta_programada)


class PruebasDelCatalogo(TestCase):
    """Lo que las consultas de la tienda dejan ver."""

    def test_solo_salen_las_publicadas_de_productos_activos(self):
        publicada = crear_en_tienda(publicado=True)
        crear_en_tienda(codigo="P-002", publicado=False)
        crear_en_tienda(codigo="P-003", publicado=True, activo=False)
        self.assertCountEqual(
            ProductoTienda.objects.publicadas(), [publicada]
        )

    def test_las_destacadas_son_las_publicadas_y_marcadas(self):
        destacada = crear_en_tienda(publicado=True, destacado=True)
        crear_en_tienda(codigo="P-002", publicado=True)
        crear_en_tienda(codigo="P-003", publicado=False, destacado=True)
        self.assertCountEqual(
            ProductoTienda.objects.destacadas(), [destacada]
        )

    def test_una_categoria_trae_lo_de_sus_subcategorias(self):
        ropa = Categoria.objects.create(nombre="Ropa")
        camisetas = Categoria.objects.create(nombre="Camisetas", padre=ropa)
        en_ropa = crear_en_tienda(publicado=True, categoria=ropa)
        en_camisetas = crear_en_tienda(codigo="P-002", publicado=True, categoria=camisetas)
        crear_en_tienda(
            codigo="P-003", publicado=True,
            categoria=Categoria.objects.create(nombre="Zapatos"),
        )
        self.assertCountEqual(
            ProductoTienda.objects.en_categoria(ropa), [en_ropa, en_camisetas]
        )

    def test_una_categoria_sin_rama_no_trae_nada(self):
        crear_en_tienda(publicado=True)
        self.assertFalse(ProductoTienda.objects.en_categoria(None).exists())

    def test_publicado_en_la_web_mira_tambien_el_producto(self):
        producto = crear_en_tienda(publicado=True)
        self.assertTrue(producto.publicado_en_la_web)
        producto.activo = False
        self.assertFalse(producto.publicado_en_la_web)

    def test_el_nombre_de_la_web_es_la_descripcion_del_producto(self):
        producto = crear_en_tienda(titulo="Camiseta de algodón")
        self.assertEqual(producto.nombre, "Camiseta azul")
        producto.descripcion = "CAMISETA ROJA"
        self.assertEqual(producto.nombre, "CAMISETA ROJA")


class PruebasDelStock(TestCase):
    """Un servicio no se agota y un bien sin inventario no se marca agotado."""

    def test_el_servicio_siempre_esta_disponible(self):
        producto = crear_en_tienda(tipo="servicio")
        self.assertTrue(producto.con_stock)

    def test_un_bien_con_existencia_se_mira_en_el_inventario(self):
        producto = crear_en_tienda()
        existencia = Existencia.objects.create(producto=producto, cantidad=Decimal("2"))
        self.assertTrue(producto.con_stock)
        existencia.cantidad = Decimal("0")
        existencia.save()
        self.assertFalse(producto.con_stock)

    def test_un_bien_sin_fila_de_existencia_se_da_por_disponible(self):
        producto = crear_en_tienda()
        self.assertTrue(producto.con_stock)


class PruebasDeLasImagenes(TestCase):
    """Las fotos, en orden: la primera es la que sale en el listado."""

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

    def setUp(self):
        self.producto = crear_en_tienda()

    def _imagen(self, nombre: str, orden: int) -> ImagenProducto:
        archivo = SimpleUploadedFile(nombre, b"\x89PNG\r\n\x1a\n", content_type="image/png")
        return ImagenProducto.objects.create(
            producto=self.producto, imagen=archivo, alt=nombre, orden=orden
        )

    def test_la_primera_por_orden_es_la_principal(self):
        segunda = self._imagen("atras.png", 2)
        primera = self._imagen("frente.png", 0)
        self.assertEqual(self.producto.imagen_principal, primera)
        self.assertNotEqual(self.producto.imagen_principal, segunda)

    def test_una_extension_que_no_es_foto_se_rechaza(self):
        archivo = SimpleUploadedFile("ficha.pdf", b"%PDF-1.4", content_type="application/pdf")
        imagen = ImagenProducto(producto=self.producto, imagen=archivo)
        with self.assertRaises(ValidationError):
            imagen.full_clean()

    def _foto_real(self, nombre: str, ancho: int, alto: int, formato: str = "PNG"):
        from io import BytesIO

        from PIL import Image

        salida = BytesIO()
        Image.new("RGB", (ancho, alto), (220, 30, 30)).save(salida, format=formato)
        return SimpleUploadedFile(
            nombre, salida.getvalue(), content_type=f"image/{formato.lower()}"
        )

    def _guardada(self, nombre: str, ancho: int, alto: int, formato: str = "PNG") -> ImagenProducto:
        return ImagenProducto.objects.create(
            producto=self.producto,
            imagen=self._foto_real(nombre, ancho, alto, formato),
            alt=nombre,
            orden=0,
        )

    def test_una_foto_ancha_queda_cuadrada_sin_recortar_el_producto(self):
        from PIL import Image

        foto = self._guardada("panorama.png", 800, 400)

        with Image.open(foto.imagen.path) as imagen:
            self.assertEqual(imagen.size, (1200, 1200))
            self.assertEqual(imagen.getpixel((600, 600)), (220, 30, 30))
            self.assertEqual(imagen.getpixel((5, 600)), (220, 30, 30))
            self.assertEqual(imagen.getpixel((600, 100)), (255, 255, 255))

    def test_una_foto_vertical_queda_cuadrada_con_fondo_blanco(self):
        from PIL import Image

        foto = self._guardada("vertical.jpg", 400, 800, formato="JPEG")

        self.assertTrue(foto.imagen.name.endswith(".jpg"))
        with Image.open(foto.imagen.path) as imagen:
            self.assertEqual(imagen.size, (1200, 1200))
            rojo = imagen.getpixel((600, 5))
            blanco = imagen.getpixel((100, 600))
            self.assertGreater(rojo[0], 180)
            self.assertLess(rojo[1], 80)
            self.assertGreater(blanco[0], 240)
            self.assertGreater(blanco[1], 240)
            self.assertGreater(blanco[2], 240)



class PruebasDelAdmin(TestCase):
    """Las pantallas del admin cargan y el inline publica el producto existente."""

    def setUp(self):
        self.usuario = User.objects.create_superuser("admin", "admin@example.com", "clave")
        self.client.force_login(self.usuario)

    def test_las_pantallas_de_la_tienda_cargan(self):
        producto = crear_en_tienda(publicado=True)
        for url in (
            reverse("admin:tienda_productotienda_changelist"),
            reverse("admin:tienda_productotienda_change", args=[producto.pk]),
            reverse("admin:tienda_categoria_changelist"),
            reverse("admin:tienda_imagenproducto_changelist"),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_el_producto_se_edita_con_su_parte_de_tienda_al_lado(self):
        producto = crear_producto()
        respuesta = self.client.get(
            reverse("admin:sri_fe_producto_change", args=[producto.pk])
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "En la tienda")

    def test_desde_el_producto_se_crea_la_extension(self):
        producto = crear_producto()
        datos = {
            "tipo": "producto",
            "codigo_principal": producto.codigo_principal,
            "codigo_auxiliar": "",
            "descripcion": producto.descripcion,
            "unidad_medida": producto.unidad_medida,
            "precio_unitario": "10.00",
            "codigo_porcentaje_iva": "4",
            "datos_adicionales": "",
            "activo": "on",
            "productotienda-TOTAL_FORMS": "1",
            "productotienda-INITIAL_FORMS": "0",
            "productotienda-MIN_NUM_FORMS": "0",
            "productotienda-MAX_NUM_FORMS": "1",
            "productotienda-0-publicado": "on",
            "productotienda-0-destacado": "",
            "productotienda-0-categoria": "",
            "productotienda-0-orden": "0",
            "productotienda-0-slug": "",
            "productotienda-0-titulo": "Camiseta de algodón",
            "productotienda-0-resumen": "",
            "productotienda-0-descripcion_larga": "",
            "productotienda-0-precio_web": "",
            "productotienda-0-precio_oferta": "",
            "productotienda-0-oferta_desde": "",
            "productotienda-0-oferta_hasta": "",
            "productotienda-0-peso": "",
            "_save": "Guardar",
        }
        respuesta = self.client.post(
            reverse("admin:sri_fe_producto_change", args=[producto.pk]),
            datos,
            follow=True,
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(Producto.objects.count(), 1)
        extension = ProductoTienda.de(producto)
        self.assertIsNotNone(extension)
        self.assertTrue(extension.publicado)
        self.assertEqual(extension.nombre, "Camiseta azul")
        self.assertEqual(extension.slug, "camiseta-azul")


def peticion():
    """Una petición con sesión, para probar el carrito sin pasar por el navegador."""
    from django.contrib.sessions.middleware import SessionMiddleware
    from django.test import RequestFactory

    request = RequestFactory().get("/")
    SessionMiddleware(lambda r: None).process_request(request)
    request.session.save()
    return request


class PruebasDelCarrito(TestCase):
    """El carrito vive en la sesión: suma, quita y no ofrece lo que ya no se vende."""

    def setUp(self):
        self.producto = crear_en_tienda(publicado=True, precio_web=Decimal("10.00"))
        self.otro = crear_en_tienda(
            codigo="P-002", descripcion="Otra cosa", publicado=True,
            precio_unitario=Decimal("5.00"),
        )

    def test_agregar_dos_veces_acumula(self):
        carrito = Carrito(peticion())
        carrito.agregar(self.producto, Decimal("2"))
        carrito.agregar(self.producto, Decimal("3"))
        self.assertEqual(carrito.cantidad_de(self.producto), Decimal("5"))
        self.assertEqual(carrito.unidades, Decimal("5"))

    def test_los_totales_llevan_el_iva(self):
        carrito = Carrito(peticion())
        carrito.agregar(self.producto, Decimal("2"))
        self.assertEqual(carrito.subtotal, Decimal("20.00"))
        self.assertEqual(carrito.iva, Decimal("3.00"))
        self.assertEqual(carrito.total, Decimal("23.00"))

    def test_fijar_en_cero_quita_la_linea(self):
        carrito = Carrito(peticion())
        carrito.agregar(self.producto, Decimal("2"))
        carrito.fijar(self.producto, Decimal("0"))
        self.assertTrue(carrito.vacio)

    def test_lo_que_se_despublica_se_cae_del_carrito(self):
        carrito = Carrito(peticion())
        carrito.agregar(self.producto, Decimal("1"))
        carrito.agregar(self.otro, Decimal("1"))
        self.producto.publicado = False
        self.producto.save()
        self.assertEqual([linea.producto for linea in carrito.lineas()], [self.otro])

    def test_lo_agotado_no_entra_en_el_carrito(self):
        Existencia.objects.create(producto=self.producto, cantidad=Decimal("0"))
        carrito = Carrito(peticion())
        carrito.agregar(self.producto, Decimal("1"))
        self.assertEqual(carrito.lineas(), [])


class PruebasDeLaLineaEnVivo(TestCase):
    """El carrito cambia la cantidad sin recargar y devuelve los importes."""

    def setUp(self):
        self.producto = crear_en_tienda(publicado=True, precio_web=Decimal("10.00"))

    def _fijar(self, cantidad, producto=None):
        return self.client.post(
            reverse("tienda:linea_carrito"),
            {"producto": (producto or self.producto).pk, "cantidad": cantidad},
        )

    def test_la_cantidad_se_guarda_y_vuelven_los_importes(self):
        respuesta = self._fijar("3")

        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertTrue(datos["ok"])
        self.assertFalse(datos["quitada"])
        self.assertEqual(datos["cantidad"], "3")
        self.assertEqual(datos["linea"], "34,50")
        self.assertEqual(datos["subtotal"], "30,00")
        self.assertEqual(datos["iva"], "4,50")
        self.assertEqual(datos["total"], "34,50")
        self.assertEqual(datos["unidades"], "3")
        self.assertFalse(datos["vacia"])
        self.assertEqual(self.client.session["carrito_tienda"], {str(self.producto.pk): "3"})

    def test_cambiar_la_cantidad_recalcula_el_total(self):
        self._fijar("2")
        datos = self._fijar("5").json()

        self.assertEqual(datos["cantidad"], "5")
        self.assertEqual(datos["linea"], "57,50")
        self.assertEqual(datos["total"], "57,50")
        self.assertEqual(self.client.session["carrito_tienda"], {str(self.producto.pk): "5"})

    def test_los_totales_suman_todas_las_lineas(self):
        otro = crear_en_tienda(
            codigo="P-002", descripcion="Otra cosa", publicado=True,
            precio_unitario=Decimal("5.00"),
        )
        self._fijar("1", otro)
        datos = self._fijar("2").json()

        self.assertEqual(datos["subtotal"], "25,00")   # 20 + 5
        self.assertEqual(datos["total"], "28,75")

    def test_cero_quita_la_linea(self):
        self._fijar("2")
        datos = self._fijar("0").json()

        self.assertTrue(datos["quitada"])
        self.assertTrue(datos["vacia"])
        self.assertEqual(datos["total"], "0,00")
        self.assertEqual(self.client.session["carrito_tienda"], {})

    def test_un_producto_que_ya_no_esta_no_se_toca(self):
        respuesta = self.client.post(
            reverse("tienda:linea_carrito"), {"producto": 999999, "cantidad": "1"}
        )

        self.assertEqual(respuesta.status_code, 404)
        self.assertFalse(respuesta.json()["ok"])

    def test_lo_agotado_no_se_puede_pedir(self):
        Existencia.objects.create(producto=self.producto, cantidad=Decimal("0"))

        respuesta = self._fijar("2")

        self.assertEqual(respuesta.status_code, 409)
        self.assertFalse(respuesta.json()["ok"])

    def test_solo_admite_el_envio_del_formulario(self):
        respuesta = self.client.get(reverse("tienda:linea_carrito"))

        self.assertEqual(respuesta.status_code, 405)

    def test_sin_javascript_queda_el_formulario_de_siempre(self):
        self.client.post(
            reverse("tienda:agregar"), {"producto": self.producto.pk, "cantidad": "1"}
        )

        respuesta = self.client.get(reverse("tienda:carrito"))

        self.assertContains(respuesta, "data-carrito")
        self.assertContains(respuesta, "Actualizar cantidades")


class PruebasDeLaFichaConOferta(TestCase):
    """La ficha dice cuál es el precio normal y cuál el de oferta."""

    def setUp(self):
        self.producto = crear_en_tienda(
            publicado=True,
            precio_web=Decimal("20.00"),
            precio_oferta=Decimal("15.00"),
        )

    def test_la_ficha_ensena_los_dos_precios(self):
        respuesta = self.client.get(
            reverse("tienda:producto", args=[self.producto.slug])
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Precio normal")
        self.assertContains(respuesta, "Precio de oferta")
        self.assertContains(respuesta, "23,00")   # el de antes, con IVA
        self.assertContains(respuesta, "17,25")   # el de la oferta, con IVA

    def test_sin_oferta_solo_hay_un_precio(self):
        self.producto.precio_oferta = None
        self.producto.save()

        respuesta = self.client.get(
            reverse("tienda:producto", args=[self.producto.slug])
        )

        self.assertNotContains(respuesta, "Precio de oferta")


class PruebasDelAvisoDeDescuento(TestCase):
    """El aviso de descuento sale solo en la ficha del producto rebajado."""

    def test_un_producto_sin_descuento_no_muestra_aviso(self):
        producto = crear_en_tienda(
            codigo="P-001", publicado=True, precio_web=Decimal("10.00")
        )

        respuesta = self.client.get(
            reverse("tienda:producto", args=[producto.slug])
        )

        self.assertNotContains(respuesta, "navegacion-promo")

    def test_un_producto_con_descuento_muestra_su_porcentaje(self):
        producto = crear_en_tienda(
            codigo="P-001", publicado=True,
            precio_web=Decimal("10.00"), precio_oferta=Decimal("7.50"),
        )

        respuesta = self.client.get(
            reverse("tienda:producto", args=[producto.slug])
        )

        self.assertContains(respuesta, "navegacion-promo")
        self.assertContains(respuesta, "Obtenga 25 % de descuento ahora")
        self.assertContains(respuesta, "/ofertas/")

    def test_la_portada_no_muestra_el_aviso_aunque_haya_ofertas(self):
        crear_en_tienda(
            codigo="P-001", publicado=True,
            precio_web=Decimal("10.00"), precio_oferta=Decimal("7.50"),
        )

        respuesta = self.client.get("/")

        self.assertNotContains(respuesta, "navegacion-promo")

    def test_una_oferta_programada_no_avisa_en_la_ficha(self):
        producto = crear_en_tienda(
            codigo="P-001", publicado=True,
            precio_web=Decimal("10.00"), precio_oferta=Decimal("7.50"),
            oferta_desde=timezone.localdate() + timedelta(days=5),
        )

        respuesta = self.client.get(
            reverse("tienda:producto", args=[producto.slug])
        )

        self.assertNotContains(respuesta, "navegacion-promo")


class PruebasDelLogoDeLaEmpresa(TestCase):
    """La tienda es del negocio: lleva su logo, no el de la aplicación."""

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

    def setUp(self):
        from configuracion.models import LogoEmisor
        from factec.django.models import ConfiguracionEmisor

        self.producto = crear_en_tienda(publicado=True)
        self.emisor = ConfiguracionEmisor.objects.create(
            nombre="Principal",
            activo=True,
            ambiente=1,
            ruc="0703886697001",
            razon_social="URDIN GONZALEZ JOHNNY EDGAR",
            nombre_comercial="ORVIQUE",
            dir_matriz="PANAMERICANA Y CARCHI",
            estab="001",
            pto_emi="001",
        )
        self.logo = LogoEmisor.objects.create(
            emisor=self.emisor,
            imagen=SimpleUploadedFile("empresa.png", b"\x89PNG\r\n\x1a\n"),
        )

    def test_la_cabecera_lleva_el_logo_de_la_empresa(self):
        respuesta = self.client.get(
            reverse("tienda:portada_tienda", args=["principal"])
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, self.logo.url)
        self.assertContains(respuesta, 'alt="ORVIQUE"')

    def test_el_pie_lleva_el_nombre_del_negocio_no_el_de_la_persona(self):
        respuesta = self.client.get(
            reverse("tienda:portada_tienda", args=["principal"])
        )

        self.assertContains(respuesta, "ORVIQUE")
        self.assertNotContains(respuesta, "URDIN GONZALEZ JOHNNY EDGAR")

    def test_sin_logo_propio_la_tienda_sigue_saliendo(self):
        self.logo.delete()

        respuesta = self.client.get(
            reverse("tienda:portada_tienda", args=["principal"])
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, "/media/logos/")

    def test_sin_logo_propio_la_cabecera_usa_el_logo_visible(self):
        self.logo.delete()

        respuesta = self.client.get(
            reverse("tienda:portada_tienda", args=["principal"])
        )

        self.assertContains(respuesta, "logo-ancho.png")
        self.assertNotContains(respuesta, "logo-ancho-blanco.png")


class PruebasDeLasDirecciones(TestCase):
    """La tienda en la raíz y lo de la empresa detrás de ``/panel_usuario/``."""

    def test_la_tienda_esta_en_la_raiz(self):
        respuesta = self.client.get("/")

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Mercado en línea")

    def test_la_trastienda_queda_detras_de_panel_usuario(self):
        self.assertEqual(reverse("gestion_tienda:pedidos"), "/panel_usuario/tienda/pedidos/")
        self.assertEqual(reverse("gestion_tienda:categorias"), "/panel_usuario/tienda/categorias/")
        self.assertEqual(reverse("facturacion:facturas"), "/panel_usuario/facturas/")
        self.assertEqual(reverse("entrar"), "/panel_usuario/entrar/")

    def test_las_direcciones_de_antes_llevan_a_su_sitio(self):
        """Los enlaces repartidos cuando la tienda vivía en ``/tienda/``."""
        respuesta = self.client.get("/tienda/p/mouse-inalambrico/")

        self.assertEqual(respuesta.status_code, 301)
        self.assertEqual(respuesta["Location"], "/p/mouse-inalambrico/")

    def test_las_de_la_trastienda_tambien(self):
        respuesta = self.client.get("/tienda/pedidos/")

        self.assertEqual(respuesta.status_code, 301)
        self.assertEqual(respuesta["Location"], "/panel_usuario/tienda/pedidos/")

    def test_la_pantalla_de_entrar_de_antes(self):
        respuesta = self.client.get("/entrar/")

        self.assertEqual(respuesta.status_code, 301)
        self.assertEqual(respuesta["Location"], "/panel_usuario/entrar/")


class PruebasDelWhatsappDelVendedor(TestCase):
    """El botón de WhatsApp de la ficha, con mensaje, enlace y foto."""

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

    def setUp(self):
        from multitienda.models import Tienda

        Tienda.objects.all().delete()
        self.tienda = Tienda.objects.create(
            nombre="Compuventas",
            slug="compuventas",
            whatsapp="+593 999 999 999",
        )
        self.producto = crear_en_tienda(
            codigo="P-001",
            descripcion="Mouse inalámbrico",
            tienda=self.tienda,
            publicado=True,
            precio_web=Decimal("10.00"),
        )
        ImagenProducto.objects.create(
            producto=self.producto,
            imagen=SimpleUploadedFile(
                "mouse.png", b"\x89PNG\r\n\x1a\n", content_type="image/png"
            ),
            alt="Mouse de frente",
            orden=0,
        )

    def test_la_ficha_ofrece_whatsapp_con_mensaje_enlace_y_foto(self):
        import re
        from urllib.parse import parse_qs, urlparse

        pagina = self.client.get(
            f"/{self.tienda.slug}/p/{self.producto.slug}/"
        )
        html = pagina.content.decode()
        self.assertEqual(pagina.status_code, 200)
        self.assertContains(pagina, "Preguntar por WhatsApp")
        self.assertContains(pagina, "Escribir al vendedor")
        encontrado = re.search(r'href="(https://wa\.me/[^"]+)"', html)
        self.assertIsNotNone(encontrado)
        url = encontrado.group(1)
        partes = urlparse(url)
        self.assertEqual(partes.netloc, "wa.me")
        self.assertEqual(partes.path, "/593999999999")
        mensaje = parse_qs(partes.query)["text"][0]
        self.assertIn("quiero información del producto", mensaje)
        self.assertIn(self.producto.nombre, mensaje)
        self.assertIn(
            f"http://testserver/{self.tienda.slug}/p/{self.producto.slug}/",
            mensaje,
        )
        self.assertIn("http://testserver/media/", mensaje)
        self.assertContains(pagina, 'property="og:image"')
        self.assertContains(pagina, "http://testserver/media/")

    def test_sin_whatsapp_configurado_no_sale_el_boton_pero_si_el_chat(self):
        self.tienda.whatsapp = ""
        self.tienda.save(update_fields=["whatsapp"])
        pagina = self.client.get(
            f"/{self.tienda.slug}/p/{self.producto.slug}/"
        )
        self.assertContains(pagina, "Escribir al vendedor")
        self.assertNotContains(pagina, "Preguntar por WhatsApp")
        self.assertNotContains(pagina, "Configurar el WhatsApp")
        self.assertNotContains(pagina, "¿Le interesa este producto?")
        self.assertNotContains(pagina, "https://wa.me/")

    def test_el_numero_de_whatsapp_se_limpia_para_wa_me(self):
        self.assertEqual(self.tienda.whatsapp_digitos, "593999999999")

class PruebasDeLaTiendaPublica(TestCase):
    """El catálogo que ve cualquiera y el pedido que deja."""

    def setUp(self):
        self.categoria = Categoria.objects.create(nombre="Ropa")
        self.producto = crear_en_tienda(
            publicado=True, categoria=self.categoria, precio_web=Decimal("10.00")
        )
        self.oculto = crear_en_tienda(
            codigo="P-002", descripcion="Lo que no se publicó", publicado=False
        )

    def test_la_portada_enseña_solo_lo_publicado(self):
        respuesta = self.client.get("/")
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, self.producto.nombre)
        self.assertNotContains(respuesta, "Lo que no se publicó")

    def test_la_portada_arma_el_escaparate_con_las_fotos(self):
        """El slider de arriba se llena con las fotos de lo publicado."""
        carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, carpeta, True)
        foto = SimpleUploadedFile("frente.png", b"\x89PNG\r\n\x1a\n", content_type="image/png")
        with override_settings(MEDIA_ROOT=carpeta):
            ImagenProducto.objects.create(
                producto=self.producto, imagen=foto, alt="La camiseta de frente", orden=0
            )
            respuesta = self.client.get("/")

        self.assertEqual(respuesta.status_code, 200)
        self.assertIn(self.producto, respuesta.context["diapositivas"])
        self.assertContains(respuesta, "data-slider")
        self.assertContains(respuesta, "data-slide")
        self.assertContains(respuesta, "class=\"slide-pie\"")
        self.assertContains(respuesta, "frente.png")

    def test_la_categoria_enseña_sus_productos(self):
        respuesta = self.client.get(f"/c/{self.categoria.slug}/")
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, self.producto.nombre)

    def test_la_ficha_de_lo_no_publicado_no_existe(self):
        respuesta = self.client.get(f"/p/{self.oculto.slug}/")
        self.assertEqual(respuesta.status_code, 404)

    def test_agregar_deja_el_producto_en_la_sesion(self):
        respuesta = self.client.post(
            "/carrito/agregar/",
            {"producto": self.producto.pk, "cantidad": "2", "seguir": "1"},
        )
        self.assertRedirects(respuesta, f"/p/{self.producto.slug}/")
        self.assertEqual(
            Decimal(self.client.session["carrito_tienda"][str(self.producto.pk)]),
            Decimal("2"),
        )

    def test_el_pedido_se_crea_con_la_cedula_y_vacia_el_carrito(self):
        self.client.post(
            "/carrito/agregar/", {"producto": self.producto.pk, "cantidad": "2"}
        )
        respuesta = self.client.post(
            "/confirmar/",
            {
                "nombre": "Ana Pérez",
                "identificacion": "1710034065",
                "email": "ana@example.com",
                "telefono": "0999999999",
                "direccion": "Av. Siempre Viva 123",
                "ciudad": "Quito",
                "nota": "Entregar por la tarde",
            },
        )

        pedido = Pedido.objects.get()
        self.assertRedirects(respuesta, f"/gracias/{pedido.referencia}/")
        self.assertEqual(pedido.ciudad, "Quito")
        self.assertEqual(pedido.lineas.count(), 1)
        self.assertEqual(pedido.subtotal, Decimal("20.00"))
        self.assertEqual(pedido.iva, Decimal("3.00"))
        self.assertEqual(pedido.total, Decimal("23.00"))
        self.assertEqual(pedido.cliente.tipo_identificacion, "05")
        self.assertEqual(pedido.cliente.identificacion, "1710034065")
        self.assertEqual(pedido.nombre, "Ana Pérez")
        self.assertEqual(self.client.session["carrito_tienda"], {})

    def test_sin_identificacion_la_factura_va_a_consumidor_final(self):
        self.client.post(
            "/carrito/agregar/", {"producto": self.producto.pk, "cantidad": "1"}
        )
        self.client.post("/confirmar/", {"nombre": "Quien sea"})

        pedido = Pedido.objects.get()
        self.assertEqual(pedido.cliente.identificacion, Cliente.CONSUMIDOR_FINAL)
        self.assertEqual(pedido.cliente.tipo_identificacion, "07")

    def test_por_omision_la_factura_usa_los_datos_del_comprador(self):
        self.client.post(
            "/carrito/agregar/", {"producto": self.producto.pk, "cantidad": "1"}
        )
        self.client.post(
            "/confirmar/",
            {
                "nombre": "Ana Pérez",
                "identificacion": "1710034065",
                "email": "ana@example.com",
                "telefono": "0999999999",
                "direccion": "Av. Amazonas 123",
                "ciudad": "Quito",
                "mismos_datos_facturacion": "on",
            },
        )

        pedido = Pedido.objects.get()
        self.assertTrue(pedido.mismos_datos_facturacion)
        self.assertEqual(pedido.facturacion_nombre, "Ana Pérez")
        self.assertEqual(pedido.facturacion_identificacion, "1710034065")
        self.assertEqual(pedido.facturacion_email, "ana@example.com")
        self.assertEqual(pedido.facturacion_direccion, "Av. Amazonas 123, Quito")
        self.assertEqual(pedido.datos_de_facturacion["nombre"], "Ana Pérez")

    def test_el_pedido_puede_facturarse_con_otros_datos(self):
        from .servicios import factura_del_pedido

        self.client.post(
            "/carrito/agregar/", {"producto": self.producto.pk, "cantidad": "1"}
        )
        respuesta = self.client.post(
            "/confirmar/",
            {
                "nombre": "Ana Pérez",
                "identificacion": "1710034065",
                "email": "ana@example.com",
                "telefono": "0999999999",
                "direccion": "Av. Amazonas 123",
                "ciudad": "Quito",
                "facturacion_nombre": "Comercial Andina S.A.",
                "facturacion_identificacion": "1790012345001",
                "facturacion_email": "facturacion@andina.ec",
                "facturacion_direccion": "Av. República 456, Quito",
                "facturacion_telefono": "022222222",
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        pedido = Pedido.objects.get()
        self.assertFalse(pedido.mismos_datos_facturacion)
        self.assertEqual(pedido.nombre, "Ana Pérez")
        self.assertEqual(pedido.facturacion_nombre, "Comercial Andina S.A.")
        self.assertEqual(pedido.cliente.razon_social, "Comercial Andina S.A.")
        self.assertEqual(pedido.cliente.identificacion, "1790012345001")
        self.assertEqual(pedido.cliente.tipo_identificacion, "04")
        self.assertEqual(pedido.cliente.direccion, "Av. República 456, Quito")

        factura = factura_del_pedido(pedido)
        self.assertEqual(factura.receptor, pedido.cliente)

    def test_los_datos_de_facturacion_propios_se_validan(self):
        self.client.post(
            "/carrito/agregar/", {"producto": self.producto.pk, "cantidad": "1"}
        )
        sin_nombre = self.client.post(
            "/confirmar/",
            {
                "nombre": "Ana Pérez",
                "facturacion_identificacion": "1790012345001",
            },
        )
        self.assertIn("facturacion_nombre", sin_nombre.context["formulario"].errors)
        self.assertEqual(Pedido.objects.count(), 0)

        mala_identificacion = self.client.post(
            "/confirmar/",
            {
                "nombre": "Ana Pérez",
                "facturacion_nombre": "Comercial Andina S.A.",
                "facturacion_identificacion": "123",
            },
        )
        self.assertIn(
            "facturacion_identificacion",
            mala_identificacion.context["formulario"].errors,
        )
        self.assertEqual(Pedido.objects.count(), 0)

    def test_el_checkout_ofrece_los_datos_de_facturacion(self):
        self.client.post(
            "/carrito/agregar/", {"producto": self.producto.pk, "cantidad": "1"}
        )
        pagina = self.client.get("/confirmar/")
        self.assertContains(pagina, 'name="mismos_datos_facturacion"')
        self.assertContains(pagina, 'name="facturacion_nombre"')
        self.assertContains(pagina, 'name="facturacion_identificacion"')

    def test_el_checkout_guarda_las_observaciones_de_entrega(self):
        self.client.post(
            "/carrito/agregar/", {"producto": self.producto.pk, "cantidad": "1"}
        )
        respuesta = self.client.post(
            "/confirmar/",
            {
                "nombre": "Ana Pérez",
                "direccion": "Av. Amazonas 123",
                "ciudad": "Quito",
                "observaciones_entrega": "Entregar en la portería",
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        pedido = Pedido.objects.get()
        self.assertEqual(pedido.observaciones_entrega, "Entregar en la portería")
        self.assertEqual(pedido.envio.observaciones, "Entregar en la portería")

    def test_una_identificacion_mal_escrita_no_crea_el_pedido(self):
        self.client.post(
            "/carrito/agregar/", {"producto": self.producto.pk, "cantidad": "1"}
        )
        respuesta = self.client.post(
            "/confirmar/", {"nombre": "Ana", "identificacion": "123"}
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(Pedido.objects.count(), 0)
        self.assertIn("identificacion", respuesta.context["formulario"].errors)

    def test_el_acuse_se_ve_por_la_referencia(self):
        self.client.post(
            "/carrito/agregar/", {"producto": self.producto.pk, "cantidad": "1"}
        )
        self.client.post("/confirmar/", {"nombre": "Ana"})
        pedido = Pedido.objects.get()

        respuesta = self.client.get(f"/gracias/{pedido.referencia}/")
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, pedido.numero)

    def test_el_acuse_muestra_el_estado_y_quien_lleva_el_pedido(self):
        self.client.post(
            "/carrito/agregar/", {"producto": self.producto.pk, "cantidad": "1"}
        )
        self.client.post(
            "/confirmar/",
            {"nombre": "Ana", "direccion": "Av. Amazonas 123", "ciudad": "Quito"},
        )
        pedido = Pedido.objects.get()

        respuesta = self.client.get(f"/gracias/{pedido.referencia}/")

        self.assertContains(respuesta, "Estado del envío")
        self.assertContains(respuesta, "Entrega por el vendedor")

    def test_el_pedido_y_la_guia_llevan_la_ciudad(self):
        self.client.post(
            "/carrito/agregar/", {"producto": self.producto.pk, "cantidad": "1"}
        )
        self.client.post(
            "/confirmar/",
            {
                "nombre": "Ana Pérez",
                "direccion": "Av. Amazonas 123",
                "ciudad": "Quito",
            },
        )
        pedido = Pedido.objects.latest("pk")
        envio = pedido.envio
        self.assertEqual(pedido.direccion_completa, "Av. Amazonas 123, Quito")
        self.assertEqual(envio.direccion_entrega, "Av. Amazonas 123, Quito")
        self.assertEqual(
            envio.guia.destinatarios.first().direccion,
            "Av. Amazonas 123, Quito",
        )

    def test_el_acuse_dice_cuando_la_entrega_es_por_mensajeria(self):
        pedido = Pedido.objects.create(nombre="Ana", email="ana@example.com")
        EnvioPedido.objects.create(
            pedido=pedido,
            tipo_guia=EnvioPedido.TipoGuia.TERCEROS.value,
            estado=EnvioPedido.Estado.EN_TRANSITO.value,
            empresa_transporte="Servientrega",
            codigo_seguimiento="9037936325",
            url_seguimiento="https://www.servientrega.com.ec/Tracking/?guia=9037936325&tipo=GUIA",
            estado_transportadora="En reparto",
        )

        respuesta = self.client.get(f"/gracias/{pedido.referencia}/")

        self.assertContains(respuesta, "Estado del envío")
        self.assertContains(respuesta, "En tránsito")
        self.assertContains(respuesta, "Servicio de mensajería · Servientrega")
        self.assertContains(respuesta, "En reparto")
        self.assertContains(respuesta, "Seguir envío")


class PruebasDelCssDeLaFicha(TestCase):
    """Lo que no se puede medir con una petición: que en el móvil no se desborde.

    La galería pone las miniaturas en fila; con más de tres, la página se iba a lo
    ancho y aparecía una franja gris al costado. La tira se desliza en su caja y las
    columnas de la ficha no crecen con el contenido (``minmax(0, 1fr)``).
    """

    @staticmethod
    def _bloque_movil() -> str:
        from pathlib import Path

        from django.conf import settings

        css = (Path(settings.BASE_DIR) / "static" / "css" / "tienda.css").read_text(
            encoding="utf-8"
        )
        inicio = css.index("@media (max-width: 900px)")
        return css[inicio:css.index("\n}\n", inicio)]

    def test_las_miniaturas_se_deslizan_en_su_caja(self):
        bloque = self._bloque_movil()

        self.assertIn("overflow-x: auto", bloque)
        self.assertIn(".miniaturas", bloque)

    def test_la_ficha_no_crece_con_las_miniaturas(self):
        bloque = self._bloque_movil()

        self.assertIn(".ficha, .dos-columnas { grid-template-columns: minmax(0, 1fr)", bloque)
        self.assertIn(".galeria { grid-template-columns: minmax(0, 1fr)", bloque)


class PruebasDeLosPedidos(TestCase):
    """La pantalla de pedidos y el paso a la factura."""

    def setUp(self):
        User.objects.create_user("quien-lleva-la-tienda", password="clave")
        self.client.force_login(User.objects.get(username="quien-lleva-la-tienda"))
        self.producto = crear_en_tienda(publicado=True, precio_web=Decimal("10.00"))
        self.pedido = Pedido.objects.create(
            nombre="Ana Pérez", identificacion="1710034065",
            cliente=Cliente.objects.create(
                razon_social="Ana Pérez", identificacion="1710034065",
                tipo_identificacion="05",
            ),
        )
        LineaPedido.objects.create(
            pedido=self.pedido, producto=self.producto,
            codigo=self.producto.codigo_principal, descripcion=self.producto.nombre,
            cantidad=Decimal("2"), precio_unitario=Decimal("10.00"), tarifa_iva=Decimal("15.00"),
        )
        self.pedido.calcular_totales()
        self.pedido.save()

    def test_sin_sesion_no_se_entra(self):
        self.client.logout()
        respuesta = self.client.get("/panel_usuario/tienda/pedidos/")
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn("/panel_usuario/entrar/", respuesta["Location"])

    def test_la_lista_y_el_detalle_cargan(self):
        lista = self.client.get("/panel_usuario/tienda/pedidos/")
        detalle = self.client.get(f"/panel_usuario/tienda/pedidos/{self.pedido.pk}/")
        self.assertEqual(lista.status_code, 200)
        self.assertEqual(detalle.status_code, 200)
        self.assertContains(lista, self.pedido.numero)

    def test_la_guia_toma_el_numero_y_la_fecha_de_la_factura_del_pedido(self):
        from django.contrib.contenttypes.models import ContentType
        from factec.django.models import ComprobanteEmitido, EstadoComprobante

        factura = Factura.objects.create(
            receptor=self.pedido.cliente, fecha_emision="2026-10-09"
        )
        comprobante = ComprobanteEmitido.objects.create(
            content_type=ContentType.objects.get_for_model(Factura),
            object_id=factura.pk,
            tipo_comprobante="01",
            ambiente=1,
            estab="001",
            pto_emi="001",
            secuencial="1",
            fecha_emision="2026-10-09",
            estado=EstadoComprobante.AUTORIZADO,
            razon_social_receptor=self.pedido.cliente.razon_social,
            identificacion_receptor=self.pedido.cliente.identificacion,
        )
        factura.comprobante = comprobante
        factura.save(update_fields=["comprobante"])
        self.pedido.factura = factura
        self.pedido.save(update_fields=["factura"])
        respuesta = self.client.get(
            f"/panel_usuario/tienda/pedidos/{self.pedido.pk}/"
        )
        self.assertEqual(respuesta.status_code, 200)
        envio = EnvioPedido.objects.get(pedido=self.pedido)
        destinatario = envio.guia.destinatarios.first()
        factura.refresh_from_db()
        self.assertEqual(destinatario.cod_doc_sustento, "01")
        self.assertEqual(destinatario.num_doc_sustento, "001-001-000000001")
        self.assertEqual(destinatario.fecha_emision_doc_sustento, factura.fecha_emision)

    def test_el_pedido_confirmado_genera_su_guia_de_remision(self):
        self.client.post(
            "/carrito/agregar/", {"producto": self.producto.pk, "cantidad": "1"}
        )
        self.client.post(
            "/confirmar/",
            {"nombre": "Ana Pérez", "identificacion": "1710034065", "email": "ana@example.com"},
        )
        pedido = Pedido.objects.order_by("-pk").first()
        envio = pedido.envio
        self.assertEqual(envio.estado, EnvioPedido.Estado.PENDIENTE.value)
        self.assertIsNotNone(envio.guia)
        guia = envio.guia
        self.assertIsNone(guia.comprobante_id)
        self.assertEqual(guia.destinatarios.count(), 1)
        destinatario = guia.destinatarios.first()
        self.assertEqual(destinatario.razon_social, "Ana Pérez")
        self.assertEqual(destinatario.identificacion, "1710034065")
        self.assertEqual(destinatario.detalles.count(), 1)
        self.assertEqual(envio.cambios.count(), 1)

    def test_el_vendedor_prepara_los_datos_de_envio_de_la_guia(self):
        respuesta = self.client.post(
            f"/panel_usuario/tienda/pedidos/{self.pedido.pk}/",
            {
                "accion": "guardar_envio",
                "direccion_partida": "Bodega Quito",
                "direccion_entrega": "Av. Amazonas 123",
                "ruta": "Quito - Ambato",
                "motivo_traslado": "01",
                "conductor": "",
                "vehiculo": "",
                "fecha_ini_transporte": "2026-12-15",
                "fecha_fin_transporte": "2026-12-16",
                "observaciones": "Entregar en la tarde",
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        envio = EnvioPedido.objects.get(pedido=self.pedido)
        self.assertEqual(envio.direccion_partida, "Bodega Quito")
        self.assertEqual(envio.direccion_entrega, "Av. Amazonas 123")
        guia = envio.guia
        self.assertEqual(guia.dir_partida, "Bodega Quito")
        destinatario = guia.destinatarios.first()
        self.assertEqual(destinatario.direccion, "Av. Amazonas 123")
        self.assertEqual(destinatario.ruta, "Quito - Ambato")
        self.assertEqual(guia.observaciones, "Entregar en la tarde")

    def test_se_registran_los_estados_de_entrega_del_envio(self):
        url = f"/panel_usuario/tienda/pedidos/{self.pedido.pk}/"
        self.client.get(url)
        self.client.post(
            url,
            {"accion": "cambiar_estado", "estado": "en_transito", "nota": "Salió de bodega"},
        )
        envio = EnvioPedido.objects.get(pedido=self.pedido)
        self.assertEqual(envio.estado, EnvioPedido.Estado.EN_TRANSITO.value)
        self.assertEqual(
            CambioEnvio.objects.filter(envio=envio).order_by("-pk").first().nota,
            "Salió de bodega",
        )
        self.client.post(
            url,
            {"accion": "cambiar_estado", "estado": "entregado", "nota": "Recibido"},
        )
        envio.refresh_from_db()
        self.assertEqual(envio.estado, EnvioPedido.Estado.ENTREGADO.value)
        self.assertEqual(envio.cambios.count(), 3)

    def test_el_vendedor_emite_la_guia_con_los_datos_de_envio(self):
        from unittest.mock import patch

        from factec.django.documentos import Conductor, Vehiculo

        conductor = Conductor.objects.create(
            razon_social="Transportes Andinos", identificacion="1790012345001"
        )
        vehiculo = Vehiculo.objects.create(placa="PBX-1234", descripcion="Camión")
        url = f"/panel_usuario/tienda/pedidos/{self.pedido.pk}/"
        self.client.get(url)
        class RegistroFalso:
            autorizado = True
            secuencial = "000000001"
            numero_autorizacion = "1234567890"

        with patch(
            "factec.django.facturacion.emitir", return_value=RegistroFalso()
        ) as emitir:
            respuesta = self.client.post(
                url,
                {
                    "accion": "emitir_guia",
                    "direccion_partida": "Bodega Quito",
                    "direccion_entrega": "Av. Amazonas 123",
                    "ruta": "Quito - Ambato",
                    "motivo_traslado": "01",
                    "conductor": conductor.pk,
                    "vehiculo": vehiculo.pk,
                    "fecha_ini_transporte": "2026-12-15",
                    "fecha_fin_transporte": "2026-12-16",
                    "observaciones": "",
                },
                follow=True,
            )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Guía de remisión 000000001 autorizada")
        emitir.assert_called_once()
        envio = EnvioPedido.objects.get(pedido=self.pedido)
        self.assertEqual(envio.guia.conductor_id, conductor.pk)
        self.assertEqual(envio.guia.vehiculo_id, vehiculo.pk)
        self.assertEqual(envio.guia.placa, "PBX-1234")

    def test_el_vendedor_agrega_enlace_de_tracking_externo(self):
        url = f"/panel_usuario/tienda/pedidos/{self.pedido.pk}/"
        respuesta = self.client.post(
            url,
            {
                "accion": "guardar_envio",
                "direccion_partida": "Bodega Quito",
                "direccion_entrega": "Av. Amazonas 123",
                "ruta": "",
                "motivo_traslado": "01",
                "conductor": "",
                "vehiculo": "",
                "fecha_ini_transporte": "2026-12-15",
                "fecha_fin_transporte": "2026-12-16",
                "empresa_transporte": "Servientrega",
                "codigo_seguimiento": "ST-9988",
                "url_seguimiento": "servientrega.com/tracking/ST-9988",
                "observaciones": "",
            },
            follow=True,
        )
        self.assertEqual(respuesta.status_code, 200)
        envio = EnvioPedido.objects.get(pedido=self.pedido)
        self.assertEqual(envio.empresa_transporte, "Servientrega")
        self.assertEqual(envio.codigo_seguimiento, "ST-9988")
        self.assertEqual(
            envio.url_seguimiento, "https://servientrega.com/tracking/ST-9988"
        )
        self.assertContains(respuesta, "Servientrega")
        self.assertContains(respuesta, "ST-9988")
        self.assertContains(respuesta, 'href="https://servientrega.com/tracking/ST-9988"')
        self.assertContains(respuesta, "Ver tracking")

    def test_un_enlace_de_tracking_invalido_no_se_guarda(self):
        url = f"/panel_usuario/tienda/pedidos/{self.pedido.pk}/"
        respuesta = self.client.post(
            url,
            {
                "accion": "guardar_envio",
                "direccion_partida": "Bodega Quito",
                "direccion_entrega": "Av. Amazonas 123",
                "ruta": "",
                "motivo_traslado": "01",
                "conductor": "",
                "vehiculo": "",
                "fecha_ini_transporte": "2026-12-15",
                "fecha_fin_transporte": "2026-12-16",
                "empresa_transporte": "Servientrega",
                "codigo_seguimiento": "",
                "url_seguimiento": "no es un enlace",
                "observaciones": "",
            },
            follow=True,
        )
        self.assertContains(respuesta, "Escriba un enlace completo")
        envio = EnvioPedido.objects.get(pedido=self.pedido)
        self.assertEqual(envio.url_seguimiento, "")

    def test_un_conductor_con_cedula_no_pasa_a_la_guia(self):
        from comprobantes.forms import FormularioGuiaRemision
        from factec.django.documentos import Conductor, GuiaRemision, Vehiculo

        conductor = Conductor.objects.create(
            razon_social="URDIN GONZALEZ JOHNNY EDGAR",
            identificacion="0703886697",
            tipo_identificacion="05",
        )
        vehiculo = Vehiculo.objects.create(placa="JU778B", descripcion="Camión")
        datos = {
            "fecha_emision": "2026-12-15",
            "dir_partida": "Bodega Quito",
            "fecha_ini_transporte": "2026-12-15",
            "fecha_fin_transporte": "2026-12-16",
            "conductor": conductor.pk,
            "vehiculo": vehiculo.pk,
        }

        formulario = FormularioGuiaRemision(datos, instance=GuiaRemision())

        self.assertFalse(formulario.is_valid())
        self.assertIn("RUC de 13 dígitos", formulario.errors["conductor"][0])

        conductor.identificacion = "0703886697001"
        conductor.tipo_identificacion = "04"
        conductor.save(update_fields=["identificacion", "tipo_identificacion"])
        formulario = FormularioGuiaRemision(datos, instance=GuiaRemision())
        self.assertTrue(formulario.is_valid(), formulario.errors)
        guia = formulario.save()
        self.assertEqual(guia.ruc_transportista, "0703886697001")
        self.assertEqual(guia.placa, "JU778B")

    def _datos_de_envio(self, **extra):
        datos = {
            "accion": "guardar_envio",
            "direccion_partida": "Bodega Quito",
            "direccion_entrega": "Av. Amazonas 123",
            "ruta": "Quito - Ambato",
            "motivo_traslado": "01",
            "conductor": "",
            "vehiculo": "",
            "fecha_ini_transporte": "2026-12-15",
            "fecha_fin_transporte": "2026-12-16",
            "observaciones": "",
        }
        datos.update(extra)
        return datos

    def test_el_desplegable_trae_las_empresas_de_mensajeria(self):
        from .forms import FormularioEnvioPedido
        from .mensajerias import EMPRESAS_MENSAJERIA

        envio = EnvioPedido.objects.create(pedido=self.pedido)
        formulario = FormularioEnvioPedido(instance=envio)
        valores = [valor for valor, _ in formulario.fields["empresa_transporte"].choices]

        self.assertIn("Servientrega", valores)
        self.assertIn("Laar Courier", valores)
        self.assertIn("Tramaco Express", valores)
        self.assertIn("Servicios Postales del Ecuador (SPE)", valores)
        self.assertIn(FormularioEnvioPedido.OTRA_EMPRESA, valores)
        self.assertEqual(len([v for v in valores if v]), len(EMPRESAS_MENSAJERIA) + 1)

    def test_la_empresa_y_el_numero_de_guia_arman_el_enlace(self):
        from .forms import FormularioEnvioPedido

        envio = EnvioPedido.objects.create(pedido=self.pedido)
        formulario = FormularioEnvioPedido(
            self._datos_de_envio(
                empresa_transporte="Servientrega",
                codigo_seguimiento="9037936325",
            ),
            instance=envio,
        )

        self.assertTrue(formulario.is_valid(), formulario.errors)
        envio = formulario.save()
        self.assertEqual(
            envio.url_seguimiento,
            "https://www.servientrega.com.ec/Tracking/?guia=9037936325&tipo=GUIA",
        )

    def test_un_enlace_de_servientrega_pegao_reconoce_guia_y_empresa(self):
        from .forms import FormularioEnvioPedido

        envio = EnvioPedido.objects.create(pedido=self.pedido)
        formulario = FormularioEnvioPedido(
            self._datos_de_envio(
                url_seguimiento=(
                    "https://www.servientrega.com.ec/Tracking/"
                    "?guia=9037936325&tipo=GUIA"
                )
            ),
            instance=envio,
        )

        self.assertTrue(formulario.is_valid(), formulario.errors)
        envio = formulario.save()
        self.assertEqual(envio.empresa_transporte, "Servientrega")
        self.assertEqual(envio.codigo_seguimiento, "9037936325")

    def test_la_empresa_se_puede_cambiar_por_otra_escrita_a_mano(self):
        from .forms import FormularioEnvioPedido

        envio = EnvioPedido.objects.create(pedido=self.pedido)
        formulario = FormularioEnvioPedido(
            self._datos_de_envio(
                empresa_transporte=FormularioEnvioPedido.OTRA_EMPRESA,
                otra_empresa="Transportes del Pacífico",
                codigo_seguimiento="TP-77",
                url_seguimiento="https://transportesdelpacifico.ec/rastreo/TP-77",
            ),
            instance=envio,
        )

        self.assertTrue(formulario.is_valid(), formulario.errors)
        envio = formulario.save()
        self.assertEqual(envio.empresa_transporte, "Transportes del Pacífico")
        self.assertEqual(envio.codigo_seguimiento, "TP-77")

    def test_consulta_el_estado_en_servientrega_y_lo_actualiza(self):
        from unittest.mock import patch

        from .envios import consultar_estado_transportadora
        from .mensajerias import ResultadoConsulta

        envio = EnvioPedido.objects.create(
            pedido=self.pedido,
            tipo_guia=EnvioPedido.TipoGuia.TERCEROS.value,
            estado=EnvioPedido.Estado.EN_TRANSITO.value,
            empresa_transporte="Servientrega",
            codigo_seguimiento="9037936325",
        )
        resultado = ResultadoConsulta(
            encontrado=True,
            estado_texto="ENTREGADO",
            detalle="2026-12-01 14:01 · Reportado Entregado en App",
            estado_interno="entregado",
        )
        with patch(
            "tienda.mensajerias.consultar_transportadora", return_value=resultado
        ) as consultar:
            envio, devuelto = consultar_estado_transportadora(envio)

        consultar.assert_called_once_with("Servientrega", "9037936325")
        envio.refresh_from_db()
        self.assertEqual(devuelto, resultado)
        self.assertEqual(envio.estado, EnvioPedido.Estado.ENTREGADO.value)
        self.assertEqual(envio.estado_transportadora, "ENTREGADO")
        self.assertIn("Reportado Entregado", envio.detalle_transportadora)
        self.assertIsNotNone(envio.ultima_consulta_transportadora)
        ultimo = envio.cambios.order_by("-pk").first()
        self.assertEqual(ultimo.nota, "Transportadora Servientrega: ENTREGADO · 2026-12-01 14:01 · Reportado Entregado en App")

    def test_la_consulta_no_devuelve_el_estado_a_uno_anterior(self):
        from unittest.mock import patch

        from .envios import consultar_estado_transportadora
        from .mensajerias import ResultadoConsulta

        envio = EnvioPedido.objects.create(
            pedido=self.pedido,
            tipo_guia=EnvioPedido.TipoGuia.TERCEROS.value,
            estado=EnvioPedido.Estado.ENTREGADO.value,
            empresa_transporte="Laar Courier",
            codigo_seguimiento="1234567890",
        )
        resultado = ResultadoConsulta(
            encontrado=True,
            estado_texto="En tránsito",
            estado_interno="en_transito",
        )
        with patch(
            "tienda.mensajerias.consultar_transportadora", return_value=resultado
        ):
            envio, _ = consultar_estado_transportadora(envio)

        envio.refresh_from_db()
        self.assertEqual(envio.estado, EnvioPedido.Estado.ENTREGADO.value)
        self.assertEqual(envio.estado_transportadora, "En tránsito")

    def test_el_boton_consultar_estado_actualiza_el_envio(self):
        from unittest.mock import patch

        from .mensajerias import ResultadoConsulta

        envio = EnvioPedido.objects.create(
            pedido=self.pedido,
            tipo_guia=EnvioPedido.TipoGuia.TERCEROS.value,
            estado=EnvioPedido.Estado.EN_TRANSITO.value,
            empresa_transporte="Servientrega",
            codigo_seguimiento="9037936325",
        )
        resultado = ResultadoConsulta(
            encontrado=True,
            estado_texto="ENTREGADO",
            detalle="Reportado Entregado en App",
            estado_interno="entregado",
        )
        with patch(
            "tienda.mensajerias.consultar_transportadora", return_value=resultado
        ):
            respuesta = self.client.post(
                f"/panel_usuario/tienda/pedidos/{self.pedido.pk}/",
                {"accion": "consultar_estado"},
                follow=True,
            )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "ENTREGADO")
        envio.refresh_from_db()
        self.assertEqual(envio.estado, EnvioPedido.Estado.ENTREGADO.value)

    def test_una_empresa_sin_consulta_automatica_avisa_al_vendedor(self):
        from unittest.mock import patch

        from .mensajerias import ConsultaTransportadoraError

        envio = EnvioPedido.objects.create(
            pedido=self.pedido,
            tipo_guia=EnvioPedido.TipoGuia.TERCEROS.value,
            empresa_transporte="DHL Express",
            codigo_seguimiento="1234567890",
        )
        with patch(
            "tienda.mensajerias.consultar_transportadora",
            side_effect=ConsultaTransportadoraError(
                "DHL Express no tiene consulta automática configurada."
            ),
        ):
            respuesta = self.client.post(
                f"/panel_usuario/tienda/pedidos/{self.pedido.pk}/",
                {"accion": "consultar_estado"},
                follow=True,
            )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "DHL Express no tiene consulta automática")

    def test_el_manual_tambien_guarda_el_estado_de_la_transportadora(self):
        EnvioPedido.objects.create(pedido=self.pedido)
        respuesta = self.client.post(
            f"/panel_usuario/tienda/pedidos/{self.pedido.pk}/",
            {
                "accion": "cambiar_estado",
                "estado": EnvioPedido.Estado.EN_TRANSITO.value,
                "estado_transportadora": "En reparto",
                "nota": "Salió a ruta",
            },
            follow=True,
        )

        self.assertEqual(respuesta.status_code, 200)
        envio = EnvioPedido.objects.get(pedido=self.pedido)
        self.assertEqual(envio.estado_transportadora, "En reparto")
        self.assertContains(respuesta, "En reparto")

    def test_los_adaptadores_leen_el_estado_de_servientrega_y_spe(self):
        from unittest.mock import patch

        from .mensajerias import consultar_transportadora

        html = """
        <div class="timeline-header">Estado actual:<span> ENTREGADO </span></div>
        <div class="timeline-item"><h6>ENTREGADO</h6><p>2026-12-01 14:01</p>
        <p>Reportado Entregado en App</p></div>
        """
        with patch("tienda.mensajerias._bajar", return_value=html) as bajar:
            resultado = consultar_transportadora("SERVIENTREGA", "9037936325")
        self.assertEqual(resultado.estado_texto, "ENTREGADO")
        self.assertEqual(resultado.estado_interno, "entregado")
        self.assertIn("guia=9037936325", bajar.call_args[0][0])

        spe = json.dumps({
            "success": True,
            "data": {
                "encontrado": True,
                "eventos": [
                    {"gestion": "ENTREGADO", "fecha": "2026-12-02", "hora": "10:00",
                     "descripcion": "Entregado al destinatario"}
                ],
            },
        })
        with patch("tienda.mensajerias._bajar", return_value=spe):
            resultado = consultar_transportadora("SPE", "EC123456789EC")
        self.assertEqual(resultado.estado_interno, "entregado")

    def test_una_empresa_sin_consulta_publica_no_inventa_el_estado(self):
        from .mensajerias import ConsultaTransportadoraError, consultar_transportadora

        with self.assertRaises(ConsultaTransportadoraError):
            consultar_transportadora("DHL Express", "1234567890")

    def test_la_ficha_del_pedido_esta_organizada_en_pestanas(self):
        respuesta = self.client.get(f"/panel_usuario/tienda/pedidos/{self.pedido.pk}/")

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "data-pedido-tabs")
        for tab in ("panel-pedido", "panel-envio", "panel-seguimiento"):
            self.assertContains(respuesta, f'data-pedido-tab="{tab}"')
            self.assertContains(respuesta, f'id="{tab}"')

    def test_la_guia_puede_ser_propia_o_de_terceros(self):
        EnvioPedido.objects.create(pedido=self.pedido)
        respuesta = self.client.post(
            f"/panel_usuario/tienda/pedidos/{self.pedido.pk}/",
            self._datos_de_envio(
                tipo_guia=EnvioPedido.TipoGuia.TERCEROS.value,
                empresa_transporte="Servientrega",
                codigo_seguimiento="9037936325",
            ),
            follow=True,
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Guía de terceros")
        envio = EnvioPedido.objects.get(pedido=self.pedido)
        self.assertEqual(envio.tipo_guia, EnvioPedido.TipoGuia.TERCEROS.value)
        self.assertEqual(
            envio.url_seguimiento,
            "https://www.servientrega.com.ec/Tracking/?guia=9037936325&tipo=GUIA",
        )

    def test_la_guia_propia_guarda_su_tipo(self):
        EnvioPedido.objects.create(pedido=self.pedido)
        respuesta = self.client.post(
            f"/panel_usuario/tienda/pedidos/{self.pedido.pk}/",
            self._datos_de_envio(tipo_guia=EnvioPedido.TipoGuia.PROPIA.value),
            follow=True,
        )

        self.assertEqual(respuesta.status_code, 200)
        envio = EnvioPedido.objects.get(pedido=self.pedido)
        self.assertEqual(envio.tipo_guia, EnvioPedido.TipoGuia.PROPIA.value)
        self.assertContains(respuesta, "Entrega por el vendedor")

    def test_no_se_emite_la_guia_sin_transportista_ni_vehiculo(self):
        url = f"/panel_usuario/tienda/pedidos/{self.pedido.pk}/"
        self.client.get(url)
        respuesta = self.client.post(
            url,
            {
                "accion": "emitir_guia",
                "direccion_partida": "Bodega Quito",
                "direccion_entrega": "Av. Amazonas 123",
                "ruta": "",
                "motivo_traslado": "01",
                "conductor": "",
                "vehiculo": "",
                "fecha_ini_transporte": "2026-12-15",
                "fecha_fin_transporte": "2026-12-16",
                "observaciones": "",
            },
            follow=True,
        )
        self.assertContains(respuesta, "Complete los datos de envío")

    def test_facturar_arma_la_factura_con_sus_lineas(self):
        respuesta = self.client.post(f"/panel_usuario/tienda/pedidos/{self.pedido.pk}/facturar/")

        self.pedido.refresh_from_db()
        self.assertIsNotNone(self.pedido.factura_id)
        factura = self.pedido.factura
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(respuesta["Location"], f"/panel_usuario/facturar/{factura.pk}/")
        self.assertEqual(factura.detalles.count(), 1)
        self.assertEqual(factura.receptor, self.pedido.cliente)
        self.assertEqual(factura.detalles.first().precio_unitario, Decimal("10.00"))
        self.assertIn(self.pedido.numero, factura.observaciones)

    def test_la_factura_del_pedido_se_abre_en_la_tienda_del_pedido(self):
        from caja import servicios as caja_servicios
        from facturacion.models import RegistroComprobante
        from multitienda.models import Tienda

        usuario = User.objects.get(username="quien-lleva-la-tienda")
        tienda = Tienda.objects.create(
            nombre="Tienda del pedido", slug="tienda-pedido", administrador=usuario
        )
        self.pedido.tienda = tienda
        self.pedido.save(update_fields=["tienda"])
        respuesta = self.client.post(
            f"/panel_usuario/tienda/pedidos/{self.pedido.pk}/facturar/"
        )
        factura = Pedido.objects.get(pk=self.pedido.pk).factura
        self.assertEqual(
            respuesta["Location"], f"/panel_usuario/facturar/{factura.pk}/"
        )
        registro = RegistroComprobante.objects.get(tipo="01", objeto_id=factura.pk)
        self.assertEqual(registro.tienda_id, tienda.pk)
        caja_servicios.abrir(usuario)
        editar = self.client.get(respuesta["Location"])
        self.assertEqual(editar.status_code, 200)

    def test_la_ficha_muestra_los_datos_de_facturacion_propios(self):
        self.pedido.mismos_datos_facturacion = False
        self.pedido.facturacion_nombre = "Comercial Andina S.A."
        self.pedido.facturacion_identificacion = "1790012345001"
        self.pedido.facturacion_email = "facturacion@andina.ec"
        self.pedido.save()
        respuesta = self.client.get(f"/panel_usuario/tienda/pedidos/{self.pedido.pk}/")
        self.assertContains(respuesta, "Datos de facturación")
        self.assertContains(respuesta, "Comercial Andina S.A.")
        self.assertContains(respuesta, "1790012345001")
        self.assertContains(respuesta, "facturacion@andina.ec")

    def test_facturar_dos_veces_no_duplica(self):
        self.client.post(f"/panel_usuario/tienda/pedidos/{self.pedido.pk}/facturar/")
        self.client.post(f"/panel_usuario/tienda/pedidos/{self.pedido.pk}/facturar/")
        self.assertEqual(Factura.objects.count(), 1)
        self.assertEqual(Pedido.objects.get(pk=self.pedido.pk).factura.detalles.count(), 1)

    def test_un_pedido_anulado_no_se_factura(self):
        self.pedido.anulado = True
        self.pedido.save()
        self.client.post(f"/panel_usuario/tienda/pedidos/{self.pedido.pk}/facturar/")
        self.pedido.refresh_from_db()
        self.assertIsNone(self.pedido.factura_id)

    def test_se_puede_anular_mientras_no_tenga_factura(self):
        respuesta = self.client.post(f"/panel_usuario/tienda/pedidos/{self.pedido.pk}/anular/")
        self.assertEqual(respuesta.status_code, 302)
        self.pedido.refresh_from_db()
        self.assertTrue(self.pedido.anulado)

    def test_la_opcion_del_menu_existe(self):
        from personalize_options.models import Opcion

        opcion = Opcion.objects.get(clave="pedidos")
        self.assertTrue(opcion.en_menu)
        self.assertEqual(opcion.url, "/panel_usuario/tienda/pedidos/")
        # La tienda tiene su apartado, después de Catálogo.
        self.assertEqual(opcion.grupo, "Tienda")
        self.assertGreater(opcion.categoria.orden, 40)   # Catálogo
        self.assertLess(opcion.categoria.orden, 45)      # Caja


class PruebasDeLasCategorias(TestCase):
    """Las categorías globales las administra la plataforma."""

    def setUp(self):
        User.objects.create_superuser(
            "quien-lleva-la-tienda", password="clave"
        )
        self.client.force_login(User.objects.get(username="quien-lleva-la-tienda"))

    def test_sin_sesion_no_se_entra(self):
        self.client.logout()
        respuesta = self.client.get("/panel_usuario/tienda/categorias/")
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn("/panel_usuario/entrar/", respuesta["Location"])

    def test_la_pantalla_lista_las_categorias(self):
        Categoria.objects.create(nombre="Ropa")
        respuesta = self.client.get("/panel_usuario/tienda/categorias/")
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Ropa")

    def test_se_crea_una_categoria(self):
        respuesta = self.client.post(
            "/panel_usuario/tienda/categorias/nueva/",
            {"nombre": "Ropa de niño", "padre": "", "descripcion": "", "orden": "0",
             "activa": "on", "slug": ""},
        )
        categoria = Categoria.objects.get()
        self.assertRedirects(respuesta, f"/panel_usuario/tienda/categorias/{categoria.pk}/")
        self.assertEqual(categoria.nombre, "Ropa de niño")
        self.assertEqual(categoria.slug, "ropa-de-nino")
        self.assertTrue(categoria.activa)

    def test_no_se_puede_colgar_de_su_hija(self):
        ropa = Categoria.objects.create(nombre="Ropa")
        camisetas = Categoria.objects.create(nombre="Camisetas", padre=ropa)

        respuesta = self.client.post(
            f"/panel_usuario/tienda/categorias/{ropa.pk}/",
            {"nombre": "Ropa", "padre": camisetas.pk, "descripcion": "", "orden": "0",
             "activa": "on", "slug": ropa.slug},
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertIn("padre", respuesta.context["formulario"].errors)
        ropa.refresh_from_db()
        self.assertIsNone(ropa.padre_id)

    def test_la_categoria_guarda_su_icono_predefinido(self):
        respuesta = self.client.post(
            "/panel_usuario/tienda/categorias/nueva/",
            {"nombre": "Tecnología", "padre": "", "descripcion": "",
             "icono": "tecnologia", "orden": "0", "activa": "on", "slug": ""},
        )
        categoria = Categoria.objects.get()
        self.assertRedirects(respuesta, f"/panel_usuario/tienda/categorias/{categoria.pk}/")
        self.assertEqual(categoria.icono, "tecnologia")
        listado = self.client.get("/panel_usuario/tienda/categorias/")
        self.assertContains(listado, 'data-icono="tecnologia"')

    def test_la_categoria_acepta_un_icono_como_imagen(self):
        from io import BytesIO

        from PIL import Image

        carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, carpeta, True)
        salida = BytesIO()
        Image.new("RGB", (64, 64), (220, 30, 30)).save(salida, format="PNG")
        archivo = SimpleUploadedFile(
            "icono.png", salida.getvalue(), content_type="image/png"
        )
        with override_settings(MEDIA_ROOT=carpeta):
            respuesta = self.client.post(
                "/panel_usuario/tienda/categorias/nueva/",
                {"nombre": "Tecnología", "padre": "", "descripcion": "",
                 "icono": "", "imagen_icono": archivo, "orden": "0",
                 "activa": "on", "slug": ""},
            )
            categoria = Categoria.objects.get()
            self.assertRedirects(
                respuesta, f"/panel_usuario/tienda/categorias/{categoria.pk}/"
            )
            self.assertTrue(categoria.imagen_icono)
            listado = self.client.get("/panel_usuario/tienda/categorias/")
            self.assertContains(listado, "icono-categoria-imagen")
            self.assertContains(listado, categoria.imagen_icono.url)

    def test_el_formulario_ofrece_icono_o_imagen(self):
        respuesta = self.client.get("/panel_usuario/tienda/categorias/nueva/")
        self.assertContains(respuesta, 'name="icono"')
        self.assertContains(respuesta, 'name="imagen_icono"')

    def test_el_selector_incluye_iconos_para_las_categorias_comunes(self):
        from tienda.iconos import ICONOS_CATEGORIA

        claves = {clave for clave, _ in ICONOS_CATEGORIA}
        for clave in (
            "calzado",
            "software",
            "herramientas",
            "perifericos",
            "computadoras",
            "electronica",
            "muebles",
            "automotriz",
        ):
            self.assertIn(clave, claves)

    def test_el_selector_de_iconos_tiene_buscador(self):
        respuesta = self.client.get("/panel_usuario/tienda/categorias/nueva/")
        self.assertContains(respuesta, "data-icono-buscar")
        self.assertContains(respuesta, "Buscar icono")
        self.assertContains(respuesta, "data-icono-sin-resultados")

    def test_todos_los_iconos_salen_en_el_selector_con_su_vista_previa(self):
        from tienda.iconos import ICONOS_CATEGORIA

        respuesta = self.client.get("/panel_usuario/tienda/categorias/nueva/")
        for clave, _ in ICONOS_CATEGORIA:
            self.assertContains(respuesta, f'data-icono="{clave}"')
        self.assertContains(respuesta, 'data-icono-preview-caja')
        self.assertContains(respuesta, 'class="icono-selector"')

    def test_la_opcion_del_menu_es_de_la_plataforma(self):
        from personalize_options.models import Opcion

        opcion = Opcion.objects.get(clave="categorias_tienda")
        self.assertEqual(opcion.grupo, "Sistema")
        self.assertEqual(opcion.url, "/panel_usuario/tienda/categorias/")

    def test_un_vendedor_no_puede_entrar_a_categorias_globales(self):
        User.objects.create_user("vendedor", password="clave")
        self.client.force_login(User.objects.get(username="vendedor"))
        self.assertEqual(
            self.client.get("/panel_usuario/tienda/categorias/").status_code, 403
        )
        self.assertEqual(
            self.client.get("/panel_usuario/tienda/categorias/nueva/").status_code, 403
        )


class PruebasDeCategoriasGlobales(TestCase):
    """Una sola categoría sirve a todas las tiendas, sin perder su enlace."""

    def setUp(self):
        from multitienda.models import Tienda

        Tienda.objects.all().delete()
        self.tienda = Tienda.objects.create(nombre="Compuventas", slug="compuventas")
        self.otra = Tienda.objects.create(nombre="Otra", slug="otra")
        self.categoria = Categoria.objects.create(nombre="Periféricos", slug="perifericos")
        self.de_aqui = crear_en_tienda(
            codigo="P-001", descripcion="Mouse de aquí", tienda=self.tienda,
            publicado=True, categoria=self.categoria, precio_web=Decimal("10.00"),
        )
        self.de_otra = crear_en_tienda(
            codigo="P-002", descripcion="Mouse de otra", tienda=self.otra,
            publicado=True, categoria=self.categoria, precio_web=Decimal("20.00"),
        )

    def test_cada_tienda_filtra_sus_productos_con_la_misma_categoria(self):
        aqui = self.client.get(f"/{self.tienda.slug}/c/{self.categoria.slug}/")
        otra = self.client.get(f"/{self.otra.slug}/c/{self.categoria.slug}/")

        self.assertEqual(aqui.status_code, 200)
        self.assertEqual(otra.status_code, 200)
        self.assertContains(aqui, "Mouse de aquí")
        self.assertNotContains(aqui, "Mouse de otra")
        self.assertContains(otra, "Mouse de otra")
        self.assertNotContains(otra, "Mouse de aquí")

    def test_el_menu_de_cada_tienda_apunta_a_su_enlace_con_la_categoria_global(self):
        pagina = self.client.get(f"/{self.tienda.slug}/")
        self.assertContains(pagina, f"/{self.tienda.slug}/c/{self.categoria.slug}/")

    def test_la_categoria_muestra_su_icono_en_la_vitrina_y_en_el_menu_movil(self):
        self.categoria.icono = "tecnologia"
        self.categoria.save(update_fields=["icono"])
        pagina = self.client.get(f"/{self.tienda.slug}/")
        self.assertContains(pagina, 'data-icono="tecnologia"')
        self.assertContains(pagina, "menu-movil-categoria")

    def test_una_categoria_sin_icono_usa_el_sugerido_por_su_nombre(self):
        calzado = Categoria.objects.create(nombre="Calzado")
        crear_en_tienda(
            codigo="P-009", descripcion="Zapatilla deportiva",
            tienda=self.tienda, publicado=True, categoria=calzado,
            precio_web=Decimal("35.00"),
        )
        pagina = self.client.get(f"/{self.tienda.slug}/")
        self.assertContains(pagina, 'data-icono="calzado"')

    def test_la_tienda_solo_muestra_categorias_con_sus_productos(self):
        vacia = Categoria.objects.create(nombre="Herramientas")
        ropa = Categoria.objects.create(nombre="Ropa")
        dama = Categoria.objects.create(nombre="Ropa para dama", padre=ropa)
        crear_en_tienda(
            codigo="P-010", descripcion="Blusa de dama", tienda=self.tienda,
            publicado=True, categoria=dama, precio_web=Decimal("18.00"),
        )
        pagina = self.client.get(f"/{self.tienda.slug}/productos/")
        self.assertContains(pagina, self.categoria.nombre)
        self.assertContains(pagina, "Ropa para dama")
        self.assertNotContains(pagina, vacia.nombre)

    def test_la_imagen_del_icono_tiene_prioridad_en_la_vitrina(self):
        from io import BytesIO

        from PIL import Image

        carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, carpeta, True)
        salida = BytesIO()
        Image.new("RGB", (64, 64), (20, 120, 220)).save(salida, format="PNG")
        self.categoria.icono = "tecnologia"
        self.categoria.imagen_icono = SimpleUploadedFile(
            "icono.png", salida.getvalue(), content_type="image/png"
        )
        self.categoria.save()
        with override_settings(MEDIA_ROOT=carpeta):
            pagina = self.client.get(f"/{self.tienda.slug}/")
            self.assertContains(pagina, "icono-categoria-imagen")
            self.assertContains(pagina, self.categoria.imagen_icono.url)


class PruebasDelListado(TestCase):
    """El buscador, los filtros y el orden de los listados."""

    def setUp(self):
        self.categoria = Categoria.objects.create(nombre="Todo")
        self.barato = crear_en_tienda(
            codigo="P-001", descripcion="Mouse barato", publicado=True,
            categoria=self.categoria, precio_unitario=Decimal("10.00"),
        )
        self.caro = crear_en_tienda(
            codigo="P-002", descripcion="Teclado caro", publicado=True,
            categoria=self.categoria, precio_unitario=Decimal("50.00"),
        )
        self.en_oferta = crear_en_tienda(
            codigo="P-003", descripcion="Producto con descuento", publicado=True,
            categoria=self.categoria, precio_unitario=Decimal("20.00"),
            precio_oferta=Decimal("15.00"),
        )

    def _categoria(self, **filtros):
        return self.client.get("/c/todo/", filtros)

    def test_la_busqueda_encuentra_por_nombre(self):
        respuesta = self.client.get("/buscar/", {"q": "mouse"})
        self.assertContains(respuesta, "Mouse barato")
        self.assertNotContains(respuesta, "Teclado caro")

    def test_el_orden_por_precio(self):
        menor = self._categoria(orden="menor")
        mayor = self._categoria(orden="mayor")
        self.assertEqual(
            [p.nombre for p in menor.context["productos"]],
            ["Mouse barato", "Producto con descuento", "Teclado caro"],
        )
        self.assertEqual(
            [p.nombre for p in mayor.context["productos"]],
            ["Teclado caro", "Producto con descuento", "Mouse barato"],
        )

    def test_el_filtro_de_precio_se_aplica_al_precio_con_iva(self):
        respuesta = self._categoria(min="15")
        self.assertCountEqual(
            [p.nombre for p in respuesta.context["productos"]],
            ["Producto con descuento", "Teclado caro"],
        )

    def test_el_filtro_de_oferta(self):
        respuesta = self._categoria(oferta="1")
        self.assertEqual(
            [p.nombre for p in respuesta.context["productos"]],
            ["Producto con descuento"],
        )

    def test_el_filtro_de_stock(self):
        Existencia.objects.create(producto=self.caro, cantidad=Decimal("0"))
        respuesta = self._categoria(stock="1")
        self.assertNotIn("Teclado caro", [p.nombre for p in respuesta.context["productos"]])

    def test_las_ofertas_son_las_que_estan_vigentes(self):
        respuesta = self.client.get("/ofertas/")
        nombres = [p.nombre for p in respuesta.context["productos"]]
        self.assertIn("Producto con descuento", nombres)
        self.assertNotIn("Mouse barato", nombres)

    def test_comprar_ahora_lleva_derecho_al_pedido(self):
        respuesta = self.client.post(
            "/carrito/agregar/",
            {"producto": self.barato.pk, "cantidad": "1", "comprar": "1"},
        )
        self.assertRedirects(respuesta, "/confirmar/")


class PruebasDeExplorarTodasLasTiendas(TestCase):
    """Buscar y explorar como en un mercado: se ven todas las tiendas activas."""

    def setUp(self):
        from multitienda.models import Tienda

        Tienda.objects.all().delete()
        self.principal = Tienda.objects.create(nombre="ORVIQUE", slug="orvique")
        self.otra = Tienda.objects.create(nombre="CRISTHIAN JR", slug="cristhian-jr")
        self.inactiva = Tienda.objects.create(
            nombre="Cerrada", slug="cerrada", activa=False
        )
        self.de_principal = crear_en_tienda(
            codigo="P-001",
            descripcion="Mouse inalámbrico",
            tienda=self.principal,
            publicado=True,
            precio_web=Decimal("10.00"),
        )
        self.de_otra = crear_en_tienda(
            codigo="P-002",
            descripcion="Mouse gamer",
            tienda=self.otra,
            publicado=True,
            precio_web=Decimal("20.00"),
        )
        self.oculto = crear_en_tienda(
            codigo="P-003",
            descripcion="Mouse oculto",
            tienda=self.otra,
            publicado=False,
            precio_web=Decimal("30.00"),
        )
        self.de_inactiva = crear_en_tienda(
            codigo="P-004",
            descripcion="Mouse de tienda cerrada",
            tienda=self.inactiva,
            publicado=True,
            precio_web=Decimal("40.00"),
        )
        self.categoria = Categoria.objects.create(nombre="Periféricos")

    def test_desde_una_tienda_se_encuentran_productos_de_todas(self):
        respuesta = self.client.get("/cristhian-jr/buscar/", {"q": "mouse"})

        self.assertEqual(respuesta.status_code, 200)
        self.assertCountEqual(
            [producto.nombre for producto in respuesta.context["productos"]],
            ["Mouse inalámbrico", "Mouse gamer"],
        )
        self.assertEqual(respuesta.context["alcance"], "todas")
        self.assertContains(respuesta, f"/{self.otra.slug}/p/{self.de_otra.slug}/")
        self.assertContains(respuesta, f"/{self.principal.slug}/")
        self.assertNotContains(respuesta, "Mouse oculto")
        self.assertNotContains(respuesta, "Mouse de tienda cerrada")

    def test_los_enlaces_de_tienda_en_la_busqueda_la_acotan_a_esa_tienda(self):
        respuesta = self.client.get("/buscar/", {"q": "mouse"})

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(
            respuesta, f"/{self.principal.slug}/buscar/?q=mouse&amp;alcance=tienda"
        )
        self.assertContains(
            respuesta, f"/{self.otra.slug}/buscar/?q=mouse&amp;alcance=tienda"
        )
        self.assertNotContains(respuesta, "Solo en ORVIQUE")

    def test_la_busqueda_de_una_tienda_solo_muestra_esa_tienda(self):
        respuesta = self.client.get(
            "/cristhian-jr/buscar/", {"q": "mouse", "alcance": "tienda"}
        )

        self.assertContains(respuesta, "Solo en CRISTHIAN JR")
        self.assertNotContains(respuesta, "Solo en ORVIQUE")
        self.assertContains(respuesta, "/buscar/?q=mouse")
        self.assertEqual(
            [producto.nombre for producto in respuesta.context["productos"]],
            ["Mouse gamer"],
        )

    def test_la_pestana_de_la_tienda_acota_la_busqueda_a_su_catalogo(self):
        respuesta = self.client.get(
            "/cristhian-jr/buscar/", {"q": "mouse", "alcance": "tienda"}
        )

        self.assertEqual(
            [producto.nombre for producto in respuesta.context["productos"]],
            ["Mouse gamer"],
        )
        self.assertEqual(respuesta.context["alcance"], "tienda")
        self.assertEqual(respuesta.context["nombre_tienda"], "CRISTHIAN JR")

    def test_buscar_dentro_de_una_tienda_encuentra_lo_de_otra(self):
        respuesta = self.client.get("/cristhian-jr/buscar/", {"q": "inalámbrico"})

        self.assertEqual(
            [producto.nombre for producto in respuesta.context["productos"]],
            ["Mouse inalámbrico"],
        )
        self.assertContains(respuesta, f"/{self.principal.slug}/")

    def test_explorar_muestra_solo_tiendas_activas_y_con_marca_factiz(self):
        respuesta = self.client.get("/cristhian-jr/explorar/")

        self.assertEqual(respuesta.status_code, 200)
        self.assertCountEqual(
            [producto.nombre for producto in respuesta.context["productos"]],
            ["Mouse inalámbrico", "Mouse gamer"],
        )
        self.assertNotContains(respuesta, "Mouse de tienda cerrada")
        self.assertTrue(respuesta.context["mercado"])
        self.assertEqual(respuesta.context["nombre_tienda"], "Factiz")
        self.assertEqual(respuesta.context["logo_empresa"], "")
        self.assertEqual(respuesta.context["categorias_del_menu"], [])
        self.assertCountEqual(
            [tienda.slug for tienda in respuesta.context["tiendas_publicas"]],
            ["cristhian-jr", "orvique"],
        )

    def test_la_busqueda_en_todas_las_tiendas_usa_la_marca_factiz(self):
        respuesta = self.client.get("/cristhian-jr/buscar/", {"q": "mouse"})

        self.assertEqual(respuesta.context["nombre_tienda"], "Factiz")
        self.assertEqual(respuesta.context["logo_empresa"], "")
        self.assertEqual(respuesta.context["categorias_del_menu"], [])
        self.assertContains(respuesta, "Todas las tiendas")
        self.assertContains(respuesta, "Solo en CRISTHIAN JR")

    def test_explorar_en_la_raiz_tambien_es_del_mercado(self):
        respuesta = self.client.get("/explorar/")

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context["nombre_tienda"], "Factiz")
        self.assertEqual(respuesta.context["logo_empresa"], "")

    def test_la_raiz_es_el_mercado_y_el_logo_lleva_a_ella(self):
        respuesta = self.client.get("/")

        self.assertEqual(respuesta.status_code, 200)
        self.assertTrue(respuesta.context["mercado"])
        self.assertEqual(respuesta.context["nombre_tienda"], "Factiz")
        self.assertEqual(respuesta.context["logo_empresa"], "")
        self.assertContains(respuesta, 'class="marca" href="/"')
        for url in ("/orvique/", "/cristhian-jr/explorar/"):
            self.assertContains(self.client.get(url), 'class="marca" href="/"')

    def test_las_pantallas_de_la_raiz_sin_sesion_usan_la_marca_del_mercado(self):
        for url in (
            "/cuenta/entrar/",
            "/cuenta/registro/",
            "/carrito/",
            "/seguimiento/",
            "/ofertas/",
            "/productos/",
        ):
            with self.subTest(url=url):
                respuesta = self.client.get(url)
                self.assertEqual(respuesta.status_code, 200)
                self.assertTrue(respuesta.context["mercado"])
                self.assertEqual(respuesta.context["nombre_tienda"], "Factiz")
                self.assertEqual(respuesta.context["logo_empresa"], "")

    def test_la_misma_pantalla_con_prefijo_usa_la_marca_de_la_tienda(self):
        respuesta = self.client.get(f"/{self.otra.slug}/cuenta/entrar/")

        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(respuesta.context["mercado"])
        self.assertEqual(respuesta.context["nombre_tienda"], self.otra.nombre)

    def test_el_catalogo_y_la_categoria_de_la_raiz_reunen_las_tiendas_activas(self):
        ProductoTienda.objects.filter(
            pk__in=[self.de_principal.pk, self.de_otra.pk]
        ).update(categoria=self.categoria)
        for url in ("/productos/", f"/c/{self.categoria.slug}/"):
            with self.subTest(url=url):
                respuesta = self.client.get(url)
                self.assertCountEqual(
                    [producto.nombre for producto in respuesta.context["productos"]],
                    ["Mouse inalámbrico", "Mouse gamer"],
                )
                self.assertNotContains(respuesta, "Mouse de tienda cerrada")

    def test_el_catalogo_del_vendedor_muestra_solo_sus_productos(self):
        respuesta = self.client.get(f"/{self.otra.slug}/productos/")

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(
            [producto.nombre for producto in respuesta.context["productos"]],
            ["Mouse gamer"],
        )
        self.assertContains(respuesta, self.otra.nombre)
        self.assertContains(respuesta, "Perfil de la tienda")
        self.assertNotContains(respuesta, "Mouse inalámbrico")

    def test_el_catalogo_del_vendedor_no_muestra_tiendas_cerradas(self):
        respuesta = self.client.get(f"/{self.inactiva.slug}/productos/")

        self.assertEqual(respuesta.status_code, 404)

    def test_la_ficha_tiene_pestanas_y_selector_de_cantidad(self):
        respuesta = self.client.get(f"/{self.principal.slug}/p/{self.de_principal.slug}/")

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'data-ficha-tab="panel-detalles"')
        self.assertContains(respuesta, 'data-ficha-tab="panel-informacion"')
        self.assertContains(respuesta, 'data-ficha-tab="panel-opiniones"')
        self.assertContains(respuesta, "data-cantidad-sumar")


class PruebasDelChat(TestCase):
    """El chat entre el comprador y la tienda."""

    def setUp(self):
        from multitienda.models import Tienda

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
        from multitienda.models import MiembroTienda

        MiembroTienda.objects.create(
            tienda=self.tienda,
            usuario=self.vendedor,
            rol=MiembroTienda.Rol.ADMINISTRADOR,
        )
        self.producto = crear_en_tienda(
            codigo="P-100", descripcion="Mouse", tienda=self.tienda,
            publicado=True, precio_web=Decimal("10.00"),
        )

    def test_sin_sesion_el_chat_pide_entrar(self):
        respuesta = self.client.get("/compuventas/mensajes/")
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn("/compuventas/cuenta/entrar/", respuesta["Location"])

    def test_los_avisos_de_la_tienda_se_muestran_en_un_modal(self):
        self.client.force_login(self.cliente)
        respuesta = self.client.post("/compuventas/cuenta/salir/", follow=True)
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "data-mensajes-sistema")
        self.assertContains(respuesta, 'data-aviso="info"')
        self.assertContains(respuesta, "vendor/sweetalert2/sweetalert2.all.min.js")
        self.assertContains(respuesta, "js/notificaciones.js")
        self.assertContains(respuesta, "Su sesión se cerró. ¡Vuelva pronto!")
        self.assertNotContains(respuesta, 'class="aviso info"')
        self.assertNotContains(respuesta, "mensajes-sistema-caja")

    def test_el_comprador_escribe_y_el_vendedor_le_responde(self):
        from .models import Conversacion, Mensaje

        self.client.force_login(self.cliente)
        respuesta = self.client.post(
            "/compuventas/mensajes/",
            {"texto": "Hola, ¿lo tienen en negro?"},
        )
        self.assertRedirects(respuesta, "/compuventas/mensajes/")
        conversacion = Conversacion.objects.get(tienda=self.tienda, usuario=self.cliente)
        mensaje = conversacion.mensajes.get()
        self.assertFalse(mensaje.es_vendedor)
        self.assertEqual(mensaje.nombre, "Ana Pérez")
        self.assertFalse(mensaje.leido_por_vendedor)

        self.client.force_login(self.vendedor)
        bandeja = self.client.get("/panel_usuario/tienda/mensajes/")
        self.assertEqual(bandeja.status_code, 200)
        self.assertContains(bandeja, "Ana Pérez")
        self.assertContains(bandeja, "Hola, ¿lo tienen en negro?")

        hilo = self.client.get(f"/panel_usuario/tienda/mensajes/{conversacion.pk}/")
        self.assertEqual(hilo.status_code, 200)
        self.assertContains(hilo, "Hola, ¿lo tienen en negro?")
        self.assertContains(hilo, "chat-sidebar")
        self.assertContains(hilo, 'data-chat-socket="/ws/chat/')
        mensaje.refresh_from_db()
        self.assertTrue(mensaje.leido_por_vendedor)

        respuesta = self.client.post(
            f"/panel_usuario/tienda/mensajes/{conversacion.pk}/",
            {"texto": "Sí, lo tenemos en negro."},
        )
        self.assertRedirects(
            respuesta, f"/panel_usuario/tienda/mensajes/{conversacion.pk}/"
        )
        del_vendedor = Mensaje.objects.get(es_vendedor=True)
        self.assertEqual(del_vendedor.texto, "Sí, lo tenemos en negro.")
        self.assertEqual(del_vendedor.nombre, "Luis Vendedor")

        self.client.force_login(self.cliente)
        pagina = self.client.get("/compuventas/mensajes/")
        self.assertContains(pagina, "Sí, lo tenemos en negro.")
        self.assertContains(pagina, "chat-sidebar")
        self.assertContains(pagina, 'data-chat-socket="/ws/chat/')
        del_vendedor.refresh_from_db()
        self.assertTrue(del_vendedor.leido_por_cliente)

    def test_el_vendedor_solo_ve_las_conversaciones_de_su_tienda(self):
        from .models import Conversacion

        ajena = Conversacion.objects.create(
            tienda=self.otra, usuario=self.cliente, nombre="Ana Pérez",
            email="ana@example.com",
        )
        self.client.force_login(self.vendedor)
        lista = self.client.get("/panel_usuario/tienda/mensajes/")
        self.assertNotContains(lista, self.otra.nombre)
        self.assertEqual(
            self.client.get(
                f"/panel_usuario/tienda/mensajes/{ajena.pk}/"
            ).status_code,
            404,
        )

    def test_la_bandeja_del_comprador_lista_sus_conversaciones(self):
        from .models import Conversacion

        Conversacion.objects.create(
            tienda=self.tienda, usuario=self.cliente, nombre="Ana Pérez",
            email="ana@example.com",
        )
        self.client.force_login(self.cliente)
        respuesta = self.client.get("/mensajes/")
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Compuventas")
        self.assertContains(respuesta, "Mis mensajes")

    def test_el_mensaje_del_producto_solo_se_precarga_en_el_primer_mensaje(self):
        from .models import Conversacion, Mensaje

        conversacion = Conversacion.objects.create(
            tienda=self.tienda, usuario=self.cliente, nombre="Ana Pérez",
            email="ana@example.com",
        )
        Mensaje.objects.create(
            conversacion=conversacion, autor=self.cliente, nombre="Ana Pérez",
            texto="Primer mensaje", es_vendedor=False, leido_por_cliente=True,
        )
        self.client.force_login(self.cliente)
        respuesta = self.client.get(
            f"/compuventas/mensajes/?producto={self.producto.pk}"
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.context["texto_inicial"], "")
        self.assertNotContains(respuesta, "Hola, quiero información del producto:")

    def test_el_chat_desde_el_producto_trae_el_mismo_mensaje_que_whatsapp(self):
        self.tienda.whatsapp = "+593 999 999 999"
        self.tienda.save(update_fields=["whatsapp"])
        self.client.force_login(self.cliente)
        respuesta = self.client.get(
            f"/compuventas/mensajes/?producto={self.producto.pk}"
        )

        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Hola, quiero información del producto:")
        self.assertContains(respuesta, self.producto.nombre)
        self.assertContains(
            respuesta,
            f"http://testserver/compuventas/p/{self.producto.slug}/",
        )

    def test_los_mensajes_nuevos_llegan_al_comprador_sin_recargar(self):
        from .models import Conversacion, Mensaje

        conversacion = Conversacion.objects.create(
            tienda=self.tienda, usuario=self.cliente, nombre="Ana Pérez",
            email="ana@example.com",
        )
        primero = Mensaje.objects.create(
            conversacion=conversacion, autor=self.cliente, nombre="Ana Pérez",
            texto="Hola", es_vendedor=False, leido_por_cliente=True,
        )
        self.client.force_login(self.cliente)
        respuesta = self.client.get(
            f"/mensajes/{conversacion.pk}/nuevos/?desde={primero.pk}",
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["mensajes"], [])

        self.client.force_login(self.vendedor)
        respuesta = self.client.post(
            f"/panel_usuario/tienda/mensajes/{conversacion.pk}/",
            {"texto": "Sí, está disponible."},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertTrue(datos["ok"])
        self.assertGreater(datos["mensaje"]["id"], primero.pk)
        self.assertIn("Sí, está disponible.", datos["mensaje"]["html"])
        self.assertTrue(datos["mensaje"]["es_vendedor"])

        self.client.force_login(self.cliente)
        respuesta = self.client.get(
            f"/mensajes/{conversacion.pk}/nuevos/?desde={primero.pk}",
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        datos = respuesta.json()
        self.assertEqual(len(datos["mensajes"]), 1)
        self.assertIn("Sí, está disponible.", datos["mensajes"][0]["html"])
        self.assertEqual(datos["total_sin_leer"], 0)
        self.assertTrue(
            Mensaje.objects.get(es_vendedor=True).leido_por_cliente
        )

    def test_el_comprador_envia_por_ajax_y_el_vendedor_recibe_el_aviso(self):
        from .models import Conversacion, Mensaje

        self.client.force_login(self.cliente)
        respuesta = self.client.post(
            "/compuventas/mensajes/",
            {"texto": "¿Tienen factura?"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertTrue(datos["ok"])
        self.assertIn("¿Tienen factura?", datos["mensaje"]["html"])
        self.assertTrue(datos["url_nuevos"].endswith("/nuevos/"))
        conversacion = Conversacion.objects.get(tienda=self.tienda, usuario=self.cliente)
        self.assertEqual(conversacion.mensajes.count(), 1)
        mensaje = conversacion.mensajes.get()
        self.assertEqual(mensaje.texto, "¿Tienen factura?")

        self.client.force_login(self.vendedor)
        aviso = self.client.get(
            "/panel_usuario/tienda/mensajes/pendientes/",
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(aviso.status_code, 200)
        datos = aviso.json()
        self.assertEqual(datos["total"], 1)
        self.assertEqual(datos["conversacion"], conversacion.pk)
        self.assertIn("¿Tienen factura?", datos["texto"])
        self.assertIn(f"/mensajes/{conversacion.pk}/", datos["url"])

        nuevos = self.client.get(
            f"/panel_usuario/tienda/mensajes/{conversacion.pk}/nuevos/?desde=0",
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(nuevos.status_code, 200)
        self.assertEqual(len(nuevos.json()["mensajes"]), 1)
        self.assertTrue(Mensaje.objects.get(pk=mensaje.pk).leido_por_vendedor)

        panel = self.client.get("/panel_usuario/tienda/mensajes/")
        self.assertContains(panel, "data-mensajes-pendientes-url")
        self.assertContains(panel, "data-mensajes-tienda-sin-leer")
        self.assertContains(panel, "/static/js/chat.js")

    def test_el_comprador_ve_el_aviso_en_la_cabecera(self):
        from .models import Conversacion, Mensaje

        conversacion = Conversacion.objects.create(
            tienda=self.tienda, usuario=self.cliente, nombre="Ana Pérez",
            email="ana@example.com",
        )
        Mensaje.objects.create(
            conversacion=conversacion, autor=self.vendedor, nombre="Luis Vendedor",
            texto="Le respondo", es_vendedor=True, leido_por_cliente=False,
        )
        self.client.force_login(self.cliente)
        aviso = self.client.get("/mensajes/pendientes/")
        self.assertEqual(aviso.status_code, 200)
        datos = aviso.json()
        self.assertEqual(datos["total"], 1)
        self.assertEqual(datos["titulo"], "Compuventas")
        self.assertIn("Le respondo", datos["texto"])
        pagina = self.client.get("/mensajes/")
        self.assertContains(pagina, "data-mensajes-sin-leer")
        self.assertContains(pagina, "data-mensajes-pendientes-url")

    def test_los_avisos_del_chat_son_solo_del_dueno(self):
        from .models import Conversacion

        conversacion = Conversacion.objects.create(
            tienda=self.tienda, usuario=self.cliente, nombre="Ana Pérez",
            email="ana@example.com",
        )
        otro = User.objects.create_user(
            "beto", email="beto@example.com", password="Clave-Segura-2026!"
        )
        self.client.force_login(otro)
        self.assertEqual(
            self.client.get(f"/mensajes/{conversacion.pk}/nuevos/").status_code, 404
        )
        self.assertEqual(
            self.client.get("/mensajes/pendientes/").json()["total"], 0
        )

    def test_el_vendedor_solo_recibe_avisos_de_su_tienda(self):
        from .models import Conversacion, Mensaje

        conversacion = Conversacion.objects.create(
            tienda=self.otra, usuario=self.cliente, nombre="Ana Pérez",
            email="ana@example.com",
        )
        Mensaje.objects.create(
            conversacion=conversacion, autor=self.cliente, nombre="Ana Pérez",
            texto="Mensaje para otra tienda", es_vendedor=False,
        )
        self.client.force_login(self.vendedor)
        self.assertEqual(
            self.client.get(
                "/panel_usuario/tienda/mensajes/pendientes/"
            ).json()["total"],
            0,
        )
        self.assertEqual(
            self.client.get(
                f"/panel_usuario/tienda/mensajes/{conversacion.pk}/nuevos/"
            ).status_code,
            404,
        )

    def test_el_chat_desde_el_pedido_abre_la_conversacion(self):
        from .models import Conversacion
        from tienda.models import Pedido

        pedido = Pedido.objects.create(
            tienda=self.tienda, usuario=self.cliente, nombre="Ana Pérez",
            email="ana@example.com", total=Decimal("10.00"),
        )
        self.client.force_login(self.cliente)
        respuesta = self.client.get(f"/compuventas/mensajes/?pedido={pedido.pk}")
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, pedido.numero)
        self.assertContains(respuesta, "Consulta sobre el pedido")
        self.assertEqual(Conversacion.objects.count(), 0)


class PruebasDelTextoEnriquecido(TestCase):
    """La descripción larga: lo del editor visual, ya limpio, en la ficha."""

    def test_el_markdown_se_convierte(self):
        from .texto import markdown_a_html

        html = markdown_a_html("**Oferta** y *nuevo*")
        self.assertIn("<strong>Oferta</strong>", html)
        self.assertIn("<em>nuevo</em>", html)

    def test_las_tablas_salen(self):
        from .texto import markdown_a_html

        html = markdown_a_html("| Talla | Precio |\n| --- | --- |\n| M | 10 |")
        self.assertIn("<table>", html)
        self.assertIn("<th>Talla</th>", html)

    def test_una_tabla_de_una_columna_se_lee_como_lista(self):
        """Pegada de una ficha, la tabla llega con una columna y Markdown no la
        reconoce: antes el comprador leía las barras."""
        from .texto import markdown_a_html

        html = markdown_a_html("| Directa |\n| --- |\n| 300 ppm |")
        self.assertIn("<ul>", html)
        self.assertIn("<li>Directa</li>", html)
        self.assertNotIn("|", html)

    def test_lo_que_no_es_texto_se_quita(self):
        from .texto import markdown_a_html

        html = markdown_a_html('Hola <script>alert("x")</script> **mundo**')
        self.assertNotIn("<script", html)
        self.assertNotIn("alert", html)
        self.assertIn("<strong>mundo</strong>", html)

    def test_los_estilos_y_los_guiones_se_van(self):
        from .texto import markdown_a_html

        html = markdown_a_html('<p style="color:red" onclick="malo()">Texto</p>')
        self.assertNotIn("style=", html)
        self.assertNotIn("onclick", html)

    def test_un_enlace_de_javascript_no_pasa(self):
        from .texto import markdown_a_html

        html = markdown_a_html("[pulse](javascript:alert(1))")
        self.assertNotIn("javascript:", html)

    def test_el_texto_vacio_no_arma_nada(self):
        from .texto import markdown_a_html

        self.assertEqual(markdown_a_html(""), "")
        self.assertEqual(markdown_a_html("   "), "")

    def test_la_alineacion_del_editor_se_conserva_saneada(self):
        from .texto import a_html

        html = a_html('<p style="text-align: justify; background: url(javascript:alert(1)); color: red">Texto</p>')
        self.assertIn("text-align: justify", html)
        self.assertNotIn("background", html)
        self.assertNotIn("color", html)
        self.assertNotIn("javascript", html)

    def test_la_ficha_muestra_el_texto_justificado(self):
        producto = crear_en_tienda(
            publicado=True,
            precio_web=Decimal("10.00"),
            descripcion_larga='<p style="text-align: justify">Texto <b>justificado</b></p>',
        )
        respuesta = self.client.get(f"/p/{producto.slug}/")
        self.assertContains(respuesta, 'style="text-align: justify;"')

    def test_el_html_del_editor_se_respeta(self):
        from .texto import a_html

        html = a_html("<h2>Medidas</h2><p>Ancho <strong>40 cm</strong></p>")
        self.assertIn("<h2>Medidas</h2>", html)
        self.assertIn("<strong>40 cm</strong>", html)

    def test_un_parrafo_vacio_no_deja_hueco(self):
        """El editor deja un párrafo suelto al pulsar Enter de más."""
        from .texto import a_html

        self.assertEqual(a_html("<p>Hola</p><p><br></p>"), "<p>Hola</p>")
        self.assertEqual(a_html("<p><br></p>"), "")

    def test_las_celdas_unidas_se_conservan(self):
        """El editor deja unir celdas; la ficha tiene que respetarlo."""
        from .texto import a_html

        html = a_html('<table><tr><td colspan="2" rowspan="3">A</td></tr></table>')

        self.assertIn('colspan="2"', html)
        self.assertIn('rowspan="3"', html)

    def test_el_ancho_de_una_columna_se_conserva(self):
        """El editor deja estirar las columnas; la ficha tiene que respetarlo."""
        from .texto import a_html

        html = a_html('<table><tr><td width="30%">A</td><td width="70%">B</td></tr></table>')

        self.assertIn('width="30%"', html)
        self.assertIn('width="70%"', html)

    def test_un_ancho_imposible_se_queda_fuera(self):
        from .texto import a_html

        self.assertNotIn("width", a_html('<table><tr><td width="300%">A</td></tr></table>'))
        self.assertNotIn(
            "width", a_html('<table><tr><td width="javascript:x">A</td></tr></table>')
        )

    def test_una_union_absurda_se_queda_fuera(self):
        from .texto import a_html

        self.assertNotIn("colspan", a_html('<table><tr><td colspan="9999">A</td></tr></table>'))
        self.assertNotIn("colspan", a_html('<table><tr><td colspan="dos">A</td></tr></table>'))

    def test_una_tabla_sola_no_esta_vacia(self):
        from .texto import a_html

        html = a_html("<table><tbody><tr><td>1</td><td>2</td></tr></tbody></table><p><br></p>")
        self.assertIn("<table>", html)

    def test_el_producto_publica_la_descripcion_ya_formateada(self):
        producto = crear_en_tienda(
            publicado=True,
            descripcion_larga="## Materiales\n\n- Algodón\n- **Poliéster**",
        )
        self.assertIn("<h2>Materiales</h2>", producto.descripcion_html)
        self.assertIn("<li>Algodón</li>", producto.descripcion_html)

    def test_sin_descripcion_larga_no_hay_html(self):
        producto = crear_en_tienda(publicado=True)
        self.assertEqual(producto.descripcion_html, "")

    def test_la_ficha_enseña_la_descripcion_formateada(self):
        producto = crear_en_tienda(
            publicado=True,
            precio_web=Decimal("10.00"),
            descripcion_larga="| Talla | Precio |\n| --- | --- |\n| M | 10 |",
        )
        respuesta = self.client.get(f"/p/{producto.slug}/")
        self.assertContains(respuesta, "<table>")


class PruebasDeLasPreguntas(TestCase):
    """Lo que preguntan en la ficha y la respuesta del vendedor."""

    def setUp(self):
        self.producto = crear_en_tienda(
            publicado=True, precio_web=Decimal("10.00")
        )
        User.objects.create_user("quien-lleva-la-tienda", password="clave-de-prueba")
        self.gente = User.objects.get(username="quien-lleva-la-tienda")

    def test_sin_sesion_no_se_entra_a_la_pantalla(self):
        respuesta = self.client.get("/panel_usuario/tienda/preguntas/")
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn("/panel_usuario/entrar/", respuesta["Location"])

    def _cliente(self, nombre: str = "Ana Pérez", email: str = "ana@example.com") -> User:
        return User.objects.create_user(
            email.split("@")[0] or "comprador",
            email=email,
            password="Clave-Segura-2026!",
            first_name=nombre,
        )

    def test_un_comprador_con_sesion_deja_su_pregunta(self):
        cliente = self._cliente()
        self.client.force_login(cliente)
        respuesta = self.client.post(
            f"/p/{self.producto.slug}/preguntar/",
            {"texto": "¿Llega el lunes?"},
        )
        self.assertRedirects(respuesta, f"/p/{self.producto.slug}/")
        pregunta = Pregunta.objects.get()
        self.assertEqual(pregunta.usuario, cliente)
        self.assertEqual(pregunta.nombre, "Ana Pérez")
        self.assertEqual(pregunta.email, "ana@example.com")
        self.assertEqual(pregunta.producto, self.producto)
        self.assertFalse(pregunta.contestada)

    def test_sin_sesion_no_se_puede_preguntar(self):
        respuesta = self.client.post(
            f"/p/{self.producto.slug}/preguntar/",
            {"texto": "¿Llega el lunes?"},
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn("/cuenta/entrar/", respuesta["Location"])
        self.assertEqual(Pregunta.objects.count(), 0)

    def test_la_ficha_no_pide_nombre_ni_correo_para_preguntar_con_sesion(self):
        self.client.force_login(self._cliente())
        respuesta = self.client.get(f"/p/{self.producto.slug}/")
        self.assertContains(respuesta, "Preguntando como")
        self.assertContains(respuesta, 'name="texto"')
        self.assertNotContains(respuesta, "id_pregunta_nombre")
        self.assertNotContains(respuesta, "id_pregunta_email")

    def test_sin_sesion_la_ficha_invita_a_entrar_para_preguntar(self):
        respuesta = self.client.get(f"/p/{self.producto.slug}/")
        self.assertContains(respuesta, "para hacer una pregunta al vendedor")
        self.assertContains(respuesta, "/cuenta/entrar/")

    def test_la_pregunta_sin_responder_no_sale_en_la_ficha(self):
        Pregunta.objects.create(
            producto=self.producto, nombre="Ana", texto="¿Llega el lunes?"
        )
        respuesta = self.client.get(f"/p/{self.producto.slug}/")
        self.assertNotContains(respuesta, "¿Llega el lunes?")

    def test_la_respondida_sale_con_su_respuesta(self):
        Pregunta.objects.create(
            producto=self.producto, nombre="Ana", texto="¿Llega el lunes?",
            respuesta="Sí, llega.", publicada=True,
        )
        respuesta = self.client.get(f"/p/{self.producto.slug}/")
        self.assertContains(respuesta, "¿Llega el lunes?")
        self.assertContains(respuesta, "Sí, llega.")

    def test_la_oculta_no_sale_aunque_este_respondida(self):
        Pregunta.objects.create(
            producto=self.producto, nombre="Ana", texto="¿Llega el lunes?",
            respuesta="Sí, llega.", publicada=False,
        )
        respuesta = self.client.get(f"/p/{self.producto.slug}/")
        self.assertNotContains(respuesta, "¿Llega el lunes?")

    def test_el_robot_que_llena_la_trampa_no_pasa(self):
        self.client.post(
            f"/p/{self.producto.slug}/preguntar/",
            {"nombre": "Ana", "texto": "Compra ya", "trampa": "spam"},
        )
        self.assertEqual(Pregunta.objects.count(), 0)

    def test_el_comprador_puede_responder_a_la_respuesta_del_vendedor(self):
        from .models import RespuestaPregunta

        cliente = self._cliente()
        pregunta = Pregunta.objects.create(
            producto=self.producto, usuario=cliente, nombre="Ana Pérez",
            email="ana@example.com", texto="¿Llega el lunes?",
        )
        pregunta.responder("Sí, llega el lunes.", self.gente)
        self.client.force_login(cliente)
        respuesta = self.client.post(
            f"/p/{self.producto.slug}/pregunta/{pregunta.pk}/responder/",
            {"texto": "Gracias, lo pediré entonces."},
        )
        self.assertRedirects(respuesta, f"/p/{self.producto.slug}/")
        hilo = list(pregunta.respuestas.all())
        self.assertEqual(len(hilo), 2)
        self.assertTrue(hilo[0].es_vendedor)
        self.assertFalse(hilo[1].es_vendedor)
        self.assertEqual(hilo[1].usuario, cliente)
        self.assertEqual(hilo[1].texto, "Gracias, lo pediré entonces.")
        ficha = self.client.get(f"/p/{self.producto.slug}/")
        self.assertContains(ficha, "Sí, llega el lunes.")
        self.assertContains(ficha, "Gracias, lo pediré entonces.")
        self.assertContains(ficha, "Responder al vendedor")

    def test_solo_quien_pregunto_puede_responder_su_pregunta(self):
        from .models import RespuestaPregunta

        autor = self._cliente()
        otro = self._cliente("Luis Gómez", "luis@example.com")
        pregunta = Pregunta.objects.create(
            producto=self.producto, usuario=autor, nombre="Ana Pérez",
            email="ana@example.com", texto="¿Llega el lunes?",
        )
        pregunta.responder("Sí, llega.", self.gente)
        self.client.force_login(otro)
        respuesta = self.client.post(
            f"/p/{self.producto.slug}/pregunta/{pregunta.pk}/responder/",
            {"texto": "Me cuelo en la conversación"},
            follow=True,
        )
        self.assertContains(respuesta, "Solo quien hizo la pregunta puede responderla")
        self.assertEqual(
            RespuestaPregunta.objects.filter(pregunta=pregunta, es_vendedor=False).count(), 0
        )

    def test_sin_sesion_no_se_puede_responder_una_pregunta(self):
        from .models import RespuestaPregunta

        cliente = self._cliente()
        pregunta = Pregunta.objects.create(
            producto=self.producto, usuario=cliente, nombre="Ana Pérez",
            email="ana@example.com", texto="¿Llega el lunes?",
        )
        pregunta.responder("Sí, llega.", self.gente)
        respuesta = self.client.post(
            f"/p/{self.producto.slug}/pregunta/{pregunta.pk}/responder/",
            {"texto": "Respuesta sin sesión"},
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn("/cuenta/entrar/", respuesta["Location"])
        self.assertEqual(
            RespuestaPregunta.objects.filter(pregunta=pregunta, es_vendedor=False).count(), 0
        )

    def test_el_vendedor_puede_volver_a_responder_en_la_conversacion(self):
        from .models import RespuestaPregunta

        cliente = self._cliente()
        pregunta = Pregunta.objects.create(
            producto=self.producto, usuario=cliente, nombre="Ana Pérez",
            email="ana@example.com", texto="¿Llega el lunes?",
        )
        self.client.force_login(self.gente)
        self.client.post(
            f"/panel_usuario/tienda/preguntas/{pregunta.pk}/responder/",
            {"respuesta": "Sí, llega el lunes."},
        )
        self.client.post(
            f"/panel_usuario/tienda/preguntas/{pregunta.pk}/responder/",
            {"respuesta": "Le confirmamos el martes."},
        )
        self.assertEqual(
            RespuestaPregunta.objects.filter(pregunta=pregunta, es_vendedor=True).count(), 2
        )
        pagina = self.client.get(
            "/panel_usuario/tienda/preguntas/?estado=respondidas"
        ).content.decode()
        self.assertIn("Sí, llega el lunes.", pagina)
        self.assertIn("Le confirmamos el martes.", pagina)

    def test_el_comprador_ve_las_respuestas_en_su_panel_y_puede_contestar(self):
        from .models import RespuestaPregunta

        cliente = self._cliente()
        pregunta = Pregunta.objects.create(
            producto=self.producto, usuario=cliente, nombre="Ana Pérez",
            email="ana@example.com", texto="¿Llega el lunes?",
        )
        pregunta.responder("Sí, llega el lunes.", self.gente)
        self.client.force_login(cliente)
        cuenta = self.client.get("/cuenta/")
        self.assertContains(cuenta, "Mis preguntas")
        self.assertContains(cuenta, "¿Llega el lunes?")
        self.assertContains(cuenta, "Sí, llega el lunes.")
        self.assertContains(cuenta, "Responder al vendedor")

        respuesta = self.client.post(
            f"/p/{self.producto.slug}/pregunta/{pregunta.pk}/responder/",
            {"texto": "Perfecto, gracias.", "next": "/cuenta/"},
        )
        self.assertRedirects(respuesta, "/cuenta/")
        self.assertTrue(
            RespuestaPregunta.objects.filter(
                pregunta=pregunta, es_vendedor=False, texto="Perfecto, gracias."
            ).exists()
        )
        cuenta = self.client.get("/cuenta/")
        self.assertContains(cuenta, "Perfecto, gracias.")

    def test_las_preguntas_de_mi_cuenta_se_paginan_de_cinco_en_cinco(self):
        cliente = self._cliente()
        for numero in range(6):
            Pregunta.objects.create(
                producto=self.producto, usuario=cliente, nombre="Ana Pérez",
                email="ana@example.com", texto=f"Pregunta {numero}",
            )
        self.client.force_login(cliente)

        primera = self.client.get("/cuenta/")

        self.assertEqual(primera.context["total_preguntas"], 6)
        self.assertEqual(len(primera.context["preguntas"]), 5)
        self.assertContains(primera, "Pregunta 5")
        self.assertNotContains(primera, "Pregunta 0")
        self.assertContains(primera, "?preguntas_pagina=2#panel-preguntas")

        segunda = self.client.get("/cuenta/", {"preguntas_pagina": 2})

        self.assertContains(segunda, "Pregunta 0")
        self.assertNotContains(segunda, "Pregunta 5")
        self.assertEqual(len(segunda.context["preguntas"]), 1)

    def test_la_replica_del_comprador_vuelve_a_salir_en_el_panel_del_vendedor(self):
        cliente = self._cliente()
        pregunta = Pregunta.objects.create(
            producto=self.producto, usuario=cliente, nombre="Ana Pérez",
            email="ana@example.com", texto="¿Llega el lunes?",
        )
        pregunta.responder("Sí, llega el lunes.", self.gente)
        self.client.force_login(cliente)
        self.client.post(
            f"/p/{self.producto.slug}/pregunta/{pregunta.pk}/responder/",
            {"texto": "Perfecto, gracias.", "next": "/cuenta/"},
        )
        self.client.force_login(self.gente)
        panel = self.client.get("/panel_usuario/tienda/preguntas/")
        self.assertContains(panel, "¿Llega el lunes?")
        self.assertContains(panel, "Sí, llega el lunes.")
        self.assertContains(panel, "Perfecto, gracias.")
        self.assertContains(panel, "réplica pendiente")
        self.assertEqual(panel.context["sin_responder"], 1)

    def test_el_panel_no_muestra_preguntas_de_otros_compradores(self):
        cliente = self._cliente()
        otro = self._cliente("Luis Gómez", "luis@example.com")
        pregunta = Pregunta.objects.create(
            producto=self.producto, usuario=otro, nombre="Luis Gómez",
            email="luis@example.com", texto="¿Tiene garantía?",
        )
        pregunta.responder("Sí, tiene garantía.", self.gente)
        self.client.force_login(cliente)
        cuenta = self.client.get("/cuenta/")
        self.assertNotContains(cuenta, "¿Tiene garantía?")

    def test_el_vendedor_responde(self):
        pregunta = Pregunta.objects.create(
            producto=self.producto, nombre="Ana", texto="¿Llega el lunes?"
        )
        self.client.force_login(self.gente)
        respuesta = self.client.post(
            f"/panel_usuario/tienda/preguntas/{pregunta.pk}/responder/", {"respuesta": "Sí, el lunes."}
        )
        self.assertRedirects(respuesta, "/panel_usuario/tienda/preguntas/")
        pregunta.refresh_from_db()
        self.assertTrue(pregunta.contestada)
        self.assertEqual(pregunta.respondida_por, self.gente)
        self.assertIsNotNone(pregunta.respondida)

    def test_una_respuesta_vacia_no_borra_la_anterior(self):
        pregunta = Pregunta.objects.create(
            producto=self.producto, nombre="Ana", texto="¿Llega?",
            respuesta="Sí, llega.",
        )
        self.client.force_login(self.gente)
        self.client.post(f"/panel_usuario/tienda/preguntas/{pregunta.pk}/responder/", {"respuesta": "  "})
        pregunta.refresh_from_db()
        self.assertEqual(pregunta.respuesta, "Sí, llega.")

    def test_el_vendedor_oculta_y_vuelve_a_mostrar(self):
        pregunta = Pregunta.objects.create(
            producto=self.producto, nombre="Ana", texto="¿Llega?", respuesta="Sí"
        )
        self.client.force_login(self.gente)
        self.client.post(f"/panel_usuario/tienda/preguntas/{pregunta.pk}/publicar/")
        pregunta.refresh_from_db()
        self.assertFalse(pregunta.publicada)
        self.client.post(f"/panel_usuario/tienda/preguntas/{pregunta.pk}/publicar/")
        pregunta.refresh_from_db()
        self.assertTrue(pregunta.publicada)

    def test_la_pantalla_cuenta_las_que_faltan(self):
        Pregunta.objects.create(producto=self.producto, nombre="Ana", texto="Una")
        self.client.force_login(self.gente)
        respuesta = self.client.get("/panel_usuario/tienda/preguntas/")
        self.assertEqual(respuesta.context["sin_responder"], 1)

    def test_las_opciones_del_menu_tienen_su_orden(self):
        from personalize_options.models import Opcion

        preguntas = Opcion.objects.get(clave="preguntas_tienda")
        resenas = Opcion.objects.get(clave="resenas_tienda")
        self.assertEqual(preguntas.grupo, "Tienda")
        self.assertEqual(preguntas.url, "/panel_usuario/tienda/preguntas/")
        self.assertEqual(resenas.url, "/panel_usuario/tienda/resenas/")
        self.assertLess(Opcion.objects.get(clave="pedidos").orden, preguntas.orden)
        self.assertLess(preguntas.orden, resenas.orden)


class PruebasDeLasResenas(TestCase):
    """Las opiniones con estrellas: esperan aprobación y forman el promedio."""

    def setUp(self):
        self.producto = crear_en_tienda(
            publicado=True, precio_web=Decimal("10.00")
        )
        User.objects.create_user("quien-lleva-la-tienda", password="clave-de-prueba")
        self.gente = User.objects.get(username="quien-lleva-la-tienda")

    def _cliente(self, nombre: str = "Ana Pérez", email: str = "ana@example.com") -> User:
        usuario = User.objects.create_user(
            email.split("@")[0],
            email=email,
            password="Clave-Segura-2026!",
            first_name=nombre,
        )
        return usuario

    def _compra(self, cliente: User, producto: ProductoTienda = None):
        from .models import LineaPedido, Pedido

        pedido = Pedido.objects.create(
            nombre=cliente.get_full_name(),
            email=cliente.email,
            usuario=cliente,
        )
        LineaPedido.objects.create(
            pedido=pedido,
            producto=producto or self.producto,
            descripcion="Camiseta",
            cantidad=Decimal("1"),
            precio_unitario=Decimal("10.00"),
            tarifa_iva=Decimal("15.00"),
        )
        return pedido

    def test_un_comprador_con_sesion_deja_su_resena_y_queda_por_aprobar(self):
        cliente = self._cliente()
        compra = self._compra(cliente)
        self.client.force_login(cliente)
        respuesta = self.client.post(
            f"/p/{self.producto.slug}/resenar/",
            {"calificacion": "4", "comentario": "Muy bueno"},
        )
        self.assertRedirects(respuesta, f"/p/{self.producto.slug}/")
        resena = Resena.objects.get()
        self.assertEqual(resena.calificacion, 4)
        self.assertEqual(resena.usuario, cliente)
        self.assertEqual(resena.nombre, "Ana Pérez")
        self.assertEqual(resena.email, "ana@example.com")
        self.assertEqual(resena.pedido, compra)
        self.assertFalse(resena.aprobada)

    def test_sin_compra_no_se_puede_dejar_resena(self):
        cliente = self._cliente()
        self.client.force_login(cliente)

        ficha = self.client.get(f"/p/{self.producto.slug}/")
        self.assertContains(ficha, "Solo puede dejar una opinión si compró este producto.")
        self.assertNotContains(ficha, 'name="calificacion"')

        respuesta = self.client.post(
            f"/p/{self.producto.slug}/resenar/",
            {"calificacion": "4", "comentario": "Muy bueno"},
            follow=True,
        )
        self.assertContains(respuesta, "Solo puede dejar una opinión si compró este producto.")
        self.assertEqual(Resena.objects.count(), 0)

    def test_una_compra_como_invitado_con_el_mismo_correo_da_derecho_a_opinar(self):
        from .models import LineaPedido, Pedido

        cliente = self._cliente()
        invitado = Pedido.objects.create(nombre="Ana Pérez", email="ana@example.com")
        LineaPedido.objects.create(
            pedido=invitado,
            producto=self.producto,
            descripcion="Camiseta",
            cantidad=Decimal("1"),
            precio_unitario=Decimal("10.00"),
            tarifa_iva=Decimal("15.00"),
        )
        self.client.force_login(cliente)

        respuesta = self.client.post(
            f"/p/{self.producto.slug}/resenar/",
            {"calificacion": "5", "comentario": "Muy bueno"},
        )

        self.assertRedirects(respuesta, f"/p/{self.producto.slug}/")
        self.assertEqual(Resena.objects.get().pedido, invitado)

    def test_sin_sesion_no_se_puede_dejar_resena(self):
        respuesta = self.client.post(
            f"/p/{self.producto.slug}/resenar/",
            {"calificacion": "4", "comentario": "Muy bueno"},
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn("/cuenta/entrar/", respuesta["Location"])
        self.assertEqual(Resena.objects.count(), 0)

    def test_cada_usuario_solo_califica_una_vez_el_mismo_producto(self):
        cliente = self._cliente()
        self._compra(cliente)
        self.client.force_login(cliente)
        self.client.post(
            f"/p/{self.producto.slug}/resenar/",
            {"calificacion": "4", "comentario": "Muy bueno"},
        )
        respuesta = self.client.post(
            f"/p/{self.producto.slug}/resenar/",
            {"calificacion": "1", "comentario": "Ahora no me gustó"},
            follow=True,
        )
        self.assertContains(respuesta, "Podrá comentarlo de nuevo cuando lo compre otra vez")
        self.assertEqual(Resena.objects.count(), 1)
        self.assertEqual(Resena.objects.get().calificacion, 4)

    def test_otro_usuario_si_puede_calificar_el_mismo_producto(self):
        primero = self._cliente()
        segundo = self._cliente("Luis Gómez", "luis@example.com")
        self._compra(primero)
        self._compra(segundo)
        self.client.force_login(primero)
        self.client.post(
            f"/p/{self.producto.slug}/resenar/",
            {"calificacion": "5", "comentario": "Uno"},
        )
        self.client.force_login(segundo)
        self.client.post(
            f"/p/{self.producto.slug}/resenar/",
            {"calificacion": "3", "comentario": "Dos"},
        )
        self.assertEqual(Resena.objects.count(), 2)

    def test_cada_compra_nueva_permite_otra_opinion(self):
        from .models import LineaPedido, Pedido

        cliente = self._cliente()
        self.client.force_login(cliente)
        primera_compra = Pedido.objects.create(
            nombre="Ana Pérez", email="ana@example.com", usuario=cliente
        )
        LineaPedido.objects.create(
            pedido=primera_compra, producto=self.producto, descripcion="Camiseta",
            cantidad=Decimal("1"), precio_unitario=Decimal("10.00"),
            tarifa_iva=Decimal("15.00"),
        )
        self.client.post(
            f"/p/{self.producto.slug}/resenar/",
            {"calificacion": "4", "comentario": "Muy bueno"},
        )
        primera = Resena.objects.get()
        self.assertEqual(primera.pedido, primera_compra)

        bloqueada = self.client.post(
            f"/p/{self.producto.slug}/resenar/",
            {"calificacion": "5", "comentario": "Otra vez"},
            follow=True,
        )
        self.assertContains(bloqueada, "Podrá comentarlo de nuevo cuando lo compre otra vez")
        self.assertEqual(Resena.objects.count(), 1)

        segunda_compra = Pedido.objects.create(
            nombre="Ana Pérez", email="ana@example.com", usuario=cliente
        )
        LineaPedido.objects.create(
            pedido=segunda_compra, producto=self.producto, descripcion="Camiseta",
            cantidad=Decimal("1"), precio_unitario=Decimal("10.00"),
            tarifa_iva=Decimal("15.00"),
        )
        ficha = self.client.get(f"/p/{self.producto.slug}/")
        self.assertContains(ficha, "Tiene una compra nueva de este producto")
        respuesta = self.client.post(
            f"/p/{self.producto.slug}/resenar/",
            {"calificacion": "5", "comentario": "La segunda también estuvo bien"},
        )
        self.assertRedirects(respuesta, f"/p/{self.producto.slug}/")
        self.assertEqual(Resena.objects.count(), 2)
        self.assertEqual(
            Resena.objects.order_by("-pk").first().pedido, segunda_compra
        )

    def test_la_ficha_avisa_cuando_el_usuario_ya_califico(self):
        cliente = self._cliente()
        self._compra(cliente)
        self.client.force_login(cliente)
        self.client.post(
            f"/p/{self.producto.slug}/resenar/",
            {"calificacion": "5", "comentario": "Excelente"},
        )
        respuesta = self.client.get(f"/p/{self.producto.slug}/")
        self.assertContains(respuesta, "Ya envió su opinión para este producto")
        self.assertNotContains(respuesta, 'name="calificacion"')

    def test_sin_sesion_la_ficha_invita_a_entrar_para_opinar(self):
        respuesta = self.client.get(f"/p/{self.producto.slug}/")
        self.assertContains(respuesta, "para dejar su opinión")
        self.assertContains(respuesta, "/cuenta/entrar/")

    def test_sin_calificacion_no_se_guarda(self):
        cliente = self._cliente()
        self._compra(cliente)
        self.client.force_login(cliente)
        self.client.post(
            f"/p/{self.producto.slug}/resenar/",
            {"comentario": "Muy bueno"},
        )
        self.assertEqual(Resena.objects.count(), 0)

    def test_la_ficha_muestra_las_estrellas_debajo_del_precio(self):
        respuesta = self.client.get(f"/p/{self.producto.slug}/")
        html = respuesta.content.decode()
        self.assertIn("☆☆☆☆☆", html)
        self.assertIn("Sin opiniones todavía", html)
        self.assertIn("estrellas-tienda", html)
        self.assertIn("Sin calificaciones todavía", html)
        self.assertLess(html.index('class="precio"'), html.index('class="estrellas-linea"'))

    def test_la_ficha_muestra_el_promedio_en_estrellas(self):
        Resena.objects.create(
            producto=self.producto, nombre="Ana", calificacion=4,
            comentario="Muy bueno", aprobada=True,
        )
        respuesta = self.client.get(f"/p/{self.producto.slug}/")
        html = respuesta.content.decode()
        self.assertIn("★★★★☆", html)
        self.assertIn("4,0", html)
        self.assertIn("1 opinión", html)
        self.assertIn("estrellas-tienda", html)
        self.assertIn("Muy buena", html)

    def test_la_pendiente_no_sale_en_la_ficha(self):
        Resena.objects.create(
            producto=self.producto, nombre="Ana", calificacion=5,
            comentario="Excelente producto",
        )
        respuesta = self.client.get(f"/p/{self.producto.slug}/")
        self.assertNotContains(respuesta, "Excelente producto")

    def test_la_aprobada_sale_con_sus_estrellas(self):
        Resena.objects.create(
            producto=self.producto, nombre="Ana", calificacion=4,
            comentario="Excelente producto", aprobada=True,
        )
        respuesta = self.client.get(f"/p/{self.producto.slug}/")
        self.assertContains(respuesta, "Excelente producto")
        self.assertContains(respuesta, "★★★★☆")

    def test_el_promedio_sale_de_las_aprobadas(self):
        Resena.objects.create(
            producto=self.producto, nombre="Ana", calificacion=5,
            comentario="Uno", aprobada=True,
        )
        Resena.objects.create(
            producto=self.producto, nombre="Luis", calificacion=3,
            comentario="Dos", aprobada=True,
        )
        Resena.objects.create(
            producto=self.producto, nombre="Eva", calificacion=1,
            comentario="Tres", aprobada=False,
        )
        respuesta = self.client.get(f"/p/{self.producto.slug}/")
        self.assertEqual(respuesta.context["promedio"], 4.0)
        self.assertEqual(len(respuesta.context["resenas"]), 2)

    def test_la_distribucion_cuenta_cada_nota(self):
        Resena.objects.create(
            producto=self.producto, nombre="Ana", calificacion=5,
            comentario="Uno", aprobada=True,
        )
        Resena.objects.create(
            producto=self.producto, nombre="Luis", calificacion=5,
            comentario="Dos", aprobada=True,
        )
        respuesta = self.client.get(f"/p/{self.producto.slug}/")
        filas = {fila["estrellas"]: fila for fila in respuesta.context["distribucion"]}
        self.assertEqual(filas[5]["cuantas"], 2)
        self.assertEqual(filas[5]["porcentaje"], 100)
        self.assertEqual(filas[1]["cuantas"], 0)

    def test_se_aprueba_y_se_retira(self):
        resena = Resena.objects.create(
            producto=self.producto, nombre="Ana", calificacion=5, comentario="Bueno"
        )
        self.client.force_login(self.gente)

        self.client.post(f"/panel_usuario/tienda/resenas/{resena.pk}/moderar/", {"accion": "aprobar"})
        resena.refresh_from_db()
        self.assertTrue(resena.aprobada)

        self.client.post(f"/panel_usuario/tienda/resenas/{resena.pk}/moderar/", {"accion": "retirar"})
        resena.refresh_from_db()
        self.assertFalse(resena.aprobada)

    def test_la_pantalla_cuenta_las_pendientes(self):
        Resena.objects.create(
            producto=self.producto, nombre="Ana", calificacion=5, comentario="Bueno"
        )
        self.client.force_login(self.gente)
        respuesta = self.client.get("/panel_usuario/tienda/resenas/")
        self.assertEqual(respuesta.context["pendientes"], 1)
        self.assertEqual(respuesta.context["cuantas"], 1)


class PruebasDelSeguimientoDelPedido(TestCase):
    """El cliente consulta su pedido con el número y su correo o su cédula."""

    def setUp(self):
        self.producto = crear_en_tienda(publicado=True, precio_web=Decimal("10.00"))
        self.pedido = Pedido.objects.create(
            nombre="Ana Pérez", identificacion="1710034065",
            email="ana@example.com",
        )

    def test_la_pantalla_carga_sin_datos(self):
        respuesta = self.client.get("/seguimiento/")
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(respuesta.context["buscado"])

    def test_con_el_correo_aparece_el_pedido(self):
        respuesta = self.client.get(
            "/seguimiento/",
            {"numero": self.pedido.numero, "contacto": "ana@example.com"},
        )
        self.assertEqual(respuesta.context["pedido"], self.pedido)

    def test_con_la_cedula_aparece_el_pedido(self):
        respuesta = self.client.get(
            "/seguimiento/", {"numero": self.pedido.numero, "contacto": "1710034065"}
        )
        self.assertEqual(respuesta.context["pedido"], self.pedido)

    def test_la_consulta_muestra_el_estado_configurado_del_envio(self):
        EnvioPedido.objects.create(
            pedido=self.pedido,
            tipo_guia=EnvioPedido.TipoGuia.TERCEROS.value,
            estado=EnvioPedido.Estado.EN_TRANSITO.value,
            empresa_transporte="Servientrega",
            codigo_seguimiento="ST-123",
            url_seguimiento="https://servientrega.com/tracking/ST-123",
        )
        respuesta = self.client.get(
            "/seguimiento/",
            {"numero": self.pedido.numero, "contacto": "ana@example.com"},
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Estado del envío")
        self.assertContains(respuesta, "En tránsito")
        self.assertContains(respuesta, "ST-123")
        self.assertContains(respuesta, "Seguir envío")
        self.assertContains(respuesta, "https://servientrega.com/tracking/ST-123")

    def test_con_otro_contacto_no_aparece(self):
        respuesta = self.client.get(
            "/seguimiento/", {"numero": self.pedido.numero, "contacto": "otro@example.com"}
        )
        self.assertIsNone(respuesta.context["pedido"])

    def test_el_numero_se_escribe_como_sea(self):
        respuesta = self.client.get(
            "/seguimiento/", {"numero": "p-000001", "contacto": "ana@example.com"}
        )
        self.assertEqual(respuesta.context["pedido"], self.pedido)

    def test_sin_numero_no_se_busca(self):
        respuesta = self.client.get("/seguimiento/", {"contacto": "ana@example.com"})
        self.assertIsNone(respuesta.context["pedido"])


class PruebasDeLaCuentaDeComprador(TestCase):
    """Los compradores crean su cuenta, entran y ven sus propios pedidos."""

    def setUp(self):
        self.producto = crear_en_tienda(publicado=True, precio_web=Decimal("10.00"))

    def test_la_cabecera_ofrece_entrar_y_crear_cuenta(self):
        pagina = self.client.get("/").content.decode()
        self.assertIn("/cuenta/entrar/", pagina)
        self.assertIn("/cuenta/registro/", pagina)
        self.assertIn("Crear cuenta", pagina)

    def test_la_portada_ofrece_el_acceso_de_administradores(self):
        pagina = self.client.get("/").content.decode()
        self.assertIn('href="/panel_usuario/entrar/"', pagina)
        self.assertIn("Acceso administradores", pagina)

    def test_la_pantalla_de_entrada_carga(self):
        respuesta = self.client.get("/cuenta/entrar/")
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'name="email"')
        self.assertContains(respuesta, 'name="password"')
        self.assertContains(respuesta, "Crear cuenta")

    def test_la_pantalla_de_registro_carga(self):
        respuesta = self.client.get("/cuenta/registro/")
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, 'name="nombre"')
        self.assertContains(respuesta, 'name="email"')
        self.assertContains(respuesta, 'name="password1"')
        self.assertContains(respuesta, 'name="password2"')

    def test_se_crea_la_cuenta_y_queda_con_sesion(self):
        respuesta = self.client.post(
            "/cuenta/registro/",
            {
                "nombre": "Ana Pérez",
                "email": "Ana@Example.com",
                "password1": "Clave-Segura-2026!",
                "password2": "Clave-Segura-2026!",
            },
        )
        self.assertRedirects(respuesta, "/")
        usuario = User.objects.get(email="ana@example.com")
        self.assertEqual(usuario.first_name, "Ana Pérez")
        self.assertEqual(usuario.username, "ana@example.com")
        self.assertTrue(usuario.check_password("Clave-Segura-2026!"))
        self.assertTrue(self.client.session.get("_auth_user_id"))
        respuesta = self.client.get("/")
        self.assertContains(respuesta, "Ana Pérez")
        self.assertContains(respuesta, "Salir")

    def test_no_permite_correo_repetido(self):
        User.objects.create_user("ana", email="ana@example.com", password="Clave-Segura-2026!")
        respuesta = self.client.post(
            "/cuenta/registro/",
            {
                "nombre": "Otra Ana",
                "email": "ANA@example.com",
                "password1": "Clave-Segura-2026!",
                "password2": "Clave-Segura-2026!",
            },
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Ya existe una cuenta con ese correo")
        self.assertEqual(User.objects.filter(email__iexact="ana@example.com").count(), 1)

    def test_no_permite_claves_distintas_ni_debiles(self):
        distintas = self.client.post(
            "/cuenta/registro/",
            {
                "nombre": "Ana",
                "email": "ana@example.com",
                "password1": "Clave-Segura-2026!",
                "password2": "Clave-Segura-2026?",
            },
        )
        self.assertContains(distintas, "Las contraseñas no coinciden")
        debil = self.client.post(
            "/cuenta/registro/",
            {
                "nombre": "Ana",
                "email": "ana@example.com",
                "password1": "12345678",
                "password2": "12345678",
            },
        )
        self.assertEqual(debil.status_code, 200)
        self.assertFalse(User.objects.filter(email="ana@example.com").exists())

    def test_el_comprador_puede_cambiar_su_clave(self):
        usuario = User.objects.create_user(
            "ana", email="ana@example.com", password="Clave-Segura-2026!"
        )
        self.client.force_login(usuario)
        pagina = self.client.get("/cuenta/")
        self.assertContains(pagina, "/cuenta/clave/")

        respuesta = self.client.post(
            "/cuenta/clave/",
            {
                "old_password": "Clave-Segura-2026!",
                "new_password1": "Clave-Nueva-2026!",
                "new_password2": "Clave-Nueva-2026!",
            },
        )

        self.assertRedirects(respuesta, "/cuenta/")
        usuario.refresh_from_db()
        self.assertTrue(usuario.check_password("Clave-Nueva-2026!"))

    def test_entrar_con_correo_y_clave(self):
        User.objects.create_user(
            "ana", email="ana@example.com", password="Clave-Segura-2026!", first_name="Ana"
        )
        respuesta = self.client.post(
            "/cuenta/entrar/?next=/carrito/",
            {"email": "ana@example.com", "password": "Clave-Segura-2026!"},
        )
        self.assertRedirects(respuesta, "/carrito/")
        self.assertTrue(self.client.session.get("_auth_user_id"))

    def test_la_clave_mala_no_entra(self):
        User.objects.create_user(
            "ana", email="ana@example.com", password="Clave-Segura-2026!"
        )
        respuesta = self.client.post(
            "/cuenta/entrar/",
            {"email": "ana@example.com", "password": "otra-clave"},
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "El correo o la contraseña no son correctos")
        self.assertFalse(self.client.session.get("_auth_user_id"))

    def test_el_next_de_otro_sitio_no_saca_de_la_tienda(self):
        User.objects.create_user(
            "ana", email="ana@example.com", password="Clave-Segura-2026!"
        )
        respuesta = self.client.post(
            "/cuenta/entrar/",
            {
                "email": "ana@example.com",
                "password": "Clave-Segura-2026!",
                "next": "https://otro-sitio.example/robar",
            },
        )
        self.assertRedirects(respuesta, "/")

    def test_cerrar_sesion_es_por_post(self):
        usuario = User.objects.create_user(
            "ana", email="ana@example.com", password="Clave-Segura-2026!"
        )
        self.client.force_login(usuario)
        respuesta = self.client.post("/cuenta/salir/")
        self.assertRedirects(respuesta, "/")
        self.assertFalse(self.client.session.get("_auth_user_id"))

    def test_la_cuenta_muestra_solo_sus_pedidos(self):
        User.objects.create_user(
            "ana", email="ana@example.com", password="Clave-Segura-2026!", first_name="Ana"
        )
        propio = Pedido.objects.create(nombre="Ana", email="ana@example.com")
        Pedido.objects.create(nombre="Luis", email="luis@example.com")
        self.client.force_login(User.objects.get(username="ana"))
        respuesta = self.client.get("/cuenta/")
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, propio.numero)
        self.assertContains(respuesta, "ana@example.com")
        self.assertNotContains(respuesta, "luis@example.com")

    def test_el_perfil_guarda_sus_datos_y_se_completan_en_el_pedido(self):
        usuario = User.objects.create_user(
            "ana-perfil", email="ana@example.com", password="Clave-Segura-2026!"
        )
        self.client.force_login(usuario)
        pagina = self.client.get("/cuenta/")
        self.assertContains(pagina, 'name="telefono"')
        self.assertContains(pagina, 'name="identificacion"')
        respuesta = self.client.post(
            "/cuenta/",
            {
                "accion": "guardar_perfil",
                "nombre": "Ana Pérez",
                "email": "ana@example.com",
                "identificacion": "1710034065",
                "telefono": "0999999999",
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn("#panel-datos", respuesta["Location"])
        usuario.refresh_from_db()
        perfil = PerfilComprador.objects.get(usuario=usuario)
        self.assertEqual(usuario.first_name, "Ana Pérez")
        self.assertEqual(usuario.email, "ana@example.com")
        self.assertEqual(perfil.identificacion, "1710034065")
        self.assertEqual(perfil.telefono, "0999999999")

        self.client.post(
            "/carrito/agregar/", {"producto": self.producto.pk, "cantidad": "1"}
        )
        confirmar = self.client.get("/confirmar/")
        formulario = confirmar.context["formulario"]
        self.assertEqual(formulario["nombre"].value(), "Ana Pérez")
        self.assertEqual(formulario["email"].value(), "ana@example.com")
        self.assertEqual(formulario["identificacion"].value(), "1710034065")
        self.assertEqual(formulario["telefono"].value(), "0999999999")

    def test_guarda_direcciones_y_elige_una_al_confirmar_el_pedido(self):
        usuario = User.objects.create_user(
            "ana-direcciones", email="ana@example.com", password="Clave-Segura-2026!"
        )
        self.client.force_login(usuario)
        self.client.post(
            "/cuenta/",
            {
                "accion": "guardar_direccion",
                "alias": "Casa",
                "direccion": "Av. Principal 123",
                "ciudad": "Quito",
                "predeterminada": "on",
            },
        )
        self.client.post(
            "/cuenta/",
            {
                "accion": "guardar_direccion",
                "alias": "Trabajo",
                "direccion": "Oficina 456",
                "ciudad": "Guayaquil",
            },
        )
        casa = DireccionEntrega.objects.get(usuario=usuario, alias="Casa")
        trabajo = DireccionEntrega.objects.get(usuario=usuario, alias="Trabajo")
        self.assertTrue(casa.predeterminada)
        self.assertFalse(trabajo.predeterminada)
        self.assertEqual(casa.ciudad, "Quito")

        self.client.post(
            "/carrito/agregar/", {"producto": self.producto.pk, "cantidad": "1"}
        )
        pagina = self.client.get("/confirmar/")
        formulario = pagina.context["formulario"]
        self.assertIn("direccion_guardada", formulario.fields)
        self.assertEqual(formulario["direccion_guardada"].value(), casa.pk)

        respuesta = self.client.post(
            "/confirmar/",
            {
                "identificacion": "1710034065",
                "nombre": "Ana Pérez",
                "email": "ana@example.com",
                "telefono": "0999999999",
                "direccion": "",
                "direccion_guardada": trabajo.pk,
                "nota": "",
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        pedido = Pedido.objects.latest("pk")
        self.assertEqual(pedido.direccion, "Oficina 456")
        self.assertEqual(pedido.ciudad, "Guayaquil")

    def test_la_direccion_guardada_guarda_y_lleva_observaciones(self):
        usuario = User.objects.create_user(
            "ana-observa", email="ana@example.com", password="Clave-Segura-2026!"
        )
        self.client.force_login(usuario)
        self.client.post(
            "/cuenta/",
            {
                "accion": "guardar_direccion",
                "alias": "Casa",
                "direccion": "Av. Principal 123",
                "ciudad": "Quito",
                "observaciones": "Portón azul, segundo piso",
            },
        )
        direccion = DireccionEntrega.objects.get(usuario=usuario)
        self.assertEqual(direccion.observaciones, "Portón azul, segundo piso")
        cuenta = self.client.get("/cuenta/")
        self.assertContains(cuenta, "Portón azul, segundo piso")

        self.client.post(
            "/carrito/agregar/", {"producto": self.producto.pk, "cantidad": "1"}
        )
        pagina = self.client.get("/confirmar/")
        formulario = pagina.context["formulario"]
        self.assertEqual(
            formulario["observaciones_entrega"].value(),
            "Portón azul, segundo piso",
        )
        self.assertContains(pagina, 'data-observaciones="Portón azul, segundo piso"')

        respuesta = self.client.post(
            "/confirmar/",
            {
                "identificacion": "1710034065",
                "nombre": "Ana Pérez",
                "email": "ana@example.com",
                "telefono": "0999999999",
                "direccion": "",
                "direccion_guardada": direccion.pk,
                "nota": "",
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        pedido = Pedido.objects.latest("pk")
        self.assertEqual(pedido.observaciones_entrega, "Portón azul, segundo piso")
        self.assertEqual(pedido.envio.observaciones, "Portón azul, segundo piso")

    def test_la_direccion_guardada_pide_ciudad_y_la_muestra(self):
        usuario = User.objects.create_user(
            "ana-ciudad", email="ana@example.com", password="Clave-Segura-2026!"
        )
        self.client.force_login(usuario)
        respuesta = self.client.post(
            "/cuenta/",
            {
                "accion": "guardar_direccion",
                "alias": "Casa",
                "direccion": "Av. Principal 123",
            },
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Escriba la ciudad")
        self.assertEqual(DireccionEntrega.objects.count(), 0)

        self.client.post(
            "/cuenta/",
            {
                "accion": "guardar_direccion",
                "alias": "Casa",
                "direccion": "Av. Principal 123",
                "ciudad": "Quito",
                "predeterminada": "on",
            },
        )
        direccion = DireccionEntrega.objects.get(usuario=usuario)
        self.assertEqual(direccion.ciudad, "Quito")
        self.assertEqual(direccion.direccion_completa, "Av. Principal 123, Quito")

        pagina = self.client.get("/cuenta/")
        self.assertContains(pagina, "Av. Principal 123, Quito")

        self.client.post(
            "/carrito/agregar/", {"producto": self.producto.pk, "cantidad": "1"}
        )
        confirmar = self.client.get("/confirmar/")
        formulario = confirmar.context["formulario"]
        self.assertIn("Quito", formulario["direccion_guardada"].field.label_from_instance(direccion))

    def test_confirmar_pide_la_ciudad_si_escribe_otra_direccion(self):
        self.client.post(
            "/carrito/agregar/", {"producto": self.producto.pk, "cantidad": "1"}
        )
        respuesta = self.client.post(
            "/confirmar/",
            {"nombre": "Ana", "direccion": "Av. Amazonas 123"},
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertIn("ciudad", respuesta.context["formulario"].errors)
        self.assertEqual(Pedido.objects.count(), 0)

    def test_editar_una_direccion_guardada(self):
        usuario = User.objects.create_user(
            "ana-editar", email="ana@example.com", password="Clave-Segura-2026!"
        )
        self.client.force_login(usuario)
        direccion = DireccionEntrega.objects.create(
            usuario=usuario, alias="Casa", direccion="Av. Principal 123",
            predeterminada=True,
        )
        pagina = self.client.get(f"/cuenta/?editar_direccion={direccion.pk}")
        self.assertEqual(pagina.status_code, 200)
        self.assertEqual(pagina.context["panel_inicial"], "panel-datos")
        self.client.post(
            "/cuenta/",
            {
                "accion": "guardar_direccion",
                "direccion_id": direccion.pk,
                "alias": "Casa nueva",
                "direccion": "Calle 9 y 10",
                "ciudad": "Cuenca",
                "predeterminada": "on",
            },
        )
        direccion.refresh_from_db()
        self.assertEqual(direccion.alias, "Casa nueva")
        self.assertEqual(direccion.direccion, "Calle 9 y 10")
        self.assertEqual(direccion.ciudad, "Cuenca")
        self.assertTrue(direccion.predeterminada)

    def test_cambiar_la_direccion_principal_y_eliminarla(self):
        usuario = User.objects.create_user(
            "ana-principal", email="ana@example.com", password="Clave-Segura-2026!"
        )
        self.client.force_login(usuario)
        casa = DireccionEntrega.objects.create(
            usuario=usuario, alias="Casa", direccion="Av. Principal 123",
            predeterminada=True,
        )
        trabajo = DireccionEntrega.objects.create(
            usuario=usuario, alias="Trabajo", direccion="Oficina 456"
        )
        self.client.post(
            "/cuenta/",
            {
                "accion": "predeterminada_direccion",
                "direccion": trabajo.pk,
            },
        )
        casa.refresh_from_db()
        trabajo.refresh_from_db()
        self.assertFalse(casa.predeterminada)
        self.assertTrue(trabajo.predeterminada)

        self.client.post(
            "/cuenta/",
            {"accion": "eliminar_direccion", "direccion": trabajo.pk},
        )
        self.assertFalse(DireccionEntrega.objects.filter(pk=trabajo.pk).exists())
        casa.refresh_from_db()
        self.assertTrue(casa.predeterminada)

    def test_el_perfil_guarda_los_datos_de_facturacion(self):
        usuario = User.objects.create_user(
            "ana-factura", email="ana@example.com", password="Clave-Segura-2026!"
        )
        self.client.force_login(usuario)
        pagina = self.client.get("/cuenta/")
        self.assertContains(pagina, "Datos de facturación")
        self.assertContains(pagina, 'name="mismos_datos_facturacion"')
        self.assertContains(pagina, 'name="facturacion_nombre"')

        respuesta = self.client.post(
            "/cuenta/",
            {
                "accion": "guardar_perfil",
                "nombre": "Ana Pérez",
                "email": "ana@example.com",
                "identificacion": "1710034065",
                "telefono": "0999999999",
                "facturacion_nombre": "Comercial Andina S.A.",
                "facturacion_identificacion": "1790012345001",
                "facturacion_email": "facturacion@andina.ec",
                "facturacion_direccion": "Av. República 456, Quito",
                "facturacion_telefono": "022222222",
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        perfil = PerfilComprador.objects.get(usuario=usuario)
        self.assertFalse(perfil.mismos_datos_facturacion)
        self.assertEqual(perfil.facturacion_nombre, "Comercial Andina S.A.")
        self.assertEqual(perfil.facturacion_identificacion, "1790012345001")
        self.assertEqual(perfil.facturacion_email, "facturacion@andina.ec")
        self.assertEqual(perfil.facturacion_direccion, "Av. República 456, Quito")
        self.assertEqual(perfil.facturacion_telefono, "022222222")

        self.client.post(
            "/carrito/agregar/", {"producto": self.producto.pk, "cantidad": "1"}
        )
        confirmar = self.client.get("/confirmar/")
        formulario = confirmar.context["formulario"]
        self.assertFalse(formulario["mismos_datos_facturacion"].value())
        self.assertEqual(
            formulario["facturacion_nombre"].value(), "Comercial Andina S.A."
        )
        self.assertEqual(
            formulario["facturacion_identificacion"].value(), "1790012345001"
        )

        respuesta = self.client.post(
            "/confirmar/",
            {
                "nombre": "Ana Pérez",
                "email": "ana@example.com",
                "identificacion": "1710034065",
                "telefono": "0999999999",
                "direccion": "Calle 10",
                "ciudad": "Quito",
                "facturacion_nombre": "Comercial Andina S.A.",
                "facturacion_identificacion": "1790012345001",
                "facturacion_email": "facturacion@andina.ec",
                "facturacion_direccion": "Av. República 456, Quito",
                "facturacion_telefono": "022222222",
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        pedido = Pedido.objects.latest("pk")
        self.assertFalse(pedido.mismos_datos_facturacion)
        self.assertEqual(pedido.cliente.razon_social, "Comercial Andina S.A.")

    def test_el_perfil_factura_con_los_datos_de_la_cuenta_por_omision(self):
        usuario = User.objects.create_user(
            "ana-mismos", email="ana@example.com", password="Clave-Segura-2026!"
        )
        self.client.force_login(usuario)
        self.client.post(
            "/cuenta/",
            {
                "accion": "guardar_perfil",
                "nombre": "Ana Pérez",
                "email": "ana@example.com",
                "identificacion": "1710034065",
                "telefono": "0999999999",
                "mismos_datos_facturacion": "on",
            },
        )
        perfil = PerfilComprador.objects.get(usuario=usuario)
        self.assertTrue(perfil.mismos_datos_facturacion)

        self.client.post(
            "/carrito/agregar/", {"producto": self.producto.pk, "cantidad": "1"}
        )
        formulario = self.client.get("/confirmar/").context["formulario"]
        self.assertTrue(formulario["mismos_datos_facturacion"].value())
        self.assertEqual(formulario["facturacion_email"].value(), "ana@example.com")

    def test_al_confirmar_el_pedido_se_guardan_los_datos_en_el_perfil(self):
        usuario = User.objects.create_user(
            "ana-compra", email="ana@example.com", password="Clave-Segura-2026!"
        )
        self.client.force_login(usuario)
        self.client.post(
            "/carrito/agregar/", {"producto": self.producto.pk, "cantidad": "1"}
        )
        self.client.post(
            "/confirmar/",
            {
                "identificacion": "1710034065",
                "nombre": "Ana Pérez",
                "email": "ana@example.com",
                "telefono": "0999999999",
                "direccion": "Calle 1",
                "ciudad": "Quito",
                "nota": "",
            },
        )
        perfil = PerfilComprador.objects.get(usuario=usuario)
        self.assertEqual(perfil.identificacion, "1710034065")
        self.assertEqual(perfil.telefono, "0999999999")

    def test_el_pedido_de_otra_tienda_se_abre_desde_mi_cuenta(self):
        from multitienda.models import Tienda

        tienda = Tienda.objects.create(nombre="Otra tienda", slug="otra-tienda")
        usuario = User.objects.create_user(
            "luis", email="luis@example.com", password="Clave-Segura-2026!"
        )
        pedido = Pedido.objects.create(
            nombre="Luis", email="luis@example.com", tienda=tienda
        )
        self.client.force_login(usuario)
        cuenta = self.client.get("/cuenta/")
        self.assertContains(cuenta, f"/otra-tienda/gracias/{pedido.referencia}/")
        self.assertContains(cuenta, f"/otra-tienda/mensajes/?pedido={pedido.pk}")
        ver = self.client.get(f"/otra-tienda/gracias/{pedido.referencia}/")
        self.assertEqual(ver.status_code, 200)
        self.assertContains(ver, pedido.numero)

    def test_mi_cuenta_muestra_el_enlace_de_tracking_del_envio(self):
        usuario = User.objects.create_user(
            "ana-tracking", email="ana@example.com", password="Clave-Segura-2026!"
        )
        pedido = Pedido.objects.create(nombre="Ana", email="ana@example.com")
        EnvioPedido.objects.create(
            pedido=pedido,
            tipo_guia=EnvioPedido.TipoGuia.TERCEROS.value,
            empresa_transporte="Servientrega",
            url_seguimiento="https://servientrega.com/tracking/ABC123",
        )
        self.client.force_login(usuario)
        cuenta = self.client.get("/cuenta/")
        self.assertContains(cuenta, "Seguir envío")
        self.assertContains(cuenta, "https://servientrega.com/tracking/ABC123")

    def test_mi_cuenta_sin_sesion_lleva_al_login(self):
        respuesta = self.client.get("/cuenta/")
        self.assertEqual(respuesta.status_code, 302)
        self.assertIn("/cuenta/entrar/", respuesta["Location"])

    def test_cada_tienda_tiene_su_cuenta_bajo_su_direccion(self):
        from multitienda.models import Tienda

        tienda = Tienda.objects.create(nombre="Compuventas", slug="compuventas")
        crear_en_tienda(
            codigo="P-200", descripcion="Laptop", tienda=tienda,
            publicado=True, precio_web=Decimal("20.00"),
        )
        registro = self.client.get("/compuventas/cuenta/registro/")
        self.assertEqual(registro.status_code, 200)
        self.assertContains(registro, "/compuventas/cuenta/entrar/")
        entrada = self.client.get("/compuventas/cuenta/entrar/")
        self.assertEqual(entrada.status_code, 200)
        sin_sesion = self.client.get("/compuventas/cuenta/")
        self.assertIn("/compuventas/cuenta/entrar/", sin_sesion["Location"])

    def test_el_pedido_confirmado_guarda_la_cuenta_del_comprador(self):
        usuario = User.objects.create_user(
            "ana", email="ana@example.com", password="Clave-Segura-2026!",
            first_name="Ana Pérez",
        )
        self.client.force_login(usuario)
        self.client.post(
            "/carrito/agregar/", {"producto": self.producto.pk, "cantidad": "1"}
        )
        respuesta = self.client.post(
            "/confirmar/",
            {"nombre": "Ana Pérez", "email": "ana@example.com", "telefono": "0999999999",
             "direccion": "Calle 10", "ciudad": "Quito", "nota": ""},
        )
        self.assertEqual(respuesta.status_code, 302)
        pedido = Pedido.objects.latest("pk")
        self.assertEqual(pedido.usuario, usuario)

    def test_el_comprador_con_sesion_ve_sus_datos_en_el_pedido(self):
        usuario = User.objects.create_user(
            "ana", email="ana@example.com", password="Clave-Segura-2026!",
            first_name="Ana Pérez",
        )
        self.client.force_login(usuario)
        self.client.post(
            "/carrito/agregar/", {"producto": self.producto.pk, "cantidad": "1"}
        )
        respuesta = self.client.get("/confirmar/")
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Ana Pérez")
        self.assertContains(respuesta, "ana@example.com")
        self.assertContains(respuesta, "Comprando con la cuenta de")


class PruebasDelEditorDeLaDescripcion(TestCase):
    """El campo enriquecido se anuncia solo para que el editor lo tome."""

    def setUp(self):
        User.objects.create_user("quien-lleva-la-tienda", password="clave-de-prueba")
        self.client.force_login(User.objects.get(username="quien-lleva-la-tienda"))

    def test_el_campo_lleva_la_marca_del_editor(self):
        producto = crear_producto()
        respuesta = self.client.get(f"/panel_usuario/catalogos/productos/{producto.pk}/")
        self.assertContains(respuesta, "data-editor-rico")
        self.assertContains(respuesta, "data-editor-host")

    def test_la_pantalla_carga_richtexteditor(self):
        producto = crear_producto()
        respuesta = self.client.get(f"/panel_usuario/catalogos/productos/{producto.pk}/")
        self.assertContains(respuesta, "js/editor_rico.js")
        self.assertContains(respuesta, "richtexteditor/rte.min.js")
        self.assertContains(respuesta, "richtexteditor/rte_theme_default.min.css")
        self.assertContains(respuesta, "richtexteditor/plugins/all_plugins.min.js")
        self.assertContains(respuesta, "richtexteditor/lang/rte-lang-es.js")
        self.assertContains(respuesta, "RTE_DefaultConfig.url_base")


class PruebasDeLasFotos(TestCase):
    """Las fotos se sueltan en un recuadro, sin perder el formulario de siempre."""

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

    def setUp(self):
        self.gente = User.objects.create_user("quien-lleva-la-tienda", "clave-de-prueba")
        self.client.force_login(self.gente)
        self.producto = crear_producto()

    def test_la_pantalla_trae_la_zona_de_soltar(self):
        respuesta = self.client.get(f"/panel_usuario/catalogos/productos/{self.producto.pk}/")

        self.assertContains(respuesta, "data-fotos")
        self.assertContains(respuesta, "Arrastre las fotos o los videos aquí")
        self.assertContains(respuesta, "data-archivo")

    def test_la_ficha_de_la_tienda_pinta_el_video(self):
        """Un video del producto se ve en la galería, con controles para reproducirlo."""
        tienda = ProductoTienda.extender(self.producto)
        tienda.publicado = True
        tienda.save()
        ImagenProducto.objects.create(
            producto=tienda,
            imagen=SimpleUploadedFile("demo.mp4", b"\x00\x00\x00\x18ftypmp42", content_type="video/mp4"),
            alt="El producto en movimiento",
            orden=0,
            es_video=True,
        )

        respuesta = self.client.get(f"/p/{tienda.slug}/")

        self.assertContains(respuesta, '<video id="foto-principal"')
        self.assertContains(respuesta, "demo.mp4")
        self.assertNotContains(respuesta, "Sin foto")

    def test_la_pantalla_carga_el_guion_de_las_fotos(self):
        respuesta = self.client.get(f"/panel_usuario/catalogos/productos/{self.producto.pk}/")

        self.assertContains(respuesta, "js/fotos_producto.js")

    def test_sin_javascript_sigue_estando_el_campo_de_archivo(self):
        respuesta = self.client.get(f"/panel_usuario/catalogos/productos/{self.producto.pk}/")

        # El input del formset no se toca: solo se esconde con JavaScript.
        self.assertContains(respuesta, 'type="file"')
        self.assertContains(respuesta, "TOTAL_FORMS")

    def test_una_foto_se_guarda_con_el_formulario(self):
        datos = {
            "tipo": self.producto.tipo,
            "codigo_principal": self.producto.codigo_principal,
            "descripcion": self.producto.descripcion,
            "unidad_medida": self.producto.unidad_medida or "UNIDAD",
            "precio_unitario": "10,00",
            "codigo_porcentaje_iva": self.producto.codigo_porcentaje_iva or "4",
            "activo": "on",
            "minimo": "0",
            "ubicacion": "",
            "publicado": "on",
            "orden": "0",
            "titulo": "",
            "resumen": "",
            "descripcion_larga": "",
            "precio_web": "",
            "precio_oferta": "",
            "oferta_desde": "",
            "oferta_hasta": "",
            "peso": "",
            "imagenes-TOTAL_FORMS": "1",
            "imagenes-INITIAL_FORMS": "0",
            "imagenes-0-alt": "De frente",
            "imagenes-0-orden": "0",
            "imagenes-0-imagen": SimpleUploadedFile(
                "frente.png", b"\x89PNG\r\n\x1a\n", content_type="image/png"
            ),
        }

        self.client.post(f"/panel_usuario/catalogos/productos/{self.producto.pk}/", datos)

        foto = ImagenProducto.objects.get(producto=self.producto)
        self.assertEqual(foto.alt, "De frente")
        self.assertEqual(foto.orden, 0)
        self.assertEqual(foto.imagen.name.rsplit(".", 1)[-1], "png")


class PruebasDeLoQueSeMiro(TestCase):
    """La portada recuerda lo último que se miró, como en un marketplace."""

    def setUp(self):
        self.primero = crear_en_tienda(
            codigo="P-101", descripcion="Primero", publicado=True, precio_web=Decimal("10.00")
        )
        self.segundo = crear_en_tienda(
            codigo="P-102", descripcion="Segundo", publicado=True, precio_web=Decimal("12.00")
        )

    def test_al_abrir_la_ficha_queda_en_la_sesion(self):
        self.client.get(f"/p/{self.primero.slug}/")
        self.assertEqual(self.client.session["vistos_tienda"], [self.primero.pk])

    def test_el_ultimo_va_primero_y_no_se_repite(self):
        self.client.get(f"/p/{self.primero.slug}/")
        self.client.get(f"/p/{self.segundo.slug}/")
        self.client.get(f"/p/{self.primero.slug}/")
        self.assertEqual(
            self.client.session["vistos_tienda"], [self.primero.pk, self.segundo.pk]
        )

    def test_la_portada_los_enseña(self):
        self.client.get(f"/p/{self.primero.slug}/")
        respuesta = self.client.get("/")
        self.assertIn(self.primero, respuesta.context["vistos"])

    def test_lo_que_se_despublica_ya_no_sale(self):
        self.client.get(f"/p/{self.primero.slug}/")
        self.primero.publicado = False
        self.primero.save(update_fields=["publicado"])
        respuesta = self.client.get("/")
        self.assertEqual(respuesta.context["vistos"], [])
