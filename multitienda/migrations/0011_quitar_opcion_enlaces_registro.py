from __future__ import annotations

from django.db import migrations


def quitar_opcion(apps, schema_editor):
    Opcion = apps.get_model("personalize_options", "Opcion")
    Permiso = apps.get_model("personalize_options", "Permiso")
    Opcion.objects.filter(clave="enlaces_registro").delete()
    Permiso.objects.filter(opcion="enlaces_registro").delete()


def restaurar_opcion(apps, schema_editor):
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


class Migration(migrations.Migration):
    dependencies = [
        ("personalize_options", "0007_alter_ajuste_options_ajuste_origen_and_more"),
        ("multitienda", "0010_asignar_datos_existentes"),
    ]

    operations = [
        migrations.RunPython(quitar_opcion, restaurar_opcion),
    ]
