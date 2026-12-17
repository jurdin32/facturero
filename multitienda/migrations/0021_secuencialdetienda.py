import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("multitienda", "0020_asignar_contabilidad"),
    ]

    operations = [
        migrations.CreateModel(
            name="SecuencialDeTienda",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("tipo_comprobante", models.CharField(max_length=2, verbose_name="tipo de comprobante")),
                ("estab", models.CharField(max_length=3, verbose_name="establecimiento")),
                ("pto_emi", models.CharField(max_length=3, verbose_name="punto de emisión")),
                ("ambiente", models.PositiveSmallIntegerField(default=1, verbose_name="ambiente")),
                ("ultimo", models.PositiveIntegerField(default=0, verbose_name="último usado")),
                ("actualizado", models.DateTimeField(auto_now=True, verbose_name="actualizado")),
                (
                    "tienda",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="secuenciales_sri",
                        to="multitienda.tienda",
                        verbose_name="tienda",
                    ),
                ),
            ],
            options={
                "verbose_name": "secuencial de tienda",
                "verbose_name_plural": "secuenciales de tienda",
                "ordering": ["tienda", "tipo_comprobante", "estab", "pto_emi", "ambiente"],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("tienda", "tipo_comprobante", "estab", "pto_emi", "ambiente"),
                        name="multitienda_secuencial_tienda_unico",
                    )
                ],
            },
        ),
    ]
