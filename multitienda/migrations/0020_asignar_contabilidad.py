from __future__ import annotations

from django.db import migrations


def asignar(apps, schema_editor):
    Tienda = apps.get_model("multitienda", "Tienda")
    Recurso = apps.get_model("multitienda", "RecursoDeTienda")
    principal = Tienda.objects.filter(activa=True).order_by("pk").first()
    if principal is None:
        return
    for tipo, modelo in (
        ("periodo_contable", "PeriodoContable"),
        ("configuracion_contable", "ConfiguracionContable"),
    ):
        try:
            ids = apps.get_model("conta_ec", modelo).objects.values_list("pk", flat=True)
        except LookupError:
            continue
        for objeto_id in ids:
            Recurso.objects.get_or_create(
                tipo=tipo, objeto_id=objeto_id, defaults={"tienda_id": principal.pk}
            )


class Migration(migrations.Migration):
    dependencies = [
        ("multitienda", "0019_tienda_resena"),
        ("conta_ec", "0006_datos_por_tienda"),
    ]

    operations = [
        migrations.RunPython(asignar, migrations.RunPython.noop),
    ]
