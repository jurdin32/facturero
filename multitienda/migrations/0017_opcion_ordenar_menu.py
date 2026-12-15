"""La opción global para ordenar el menú desde el menú del superadmin."""

from django.db import migrations


def crear_opcion(apps, schema_editor):
    Categoria = apps.get_model("personalize_options", "Categoria")
    Opcion = apps.get_model("personalize_options", "Opcion")
    categoria, _ = Categoria.objects.get_or_create(
        nombre="Sistema", defaults={"orden": 100, "icono": "cog", "activa": True}
    )
    Opcion.objects.update_or_create(
        clave="ordenar_menu",
        defaults={
            "nombre": "Ordenar el menú",
            "grupo": "Sistema",
            "categoria": categoria,
            "url": "/panel_usuario/seguridad/opciones/ordenar/",
            "icono": "menu",
            "orden": 7,
            "en_menu": True,
            "activo": True,
        },
    )


def quitar_opcion(apps, schema_editor):
    Opcion = apps.get_model("personalize_options", "Opcion")
    Permiso = apps.get_model("personalize_options", "Permiso")
    Permiso.objects.filter(opcion="ordenar_menu").delete()
    Opcion.objects.filter(clave="ordenar_menu").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("multitienda", "0016_urls_cortas"),
        ("personalize_options", "0007_alter_ajuste_options_ajuste_origen_and_more"),
    ]

    operations = [migrations.RunPython(crear_opcion, quitar_opcion)]
