from django.db import migrations


def registrar(apps, schema_editor):
    RegistroComprobante = apps.get_model("facturacion", "RegistroComprobante")
    Pedido = apps.get_model("tienda", "Pedido")
    for pedido in Pedido.objects.exclude(factura_id=None).only("factura_id", "tienda_id"):
        registro = RegistroComprobante.objects.filter(
            tipo="01", objeto_id=pedido.factura_id
        ).first()
        if registro is None:
            RegistroComprobante.objects.create(
                tipo="01", objeto_id=pedido.factura_id, tienda_id=pedido.tienda_id
            )
        elif registro.tienda_id is None and pedido.tienda_id:
            registro.tienda_id = pedido.tienda_id
            registro.save(update_fields=["tienda"])


class Migration(migrations.Migration):
    dependencies = [
        ("tienda", "0028_tracking_externo_envio"),
        ("facturacion", "0003_registrocomprobante_tienda"),
    ]
    operations = [migrations.RunPython(registrar, migrations.RunPython.noop)]
