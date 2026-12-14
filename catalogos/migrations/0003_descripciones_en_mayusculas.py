"""Normaliza a MAYÚSCULAS las descripciones de los productos ya cargados."""

from django.db import migrations


def hacia_mayusculas(apps, schema_editor):
    Producto = apps.get_model("sri_fe", "Producto")
    for producto in Producto.objects.only("pk", "descripcion").iterator():
        if producto.descripcion and producto.descripcion != producto.descripcion.upper():
            Producto.objects.filter(pk=producto.pk).update(
                descripcion=producto.descripcion.upper()
            )


class Migration(migrations.Migration):
    dependencies = [
        ("catalogos", "0002_alter_codigoretencion_codigo"),
        ("sri_fe", "0019_alter_producto_codigo_principal"),
    ]

    operations = [
        migrations.RunPython(hacia_mayusculas, migrations.RunPython.noop),
    ]
