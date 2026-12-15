"""Las categorías pasan a ser globales para todas las tiendas.

Antes cada tienda tenía su propio árbol y las categorías con el mismo nombre se
duplicaban. Se unifican las repetidas, se reasignan los productos y se quita la
relación con la tienda: el catálogo de categorías es ahora de la plataforma.
"""

from __future__ import annotations

from django.db import migrations


def unificar(apps, schema_editor):
    Categoria = apps.get_model("tienda", "Categoria")
    ProductoTienda = apps.get_model("tienda", "ProductoTienda")

    vistas = {}
    for categoria in Categoria.objects.order_by("pk"):
        clave = (
            categoria.padre_id,
            (categoria.nombre or "").strip().lower(),
        )
        repetida = vistas.get(clave)
        if repetida is None:
            vistas[clave] = categoria
            continue
        ProductoTienda.objects.filter(categoria_id=categoria.pk).update(
            categoria_id=repetida.pk
        )
        Categoria.objects.filter(padre_id=categoria.pk).update(padre_id=repetida.pk)
        categoria.delete()


def devolver(apps, schema_editor):
    # La relación no se recrea con datos: las categorías ya son globales.
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("tienda", "0021_opcion_mensajes_tienda"),
    ]

    operations = [
        migrations.RunPython(unificar, devolver),
        migrations.RemoveField(
            model_name="categoria",
            name="tienda",
        ),
    ]
