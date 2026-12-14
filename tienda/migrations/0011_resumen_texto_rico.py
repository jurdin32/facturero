from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("tienda", "0010_categoria_tienda_pedido_tienda_productotienda_tienda"),
    ]

    operations = [
        migrations.AlterField(
            model_name="productotienda",
            name="resumen",
            field=models.TextField(
                blank=True,
                help_text="Resumen con formato para los listados y el buscador.",
                max_length=500,
                verbose_name="resumen",
            ),
        ),
    ]
