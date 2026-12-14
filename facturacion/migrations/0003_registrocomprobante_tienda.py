"""La tienda del comprobante y el reparto de los registros que ya existían."""

from __future__ import annotations

import django.db.models.deletion
from django.db import migrations, models


def repartir(apps, schema_editor):
    Tienda = apps.get_model("multitienda", "Tienda")
    Registro = apps.get_model("facturacion", "RegistroComprobante")
    principal = Tienda.objects.order_by("pk").first()
    if principal is not None:
        Registro.objects.filter(tienda__isnull=True).update(tienda=principal)


class Migration(migrations.Migration):
    dependencies = [
        ("facturacion", "0002_opciones_de_facturacion"),
        ("multitienda", "0002_datos_iniciales"),
    ]

    operations = [
        migrations.AddField(
            model_name="registrocomprobante",
            name="tienda",
            field=models.ForeignKey(
                blank=True,
                help_text="La tienda a la que pertenece el comprobante.",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="comprobantes_registrados",
                to="multitienda.tienda",
                verbose_name="tienda",
            ),
        ),
        migrations.RunPython(repartir, migrations.RunPython.noop),
    ]
