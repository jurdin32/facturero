"""Las opciones del menú apuntan al prefijo nuevo ``/panel_usuario/``.

La aplicación cambió su dirección de ``/wadmin/`` a ``/panel_usuario/``. Las
opciones guardadas en la base —incluidas las de multitienda, sembradas después de
la mudanza anterior— se actualizan aquí para que el menú no lleve a un 404.
"""

from __future__ import annotations

from django.db import migrations

VIEJO = "/wadmin"
NUEVO = "/panel_usuario"


def mover(apps, schema_editor):
    Opcion = apps.get_model("personalize_options", "Opcion")
    for opcion in Opcion.objects.all().only("id", "url"):
        url = (opcion.url or "").strip()
        if not url.startswith("/"):
            continue
        if url.startswith(VIEJO + "/") or url == VIEJO:
            url = NUEVO + url[len(VIEJO):]
        elif not (url.startswith(NUEVO + "/") or url == NUEVO):
            url = NUEVO + url
        if url != opcion.url:
            opcion.url = url
            opcion.save(update_fields=["url"])


def devolver(apps, schema_editor):
    Opcion = apps.get_model("personalize_options", "Opcion")
    for opcion in Opcion.objects.all().only("id", "url"):
        url = (opcion.url or "").strip()
        if url.startswith(NUEVO):
            Opcion.objects.filter(pk=opcion.pk).update(url=VIEJO + url[len(NUEVO):])


class Migration(migrations.Migration):
    dependencies = [
        ("seguridad", "0005_las_opciones_detras_de_wadmin"),
        ("multitienda", "0004_opciones_en_sus_apartados"),
    ]

    operations = [migrations.RunPython(mover, devolver)]
