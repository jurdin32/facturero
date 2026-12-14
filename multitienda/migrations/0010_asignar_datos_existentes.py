from __future__ import annotations

from django.db import migrations


def asignar(apps, schema_editor):
    """Lo que existía antes de las tiendas queda como dato de la tienda principal."""
    Tienda = apps.get_model("multitienda", "Tienda")
    Recurso = apps.get_model("multitienda", "RecursoDeTienda")
    principal = Tienda.objects.filter(activa=True).order_by("pk").first()
    if principal is None:
        return

    ProductoTienda = apps.get_model("tienda", "ProductoTienda")
    productos = apps.get_model("sri_fe", "Producto").objects.values_list("pk", flat=True)
    for producto_id in productos:
        extension = ProductoTienda.objects.filter(pk=producto_id).first()
        tienda_id = extension.tienda_id if extension and extension.tienda_id else principal.pk
        Recurso.objects.get_or_create(
            tipo="producto", objeto_id=producto_id, defaults={"tienda_id": tienda_id}
        )

    for tipo, app, modelo in (
        ("cliente", "sri_fe", "Cliente"),
        ("conductor", "sri_fe", "Conductor"),
        ("vehiculo", "sri_fe", "Vehiculo"),
        ("factura_compra", "sri_fe", "FacturaCompra"),
        ("cuenta", "conta_ec", "Cuenta"),
        ("asiento", "conta_ec", "Asiento"),
        ("compra", "conta_ec", "Compra"),
        ("empleado", "conta_ec", "Empleado"),
    ):
        try:
            ids = apps.get_model(app, modelo).objects.values_list("pk", flat=True)
        except LookupError:
            continue
        for objeto_id in ids:
            Recurso.objects.get_or_create(
                tipo=tipo, objeto_id=objeto_id, defaults={"tienda_id": principal.pk}
            )


class Migration(migrations.Migration):
    dependencies = [
        ("multitienda", "0009_recursodetienda"),
        ("sri_fe", "0019_alter_producto_codigo_principal"),
        ("tienda", "0019_migrar_respuestas_existentes"),
        ("conta_ec", "0005_datos_de_la_app_anterior"),
    ]

    operations = [
        migrations.RunPython(asignar, migrations.RunPython.noop),
    ]
