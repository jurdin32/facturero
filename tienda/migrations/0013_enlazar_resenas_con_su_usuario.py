from __future__ import annotations

from django.db import migrations


def enlazar_resenas(apps, schema_editor):
    """Las reseñas de antes se enlazan con su cuenta si el correo es único."""
    Resena = apps.get_model("tienda", "Resena")
    Usuario = apps.get_model("auth", "User")
    for resena in Resena.objects.filter(usuario__isnull=True).exclude(email=""):
        usuarios = list(Usuario.objects.filter(email__iexact=resena.email)[:2])
        if len(usuarios) != 1:
            continue
        usuario = usuarios[0]
        if Resena.objects.filter(
            producto_id=resena.producto_id, usuario_id=usuario.pk
        ).exists():
            continue
        resena.usuario = usuario
        resena.save(update_fields=["usuario"])


class Migration(migrations.Migration):
    dependencies = [
        ("tienda", "0012_resena_usuario_and_more"),
    ]

    operations = [
        migrations.RunPython(enlazar_resenas, migrations.RunPython.noop),
    ]
