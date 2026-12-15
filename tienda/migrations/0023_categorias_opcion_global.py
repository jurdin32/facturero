"""Las categorías se administran desde la plataforma, no desde cada tienda."""

from __future__ import annotations

from django.db import migrations


def sembrar(apps, schema_editor):
    Categoria = apps.get_model("personalize_options", "Categoria")
    Opcion = apps.get_model("personalize_options", "Opcion")
    Permiso = apps.get_model("personalize_options", "Permiso")
    RolTienda = apps.get_model("multitienda", "RolTienda")

    sistema, _ = Categoria.objects.get_or_create(
        nombre="Sistema", defaults={"orden": 100, "icono": "cog", "activa": True}
    )
    Opcion.objects.filter(clave="categorias_tienda").update(
        nombre="Categorías del mercado",
        grupo="Sistema",
        categoria=sistema,
        orden=60,
        en_menu=True,
        activo=True,
    )
    roles_de_tienda = RolTienda.objects.values_list("rol_id", flat=True)
    Permiso.objects.filter(
        opcion="categorias_tienda", rol_id__in=roles_de_tienda
    ).delete()


def deshacer(apps, schema_editor):
    Categoria = apps.get_model("personalize_options", "Categoria")
    Opcion = apps.get_model("personalize_options", "Opcion")
    tienda, _ = Categoria.objects.get_or_create(
        nombre="Tienda", defaults={"orden": 42, "icono": "shop", "activa": True}
    )
    Opcion.objects.filter(clave="categorias_tienda").update(
        nombre="Categorías de la tienda",
        grupo="Tienda",
        categoria=tienda,
        orden=10,
    )


class Migration(migrations.Migration):
    dependencies = [
        ("tienda", "0022_categorias_globales"),
    ]

    operations = [migrations.RunPython(sembrar, deshacer)]
