"""Las direcciones de la aplicación: todo lo que va detrás de ``/panel_usuario/``.

La tienda pública queda fuera, en la raíz. Aquí está el día a día —facturar,
catálogos, inventario, contabilidad, caja—, la trastienda de la tienda, la
configuración del emisor y el admin de Django.
"""

from __future__ import annotations

from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from . import sesion

urlpatterns = [
    # Entrar y salir (plantilla propia, en templates/).
    path("entrar/", sesion.VistaEntrar.as_view(), name="entrar"),
    path("salir/", auth_views.LogoutView.as_view(), name="salir"),
    path("cambiar-clave/", sesion.VistaCambiarClave.as_view(), name="cambiar_clave"),

    # La pantalla se bloquea sola cuando pasa un rato sin usarla. El botón de la
    # barra la bloquea cuando uno se va.
    path("bloquear/", sesion.bloquear, name="bloquear"),
    path("bloqueado/", sesion.bloquear_pantalla, name="bloquear_pantalla"),
    path("desbloquear/", sesion.desbloquear, name="desbloquear"),

    # Facturar (la pantalla del día a día).
    path("", include("facturacion.urls")),

    # Los demás comprobantes electrónicos del SRI, todos con las mismas pantallas.
    path("comprobantes/", include("comprobantes.urls")),

    # Catálogo e inventario.
    path("catalogos/", include("catalogos.urls")),
    path("inventario/", include("inventario.urls")),

    # Proveedores y facturas de compra (integradas con inventario y contabilidad).
    path("compras/", include("compras.urls")),

    # La trastienda de la tienda: categorías, pedidos, preguntas y reseñas.
    path("tienda/", include("tienda.urls_gestion")),

    # Contabilidad: plan de cuentas, asientos, estados financieros y anexos SRI.
    path("contabilidad/", include("conta_ec.django.urls")),

    # Apertura, movimientos y cierre de caja por usuario.
    path("caja/", include("caja.urls")),

    # La supervisión de la caja: aprobar los cuadres y cobrar los faltantes con
    # vales. Es de quien controla, así que va aparte y con sus propios permisos.
    path("supervision/", include("caja.urls_supervision")),

    # La configuración del emisor y del SRI, en cuatro pasos.
    path("configuracion/", include("configuracion.urls")),

    # Los roles y quién los lleva (el paquete personalize_options guarda el cómo).
    path("seguridad/", include("seguridad.urls")),

    # Los reportes, las estadísticas y el manual del sistema.
    path("reportes/", include("reportes.urls")),

    path("admin/", admin.site.urls),
]

# Multitienda: el control monetario en /panel_usuario/control/ y cada tienda en
# /panel_usuario/<su-dirección>/. Va al final para que ninguna de las direcciones
# fijas de la aplicación quede tapada por la de una tienda.
urlpatterns += [
    path("", include("multitienda.urls")),
]
