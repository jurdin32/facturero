from __future__ import annotations

from django.db import migrations


def enlazar_preguntas(apps, schema_editor):
    """Las preguntas de antes se enlazan con su cuenta si el correo es único."""
    Pregunta = apps.get_model("tienda", "Pregunta")
    Usuario = apps.get_model("auth", "User")
    for pregunta in Pregunta.objects.filter(usuario__isnull=True).exclude(email=""):
        usuarios = list(Usuario.objects.filter(email__iexact=pregunta.email)[:2])
        if len(usuarios) == 1:
            pregunta.usuario = usuarios[0]
            pregunta.save(update_fields=["usuario"])


class Migration(migrations.Migration):
    dependencies = [
        ("tienda", "0016_pregunta_usuario"),
    ]

    operations = [
        migrations.RunPython(enlazar_preguntas, migrations.RunPython.noop),
    ]
