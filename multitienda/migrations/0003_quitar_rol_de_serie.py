"""El rol de administrador de tienda se crea cuando hace falta, no al migrar.

Tener un rol de más en una instalación vacía confundía la lista de roles; ahora lo
crea el servicio de tiendas la primera vez que se necesita.
"""

from __future__ import annotations

from django.db import migrations


def quitar(apps, schema_editor):
    Rol = apps.get_model("personalize_options", "Rol")
    rol = Rol.objects.filter(nombre="Administrador de tienda", usuarios__isnull=True).first()
    if rol is not None:
        rol.delete()


class Migration(migrations.Migration):
    dependencies = [
        ("multitienda", "0002_datos_iniciales"),
    ]

    operations = [migrations.RunPython(quitar, migrations.RunPython.noop)]
