"""Mueve Facturas de compra y Proveedores al apartado Catálogo del menú."""

from __future__ import annotations

from django.db import migrations

CLAVES = ("facturas_compra", "proveedores")


def mover(apps, schema_editor):
    Categoria = apps.get_model("personalize_options", "Categoria")
    Opcion = apps.get_model("personalize_options", "Opcion")

    catalogo, _ = Categoria.objects.get_or_create(
        nombre="Catálogo",
        defaults={"orden": 40, "icono": "cube", "activa": True},
    )
    for clave, orden in zip(CLAVES, (10, 11)):
        Opcion.objects.filter(clave=clave).update(
            grupo="Catálogo",
            categoria=catalogo,
            orden=orden,
        )
    if not Opcion.objects.filter(categoria__nombre="Compras").exists():
        Categoria.objects.filter(nombre="Compras").delete()


def deshacer(apps, schema_editor):
    Categoria = apps.get_model("personalize_options", "Categoria")
    Opcion = apps.get_model("personalize_options", "Opcion")

    compras, _ = Categoria.objects.get_or_create(
        nombre="Compras",
        defaults={
            "descripcion": "Proveedores y facturas de compra, integrados con inventario y contabilidad.",
            "orden": 48,
            "icono": "cart",
            "activa": True,
        },
    )
    for clave, orden in zip(CLAVES, (1, 2)):
        Opcion.objects.filter(clave=clave).update(
            grupo="Compras", categoria=compras, orden=orden,
        )


class Migration(migrations.Migration):
    dependencies = [
        ("compras", "0001_opciones"),
    ]

    operations = [migrations.RunPython(mover, deshacer)]
