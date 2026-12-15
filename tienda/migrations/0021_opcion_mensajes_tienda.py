"""Pone los mensajes de la tienda en el apartado Tienda, con su permiso."""

from __future__ import annotations

from django.db import migrations

NOMBRE = "Tienda"
CLAVE = "mensajes_tienda"

OPCION = {
    "clave": CLAVE,
    "nombre": "Mensajes de la tienda",
    "grupo": NOMBRE,
    "orden": 19,
    "url": "/panel_usuario/tienda/mensajes/",
    "icono": "chat-bubble-outline",
    "en_menu": True,
    "activo": True,
}


def sembrar(apps, schema_editor):
    Categoria = apps.get_model("personalize_options", "Categoria")
    Opcion = apps.get_model("personalize_options", "Opcion")
    Permiso = apps.get_model("personalize_options", "Permiso")

    tienda, _ = Categoria.objects.get_or_create(
        nombre=NOMBRE, defaults={"orden": 42, "icono": "shop", "activa": True}
    )
    Opcion.objects.update_or_create(
        clave=CLAVE, defaults={**OPCION, "categoria": tienda}
    )
    roles = set(
        Permiso.objects.filter(opcion__in=("pedidos", "preguntas_tienda")).values_list(
            "rol_id", flat=True
        )
    )
    for rol_id in roles:
        Permiso.objects.update_or_create(
            rol_id=rol_id, opcion=CLAVE, defaults={"nivel": "escritura"}
        )


def deshacer(apps, schema_editor):
    Opcion = apps.get_model("personalize_options", "Opcion")
    Permiso = apps.get_model("personalize_options", "Permiso")
    Opcion.objects.filter(clave=CLAVE).delete()
    Permiso.objects.filter(opcion=CLAVE).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("tienda", "0020_conversacion_mensaje"),
        ("personalize_options", "0005_categorias_de_serie"),
    ]

    operations = [migrations.RunPython(sembrar, deshacer)]
