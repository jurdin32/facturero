"""Las direcciones del proyecto: la tienda en la raíz y la aplicación en ``/panel_usuario/``.

Lo que ve un visitante —la tienda en línea— se atiende desde ``/``, sin sesión, para
que cualquiera pueda comprar. Todo lo de la empresa —facturar, catálogos,
inventario, contabilidad, caja, la configuración del SRI, el admin de Django y la
trastienda de la tienda— vive detrás de ``/panel_usuario/``, con su sesión y sus permisos.
"""

from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path
from django.views.generic import RedirectView

from tienda import views as tienda_views

from . import redirecciones

urlpatterns = [
    # Las direcciones de antes (``/tienda/...``) llevan a donde están ahora.
    path("tienda/", tienda_views.enlace_viejo),
    path("tienda/<path:resto>", tienda_views.enlace_viejo),
    path("entrar/", RedirectView.as_view(url="/panel_usuario/entrar/", permanent=True)),
]

# Y las de la aplicación, que ahora vive detrás de /panel_usuario/: un marcador al admin
# o a las facturas de antes sigue llevando a su pantalla.
urlpatterns += [
    path(f"{prefijo}/", redirecciones.al_privado) for prefijo in redirecciones.PRIVADOS
]
urlpatterns += [
    path(f"{prefijo}/<path:resto>", redirecciones.al_privado)
    for prefijo in redirecciones.PRIVADOS
]

urlpatterns += [
    # Registro público de una tienda desde el enlace único por RUC.
    path("registro/", include("multitienda.urls_publico")),

    # La aplicación, detrás de /panel_usuario/, va antes que la vitrina: si no, una tienda
    # cuyo slug fuera «panel_usuario» o cualquier prefijo de la app la taparía.
    path("panel_usuario/", include("facturero.urls_privado")),

    # La tienda en línea, pública, en la raíz del dominio (y en /<slug>/ para cada tienda).
    path("", include("tienda.urls")),
]

# En desarrollo el servidor también sirve lo que se sube —el logo del emisor, las
# fotos de los productos—: sin esto las imágenes saldrían rotas. En producción lo
# pone el servidor web.
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
