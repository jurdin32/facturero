"""Pone Compras y Proveedores en el menú, en los permisos y en la categoría.

La pantalla ya existe y las tablas las crea ``factec`` al migrar; aquí se crea lo
que la aplicación necesita para enseñar el módulo: la categoría «Compras», sus dos
opciones y el permiso de escritura para el rol de administrador de tienda que ya
estuviera creado. Las tiendas nuevas lo reciben solas al construirse su rol.
"""

from __future__ import annotations

from django.db import migrations

OPCIONES = (
    (
        "facturas_compra",
        "Facturas de compra",
        "/panel_usuario/compras/",
        "cart-product",
        1,
    ),
    (
        "proveedores",
        "Proveedores",
        "/panel_usuario/compras/proveedores/",
        "person-card",
        2,
    ),
)


def sembrar(apps, schema_editor):
    Categoria = apps.get_model("personalize_options", "Categoria")
    Opcion = apps.get_model("personalize_options", "Opcion")
    Rol = apps.get_model("personalize_options", "Rol")
    Permiso = apps.get_model("personalize_options", "Permiso")

    categoria, _ = Categoria.objects.get_or_create(
        nombre="Compras",
        defaults={
            "descripcion": "Proveedores y facturas de compra, integrados con inventario y contabilidad.",
            "orden": 48,
            "icono": "cart",
            "activa": True,
        },
    )
    for clave, nombre, url, icono, orden in OPCIONES:
        Opcion.objects.update_or_create(
            clave=clave,
            defaults={
                "nombre": nombre,
                "categoria": categoria,
                "grupo": "Compras",
                "orden": orden,
                "url": url,
                "icono": icono,
                "en_menu": True,
                "activo": True,
            },
        )

    rol = Rol.objects.filter(nombre="Administrador de tienda", activo=True).first()
    if rol is not None:
        for clave, *_ in OPCIONES:
            Permiso.objects.update_or_create(
                rol=rol,
                opcion=clave,
                defaults={"nivel": "escritura"},
            )


def deshacer(apps, schema_editor):
    Opcion = apps.get_model("personalize_options", "Opcion")
    Permiso = apps.get_model("personalize_options", "Permiso")
    claves = [fila[0] for fila in OPCIONES]
    Permiso.objects.filter(opcion__in=claves).delete()
    Opcion.objects.filter(clave__in=claves).delete()
    Categoria = apps.get_model("personalize_options", "Categoria")
    Categoria.objects.filter(nombre="Compras", opciones__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("personalize_options", "0007_alter_ajuste_options_ajuste_origen_and_more"),
    ]

    operations = [migrations.RunPython(sembrar, deshacer)]
