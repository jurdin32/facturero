from __future__ import annotations

from django.db import migrations


def quitar(apps, schema_editor):
    """Los enlaces de registro son solo del superadministrador de la plataforma."""
    Permiso = apps.get_model("personalize_options", "Permiso")
    Permiso.objects.filter(opcion="enlaces_registro").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("multitienda", "0007_opcion_enlaces_registro"),
    ]

    operations = [
        migrations.RunPython(quitar, migrations.RunPython.noop),
    ]
