"""Pruebas de aislamiento de la contabilidad y la configuración por tienda."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from factec.django.documentos import Producto
from factec.django.models import ComprobanteEmitido, ConfiguracionEmisor

from configuracion.models import EmisorDeTienda
from configuracion.tienda_contexto import fijar_tienda, soltar_tienda
from facturacion.models import RegistroComprobante
from multitienda.models import RecursoDeTienda, SecuencialDeTienda, Tienda
from multitienda.secuenciales import siguiente_de_tienda


class _BaseContabilidad(TestCase):
    def setUp(self) -> None:
        Usuario = get_user_model()
        self.admin_a = Usuario.objects.create_user("admin_a", password="clave-a")
        self.admin_b = Usuario.objects.create_user("admin_b", password="clave-b")
        self.tienda_a = Tienda.objects.create(
            nombre="Tienda A", slug="tienda-a", administrador=self.admin_a
        )
        self.tienda_b = Tienda.objects.create(
            nombre="Tienda B", slug="tienda-b", administrador=self.admin_b
        )

    def _en_tienda(self, tienda):
        return _ContextoDeTienda(tienda)

    def _sembrar(self, tienda):
        from conta_ec.django.plan import sembrar

        with self._en_tienda(tienda):
            sembrar()


class _ContextoDeTienda:
    def __init__(self, tienda):
        self.tienda = tienda
        self.token = None

    def __enter__(self):
        self.token = fijar_tienda(self.tienda)
        return self.tienda

    def __exit__(self, *args):
        soltar_tienda(self.token)


class PruebasDeAislamientoContable(_BaseContabilidad):
    def test_cada_tienda_tiene_su_propio_plan_y_configuracion(self) -> None:
        from conta_ec.django.models import ConfiguracionContable, Cuenta

        self._sembrar(self.tienda_a)
        self._sembrar(self.tienda_b)

        with self._en_tienda(self.tienda_a):
            cuentas_a = set(Cuenta.objects.values_list("pk", flat=True))
            config_a = ConfiguracionContable.activa_actual()
            assert config_a is not None
        with self._en_tienda(self.tienda_b):
            cuentas_b = set(Cuenta.objects.values_list("pk", flat=True))
            config_b = ConfiguracionContable.activa_actual()
            assert config_b is not None

        self.assertTrue(cuentas_a)
        self.assertTrue(cuentas_b)
        self.assertFalse(cuentas_a & cuentas_b)
        self.assertNotEqual(config_a.pk, config_b.pk)

    def test_un_admin_no_ve_ni_abre_cuentas_de_otra_tienda(self) -> None:
        from conta_ec.django.models import Cuenta

        self._sembrar(self.tienda_a)
        self._sembrar(self.tienda_b)
        with self._en_tienda(self.tienda_a):
            cuenta_a = Cuenta.objects.create(
                codigo="9.9.1", nombre="SOLO DE TIENDA A", tipo="activo"
            )
        with self._en_tienda(self.tienda_b):
            cuenta_b = Cuenta.objects.create(
                codigo="9.9.1", nombre="SOLO DE TIENDA B", tipo="activo"
            )

        self.client.force_login(self.admin_a)
        plan = self.client.get(reverse("contabilidad:plan")).content.decode()
        self.assertIn("SOLO DE TIENDA A", plan)
        self.assertNotIn("SOLO DE TIENDA B", plan)
        self.assertEqual(
            self.client.get(reverse("contabilidad:cuenta", args=[cuenta_b.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse("contabilidad:cuenta", args=[cuenta_a.pk])).status_code,
            200,
        )

    def test_un_asiento_solo_se_ve_y_se_abre_en_su_tienda(self) -> None:
        from conta_ec.django import servicios
        from conta_ec.django.models import Asiento

        self._sembrar(self.tienda_a)
        self._sembrar(self.tienda_b)
        with self._en_tienda(self.tienda_a):
            config = servicios.configuracion()
            asiento_a = servicios.crear_asiento(
                fecha=date(2026, 1, 2),
                concepto="Asiento de A",
                lineas=[
                    {"cuenta": config.cuenta_clientes, "debe": Decimal("10"), "haber": Decimal("0")},
                    {"cuenta": config.cuenta_ventas_bienes, "debe": Decimal("0"), "haber": Decimal("10")},
                ],
            )
            assert asiento_a is not None
        with self._en_tienda(self.tienda_b):
            self.assertEqual(Asiento.objects.count(), 0)

        self.client.force_login(self.admin_b)
        self.assertEqual(
            self.client.get(reverse("contabilidad:asiento_detalle", args=[asiento_a.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse("contabilidad:asientos")).status_code, 200
        )

    def test_los_comprobantes_pendientes_se_filtran_por_tienda(self) -> None:
        from conta_ec.django import tenencia

        comprobante_a = ComprobanteEmitido.objects.create(
            clave_acceso="1" * 49,
            tipo_comprobante="01",
            secuencial="000000001",
            fecha_emision=date(2026, 1, 2),
            object_id=901,
        )
        comprobante_b = ComprobanteEmitido.objects.create(
            clave_acceso="2" * 49,
            tipo_comprobante="01",
            secuencial="000000002",
            fecha_emision=date(2026, 1, 2),
            object_id=902,
        )
        RegistroComprobante.objects.create(
            tipo="01", objeto_id=901, tienda=self.tienda_a
        )
        RegistroComprobante.objects.create(
            tipo="01", objeto_id=902, tienda=self.tienda_b
        )

        with self._en_tienda(self.tienda_a):
            visibles = list(
                tenencia.filtrar_comprobantes(ComprobanteEmitido.objects.all())
            )
        self.assertEqual([c.pk for c in visibles], [comprobante_a.pk])
        self.assertNotIn(comprobante_b.pk, [c.pk for c in visibles])

    def test_cada_tienda_lleva_su_propio_secuencial(self) -> None:
        a1 = siguiente_de_tienda(
            self.tienda_a, "01", estab="001", pto_emi="001", ambiente=1
        )
        a2 = siguiente_de_tienda(
            self.tienda_a, "01", estab="001", pto_emi="001", ambiente=1
        )
        b1 = siguiente_de_tienda(
            self.tienda_b, "01", estab="001", pto_emi="001", ambiente=1
        )
        self.assertEqual((a1, a2, b1), ("1", "2", "1"))
        self.assertEqual(SecuencialDeTienda.objects.count(), 2)

    def test_la_configuracion_sri_de_una_tienda_no_se_mezcla(self) -> None:
        config_a = ConfiguracionEmisor.objects.create(
            nombre="Emisor A",
            ruc="1790012345001",
            razon_social="EMISOR A",
            dir_matriz="Quito",
            estab="001",
            pto_emi="001",
            ambiente=1,
            activo=False,
        )
        config_b = ConfiguracionEmisor.objects.create(
            nombre="Emisor B",
            ruc="1790012345002",
            razon_social="EMISOR B",
            dir_matriz="Guayaquil",
            estab="001",
            pto_emi="001",
            ambiente=1,
            activo=False,
        )
        EmisorDeTienda.objects.create(
            tienda=self.tienda_a, configuracion=config_a, activo=True
        )
        EmisorDeTienda.objects.create(
            tienda=self.tienda_b, configuracion=config_b, activo=True
        )

        self.client.force_login(self.admin_a)
        pagina = self.client.get(reverse("configuracion:sri")).content.decode()
        self.assertIn("Emisor A", pagina)
        self.assertNotIn("Emisor B", pagina)
        self.assertEqual(
            self.client.post(
                reverse("configuracion:activar", args=[config_b.pk])
            ).status_code,
            404,
        )

    def test_los_reportes_contables_no_mezclan_asientos_de_otra_tienda(self) -> None:
        from conta_ec.django import servicios
        from reportes import consultas
        from reportes.periodos import Filtro

        self._sembrar(self.tienda_a)
        self._sembrar(self.tienda_b)
        with self._en_tienda(self.tienda_a):
            config = servicios.configuracion()
            servicios.crear_asiento(
                fecha=date(2026, 1, 2),
                concepto="SOLO ASIENTO DE A",
                lineas=[
                    {"cuenta": config.cuenta_clientes, "debe": Decimal("10"), "haber": Decimal("0")},
                    {"cuenta": config.cuenta_ventas_bienes, "debe": Decimal("0"), "haber": Decimal("10")},
                ],
            )
        with self._en_tienda(self.tienda_b):
            config = servicios.configuracion()
            servicios.crear_asiento(
                fecha=date(2026, 1, 2),
                concepto="SOLO ASIENTO DE B",
                lineas=[
                    {"cuenta": config.cuenta_clientes, "debe": Decimal("99"), "haber": Decimal("0")},
                    {"cuenta": config.cuenta_ventas_bienes, "debe": Decimal("0"), "haber": Decimal("99")},
                ],
            )

        filtro_a = Filtro(
            clave="personalizado",
            desde=date(2026, 1, 1),
            hasta=date(2026, 1, 31),
            tienda=self.tienda_a,
        )
        diario = consultas.libro_diario(filtro_a)
        conceptos = " ".join(str(fila[2]) for fila in diario.filas)
        self.assertIn("SOLO ASIENTO DE A", conceptos)
        self.assertNotIn("SOLO ASIENTO DE B", conceptos)
        balance = consultas.balance(filtro_a)
        self.assertEqual(balance.totales[2], Decimal("10.00"))

    def test_el_libro_mayor_ignora_una_cuenta_de_otra_tienda(self) -> None:
        from conta_ec.django.models import Cuenta
        from reportes import consultas
        from reportes.periodos import Filtro

        self._sembrar(self.tienda_a)
        self._sembrar(self.tienda_b)
        with self._en_tienda(self.tienda_b):
            cuenta_b = Cuenta.objects.create(
                codigo="9.8.1", nombre="CUENTA SECRETA B", tipo="activo"
            )
        filtro_a = Filtro(
            clave="personalizado",
            desde=date(2026, 1, 1),
            hasta=date(2026, 1, 31),
            tienda=self.tienda_a,
        )
        tabla = consultas.libro_mayor(filtro_a, cuenta_b)
        self.assertNotIn("CUENTA SECRETA B", tabla.titulo)

    def test_nota_de_credito_no_acepta_producto_de_otra_tienda(self) -> None:
        from comprobantes.forms import LineaDeNotaCredito

        producto_a = Producto.objects.create(
            tipo="producto",
            codigo_principal="P-A",
            descripcion="PRODUCTO A",
            unidad_medida="UNIDAD",
            precio_unitario=Decimal("1"),
            codigo_porcentaje_iva="4",
        )
        producto_b = Producto.objects.create(
            tipo="producto",
            codigo_principal="P-B",
            descripcion="PRODUCTO B",
            unidad_medida="UNIDAD",
            precio_unitario=Decimal("1"),
            codigo_porcentaje_iva="4",
        )
        RecursoDeTienda.objects.create(
            tipo="producto", objeto_id=producto_a.pk, tienda=self.tienda_a
        )
        RecursoDeTienda.objects.create(
            tipo="producto", objeto_id=producto_b.pk, tienda=self.tienda_b
        )
        formulario = LineaDeNotaCredito(
            {
                "producto": str(producto_b.pk),
                "codigo_principal": "P-B",
                "descripcion": "PRODUCTO B",
                "unidad_medida": "UNIDAD",
                "cantidad": "1",
                "precio_unitario": "1",
                "descuento": "0",
                "codigo_porcentaje_iva": "4",
            },
            tienda=self.tienda_a,
        )
        self.assertFalse(formulario.is_valid())
        self.assertIn("producto", formulario.errors)

    def test_el_analisis_de_ventas_solo_lista_usuarios_de_su_tienda(self) -> None:
        from reportes.analisis_ventas import usuarios_disponibles

        RegistroComprobante.objects.create(
            tipo="01", objeto_id=801, tienda=self.tienda_a, usuario=self.admin_a
        )
        RegistroComprobante.objects.create(
            tipo="01", objeto_id=802, tienda=self.tienda_b, usuario=self.admin_b
        )
        disponibles_a = dict(usuarios_disponibles(self.tienda_a))
        self.assertIn(str(self.admin_a.pk), disponibles_a)
        self.assertNotIn(str(self.admin_b.pk), disponibles_a)
