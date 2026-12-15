from __future__ import annotations

import unicodedata

from django.db import migrations


def _normalizar(texto: str) -> str:
    base = unicodedata.normalize("NFKD", texto or "")
    return "".join(letra for letra in base if not unicodedata.combining(letra)).strip().lower()


def ajustar_iconos_conocidos(apps, schema_editor):
    from tienda.iconos import ICONOS_CATEGORIA, icono_sugerido

    Categoria = apps.get_model("tienda", "Categoria")
    etiquetas = dict(ICONOS_CATEGORIA)
    for categoria in Categoria.objects.all():
        sugerido = icono_sugerido(categoria)
        etiqueta = _normalizar(etiquetas.get(sugerido, sugerido))
        nombre = _normalizar(categoria.nombre)
        if nombre in (etiqueta, _normalizar(sugerido)) and categoria.icono != sugerido:
            categoria.icono = sugerido
            categoria.save(update_fields=["icono"])


class Migration(migrations.Migration):
    dependencies = [
        ("tienda", "0024_categoria_icono"),
    ]

    operations = [
        migrations.RunPython(ajustar_iconos_conocidos, migrations.RunPython.noop),
    ]
