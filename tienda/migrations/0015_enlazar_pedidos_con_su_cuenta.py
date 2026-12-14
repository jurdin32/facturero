from __future__ import annotations

from django.db import migrations


def enlazar_pedidos(apps, schema_editor):
    """Los pedidos de antes se enlazan con su cuenta si el correo es único."""
    Pedido = apps.get_model("tienda", "Pedido")
    Usuario = apps.get_model("auth", "User")
    for pedido in Pedido.objects.filter(usuario__isnull=True).exclude(email=""):
        usuarios = list(Usuario.objects.filter(email__iexact=pedido.email)[:2])
        if len(usuarios) == 1:
            pedido.usuario = usuarios[0]
            pedido.save(update_fields=["usuario"])


class Migration(migrations.Migration):
    dependencies = [
        ("tienda", "0014_remove_resena_tienda_resena_unica_por_usuario_and_more"),
    ]

    operations = [
        migrations.RunPython(enlazar_pedidos, migrations.RunPython.noop),
    ]
