"""Las opciones de multitienda viven en los apartados que ya existían."""

from __future__ import annotations

from django.db import migrations

DESTINOS = (
    ("control_monetario", "Sistema"),
    ("tiendas", "Sistema"),
    ("mi_tienda", "Tienda"),
    ("usuarios_tienda", "Tienda"),
    ("movimientos_tienda", "Tienda"),
)


def mover(apps, schema_editor):
    Opcion = apps.get_model("personalize_options", "Opcion")
    CategoriaOpcion = apps.get_model("personalize_options", "Categoria")
    for clave, grupo in DESTINOS:
        categoria, _ = CategoriaOpcion.objects.get_or_create(
            nombre=grupo, defaults={"orden": 100, "activa": True}
        )
        Opcion.objects.filter(clave=clave).update(grupo=grupo, categoria=categoria)


def deshacer(apps, schema_editor):
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("multitienda", "0003_quitar_rol_de_serie"),
    ]

    operations = [migrations.RunPython(mover, deshacer)]
