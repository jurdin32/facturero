"""Enlaza las opciones de contabilidad con su categoría de permisos.

La migración de opciones de ``conta_ec`` corre después de
``seguridad.0002_categorias_de_las_opciones`` y crea sus opciones sin categoría.
Aquí se repite el enlace, de forma idempotente, cuando ya existen todas.
"""

from __future__ import annotations

from django.db import migrations


def enlazar(apps, schema_editor):
    Categoria = apps.get_model("personalize_options", "Categoria")
    Opcion = apps.get_model("personalize_options", "Opcion")

    apartados = (
        Opcion.objects.exclude(grupo="")
        .filter(categoria__isnull=True)
        .values_list("grupo", flat=True)
        .distinct()
    )
    for nombre in apartados:
        Categoria.objects.get_or_create(
            nombre=nombre, defaults={"orden": 100 + len(nombre), "activa": True}
        )

    for categoria in Categoria.objects.all():
        Opcion.objects.filter(grupo=categoria.nombre, categoria__isnull=True).update(
            categoria=categoria
        )


def deshacer(apps, schema_editor):
    """No se deshace: quitar la categoría dejaría las opciones sin grupo visible."""


class Migration(migrations.Migration):
    dependencies = [
        ("seguridad", "0006_el_prefijo_panel_usuario"),
        ("conta_ec", "0002_plan_y_opciones"),
    ]

    operations = [migrations.RunPython(enlazar, deshacer)]
