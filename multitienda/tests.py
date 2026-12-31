"""Pruebas de multitienda: tiendas por dominio, usuarios, dinero y reputación."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from personalize_options import ajustes
from personalize_options.models import Opcion

from tienda.models import Pedido, ProductoTienda, Resena

from .models import MiembroTienda, MovimientoMonetario, Tienda
from .servicios import porcentaje_global, registrar_venta, reputacion_de_tienda

__all__ = [
    "PruebasDeTiendas",
    "PruebasDelControlMonetario",
    "PruebasDeLaReputacion",
]


def _resultado_sri(
    ruc: str,
    razon_social: str = "COMPUVENTAS S.A.",
    nombre_comercial: str = "DIZOF",
    dir_matriz: str = "PANAMERICANA Y CARCHI",
    estado: str = "ACTIVO",
    encontrado: bool = True,
):
    """Un resultado del catastro del SRI para probar la carga inicial."""
    from factec.django import sri_datos
    from factec.sri.consulta_ruc import DatosRuc

    datos = DatosRuc(
        ruc=ruc,
        razon_social=razon_social,
        estado=estado,
        regimen="RIMPE",
        categoria="NEGOCIO POPULAR",
        obligado_contabilidad=True,
        nombre_comercial=nombre_comercial,
        dir_matriz=dir_matriz,
        encontrado=encontrado,
    )
    return sri_datos.ResultadoConsulta(
        datos=datos, campos=sri_datos.mapear_datos(datos), avisos=[]
    )


class PruebasDeTiendas(TestCase):
    def setUp(self):
        self.dueno = get_user_model().objects.create_superuser(
            "dueno", "dueno@example.com", "clave-de-pruebas"
        )
        self.client.force_login(self.dueno)

    def _crear_tienda(self, slug="compuventas", porcentaje="20"):
        return Tienda.objects.create(
            nombre="Compuventas",
            slug=slug,
            administrador=None,
            porcentaje_ganancia=Decimal(porcentaje) if porcentaje is not None else None,
        )

    def test_la_tienda_guarda_y_muestra_su_resena_en_el_banner(self):
        tienda = self._crear_tienda(slug="compuventas")
        admin = get_user_model().objects.create_user(
            "admin_compuventas", password="Clave-Segura-2026!"
        )
        tienda.administrador = admin
        tienda.save(update_fields=["administrador"])
        self.client.force_login(admin)
        resena = "Vendemos computadoras, laptops y accesorios tecnológicos."
        respuesta = self.client.post(
            reverse("multitienda:mi_tienda_config", args=[tienda.slug]),
            {
                "nombre": "Compuventas",
                "descripcion": "Equipos de cómputo",
                "resena": resena,
                "color_primario": "#1570ef",
                "whatsapp": "",
            },
        )
        self.assertRedirects(
            respuesta, reverse("multitienda:mi_tienda_config", args=[tienda.slug])
        )
        tienda.refresh_from_db()
        self.assertEqual(tienda.resena, resena)
        pagina = self.client.get(f"/{tienda.slug}/productos/")
        self.assertContains(pagina, resena)

    def test_el_banner_muestra_el_logo_de_la_tienda_o_su_inicial(self):
        import shutil
        import tempfile

        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings

        tienda = self._crear_tienda(slug="compuventas")
        pagina = self.client.get(f"/{tienda.slug}/productos/").content.decode()
        self.assertRegex(pagina, r'class="vendor-avatar"[^>]*>\s*C\s*</span>')

        carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, carpeta, True)
        from configuracion.models import EmisorDeTienda, LogoEmisor
        from factec.django.models import ConfiguracionEmisor

        with override_settings(MEDIA_ROOT=carpeta):
            emisor = ConfiguracionEmisor.objects.create(
                nombre="Tienda",
                activo=True,
                ambiente=1,
                ruc="0703886697001",
                razon_social="COMPUVENTAS S.A.",
                nombre_comercial="Compuventas",
                dir_matriz="PANAMERICANA Y CARCHI",
                estab="001",
                pto_emi="001",
            )
            EmisorDeTienda.objects.create(
                tienda=tienda, configuracion=emisor, activo=True
            )
            logo = LogoEmisor.objects.create(
                emisor=emisor,
                imagen=SimpleUploadedFile("logo.png", b"\x89PNG\r\n\x1a\n"),
            )
            pagina = self.client.get(f"/{tienda.slug}/productos/").content.decode()
            self.assertIn(logo.url, pagina)
            self.assertRegex(
                pagina,
                r'class="vendor-avatar"[^>]*>\s*<img[^>]+src="[^"]*logos/logo\.png"',
            )

    def test_la_resena_de_la_tienda_se_muestra_saneada_en_el_banner(self):
        tienda = self._crear_tienda(slug="compuventas")
        tienda.resena = "<p><strong>Computadoras</strong> y accesorios</p><script>alert('x')</script>"
        tienda.save(update_fields=["resena"])
        pagina = self.client.get(f"/{tienda.slug}/productos/")
        self.assertContains(pagina, "<strong>Computadoras</strong>")
        self.assertNotContains(pagina, "<script>alert")

    def test_la_configuracion_de_la_tienda_usa_el_editor_rico(self):
        tienda = self._crear_tienda(slug="compuventas")
        admin = get_user_model().objects.create_user(
            "admin_compuventas", password="Clave-Segura-2026!"
        )
        tienda.administrador = admin
        tienda.save(update_fields=["administrador"])
        self.client.force_login(admin)
        pagina = self.client.get(
            reverse("multitienda:mi_tienda_config", args=[tienda.slug])
        )
        self.assertContains(pagina, "data-editor-rico")
        self.assertContains(pagina, 'name="resena"')
        self.assertContains(pagina, "editor_rico.js")
        self.assertContains(pagina, "rte_theme_default.min.css")
        self.assertContains(pagina, "data-banner-preview")
        self.assertContains(pagina, "vista_previa_banner.js")

    def test_el_dueno_crea_una_tienda_con_su_administrador(self):
        respuesta = self.client.post(
            reverse("multitienda:tienda_nueva"),
            {
                "nombre": "Compuventas",
                "ruc": "0703886697001",
                "slug": "compuventas",
                "descripcion": "Equipos de cómputo",
                "color_primario": "#1570ef",
                "porcentaje_ganancia": "15",
                "activa": "on",
                "admin_username": "admin_compuventas",
                "admin_first_name": "Ana",
                "admin_last_name": "Torres",
                "admin_email": "ana@example.com",
                "admin_password": "Clave-Segura-2026!",
            },
        )
        tienda = Tienda.objects.get(slug="compuventas")
        self.assertRedirects(respuesta, f"/panel_usuario/control/tiendas/{tienda.pk}/editar/")
        self.assertIsNotNone(tienda.administrador)
        self.assertEqual(tienda.administrador.username, "admin_compuventas")
        self.assertTrue(tienda.administrador.check_password("Clave-Segura-2026!"))
        self.assertFalse(tienda.administrador.is_superuser)
        self.assertTrue(
            MiembroTienda.objects.filter(
                tienda=tienda,
                usuario=tienda.administrador,
                rol=MiembroTienda.Rol.ADMINISTRADOR,
            ).exists()
        )

    def test_el_formulario_de_tienda_muestra_el_selector_de_color(self):
        pagina = self.client.get(reverse("multitienda:tienda_nueva"))
        self.assertEqual(pagina.status_code, 200)
        self.assertContains(pagina, 'data-color-campo')
        self.assertContains(pagina, 'data-color-selector')
        self.assertContains(pagina, 'type="color"')
        self.assertContains(pagina, 'value="#1570ef"')

    def test_la_tienda_tiene_su_direccion_en_el_dominio(self):
        tienda = self._crear_tienda()
        productotienda = ProductoTienda.objects.create(
            codigo_principal="P-100",
            descripcion="Laptop 14",
            tienda=tienda,
            publicado=True,
            precio_web=Decimal("500.00"),
        )
        raiz = self.client.get("/")
        propia = self.client.get(f"/{tienda.slug}/")
        ficha = self.client.get(f"/{tienda.slug}/p/{productotienda.slug}/")
        self.assertEqual(propia.status_code, 200)
        self.assertContains(propia, "Laptop 14")
        self.assertContains(raiz, "Laptop 14")
        self.assertContains(raiz, "Explorar todas las tiendas")
        self.assertEqual(ficha.status_code, 200)
        self.assertContains(ficha, f"/{tienda.slug}/p/")
        self.assertEqual(self.client.get("/no-existe-como-tienda/").status_code, 404)

    def test_una_tienda_no_puede_usar_una_direccion_reservada(self):
        from django.core.exceptions import ValidationError

        tienda = Tienda(nombre="Admin", slug="panel_usuario")
        with self.assertRaises(ValidationError):
            tienda.full_clean()

    def test_el_administrador_de_tienda_crea_sus_usuarios(self):
        tienda = self._crear_tienda()
        admin = get_user_model().objects.create_user("admin_tienda", password="clave-admin")
        MiembroTienda.objects.create(
            tienda=tienda, usuario=admin, rol=MiembroTienda.Rol.ADMINISTRADOR
        )
        tienda.administrador = admin
        tienda.save()
        self.client.force_login(admin)

        pantalla = self.client.get(reverse("multitienda:mi_tienda", args=[tienda.slug]))
        self.assertEqual(pantalla.status_code, 200)
        lista = self.client.get(reverse("multitienda:usuarios_tienda", args=[tienda.slug]))
        self.assertEqual(lista.status_code, 200)
        self.assertContains(lista, 'id="modal-usuario"')
        self.assertContains(lista, 'data-abrir-modal="modal-usuario"')
        self.assertContains(lista, "data-formulario-usuario")
        lista_nueva = self.client.get(reverse("multitienda:usuarios_tienda", args=[tienda.slug]) + "?nuevo=1")
        self.assertContains(lista_nueva, 'id="modal-usuario"')
        self.assertNotContains(lista_nueva, 'id="modal-usuario" hidden')
        respuesta = self.client.post(
            reverse("multitienda:usuario_tienda_nuevo", args=[tienda.slug]),
            {
                "username": "vendedor1",
                "first_name": "Luis",
                "last_name": "Pérez",
                "email": "luis@example.com",
                "is_active": "on",
                "clave": "Clave-Segura-2026!",
                "clave2": "Clave-Segura-2026!",
                "rol": MiembroTienda.Rol.VENDEDOR,
            },
        )
        nuevo = get_user_model().objects.get(username="vendedor1")
        self.assertRedirects(
            respuesta,
            reverse("multitienda:usuario_tienda_editar", args=[tienda.slug, nuevo.pk]),
        )
        self.assertTrue(nuevo.check_password("Clave-Segura-2026!"))
        self.assertFalse(nuevo.is_staff)
        self.assertTrue(
            MiembroTienda.objects.filter(
                tienda=tienda, usuario=nuevo, rol=MiembroTienda.Rol.VENDEDOR
            ).exists()
        )

    def test_el_usuario_tiene_un_solo_rol_de_permisos(self):
        from .servicios import crear_rol_de_tienda

        tienda = self._crear_tienda()
        admin = get_user_model().objects.create_user("admin_un_rol", password="clave-admin")
        MiembroTienda.objects.create(
            tienda=tienda, usuario=admin, rol=MiembroTienda.Rol.ADMINISTRADOR
        )
        tienda.administrador = admin
        tienda.save()
        self.client.force_login(admin)
        elegido = crear_rol_de_tienda(tienda, "Facturador")

        respuesta = self.client.post(
            reverse("multitienda:usuarios_tienda", args=[tienda.slug]),
            {
                "username": "un_solo_rol",
                "first_name": "Luis",
                "last_name": "Pérez",
                "email": "luis@example.com",
                "is_active": "on",
                "clave": "Clave-Segura-2026!",
                "clave2": "Clave-Segura-2026!",
                "rol": MiembroTienda.Rol.VENDEDOR,
                "roles": str(elegido.rol_id),
            },
        )

        self.assertRedirects(respuesta, reverse("multitienda:usuarios_tienda", args=[tienda.slug]))
        creado = get_user_model().objects.get(username="un_solo_rol")
        self.assertEqual(list(creado.roles.values_list("nombre", flat=True)), [elegido.rol.nombre])
        pagina = self.client.get(reverse("multitienda:usuarios_tienda", args=[tienda.slug])).content.decode()
        self.assertIn('type="radio" name="roles"', pagina)
        self.assertNotIn('type="checkbox" name="roles"', pagina)

    def test_el_administrador_crea_y_edita_usuarios_en_el_modal(self):
        tienda = self._crear_tienda()
        admin = get_user_model().objects.create_user("admin_tienda2", password="clave-admin")
        MiembroTienda.objects.create(
            tienda=tienda, usuario=admin, rol=MiembroTienda.Rol.ADMINISTRADOR
        )
        tienda.administrador = admin
        tienda.save()
        self.client.force_login(admin)

        respuesta = self.client.post(
            reverse("multitienda:usuarios_tienda", args=[tienda.slug]),
            {
                "username": "modal_vendedor",
                "first_name": "Luis",
                "last_name": "Pérez",
                "email": "luis@example.com",
                "is_active": "on",
                "clave": "Clave-Segura-2026!",
                "clave2": "Clave-Segura-2026!",
                "rol": MiembroTienda.Rol.VENDEDOR,
            },
        )
        self.assertRedirects(respuesta, reverse("multitienda:usuarios_tienda", args=[tienda.slug]))
        creado = get_user_model().objects.get(username="modal_vendedor")
        self.assertTrue(
            MiembroTienda.objects.filter(tienda=tienda, usuario=creado).exists()
        )

        pagina = self.client.get(reverse("multitienda:usuarios_tienda", args=[tienda.slug]))
        self.assertContains(pagina, f'data-usuario-id="{creado.pk}"')

        respuesta = self.client.post(
            reverse("multitienda:usuarios_tienda", args=[tienda.slug]),
            {
                "usuario_id": str(creado.pk),
                "username": "modal_vendedor",
                "first_name": "Luis Alberto",
                "last_name": "Pérez",
                "email": "luis@example.com",
                "is_active": "on",
                "clave": "",
                "clave2": "",
                "rol": MiembroTienda.Rol.CAJERO,
            },
        )
        self.assertRedirects(respuesta, reverse("multitienda:usuarios_tienda", args=[tienda.slug]))
        creado.refresh_from_db()
        self.assertEqual(creado.first_name, "Luis Alberto")
        self.assertTrue(
            MiembroTienda.objects.filter(
                tienda=tienda, usuario=creado, rol=MiembroTienda.Rol.CAJERO
            ).exists()
        )

        # Un error de validación vuelve a abrir el modal con el formulario.
        respuesta = self.client.post(
            reverse("multitienda:usuarios_tienda", args=[tienda.slug]),
            {
                "username": "modal_vendedor",
                "first_name": "Luis",
                "last_name": "Pérez",
                "email": "luis@example.com",
                "is_active": "on",
                "clave": "corta",
                "clave2": "corta",
                "rol": MiembroTienda.Rol.VENDEDOR,
            },
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(respuesta, 'id="modal-usuario" hidden')
        self.assertContains(respuesta, "data-formulario-usuario")

    def test_las_direcciones_de_la_tienda_llevan_su_nombre_y_son_cortas(self):
        tienda = self._crear_tienda()
        admin = get_user_model().objects.create_user("admin_urls", password="clave-admin")
        MiembroTienda.objects.create(
            tienda=tienda, usuario=admin, rol=MiembroTienda.Rol.ADMINISTRADOR
        )
        tienda.administrador = admin
        tienda.save()
        self.client.force_login(admin)

        self.assertEqual(
            reverse("multitienda:roles_tienda", args=[tienda.slug]),
            f"/panel_usuario/{tienda.slug}/roles/",
        )
        self.assertEqual(
            self.client.get(f"/panel_usuario/{tienda.slug}/roles/").status_code, 200
        )
        self.assertEqual(
            self.client.get("/panel_usuario/otra-tienda/roles/").status_code, 404
        )
        respuesta = self.client.get("/panel_usuario/multitienda/mi-tienda/roles/")
        self.assertRedirects(
            respuesta,
            f"/panel_usuario/{tienda.slug}/roles/",
            status_code=301,
            fetch_redirect_response=False,
        )

    def test_el_listado_de_roles_abre_la_edicion_del_rol_de_la_tienda(self):
        from .servicios import crear_rol_de_tienda

        tienda = self._crear_tienda()
        admin = get_user_model().objects.create_user("admin_roles", password="clave-admin")
        MiembroTienda.objects.create(
            tienda=tienda, usuario=admin, rol=MiembroTienda.Rol.ADMINISTRADOR
        )
        tienda.administrador = admin
        tienda.save()
        self.client.force_login(admin)
        ficha = crear_rol_de_tienda(tienda, "Vendedor")

        ficha.rol.descripcion = "Atiende el mostrador"
        ficha.rol.save(update_fields=["descripcion"])
        listado = self.client.get(reverse("multitienda:roles_tienda", args=[tienda.slug]))
        self.assertContains(
            listado,
            reverse("multitienda:rol_tienda_editar", args=[tienda.slug, ficha.pk]),
        )
        self.assertContains(listado, "Atiende el mostrador")
        self.assertContains(listado, "activo")
        self.assertNotContains(listado, "inactivo")
        edicion = self.client.get(
            reverse("multitienda:rol_tienda_editar", args=[tienda.slug, ficha.pk])
        )
        self.assertEqual(edicion.status_code, 200)
        self.assertContains(edicion, "Vendedor")
        self.assertContains(edicion, 'name="activo"')
        self.assertContains(edicion, "checked")
        self.assertContains(edicion, 'class="permiso-grupo"')
        self.assertContains(edicion, 'data-grupo-leer="0"')
        self.assertContains(edicion, 'class="switch switch-permiso"')

    def test_el_administrador_guarda_un_rol_con_sus_permisos(self):
        tienda = self._crear_tienda()
        admin = get_user_model().objects.create_user("admin_rol_nuevo", password="clave-admin")
        MiembroTienda.objects.create(
            tienda=tienda, usuario=admin, rol=MiembroTienda.Rol.ADMINISTRADOR
        )
        tienda.administrador = admin
        tienda.save()
        self.client.force_login(admin)

        respuesta = self.client.post(
            reverse("multitienda:rol_tienda_nuevo", args=[tienda.slug]),
            {
                "nombre": "Facturador",
                "descripcion": "Emite facturas",
                "activo": "on",
                "leer_facturar": "on",
                "escribir_facturar": "on",
            },
        )
        from personalize_options.models import Permiso

        from .models import RolTienda

        ficha = RolTienda.objects.get(tienda=tienda, nombre="Facturador")
        self.assertRedirects(
            respuesta,
            reverse("multitienda:rol_tienda_editar", args=[tienda.slug, ficha.pk]),
        )
        self.assertTrue(ficha.rol.activo)
        self.assertTrue(
            Permiso.objects.filter(
                rol=ficha.rol, opcion="facturar", nivel="escritura"
            ).exists()
        )
        listado = self.client.get(reverse("multitienda:roles_tienda", args=[tienda.slug]))
        self.assertContains(listado, "activo")
        self.assertNotContains(listado, "inactivo")

    def test_el_usuario_de_la_tienda_entra_a_mi_tienda_si_su_rol_lo_permite(self):
        from personalize_options.models import Permiso

        from .servicios import crear_rol_de_tienda

        tienda = self._crear_tienda()
        admin = get_user_model().objects.create_user("admin_permisos", password="clave-admin")
        MiembroTienda.objects.create(
            tienda=tienda, usuario=admin, rol=MiembroTienda.Rol.ADMINISTRADOR
        )
        tienda.administrador = admin
        tienda.save()

        vendedor = get_user_model().objects.create_user(
            "vendedor_permisos", password="clave-vendedor"
        )
        MiembroTienda.objects.create(
            tienda=tienda, usuario=vendedor, rol=MiembroTienda.Rol.VENDEDOR
        )
        ficha = crear_rol_de_tienda(tienda, "Vendedor")
        Permiso.objects.create(
            rol=ficha.rol, opcion="mi_tienda", nivel="escritura"
        )
        vendedor.roles.set([ficha.rol])
        self.client.force_login(vendedor)

        respuesta = self.client.get(
            reverse("multitienda:mi_tienda", args=[tienda.slug])
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotContains(
            respuesta, reverse("multitienda:usuarios_tienda", args=[tienda.slug])
        )
        self.assertNotContains(
            respuesta, reverse("multitienda:mi_tienda_config", args=[tienda.slug])
        )
        self.assertEqual(
            self.client.get(
                reverse("multitienda:usuarios_tienda", args=[tienda.slug])
            ).status_code,
            403,
        )

        sin_permiso = get_user_model().objects.create_user(
            "sin_mi_tienda", password="clave-sin"
        )
        MiembroTienda.objects.create(
            tienda=tienda, usuario=sin_permiso, rol=MiembroTienda.Rol.VENDEDOR
        )
        vacio = crear_rol_de_tienda(tienda, "Solo facturar")
        sin_permiso.roles.set([vacio.rol])
        self.client.force_login(sin_permiso)
        self.assertEqual(
            self.client.get(
                reverse("multitienda:mi_tienda", args=[tienda.slug])
            ).status_code,
            403,
        )

    def test_el_administrador_no_toca_usuarios_de_otra_tienda(self):
        tienda_a = self._crear_tienda("tienda-a")
        tienda_b = self._crear_tienda("tienda-b")
        admin = get_user_model().objects.create_user("admin_a", password="clave")
        ajeno = get_user_model().objects.create_user("ajeno", password="clave")
        MiembroTienda.objects.create(
            tienda=tienda_a, usuario=admin, rol=MiembroTienda.Rol.ADMINISTRADOR
        )
        MiembroTienda.objects.create(
            tienda=tienda_b, usuario=ajeno, rol=MiembroTienda.Rol.VENDEDOR
        )
        tienda_a.administrador = admin
        tienda_a.save()
        self.client.force_login(admin)

        respuesta = self.client.get(
            reverse("multitienda:usuario_tienda_editar", args=[tienda_a.slug, ajeno.pk])
        )
        self.assertEqual(respuesta.status_code, 404)

    def test_el_pedido_de_la_tienda_genera_su_movimiento_y_ganancia(self):
        tienda = self._crear_tienda(porcentaje="20")
        producto = ProductoTienda.objects.create(
            codigo_principal="P-200",
            descripcion="Mouse",
            tienda=tienda,
            publicado=True,
            precio_web=Decimal("10.00"),
        )
        self.client.post(
            f"/{tienda.slug}/carrito/agregar/",
            {"producto": producto.pk, "cantidad": "2"},
        )
        respuesta = self.client.post(
            f"/{tienda.slug}/confirmar/",
            {"nombre": "Ana Pérez", "email": "ana@example.com"},
        )
        pedido = Pedido.objects.get(tienda=tienda)
        self.assertRedirects(
            respuesta, f"/{tienda.slug}/gracias/{pedido.referencia}/"
        )
        movimiento = MovimientoMonetario.objects.get(tienda=tienda)
        self.assertEqual(movimiento.tipo, MovimientoMonetario.Tipo.VENTA)
        self.assertEqual(movimiento.monto, pedido.total)
        self.assertEqual(movimiento.porcentaje_ganancia, Decimal("20.00"))
        self.assertEqual(
            movimiento.ganancia,
            (pedido.total * Decimal("0.20")).quantize(Decimal("0.01")),
        )

    def test_las_opciones_de_la_plataforma_estan_en_el_menu(self):
        for clave in (
            "control_monetario",
            "tiendas",
            "mi_tienda",
            "usuarios_tienda",
        ):
            self.assertTrue(Opcion.objects.filter(clave=clave, activo=True, en_menu=True).exists())

    def test_el_dueno_genera_enlaces_desde_tiendas_sin_una_opcion_duplicada(self):
        self.assertFalse(Opcion.objects.filter(clave="enlaces_registro").exists())
        menu = self.client.get("/panel_usuario/control/")
        self.assertNotContains(menu, "Enlaces de registro")
        self.assertContains(menu, "/panel_usuario/control/tiendas/")
        control = self.client.get(reverse("multitienda:control"))
        self.assertNotContains(control, "Enlaces de registro")
        self.assertContains(control, reverse("multitienda:tiendas"))
        tiendas = self.client.get(reverse("multitienda:tiendas"))
        self.assertContains(tiendas, "Generar enlace")
        self.assertContains(tiendas, reverse("multitienda:invitacion_nueva"))


    def test_una_tienda_creada_por_el_superadmin_carga_los_datos_del_sri(self):
        from configuracion.models import EmisorDeTienda
        from factec.django.models import ConfiguracionEmisor

        viejo = ConfiguracionEmisor.objects.create(
            nombre="Anterior",
            ambiente=1,
            ruc="1790012345001",
            razon_social="EMPRESA ANTERIOR",
            dir_matriz="QUITO",
            estab="001",
            pto_emi="001",
        )
        self.client.post(
            reverse("multitienda:tienda_nueva"),
            {
                "nombre": "Compuventas",
                "ruc": "0703886697001",
                "slug": "compuventas",
                "descripcion": "Equipos de cómputo",
                "color_primario": "#1570ef",
                "porcentaje_ganancia": "15",
                "activa": "on",
                "admin_username": "admin_compuventas",
                "admin_first_name": "Ana",
                "admin_last_name": "Torres",
                "admin_email": "ana@example.com",
                "admin_password": "Clave-Segura-2026!",
            },
        )
        tienda = Tienda.objects.get(slug="compuventas")
        self.client.force_login(tienda.administrador)

        with patch(
            "configuracion.views.sri_datos.consultar_datos",
            return_value=_resultado_sri("0703886697001"),
        ) as consulta:
            pagina = self.client.get(reverse("configuracion:sri"))
        consulta.assert_called_once_with("0703886697001", timeout=5)
        self.assertEqual(pagina.status_code, 200)
        self.assertIsNone(pagina.context["configuracion"])
        self.assertIsNone(pagina.context["emisor"])
        self.assertTrue(pagina.context["sin_emisor"])
        formulario = pagina.context["formulario"]
        self.assertEqual(formulario["ruc"].value(), "0703886697001")
        self.assertEqual(formulario["razon_social"].value(), "COMPUVENTAS S.A.")
        self.assertEqual(formulario["regimen"].value(), "RIMPE")
        self.assertEqual(formulario["categoria"].value(), "NEGOCIO POPULAR")
        self.assertEqual(formulario["nombre_comercial"].value(), "DIZOF")
        self.assertEqual(formulario["dir_matriz"].value(), "PANAMERICANA Y CARCHI")
        self.assertTrue(formulario["obligado_contabilidad"].value())
        # Lo que el SRI no publica no se inventa: queda para escribirlo.
        self.assertFalse(formulario["dir_establecimiento"].value())
        self.assertFalse(formulario["campos_adicionales"].value())
        self.assertContains(pagina, "Datos del contribuyente cargados desde el SRI")
        self.assertNotContains(pagina, "EMPRESA ANTERIOR")
        self.assertNotContains(pagina, "1790012345001")
        self.assertFalse(EmisorDeTienda.objects.filter(tienda=tienda).exists())
        viejo.refresh_from_db()
        self.assertTrue(viejo.activo)


    def test_el_administrador_de_tienda_entra_al_tablero(self):
        tienda = self._crear_tienda(slug="compuventas")
        admin = get_user_model().objects.create_user(
            "admin_compuventas", password="Clave-Segura-2026!"
        )
        tienda.administrador = admin
        tienda.save(update_fields=["administrador"])
        self.client.logout()
        respuesta = self.client.post(
            "/panel_usuario/entrar/",
            {"username": "admin_compuventas", "password": "Clave-Segura-2026!"},
        )
        self.assertRedirects(respuesta, reverse("facturacion:tablero"))

    def test_al_guardar_la_configuracion_el_mensaje_es_un_modal_claro(self):
        tienda = self._crear_tienda(slug="compuventas")
        admin = get_user_model().objects.create_user(
            "admin_compuventas", password="Clave-Segura-2026!"
        )
        tienda.administrador = admin
        tienda.save(update_fields=["administrador"])
        self.client.force_login(admin)
        respuesta = self.client.post(
            reverse("multitienda:mi_tienda_config", args=[tienda.slug]),
            {
                "nombre": "Compuventas",
                "descripcion": "Equipos de cómputo",
                "color_primario": "#1570ef",
                "whatsapp": "",
            },
            follow=True,
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "data-mensajes-sistema")
        self.assertContains(respuesta, 'data-aviso="success"')
        self.assertContains(respuesta, "vendor/sweetalert2/sweetalert2.all.min.js")
        self.assertContains(respuesta, "js/notificaciones.js")
        self.assertContains(respuesta, "La configuración de «Compuventas» quedó guardada.")
        self.assertNotContains(respuesta, 'class="aviso aviso-success"')
        self.assertNotContains(respuesta, "mensajes-sistema-caja")

class PruebasDelControlMonetario(TestCase):
    def setUp(self):
        self.dueno = get_user_model().objects.create_superuser(
            "dueno", "dueno@example.com", "clave-de-pruebas"
        )
        self.tienda = Tienda.objects.create(nombre="Compuventas", slug="compuventas")
        self.client.force_login(self.dueno)

    def test_el_dueno_ve_el_control_y_el_admin_de_tienda_no(self):
        respuesta = self.client.get(reverse("multitienda:control"))
        self.assertEqual(respuesta.status_code, 200)

        admin = get_user_model().objects.create_user("admin_tienda", password="clave")
        MiembroTienda.objects.create(
            tienda=self.tienda, usuario=admin, rol=MiembroTienda.Rol.ADMINISTRADOR
        )
        self.tienda.administrador = admin
        self.tienda.save()
        from django.test import override_settings

        self.client.force_login(admin)
        with override_settings(PERSONALIZE_OPTIONS={"MODO": "cerrado", "SUPERUSUARIOS_TODO": True}):
            self.assertEqual(self.client.get(reverse("multitienda:control")).status_code, 403)

    def test_el_porcentaje_general_se_cambia_desde_el_control(self):
        anterior = porcentaje_global()
        try:
            respuesta = self.client.post(
                reverse("multitienda:porcentaje_global"), {"porcentaje": "17,5"}
            )
            self.assertRedirects(respuesta, reverse("multitienda:control"))
            self.assertEqual(porcentaje_global(), Decimal("17.50"))
        finally:
            ajustes.poner("multitienda_porcentaje_ganancia", str(anterior))

    def test_la_ganancia_usa_el_porcentaje_de_la_tienda_y_guarda_la_foto(self):
        self.tienda.porcentaje_ganancia = Decimal("20")
        self.tienda.save()
        primero = registrar_venta(
            tienda=self.tienda, monto=Decimal("100.00"), referencia_tipo="prueba", referencia_id=1
        )
        self.assertEqual(primero.ganancia, Decimal("20.00"))
        self.tienda.porcentaje_ganancia = Decimal("25")
        self.tienda.save()
        segundo = registrar_venta(
            tienda=self.tienda, monto=Decimal("100.00"), referencia_tipo="prueba", referencia_id=2
        )
        self.assertEqual(segundo.ganancia, Decimal("25.00"))
        primero.refresh_from_db()
        self.assertEqual(primero.ganancia, Decimal("20.00"))
        self.assertEqual(primero.porcentaje_ganancia, Decimal("20.00"))

    def test_registrar_la_misma_venta_dos_veces_no_duplica(self):
        uno = registrar_venta(
            tienda=self.tienda, monto=Decimal("50.00"), referencia_tipo="factura", referencia_id=9
        )
        dos = registrar_venta(
            tienda=self.tienda, monto=Decimal("50.00"), referencia_tipo="factura", referencia_id=9
        )
        self.assertEqual(uno.pk, dos.pk)
        self.assertEqual(MovimientoMonetario.objects.count(), 1)

    def test_un_egreso_manual_no_genera_ganancia(self):
        respuesta = self.client.post(
            reverse("multitienda:movimiento_nuevo"),
            {
                "tienda": self.tienda.pk,
                "tipo": MovimientoMonetario.Tipo.EGRESO,
                "monto": "50,00",
                "fecha": "2026-10-15",
                "descripcion": "Compra de insumos",
            },
        )
        self.assertRedirects(respuesta, reverse("multitienda:movimiento_nuevo"))
        movimiento = MovimientoMonetario.objects.get(descripcion="Compra de insumos")
        self.assertEqual(movimiento.monto, Decimal("50.00"))
        self.assertEqual(movimiento.ganancia, Decimal("0.00"))

    def test_el_dueno_elimina_una_tienda_sin_movimientos(self):
        temporal = Tienda.objects.create(nombre="Temporal", slug="temporal")
        respuesta = self.client.post(
            reverse("multitienda:tienda_eliminar", args=[temporal.pk])
        )
        self.assertRedirects(respuesta, reverse("multitienda:tiendas"))
        self.assertFalse(Tienda.objects.filter(pk=temporal.pk).exists())

    def test_no_se_elimina_una_tienda_con_movimientos(self):
        registrar_venta(
            tienda=self.tienda,
            monto=Decimal("10.00"),
            referencia_tipo="prueba",
            referencia_id=77,
        )
        respuesta = self.client.post(
            reverse("multitienda:tienda_eliminar", args=[self.tienda.pk])
        )
        self.assertRedirects(
            respuesta, reverse("multitienda:tienda_detalle", args=[self.tienda.pk])
        )
        self.assertTrue(Tienda.objects.filter(pk=self.tienda.pk).exists())

    def test_eliminar_una_tienda_exige_post(self):
        respuesta = self.client.get(
            reverse("multitienda:tienda_eliminar", args=[self.tienda.pk])
        )
        self.assertEqual(respuesta.status_code, 405)


class PruebasDeLaReputacion(TestCase):
    def setUp(self):
        self.tienda = Tienda.objects.create(nombre="Compuventas", slug="compuventas")
        self.producto = ProductoTienda.objects.create(
            codigo_principal="P-300",
            descripcion="Teclado",
            tienda=self.tienda,
            publicado=True,
            precio_web=Decimal("20.00"),
        )

    def _resena(self, calificacion, aprobada=True):
        return Resena.objects.create(
            producto=self.producto,
            nombre="Cliente",
            calificacion=calificacion,
            comentario="Opinión",
            aprobada=aprobada,
        )

    def test_la_reputacion_sale_de_las_resenas_aprobadas(self):
        self._resena(5)
        self._resena(4)
        self._resena(5)
        self._resena(1, aprobada=False)
        datos = reputacion_de_tienda(self.tienda)
        self.assertEqual(datos["total_resenas"], 3)
        self.assertEqual(datos["promedio"], 4.7)
        self.assertEqual(datos["nivel"], "Muy buena")
        self.assertTrue(datos["visible"])
        self.assertEqual(datos["puntaje"], 70)

    def test_la_vitrina_ensena_la_reputacion_de_la_tienda(self):
        self._resena(5)
        self._resena(4)
        respuesta = self.client.get(f"/{self.tienda.slug}/")
        self.assertContains(respuesta, "Reputación de la tienda")
        self.assertContains(respuesta, "Muy buena")

    def test_la_vitrina_muestra_la_tienda_nueva_con_su_nombre(self):
        respuesta = self.client.get(f"/{self.tienda.slug}/")
        self.assertContains(respuesta, "Compuventas")
        self.assertContains(respuesta, "Sin reseñas todavía")
        self.assertContains(respuesta, "☆☆☆☆☆")

    def test_la_vitrina_respeta_el_minimo_de_resenas(self):
        self._resena(5)
        anterior = ajustes.entero("reputacion_minimo_resenas", 1)
        try:
            ajustes.poner("reputacion_minimo_resenas", "5")
            self.assertFalse(reputacion_de_tienda(self.tienda)["visible"])
            respuesta = self.client.get(f"/{self.tienda.slug}/")
            self.assertNotContains(respuesta, "Reputación de la tienda")
        finally:
            ajustes.poner("reputacion_minimo_resenas", str(anterior))

    def test_el_dueño_ve_la_reputacion_en_el_panel_de_tiendas(self):
        self._resena(3)
        dueno = get_user_model().objects.create_superuser(
            "dueno", "dueno@example.com", "clave-de-pruebas"
        )
        self.client.force_login(dueno)
        respuesta = self.client.get(
            reverse("multitienda:tienda_detalle", args=[self.tienda.pk])
        )
        self.assertContains(respuesta, "Reputación de Compuventas")
        self.assertContains(respuesta, "Buena")


class PruebasDeEnlacesDeRegistro(TestCase):
    """El superadmin genera un enlace con el RUC y el primero que lo usa es el admin."""

    def setUp(self):
        self.dueno = get_user_model().objects.create_superuser(
            "dueno-enlaces", "dueno@example.com", "clave-de-pruebas"
        )
        self.client.force_login(self.dueno)
        self.ruc = "0703886697001"

    def _generar(self, ruc=None):
        ruc = ruc or self.ruc
        with patch(
            "multitienda.views.verificar_ruc_en_sri",
            return_value=(_resultado_sri(ruc), ""),
        ):
            return self.client.post(
                reverse("multitienda:invitacion_nueva"),
                {"ruc": ruc, "email": "vendedor@example.com", "accion": "generar"},
            )

    def _datos_registro(self, **extra):
        datos = {
            "ruc": self.ruc,
            "nombre": "Compuventas",
            "slug": "compuventas",
            "descripcion": "Equipos de cómputo",
            "color_primario": "#1570ef",
            "username": "admin_compuventas",
            "first_name": "Ana",
            "last_name": "Torres",
            "email": "ana@example.com",
            "clave": "Clave-Segura-2026!",
            "clave2": "Clave-Segura-2026!",
            "confirmar_datos": "on",
        }
        datos.update(extra)
        return datos

    def test_el_superadmin_genera_un_enlace_unico_atado_al_ruc(self):
        from .models import InvitacionTienda
        from .servicios import generar_invitacion

        self._generar()
        invitacion = InvitacionTienda.objects.get(ruc=self.ruc)
        self.assertEqual(invitacion.estado, InvitacionTienda.Estado.PENDIENTE)
        self.assertTrue(invitacion.token)
        self.assertEqual(invitacion.url_registro, f"/registro/{invitacion.token}/")
        # Volver a pedirlo para el mismo RUC devuelve el mismo enlace.
        self.assertEqual(generar_invitacion(self.ruc, self.dueno).pk, invitacion.pk)

        self.client.logout()
        pagina = self.client.get(invitacion.url_registro)
        self.assertEqual(pagina.status_code, 200)
        self.assertContains(pagina, self.ruc)
        self.assertContains(pagina, 'data-color-selector')
        self.assertContains(pagina, 'value="#1570ef"')

    def test_el_enlace_recorta_los_datos_largos_del_sri(self):
        from .models import InvitacionTienda

        resultado = _resultado_sri(self.ruc)
        resultado.datos.actividad_economica = "ACTIVIDAD " * 100
        resultado.datos.dir_matriz = "DIRECCION " * 100
        resultado.datos.nombre_comercial = "NOMBRE " * 100
        with patch(
            "multitienda.views.verificar_ruc_en_sri",
            return_value=(resultado, ""),
        ):
            respuesta = self.client.post(
                reverse("multitienda:invitacion_nueva"),
                {"ruc": self.ruc, "email": "vendedor@example.com", "accion": "generar"},
            )
        self.assertRedirects(respuesta, reverse("multitienda:tiendas"))
        invitacion = InvitacionTienda.objects.get(ruc=self.ruc)
        self.assertEqual(len(invitacion.actividad_economica), 300)
        self.assertEqual(len(invitacion.dir_matriz), 300)
        self.assertEqual(len(invitacion.nombre_comercial), 300)

    def test_el_enlace_registra_la_tienda_y_su_primer_usuario_administrador(self):
        from .models import InvitacionTienda

        self._generar()
        invitacion = InvitacionTienda.objects.get(ruc=self.ruc)
        self.client.logout()
        respuesta = self.client.post(
            invitacion.url_registro, self._datos_registro()
        )
        tienda = Tienda.objects.get(ruc=self.ruc)
        self.assertRedirects(
            respuesta,
            reverse("multitienda:mi_tienda", args=[tienda.slug]),
            fetch_redirect_response=False,
        )
        self.assertEqual(tienda.nombre, "Compuventas")
        self.assertEqual(tienda.slug, "compuventas")
        admin = get_user_model().objects.get(username="admin_compuventas")
        self.assertEqual(tienda.administrador, admin)
        self.assertFalse(admin.is_superuser)
        self.assertFalse(admin.is_staff)
        self.assertTrue(admin.is_active)
        self.assertTrue(admin.check_password("Clave-Segura-2026!"))
        self.assertTrue(
            MiembroTienda.objects.filter(
                tienda=tienda, usuario=admin, rol=MiembroTienda.Rol.ADMINISTRADOR
            ).exists()
        )
        self.assertTrue(
            admin.roles.filter(
                de_tienda__tienda=tienda, de_tienda__nombre="Administrador de tienda"
            ).exists()
        )

        # El enlace es de un solo uso: ya no vuelve a abrir el formulario.
        # (Con la sesión recién iniciada, la ruta pública sigue respondiendo 410.)
        self.assertEqual(self.client.get(invitacion.url_registro).status_code, 410)
        invitacion.refresh_from_db()
        self.assertEqual(invitacion.estado, InvitacionTienda.Estado.USADO)
        self.assertEqual(invitacion.usuario, admin)
        self.assertEqual(invitacion.tienda, tienda)

    def test_el_menu_de_la_tienda_no_repite_el_titulo_de_configuracion(self):
        from .models import InvitacionTienda

        self._generar()
        invitacion = InvitacionTienda.objects.get(ruc=self.ruc)
        self.client.logout()
        self.client.post(invitacion.url_registro, self._datos_registro())
        tienda = Tienda.objects.get(ruc=self.ruc)
        admin = tienda.administrador
        self.client.force_login(admin)
        pagina = self.client.get(
            reverse("multitienda:roles_tienda", args=[tienda.slug])
        ).content.decode()
        self.assertNotIn("menu-subtitulo", pagina)
        self.assertIn(f"/panel_usuario/{tienda.slug}/roles/", pagina)
        self.assertIn(f"/panel_usuario/{tienda.slug}/usuarios/", pagina)
        self.assertIn(f"/panel_usuario/{tienda.slug}/configuracion/", pagina)

    def test_el_administrador_de_tienda_no_controla_las_metricas_ni_crea_tiendas(self):
        from personalize_options.models import Permiso

        self._generar()
        from .models import InvitacionTienda

        invitacion = InvitacionTienda.objects.get(ruc=self.ruc)
        self.client.logout()
        self.client.post(invitacion.url_registro, self._datos_registro())
        tienda = Tienda.objects.get(ruc=self.ruc)
        admin = get_user_model().objects.get(username="admin_compuventas")
        rol = admin.roles.get(de_tienda__nombre="Administrador de tienda")

        self.assertTrue(
            Permiso.objects.filter(rol=rol, opcion="facturar", nivel="escritura").exists()
        )
        self.assertTrue(
            Permiso.objects.filter(rol=rol, opcion="contabilidad", nivel="escritura").exists()
        )
        self.assertFalse(
            Permiso.objects.filter(rol=rol, opcion="control_monetario").exists()
        )
        self.assertFalse(Permiso.objects.filter(rol=rol, opcion="tiendas").exists())
        self.assertFalse(
            Permiso.objects.filter(rol=rol, opcion="enlaces_registro").exists()
        )

        self.client.force_login(admin)
        self.assertEqual(
            self.client.get(reverse("multitienda:control")).status_code, 403
        )
        self.assertEqual(
            self.client.get(reverse("multitienda:tiendas")).status_code, 403
        )
        self.assertEqual(
            self.client.get(reverse("multitienda:tienda_nueva")).status_code, 403
        )
        self.assertEqual(
            self.client.get(reverse("multitienda:invitacion_nueva")).status_code, 403
        )
        menu = self.client.get(
            reverse("multitienda:mi_tienda", args=[tienda.slug])
        ).content.decode()
        self.assertNotIn("Enlaces de registro", menu)
        self.assertNotIn("/panel_usuario/control/tiendas/#enlaces-registro", menu)
        self.assertEqual(
            self.client.get(
                reverse("multitienda:mi_tienda", args=[tienda.slug])
            ).status_code,
            200,
        )

    def test_el_enlace_rechaza_un_ruc_distinto_al_generado(self):
        from .models import InvitacionTienda

        self._generar()
        invitacion = InvitacionTienda.objects.get(ruc=self.ruc)
        self.client.logout()
        respuesta = self.client.post(
            invitacion.url_registro,
            self._datos_registro(ruc="1710034065001"),
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(Tienda.objects.filter(ruc="1710034065001").exists())
        invitacion.refresh_from_db()
        self.assertEqual(invitacion.estado, InvitacionTienda.Estado.PENDIENTE)

    def test_un_ruc_solo_puede_tener_una_tienda(self):
        from django.core.exceptions import ValidationError

        from .models import InvitacionTienda
        from .servicios import generar_invitacion

        self._generar()
        invitacion = InvitacionTienda.objects.get(ruc=self.ruc)
        self.client.logout()
        self.client.post(invitacion.url_registro, self._datos_registro())
        with self.assertRaises(ValidationError):
            generar_invitacion(self.ruc, self.dueno)

    def test_revocar_el_enlace_lo_deja_sin_efecto(self):
        from .models import InvitacionTienda
        from .servicios import revocar_invitacion

        self._generar()
        invitacion = InvitacionTienda.objects.get(ruc=self.ruc)
        revocar_invitacion(invitacion)
        self.client.logout()
        self.assertIn(self.client.get(invitacion.url_registro).status_code, (404, 410))
        self.client.force_login(self.dueno)
        respuesta = self.client.post(
            reverse("multitienda:invitacion_revocar", args=[invitacion.pk])
        )
        self.assertRedirects(respuesta, reverse("multitienda:tiendas"))

    def test_el_administrador_configura_los_datos_de_su_tienda(self):
        from .models import InvitacionTienda

        self._generar()
        invitacion = InvitacionTienda.objects.get(ruc=self.ruc)
        self.client.logout()
        self.client.post(invitacion.url_registro, self._datos_registro())
        admin = get_user_model().objects.get(username="admin_compuventas")
        tienda = Tienda.objects.get(ruc=self.ruc)
        self.client.force_login(admin)
        pagina = self.client.get(
            reverse("multitienda:mi_tienda_config", args=[tienda.slug])
        )
        self.assertEqual(pagina.status_code, 200)
        self.assertContains(pagina, 'data-color-selector')
        self.assertContains(pagina, 'value="#1570ef"')
        self.assertContains(pagina, 'name="whatsapp"')
        respuesta = self.client.post(
            reverse("multitienda:mi_tienda_config", args=[tienda.slug]),
            {
                "nombre": "Compuventas Ecuador",
                "descripcion": "Tecnología",
                "color_primario": "#ff5500",
                "whatsapp": "+593 999 999 999",
            },
        )
        self.assertRedirects(
            respuesta, reverse("multitienda:mi_tienda_config", args=[tienda.slug])
        )
        tienda = Tienda.objects.get(ruc=self.ruc)
        self.assertEqual(tienda.nombre, "Compuventas Ecuador")
        self.assertEqual(tienda.color_primario, "#ff5500")
        self.assertEqual(tienda.whatsapp, "+593 999 999 999")
        self.assertEqual(tienda.whatsapp_digitos, "593999999999")
        pagina = self.client.get(
            reverse("multitienda:mi_tienda_config", args=[tienda.slug])
        )
        self.assertContains(pagina, 'value="#ff5500"')

    def test_el_superadmin_no_entra_a_mi_tienda_y_se_le_lleva_al_control(self):
        respuesta = self.client.get(
            reverse("multitienda:mi_tienda", args=["compuventas"])
        )
        self.assertRedirects(respuesta, reverse("multitienda:control"))
        menu = self.client.get(reverse("multitienda:control")).content.decode()
        self.assertNotIn("/panel_usuario/compuventas/", menu)

    def test_el_superadmin_al_entrar_va_al_control_monetario(self):
        self.client.logout()
        respuesta = self.client.post(
            reverse("entrar"),
            {"username": self.dueno.username, "password": "clave-de-pruebas"},
        )
        self.assertRedirects(respuesta, reverse("multitienda:control"))

    def test_el_color_de_la_tienda_se_aplica_en_su_vitrina_y_en_el_panel(self):
        tienda = Tienda.objects.create(
            nombre="Compuventas",
            slug="compuventas",
            color_primario="#ff5500",
        )
        admin = get_user_model().objects.create_user("admin-color", password="x")
        tienda.administrador = admin
        tienda.save()

        vitrina = self.client.get(f"/{tienda.slug}/")
        self.assertContains(vitrina, "--marca: #ff5500;")
        self.assertContains(vitrina, "--marca-tinte: #ffeee6;")

        self.client.force_login(admin)
        panel = self.client.get("/panel_usuario/catalogos/productos/")
        self.assertContains(panel, "--marca: #ff5500;")
        self.assertContains(panel, "--marca-tinte: #ffeee6;")
        self.assertContains(panel, "--marca-osc: #d14600;")

    def test_la_tienda_nueva_carga_su_sri_y_no_ve_el_de_otra(self):
        from configuracion.models import EmisorDeTienda
        from factec.django.models import ConfiguracionEmisor

        viejo = ConfiguracionEmisor.objects.create(
            nombre="Anterior",
            ambiente=1,
            ruc="1790012345001",
            razon_social="EMPRESA ANTERIOR",
            dir_matriz="QUITO",
            estab="001",
            pto_emi="001",
        )
        self._generar()
        from .models import InvitacionTienda

        invitacion = InvitacionTienda.objects.get(ruc=self.ruc)
        self.client.logout()
        self.client.post(invitacion.url_registro, self._datos_registro())
        tienda = Tienda.objects.get(ruc=self.ruc)
        admin = tienda.administrador
        self.client.force_login(admin)

        def respuesta_para(ruc, **kwargs):
            razon = "COMPUVENTAS S.A." if ruc == self.ruc else "OTRA TIENDA S.A."
            return _resultado_sri(ruc, razon)

        with patch(
            "configuracion.views.sri_datos.consultar_datos",
            side_effect=respuesta_para,
        ):
            pagina = self.client.get(reverse("configuracion:sri"))
            self.assertEqual(pagina.status_code, 200)
            self.assertIsNone(pagina.context["configuracion"])
            self.assertIsNone(pagina.context["emisor"])
            formulario = pagina.context["formulario"]
            self.assertEqual(formulario["ruc"].value(), self.ruc)
            self.assertEqual(formulario["razon_social"].value(), "COMPUVENTAS S.A.")
            self.assertEqual(formulario["nombre_comercial"].value(), "DIZOF")
            self.assertEqual(formulario["dir_matriz"].value(), "PANAMERICANA Y CARCHI")
            self.assertContains(pagina, "Datos del contribuyente cargados desde el SRI")
            self.assertNotContains(pagina, "EMPRESA ANTERIOR")
            self.assertNotContains(pagina, "1790012345001")

            # Pedir por parámetro la configuración global tampoco la muestra.
            pagina = self.client.get(reverse("configuracion:sri"), {"c": viejo.pk})
            self.assertEqual(pagina.status_code, 200)
            self.assertIsNone(pagina.context["configuracion"])
            self.assertEqual(
                pagina.context["formulario"]["razon_social"].value(),
                "COMPUVENTAS S.A.",
            )
            self.assertNotContains(pagina, "EMPRESA ANTERIOR")

            respuesta = self.client.post(
                reverse("configuracion:sri"),
                {
                    "paso": "1",
                    "consultar_sri": "on",
                    "ruc": self.ruc,
                    "razon_social": "COMPUVENTAS S.A.",
                    "dir_matriz": "AV. SIEMPRE VIVA",
                    "nombre_comercial": "",
                    "dir_establecimiento": "",
                    "regimen": "RIMPE",
                    "categoria": "NEGOCIO POPULAR",
                    "contribuyente_especial": "",
                    "agente_retencion": "",
                    "campos_adicionales": "",
                },
            )
            self.assertEqual(respuesta.status_code, 302)

        nueva = ConfiguracionEmisor.objects.get(ruc=self.ruc)
        self.assertFalse(nueva.activo)
        self.assertEqual(nueva.razon_social, "COMPUVENTAS S.A.")
        self.assertEqual(nueva.regimen, "RIMPE")
        self.assertEqual(nueva.categoria, "NEGOCIO POPULAR")
        self.assertEqual(nueva.nombre_comercial, "DIZOF")
        self.assertTrue(
            EmisorDeTienda.objects.filter(
                tienda=tienda, configuracion=nueva, activo=True
            ).exists()
        )
        viejo.refresh_from_db()
        self.assertTrue(viejo.activo)

        # Otra tienda nueva trae los datos de su propio RUC, no los de esta.
        self.client.force_login(self.dueno)
        otro_ruc = "1710034065001"
        self._generar(ruc=otro_ruc)
        otra = InvitacionTienda.objects.get(ruc=otro_ruc)
        self.client.logout()
        self.client.post(
            otra.url_registro,
            self._datos_registro(
                ruc=otro_ruc,
                nombre="Otra Tienda",
                slug="otra-tienda",
                username="admin_otra",
                email="otra@example.com",
            ),
        )
        tienda_b = Tienda.objects.get(ruc=otro_ruc)
        self.client.force_login(tienda_b.administrador)
        with patch(
            "configuracion.views.sri_datos.consultar_datos",
            return_value=_resultado_sri(
                otro_ruc,
                "OTRA TIENDA S.A.",
                nombre_comercial="OTRA FANTASIA",
                dir_matriz="DIRECCION DE OTRA",
            ),
        ):
            pagina = self.client.get(reverse("configuracion:sri"), {"c": nueva.pk})
        self.assertEqual(pagina.status_code, 200)
        self.assertIsNone(pagina.context["configuracion"])
        formulario = pagina.context["formulario"]
        self.assertEqual(formulario["ruc"].value(), otro_ruc)
        self.assertEqual(formulario["razon_social"].value(), "OTRA TIENDA S.A.")
        self.assertEqual(formulario["nombre_comercial"].value(), "OTRA FANTASIA")
        self.assertEqual(formulario["dir_matriz"].value(), "DIRECCION DE OTRA")
        self.assertNotContains(pagina, "COMPUVENTAS S.A.")
        self.assertFalse(EmisorDeTienda.objects.filter(tienda=tienda_b).exists())

    def test_si_el_sri_falla_la_tienda_nueva_solo_trae_su_ruc(self):
        from factec.excepciones import ErrorFacturacion

        self._generar()
        from .models import InvitacionTienda

        invitacion = InvitacionTienda.objects.get(ruc=self.ruc)
        self.client.logout()
        self.client.post(invitacion.url_registro, self._datos_registro())
        tienda = Tienda.objects.get(ruc=self.ruc)
        self.client.force_login(tienda.administrador)

        with patch(
            "configuracion.views.sri_datos.consultar_datos",
            side_effect=ErrorFacturacion("sin red"),
        ):
            pagina = self.client.get(reverse("configuracion:sri"))
        self.assertEqual(pagina.status_code, 200)
        formulario = pagina.context["formulario"]
        self.assertEqual(formulario["ruc"].value(), self.ruc)
        self.assertFalse(formulario["razon_social"].value())
        self.assertFalse(formulario["nombre_comercial"].value())
        self.assertFalse(formulario["dir_matriz"].value())
        self.assertFalse(formulario["regimen"].value())
        self.assertFalse(formulario["obligado_contabilidad"].value())
        self.assertContains(pagina, "No se pudo consultar el RUC")

    def test_la_verificacion_muestra_los_datos_antes_de_generar_el_enlace(self):
        from .models import InvitacionTienda

        verificacion = (_resultado_sri(self.ruc), "")
        with patch(
            "multitienda.views.verificar_ruc_en_sri", return_value=verificacion
        ):
            pagina = self.client.get(reverse("multitienda:invitacion_nueva"))
            self.assertEqual(pagina.status_code, 200)
            self.assertContains(pagina, "Verificar RUC en el SRI")
            respuesta = self.client.post(
                reverse("multitienda:invitacion_nueva"),
                {"ruc": self.ruc, "email": "vendedor@example.com", "accion": "verificar"},
            )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "COMPUVENTAS S.A.")
        self.assertContains(respuesta, "DIZOF")
        self.assertContains(respuesta, "PANAMERICANA Y CARCHI")
        self.assertContains(respuesta, "ACTIVO")
        self.assertContains(respuesta, "Puede generar el enlace de registro")
        self.assertContains(respuesta, 'value="generar"')
        self.assertFalse(InvitacionTienda.objects.exists())

        with patch(
            "multitienda.views.verificar_ruc_en_sri", return_value=verificacion
        ):
            respuesta = self.client.post(
                reverse("multitienda:invitacion_nueva"),
                {"ruc": self.ruc, "email": "vendedor@example.com", "accion": "generar"},
            )
        self.assertRedirects(respuesta, reverse("multitienda:tiendas"))
        invitacion = InvitacionTienda.objects.get(
            ruc=self.ruc, estado=InvitacionTienda.Estado.PENDIENTE
        )
        self.assertEqual(invitacion.razon_social, "COMPUVENTAS S.A.")
        self.assertEqual(invitacion.nombre_comercial, "DIZOF")
        self.assertEqual(invitacion.dir_matriz, "PANAMERICANA Y CARCHI")
        self.assertEqual(invitacion.estado_ruc, "ACTIVO")

    def test_no_genera_enlace_si_el_ruc_no_esta_activo(self):
        from .models import InvitacionTienda

        resultado = _resultado_sri(
            self.ruc, "EMPRESA CERRADA", estado="CERRADO"
        )
        problema = (
            f"El RUC {self.ruc} figura con estado «CERRADO» en el SRI. "
            "Solo se puede generar el enlace para un RUC activo y no cerrado."
        )
        with patch(
            "multitienda.views.verificar_ruc_en_sri",
            return_value=(resultado, problema),
        ):
            respuesta = self.client.post(
                reverse("multitienda:invitacion_nueva"),
                {"ruc": self.ruc, "email": "vendedor@example.com", "accion": "generar"},
            )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "EMPRESA CERRADA")
        self.assertContains(respuesta, "CERRADO")
        self.assertContains(respuesta, "No se puede generar el enlace")
        self.assertNotContains(respuesta, 'value="generar"')
        self.assertFalse(InvitacionTienda.objects.exists())

    def test_si_el_sri_no_responde_no_se_genera_el_enlace(self):
        from .models import InvitacionTienda

        with patch(
            "multitienda.views.verificar_ruc_en_sri",
            return_value=(
                None,
                "No se pudo consultar el RUC en el SRI: sin red",
            ),
        ):
            respuesta = self.client.post(
                reverse("multitienda:invitacion_nueva"),
                {"ruc": self.ruc, "email": "vendedor@example.com", "accion": "verificar"},
            )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "No se pudo consultar el RUC en el SRI")
        self.assertNotContains(respuesta, 'value="generar"')
        self.assertFalse(InvitacionTienda.objects.exists())

    def test_verificar_ruc_en_sri_activo_e_inactivo(self):
        from factec.excepciones import ErrorFacturacion

        from .servicios import verificar_ruc_en_sri

        with patch(
            "factec.django.sri_datos.consultar_datos",
            return_value=_resultado_sri(self.ruc),
        ):
            resultado, problema = verificar_ruc_en_sri(self.ruc)
        self.assertIsNotNone(resultado)
        self.assertEqual(problema, "")

        inactivo = _resultado_sri(
            self.ruc, "EMPRESA CERRADA", estado="CERRADO"
        )
        with patch(
            "factec.django.sri_datos.consultar_datos", return_value=inactivo
        ):
            resultado, problema = verificar_ruc_en_sri(self.ruc)
        self.assertIsNotNone(resultado)
        self.assertIn("CERRADO", problema)
        self.assertIn("no cerrado", problema)

        with patch(
            "factec.django.sri_datos.consultar_datos",
            side_effect=ErrorFacturacion("sin red"),
        ):
            resultado, problema = verificar_ruc_en_sri(self.ruc)
        self.assertIsNone(resultado)
        self.assertIn("No se pudo consultar el RUC en el SRI", problema)

        with patch(
            "factec.django.sri_datos.consultar_datos",
            return_value=_resultado_sri(self.ruc, encontrado=False),
        ):
            resultado, problema = verificar_ruc_en_sri(self.ruc)
        self.assertIsNone(resultado)
        self.assertIn("no devolvió datos", problema)

    def test_el_enlace_muestra_los_datos_verificados_y_precarga_la_tienda(self):
        from .models import InvitacionTienda

        self._generar()
        invitacion = InvitacionTienda.objects.get(ruc=self.ruc)
        self.client.logout()
        pagina = self.client.get(invitacion.url_registro)
        self.assertEqual(pagina.status_code, 200)
        self.assertContains(pagina, "Datos verificados en el SRI")
        self.assertContains(pagina, "COMPUVENTAS S.A.")
        self.assertContains(pagina, "DIZOF")
        self.assertContains(pagina, "PANAMERICANA Y CARCHI")
        self.assertContains(pagina, "ACTIVO")
        self.assertContains(pagina, "¡Bienvenido! Su tienda está a un paso de abrir")
        formulario = pagina.context["formulario"]
        self.assertEqual(formulario["nombre"].value(), "DIZOF")
        self.assertEqual(formulario["slug"].value(), "dizof")
        self.assertIn("confirmar_datos", formulario.fields)

    def test_no_registra_sin_confirmar_los_datos(self):
        from .models import InvitacionTienda

        self._generar()
        invitacion = InvitacionTienda.objects.get(ruc=self.ruc)
        self.client.logout()
        datos = self._datos_registro()
        datos.pop("confirmar_datos")
        respuesta = self.client.post(invitacion.url_registro, datos)
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Confirme que los datos son correctos")
        self.assertFalse(Tienda.objects.filter(ruc=self.ruc).exists())
        invitacion.refresh_from_db()
        self.assertEqual(invitacion.estado, InvitacionTienda.Estado.PENDIENTE)

    def test_al_activar_la_tienda_muestra_un_mensaje_de_bienvenida(self):
        from .models import InvitacionTienda

        self._generar()
        invitacion = InvitacionTienda.objects.get(ruc=self.ruc)
        self.client.logout()
        respuesta = self.client.post(
            invitacion.url_registro, self._datos_registro(), follow=True
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "¡Bienvenido, Ana!")
        self.assertContains(respuesta, "quedó activada con su usuario administrador")
        self.assertContains(respuesta, "empezar a vender")

    def test_el_enlace_generado_se_envia_por_correo(self):
        from django.core import mail

        from .models import InvitacionTienda

        self._generar()
        self.assertEqual(len(mail.outbox), 1)
        correo = mail.outbox[0]
        self.assertEqual(correo.to, ["vendedor@example.com"])
        self.assertIn("Tu tienda está lista para activarse", correo.subject)
        invitacion = InvitacionTienda.objects.get(ruc=self.ruc)
        self.assertIn(invitacion.url_registro, correo.body)
        html = correo.alternatives[0][0]
        self.assertIn("Activar mi tienda", html)
        self.assertIn(invitacion.url_registro, html)

    def test_el_registro_envia_correo_de_confirmacion(self):
        from django.core import mail

        from .models import InvitacionTienda

        self._generar()
        invitacion = InvitacionTienda.objects.get(ruc=self.ruc)
        mail.outbox.clear()
        self.client.logout()
        respuesta = self.client.post(
            invitacion.url_registro, self._datos_registro()
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        correo = mail.outbox[0]
        self.assertEqual(correo.to, ["ana@example.com"])
        self.assertIn("Compuventas", correo.subject)
        html = correo.alternatives[0][0]
        self.assertIn("¡Tu tienda ya está en línea!", html)
        self.assertIn("/compuventas/", html)

    def test_la_tienda_creada_desde_control_envia_correo_al_administrador(self):
        from django.core import mail

        respuesta = self.client.post(
            reverse("multitienda:tienda_nueva"),
            {
                "nombre": "Compuventas",
                "ruc": "0703886697001",
                "slug": "compuventas",
                "descripcion": "Equipos de cómputo",
                "color_primario": "#1570ef",
                "porcentaje_ganancia": "15",
                "activa": "on",
                "admin_username": "admin_compuventas",
                "admin_first_name": "Ana",
                "admin_last_name": "Torres",
                "admin_email": "ana@example.com",
                "admin_password": "Clave-Segura-2026!",
            },
        )
        self.assertEqual(respuesta.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["ana@example.com"])
        self.assertIn("Compuventas", mail.outbox[0].subject)
        self.assertIn("¡Tu tienda ya está en línea!", mail.outbox[0].alternatives[0][0])

    def test_el_dueno_envia_bienvenida_a_todas_las_tiendas(self):
        from django.contrib.auth import get_user_model
        from django.core import mail

        tienda = Tienda.objects.create(nombre="Compuventas", slug="compuventas-bienvenida")
        admin = get_user_model().objects.create_user(
            "admin-bienvenida", email="admin@compuventas.ec", password="Clave-Segura-2026!"
        )
        tienda.administrador = admin
        tienda.save(update_fields=["administrador"])
        respuesta = self.client.post(reverse("multitienda:tienda_bienvenida"))
        self.assertRedirects(respuesta, reverse("multitienda:tiendas"))
        self.assertTrue(any("admin@compuventas.ec" in correo.to for correo in mail.outbox))
        bienvenida = next(
            correo for correo in mail.outbox if "admin@compuventas.ec" in correo.to
        )
        self.assertIn("Bienvenido a Factiz", bienvenida.subject)
        self.assertIn("Facturación electrónica", bienvenida.alternatives[0][0])

    def test_el_dueno_envia_correo_personalizado_con_plantilla(self):
        from django.core import mail

        respuesta = self.client.post(
            reverse("multitienda:correos"),
            {
                "destinatarios": "correo",
                "correo": "cliente@example.com",
                "asunto": "Nueva colección",
                "mensaje": "Hola **cliente**\n\n[Ver catálogo](https://factiz.com.ec/) <script>alert(1)</script>",
            },
        )
        self.assertRedirects(respuesta, reverse("multitienda:correos"))
        self.assertEqual(len(mail.outbox), 1)
        correo = mail.outbox[0]
        self.assertEqual(correo.to, ["cliente@example.com"])
        self.assertEqual(correo.subject, "Nueva colección")
        html = correo.alternatives[0][0]
        self.assertIn("Nueva colección", html)
        self.assertIn("<strong>cliente</strong>", html)
        self.assertIn("https://factiz.com.ec/", html)
        self.assertNotIn("<script>", html)
        self.assertIn("logo-correo.png", html)


class PruebasDeCorreosDeTienda(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model

        from .models import MiembroTienda

        self.admin = get_user_model().objects.create_user(
            "admin-correos",
            email="admin@compuventas.ec",
            password="Clave-Segura-2026!",
        )
        self.tienda = Tienda.objects.create(
            nombre="Compuventas", slug="compuventas", activa=True
        )
        self.tienda.administrador = self.admin
        self.tienda.save(update_fields=["administrador"])
        MiembroTienda.objects.create(
            tienda=self.tienda,
            usuario=self.admin,
            rol=MiembroTienda.Rol.ADMINISTRADOR,
            activo=True,
        )
        self.client.force_login(self.admin)

    def _pedido(self, email="ana@example.com"):
        from tienda.models import Pedido

        return Pedido.objects.create(
            tienda=self.tienda, nombre="Ana Pérez", email=email
        )

    def test_la_pagina_de_correos_de_la_tienda_carga(self):
        respuesta = self.client.get(
            reverse("multitienda:correos_tienda", args=[self.tienda.slug])
        )
        self.assertEqual(respuesta.status_code, 200)
        self.assertContains(respuesta, "Bienvenida a mis compradores")
        self.assertContains(respuesta, "Correo personalizado")

    def test_la_tienda_envia_bienvenida_a_sus_compradores(self):
        from django.core import mail

        self._pedido()
        respuesta = self.client.post(
            reverse("multitienda:correos_tienda", args=[self.tienda.slug]),
            {"accion": "bienvenida"},
        )
        self.assertRedirects(
            respuesta,
            reverse("multitienda:correos_tienda", args=[self.tienda.slug]),
        )
        self.assertEqual(len(mail.outbox), 1)
        correo = mail.outbox[0]
        self.assertEqual(correo.to, ["ana@example.com"])
        self.assertIn("Bienvenido a Compuventas", correo.subject)
        html = correo.alternatives[0][0]
        self.assertIn("Factiz", html)
        self.assertIn("logo-correo.png", html)
        self.assertIn("Compuventas", html)
        self.assertIn("¡Bienvenido a Compuventas!", html)

    def test_la_tienda_envia_correo_personalizado_con_su_identidad(self):
        from django.core import mail

        self._pedido()
        respuesta = self.client.post(
            reverse("multitienda:correos_tienda", args=[self.tienda.slug]),
            {
                "destinatarios": "compradores_tienda",
                "asunto": "Ofertas de la semana",
                "mensaje": "Hola, tenemos **ofertas** para usted.",
            },
        )
        self.assertRedirects(
            respuesta,
            reverse("multitienda:correos_tienda", args=[self.tienda.slug]),
        )
        self.assertEqual(len(mail.outbox), 1)
        html = mail.outbox[0].alternatives[0][0]
        self.assertIn("Ofertas de la semana", html)
        self.assertIn("<strong>ofertas</strong>", html)
        self.assertIn("Compuventas", html)
        self.assertIn("logo-correo.png", html)

    def test_el_superadmin_envia_correo_a_una_tienda_especifica(self):
        from django.contrib.auth import get_user_model
        from django.core import mail

        self._pedido()
        dueno = get_user_model().objects.create_superuser(
            "dueno-correo-tienda",
            "dueno-correo-tienda@example.com",
            "clave-de-pruebas",
        )
        self.client.force_login(dueno)
        listado = self.client.get(reverse("multitienda:tiendas"))
        self.assertContains(
            listado,
            reverse("multitienda:tienda_correos", args=[self.tienda.pk]),
        )
        url = reverse("multitienda:tienda_correos", args=[self.tienda.pk])
        respuesta = self.client.post(
            url,
            {
                "destinatarios": "compradores_tienda",
                "asunto": "Novedades de Compuventas",
                "mensaje": "Hola, hay **novedades**.",
            },
        )
        self.assertRedirects(respuesta, url)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["ana@example.com"])
        self.assertIn("Novedades de Compuventas", mail.outbox[0].subject)
        self.assertIn("Compuventas", mail.outbox[0].alternatives[0][0])

    def test_el_boton_de_la_tarjeta_envia_bienvenida_a_la_tienda(self):
        from django.contrib.auth import get_user_model
        from django.core import mail

        dueno = get_user_model().objects.create_superuser(
            "dueno-bienvenida-tienda",
            "dueno-bienvenida-tienda@example.com",
            "clave-de-pruebas",
        )
        self.client.force_login(dueno)
        url = reverse("multitienda:tienda_correos", args=[self.tienda.pk])
        respuesta = self.client.post(url, {"accion": "bienvenida_tienda"})
        self.assertRedirects(respuesta, url)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["admin@compuventas.ec"])
        self.assertIn("Bienvenido a Factiz", mail.outbox[0].subject)
        html = mail.outbox[0].alternatives[0][0]
        self.assertIn("logo-correo.png", html)
        self.assertIn("Compuventas", html)

    def test_el_correo_personalizado_puede_llevar_imagen(self):
        import io
        import shutil
        import tempfile

        from django.contrib.auth import get_user_model
        from django.core import mail
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings
        from PIL import Image

        dueno = get_user_model().objects.create_superuser(
            "dueno-imagen", "dueno-imagen@example.com", "clave-de-pruebas"
        )
        self.client.force_login(dueno)
        carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, carpeta, True)
        salida = io.BytesIO()
        Image.new("RGB", (12, 12), (21, 112, 239)).save(salida, format="PNG")
        archivo = SimpleUploadedFile(
            "foto.png", salida.getvalue(), content_type="image/png"
        )
        with override_settings(MEDIA_ROOT=carpeta):
            respuesta = self.client.post(
                reverse("multitienda:correos"),
                {
                    "destinatarios": "correo",
                    "correo": "cliente@example.com",
                    "asunto": "Con imagen",
                    "mensaje": "Hola",
                    "imagen": archivo,
                },
            )
        self.assertRedirects(respuesta, reverse("multitienda:correos"))
        self.assertEqual(len(mail.outbox), 1)
        html = mail.outbox[0].alternatives[0][0]
        self.assertIn("/media/correos/", html)
        self.assertIn("<img", html)
