"""Configuración de la aplicación multitienda."""

from __future__ import annotations

from django.apps import AppConfig


class Multitienda(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "multitienda"
    verbose_name = "Tiendas y control monetario"

    def ready(self) -> None:
        from .contabilidad import instalar

        instalar()
        from personalize_options.ajustes import AjusteDeSerie, registrar

        registrar(
            AjusteDeSerie(
                "multitienda_porcentaje_ganancia",
                "10",
                tipo="texto",
                grupo="Control monetario",
                orden=1,
                descripcion=(
                    "Porcentaje de ganancia que se aplica a cada venta concretada cuando la "
                    "tienda no tiene uno propio. Escríbalo sin el signo de porcentaje "
                    "(por ejemplo, 10 o 12,5)."
                ),
            ),
            AjusteDeSerie(
                "multitienda_nombre_plataforma",
                "Facturero",
                tipo="texto",
                grupo="Control monetario",
                orden=2,
                descripcion="Nombre con el que se presenta el panel de control de la plataforma.",
            ),
            AjusteDeSerie(
                "reputacion_mostrar_en_vitrina",
                "si",
                tipo="booleano",
                grupo="Reputación",
                orden=1,
                descripcion="Enseñar la reputación de cada tienda en su vitrina pública.",
            ),
            AjusteDeSerie(
                "reputacion_minimo_resenas",
                "1",
                tipo="entero",
                grupo="Reputación",
                orden=2,
                descripcion=(
                    "Número mínimo de reseñas aprobadas para mostrar la reputación en la "
                    "vitrina. Con 0 se muestra siempre."
                ),
            ),
        )
