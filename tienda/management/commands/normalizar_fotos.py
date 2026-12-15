"""Ajusta las fotos de producto ya guardadas al cuadrado estándar."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from tienda.imagenes import LADO_ESTANDAR, normalizar_imagen
from tienda.models import ImagenProducto


class Command(BaseCommand):
    help = (
        "Ajusta las fotos de producto existentes al lienzo cuadrado estándar "
        f"de {LADO_ESTANDAR} × {LADO_ESTANDAR} px."
    )

    def handle(self, *args: object, **options: object) -> None:
        revisadas = 0
        cambiadas = 0
        for imagen in ImagenProducto.objects.filter(es_video=False).exclude(
            imagen=""
        ).iterator():
            revisadas += 1
            original = imagen.imagen
            normalizada = normalizar_imagen(original)
            if normalizada is original:
                continue
            nombre = original.name.rsplit("/", 1)[-1]
            ruta_vieja = original.name
            imagen.imagen.save(nombre, normalizada, save=False)
            imagen.save()
            if ruta_vieja and ruta_vieja != imagen.imagen.name:
                almacenamiento = imagen.imagen.storage
                if almacenamiento.exists(ruta_vieja):
                    almacenamiento.delete(ruta_vieja)
            cambiadas += 1
        self.stdout.write(
            self.style.SUCCESS(
                f"{cambiadas} de {revisadas} fotos quedaron en {LADO_ESTANDAR} × {LADO_ESTANDAR} px."
            )
        )
