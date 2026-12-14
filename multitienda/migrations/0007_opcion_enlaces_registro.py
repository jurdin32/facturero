from __future__ import annotations

from django.db import migrations


def crear_opcion(apps, schema_editor):
    Categoria = apps.get_model("personalize_options", "Categoria")
    Opcion = apps.get_model("personalize_options", "Opcion")
    categoria, _ = Categoria.objects.get_or_create(
        nombre="Sistema", defaults={"orden": 100, "icono": "cog", "activa": True}
    )
    Opcion.objects.update_or_create(
        clave="enlaces_registro",
        defaults={
            "nombre": "Enlaces de registro",
            "grupo": "Sistema",
            "categoria": categoria,
            "url": "/panel_usuario/multitienda/tiendas/#enlaces-registro",
            "icono": "link",
            "orden": 52,
            "en_menu": True,
            "activo": True,
        },
    )


def quitar_opcion(apps, schema_editor):
    Opcion = apps.get_model("personalize_options", "Opcion")
    Opcion.objects.filter(clave="enlaces_registro").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("personalize_options", "0007_alter_ajuste_options_ajuste_origen_and_more"),
        ("seguridad", "0006_el_prefijo_panel_usuario"),
        ("multitienda", "0006_invitacion_datos_sri"),
    ]

    operations = [
        migrations.RunPython(crear_opcion, quitar_opcion),
    ]
