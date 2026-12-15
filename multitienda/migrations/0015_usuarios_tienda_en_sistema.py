from __future__ import annotations

from django.db import migrations


def mover(apps, schema_editor):
    Categoria = apps.get_model("personalize_options", "Categoria")
    Opcion = apps.get_model("personalize_options", "Opcion")
    categoria, _ = Categoria.objects.get_or_create(
        nombre="Sistema", defaults={"orden": 100, "icono": "cog", "activa": True}
    )
    Opcion.objects.filter(clave="usuarios_tienda").update(
        grupo="Sistema",
        categoria=categoria,
        nombre="Usuarios de la tienda",
        orden=40,
    )


def devolver(apps, schema_editor):
    Categoria = apps.get_model("personalize_options", "Categoria")
    Opcion = apps.get_model("personalize_options", "Opcion")
    categoria, _ = Categoria.objects.get_or_create(
        nombre="Tienda", defaults={"orden": 100, "icono": "shop", "activa": True}
    )
    Opcion.objects.filter(clave="usuarios_tienda").update(
        grupo="Tienda",
        categoria=categoria,
        nombre="Usuarios de mi tienda",
        orden=2,
    )


class Migration(migrations.Migration):
    dependencies = [("multitienda", "0014_roles_de_cada_tienda")]

    operations = [migrations.RunPython(mover, devolver)]
