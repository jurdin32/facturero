"""Configuración de la aplicación seguridad."""

from __future__ import annotations

from django.apps import AppConfig


class Configuracion(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "seguridad"
    verbose_name = "Seguridad"

    def ready(self) -> None:
        """Declara el ajuste del bloqueo de pantalla."""
        from personalize_options.ajustes import AjusteDeSerie, registrar

        registrar(
            AjusteDeSerie(
                "bloqueo_inactividad_minutos",
                "15",
                tipo="entero",
                grupo="Seguridad",
                orden=3,
                descripcion=(
                    "Minutos sin tocar la pantalla antes de bloquearla y pedir la clave otra "
                    "vez. Con 0 no se bloquea nunca."
                ),
            ),
            AjusteDeSerie(
                "interfaz_nombre",
                "Facturación electrónica",
                tipo="texto",
                grupo="Apariencia",
                orden=1,
                descripcion="Nombre que se lee en el lateral y en la cabecera de la aplicación.",
            ),
            AjusteDeSerie(
                "interfaz_color_marca",
                "#1570ef",
                tipo="texto",
                grupo="Apariencia",
                orden=2,
                descripcion="Color de acento de botones, enlaces y gráficos (formato #rrggbb).",
            ),
            AjusteDeSerie(
                "interfaz_color_lateral",
                "#101828",
                tipo="texto",
                grupo="Apariencia",
                orden=3,
                descripcion="Color de fondo del menú lateral (formato #rrggbb).",
            ),
            AjusteDeSerie(
                "interfaz_radio",
                "8",
                tipo="entero",
                grupo="Apariencia",
                orden=4,
                descripcion="Redondeo de tarjetas y botones, en píxeles (de 0 a 20).",
            ),
            AjusteDeSerie(
                "interfaz_ancho",
                "1560",
                tipo="entero",
                grupo="Apariencia",
                orden=5,
                descripcion="Ancho máximo del contenido, en píxeles (de 960 a 2400).",
            ),
            AjusteDeSerie(
                "interfaz_densidad",
                "comoda",
                tipo="texto",
                grupo="Apariencia",
                orden=6,
                descripcion="Densidad de la interfaz: «comoda» o «compacta».",
            ),
            AjusteDeSerie(
                "reportes_periodo_por_omision",
                "mes",
                tipo="texto",
                grupo="Reportes",
                orden=1,
                descripcion=(
                    "Período con el que se abren los reportes cuando no se pide ninguno "
                    "(mes, trimestre, anio, semana, hoy…)."
                ),
            ),
            AjusteDeSerie(
                "reportes_mostrar_grafico",
                "si",
                tipo="booleano",
                grupo="Reportes",
                orden=2,
                descripcion="Enseñar la serie de barras sobre la tabla cuando el reporte la trae.",
            ),
            AjusteDeSerie(
                "reportes_mostrar_resumen",
                "si",
                tipo="booleano",
                grupo="Reportes",
                orden=3,
                descripcion="Enseñar las cifras destacadas sobre la tabla del reporte.",
            ),
        )
