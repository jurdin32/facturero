"""Las direcciones de la plataforma y de la tienda quedan cortas y con su nombre."""

from django.db import migrations


URLS = {
    "control_monetario": "/panel_usuario/control/",
    "tiendas": "/panel_usuario/control/tiendas/",
    "mi_tienda": "/panel_usuario/<tienda>/",
    "movimientos_tienda": "/panel_usuario/<tienda>/movimientos/",
    "usuarios_tienda": "/panel_usuario/<tienda>/usuarios/",
    "roles_tienda": "/panel_usuario/<tienda>/roles/",
    "configuracion_tienda": "/panel_usuario/<tienda>/configuracion/",
}


def poner_urls(apps, schema_editor):
    Opcion = apps.get_model("personalize_options", "Opcion")
    for clave, url in URLS.items():
        Opcion.objects.filter(clave=clave).update(url=url)


def volver(apps, schema_editor):
    Opcion = apps.get_model("personalize_options", "Opcion")
    for clave, url in URLS.items():
        if clave == "control_monetario":
            vieja = "/panel_usuario/multitienda/"
        elif clave == "tiendas":
            vieja = "/panel_usuario/multitienda/tiendas/"
        else:
            vieja = {
                "mi_tienda": "/panel_usuario/multitienda/mi-tienda/",
                "movimientos_tienda": "/panel_usuario/multitienda/mi-tienda/movimientos/",
                "usuarios_tienda": "/panel_usuario/multitienda/mi-tienda/usuarios/",
                "roles_tienda": "/panel_usuario/multitienda/mi-tienda/roles/",
                "configuracion_tienda": "/panel_usuario/multitienda/mi-tienda/configuracion/",
            }[clave]
        Opcion.objects.filter(clave=clave).update(url=vieja)


class Migration(migrations.Migration):
    dependencies = [
        ("multitienda", "0015_usuarios_tienda_en_sistema"),
    ]

    operations = [
        migrations.RunPython(poner_urls, volver),
    ]
