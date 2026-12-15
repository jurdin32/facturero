from __future__ import annotations

from django.db import migrations


def crear_opciones(apps, schema_editor):
    Categoria = apps.get_model("personalize_options", "Categoria")
    Opcion = apps.get_model("personalize_options", "Opcion")
    Permiso = apps.get_model("personalize_options", "Permiso")
    Rol = apps.get_model("personalize_options", "Rol")
    categoria, _ = Categoria.objects.get_or_create(
        nombre="Sistema", defaults={"orden": 100, "icono": "cog", "activa": True}
    )
    nueva = (
        "roles_tienda",
        "Roles de la tienda",
        "/panel_usuario/multitienda/mi-tienda/roles/",
        "security",
        41,
    )
    otra = (
        "configuracion_tienda",
        "Datos de la tienda",
        "/panel_usuario/multitienda/mi-tienda/configuracion/",
        "shop",
        42,
    )
    for clave, nombre, url, icono, orden in (nueva, otra):
        Opcion.objects.update_or_create(
            clave=clave,
            defaults={
                "nombre": nombre,
                "grupo": "Sistema",
                "categoria": categoria,
                "url": url,
                "icono": icono,
                "orden": orden,
                "en_menu": True,
                "activo": True,
            },
        )
    rol = Rol.objects.filter(nombre="Administrador de tienda").first()
    if rol is not None:
        for clave in ("roles_tienda", "configuracion_tienda"):
            Permiso.objects.update_or_create(
                rol=rol, opcion=clave, defaults={"nivel": "escritura"}
            )


def quitar_opciones(apps, schema_editor):
    Opcion = apps.get_model("personalize_options", "Opcion")
    Permiso = apps.get_model("personalize_options", "Permiso")
    claves = ("roles_tienda", "configuracion_tienda")
    Permiso.objects.filter(opcion__in=claves).delete()
    Opcion.objects.filter(clave__in=claves).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("multitienda", "0012_roltienda"),
        ("personalize_options", "0007_alter_ajuste_options_ajuste_origen_and_more"),
    ]

    operations = [migrations.RunPython(crear_opciones, quitar_opciones)]
