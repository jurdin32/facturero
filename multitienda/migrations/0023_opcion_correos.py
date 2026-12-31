"""Opción del menú para el apartado de correos personalizados."""

from __future__ import annotations

from django.db import migrations


def crear(apps, schema_editor):
    Categoria = apps.get_model("personalize_options", "Categoria")
    Opcion = apps.get_model("personalize_options", "Opcion")
    categoria, _ = Categoria.objects.get_or_create(
        nombre="Sistema",
        defaults={"orden": 70, "icono": "cog", "activa": True},
    )
    Opcion.objects.update_or_create(
        clave="correos",
        defaults={
            "nombre": "Correos",
            "grupo": "Sistema",
            "categoria": categoria,
            "url": "/panel_usuario/control/correos/",
            "icono": "email",
            "orden": 52,
            "en_menu": True,
            "activo": True,
        },
    )


def quitar(apps, schema_editor):
    Opcion = apps.get_model("personalize_options", "Opcion")
    Opcion.objects.filter(clave="correos").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("multitienda", "0022_invitaciontienda_email"),
        ("seguridad", "0007_categorias_de_contabilidad"),
    ]

    operations = [migrations.RunPython(crear, quitar)]
