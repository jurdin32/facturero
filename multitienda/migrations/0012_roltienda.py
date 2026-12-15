from __future__ import annotations

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("multitienda", "0011_quitar_opcion_enlaces_registro"),
        ("personalize_options", "0007_alter_ajuste_options_ajuste_origen_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="RolTienda",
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
                ("nombre", models.CharField(max_length=80, verbose_name="nombre del rol")),
                ("creado", models.DateTimeField(auto_now_add=True, verbose_name="creado")),
                (
                    "actualizado",
                    models.DateTimeField(auto_now=True, verbose_name="actualizado"),
                ),
                (
                    "rol",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="de_tienda",
                        to="personalize_options.rol",
                        verbose_name="rol de permisos",
                    ),
                ),
                (
                    "tienda",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="roles_de_tienda",
                        to="multitienda.tienda",
                        verbose_name="tienda",
                    ),
                ),
            ],
            options={
                "verbose_name": "rol de tienda",
                "verbose_name_plural": "roles de tienda",
                "ordering": ["tienda__nombre", "nombre"],
            },
        ),
        migrations.AddConstraint(
            model_name="roltienda",
            constraint=models.UniqueConstraint(
                fields=("tienda", "nombre"), name="multitienda_rol_tienda_unico"
            ),
        ),
    ]
