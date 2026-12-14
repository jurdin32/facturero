"""El nombre en la web deja de ser un campo aparte: usa la descripción."""

from django.db import migrations


def limpiar_titulos(apps, schema_editor):
    ProductoTienda = apps.get_model("tienda", "ProductoTienda")
    ProductoTienda.objects.exclude(titulo="").update(titulo="")


class Migration(migrations.Migration):
    dependencies = [
        ("catalogos", "0003_descripciones_en_mayusculas"),
        ("tienda", "0010_categoria_tienda_pedido_tienda_productotienda_tienda"),
    ]

    operations = [
        migrations.RunPython(limpiar_titulos, migrations.RunPython.noop),
    ]
