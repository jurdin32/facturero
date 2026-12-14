"""Datos iniciales de multitienda: tienda principal, opciones y rol de administrador."""

from __future__ import annotations

from django.db import migrations


def _tienda_principal(Tienda):
    principal = Tienda.objects.order_by("pk").first()
    if principal is not None:
        return principal
    return Tienda.objects.create(
        nombre="Tienda principal",
        slug="principal",
        descripcion="La tienda que se publica en la raíz del dominio.",
        activa=True,
    )


def sembrar(apps, schema_editor):
    Tienda = apps.get_model("multitienda", "Tienda")
    Categoria = apps.get_model("tienda", "Categoria")
    ProductoTienda = apps.get_model("tienda", "ProductoTienda")
    Pedido = apps.get_model("tienda", "Pedido")
    Opcion = apps.get_model("personalize_options", "Opcion")
    CategoriaOpcion = apps.get_model("personalize_options", "Categoria")
    Persona = apps.get_model("auth", "User")

    principal = _tienda_principal(Tienda)
    superusuario = Persona.objects.filter(is_superuser=True).order_by("pk").first()
    if superusuario is not None and principal.administrador_id is None:
        principal.administrador = superusuario
        principal.save(update_fields=["administrador"])

    for modelo in (Categoria, ProductoTienda, Pedido):
        modelo.objects.filter(tienda__isnull=True).update(tienda=principal)

    opciones = (
        (
            "control_monetario",
            "Control monetario",
            "Sistema",
            "/multitienda/",
            "charts",
            50,
            "Sistema",
        ),
        ("tiendas", "Tiendas", "Sistema", "/multitienda/tiendas/", "shop", 51, "Sistema"),
        (
            "mi_tienda",
            "Mi tienda",
            "Tienda",
            "/multitienda/mi-tienda/",
            "shop",
            50,
            "Tienda",
        ),
        (
            "usuarios_tienda",
            "Usuarios de mi tienda",
            "Tienda",
            "/multitienda/mi-tienda/usuarios/",
            "person",
            51,
            "Tienda",
        ),
        (
            "movimientos_tienda",
            "Movimientos de mi tienda",
            "Tienda",
            "/multitienda/mi-tienda/movimientos/",
            "money",
            52,
            "Tienda",
        ),
    )
    for clave, nombre, grupo, url, icono, orden, _categoria in opciones:
        cat, _ = CategoriaOpcion.objects.get_or_create(
            nombre=grupo,
            defaults={"orden": 100, "icono": icono, "activa": True},
        )
        Opcion.objects.update_or_create(
            clave=clave,
            defaults={
                "nombre": nombre,
                "grupo": grupo,
                "categoria": cat,
                "url": url,
                "icono": icono,
                "orden": orden,
                "en_menu": True,
                "activo": True,
            },
        )



def retirar(apps, schema_editor):
    Opcion = apps.get_model("personalize_options", "Opcion")
    CategoriaOpcion = apps.get_model("personalize_options", "Categoria")
    Rol = apps.get_model("personalize_options", "Rol")
    Opcion.objects.filter(
        clave__in=[
            "control_monetario",
            "tiendas",
            "mi_tienda",
            "usuarios_tienda",
            "movimientos_tienda",
        ]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("multitienda", "0001_initial"),
        ("tienda", "0010_categoria_tienda_pedido_tienda_productotienda_tienda"),
        ("personalize_options", "0007_alter_ajuste_options_ajuste_origen_and_more"),
    ]

    operations = [migrations.RunPython(sembrar, retirar)]
