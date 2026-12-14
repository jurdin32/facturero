from __future__ import annotations

from django.db import migrations


def pasar_respuestas(apps, schema_editor):
    """La respuesta única que ya tenían las preguntas pasa a ser su primer mensaje."""
    Pregunta = apps.get_model("tienda", "Pregunta")
    RespuestaPregunta = apps.get_model("tienda", "RespuestaPregunta")
    Usuario = apps.get_model("auth", "User")
    for pregunta in Pregunta.objects.exclude(respuesta=""):
        if RespuestaPregunta.objects.filter(pregunta_id=pregunta.pk).exists():
            continue
        usuario = (
            Usuario.objects.filter(pk=pregunta.respondida_por_id).first()
            if pregunta.respondida_por_id
            else None
        )
        nombre = ""
        if usuario is not None:
            nombre = (
                f"{usuario.first_name} {usuario.last_name}".strip()
                or usuario.username
            )
        RespuestaPregunta.objects.create(
            pregunta_id=pregunta.pk,
            usuario_id=pregunta.respondida_por_id,
            nombre=(nombre or "Vendedor")[:120],
            texto=pregunta.respuesta,
            es_vendedor=True,
        )


class Migration(migrations.Migration):
    dependencies = [
        ("tienda", "0018_respuestapregunta"),
    ]

    operations = [
        migrations.RunPython(pasar_respuestas, migrations.RunPython.noop),
    ]
