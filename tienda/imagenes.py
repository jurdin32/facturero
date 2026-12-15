"""Las fotos de producto siempre se guardan en un lienzo cuadrado estándar.

Se escala la foto conservando su proporción y se centra sobre un fondo blanco
(o transparente si el formato lleva alfa). Así el producto no se recorta y todas
las fotos se ven igual en las tarjetas, la galería y el carrito.
"""

from __future__ import annotations

from io import BytesIO
from typing import Any

from django.core.files.base import ContentFile
from PIL import Image, ImageOps, UnidentifiedImageError

__all__ = ["LADO_ESTANDAR", "normalizar_imagen"]

#: Lado del cuadrado estándar, en píxeles.
LADO_ESTANDAR = 1200

_CALIDAD_JPEG = 88
_CALIDAD_WEBP = 88
_CALIDAD_AVIF = 70


def _abrir(archivo: Any) -> Any:
    if hasattr(archivo, "open") and getattr(archivo, "closed", False):
        archivo.open("rb")
    if hasattr(archivo, "seek"):
        archivo.seek(0)
    return archivo


def _tiene_alfa(imagen: Image.Image) -> bool:
    return imagen.mode in ("RGBA", "LA") or (
        imagen.mode == "P" and "transparency" in imagen.info
    )


def normalizar_imagen(archivo: Any, lado: int = LADO_ESTANDAR) -> Any:
    """Deja la foto en un lienzo cuadrado de ``lado`` píxeles sin recortarla.

    Si el archivo no es una foto legible, es un video o ya mide el tamaño
    estándar, se devuelve tal cual para no romper una subida por un formato raro.
    """
    if not archivo:
        return archivo
    try:
        archivo = _abrir(archivo)
        with Image.open(archivo) as original:
            formato = (original.format or "").upper()
            if formato not in ("JPEG", "PNG", "WEBP", "AVIF"):
                if hasattr(archivo, "seek"):
                    archivo.seek(0)
                return archivo
            if original.size == (lado, lado) and getattr(original, "n_frames", 1) == 1:
                if hasattr(archivo, "seek"):
                    archivo.seek(0)
                return archivo
            if getattr(original, "n_frames", 1) > 1:
                if hasattr(archivo, "seek"):
                    archivo.seek(0)
                return archivo

            orientada = ImageOps.exif_transpose(original)
            con_alfa = _tiene_alfa(orientada)
            base = orientada.convert("RGBA" if con_alfa else "RGB")
            mayor = max(base.width, base.height)
            if mayor != lado:
                escala = lado / mayor
                base = base.resize(
                    (
                        max(1, round(base.width * escala)),
                        max(1, round(base.height * escala)),
                    ),
                    Image.Resampling.LANCZOS,
                )

            fondo = (255, 255, 255, 0) if con_alfa else (255, 255, 255)
            lienzo = Image.new("RGBA" if con_alfa else "RGB", (lado, lado), fondo)
            equis = (lado - base.width) // 2
            ye = (lado - base.height) // 2
            lienzo.paste(base, (equis, ye), base if con_alfa else None)

        salida = BytesIO()
        if formato == "JPEG":
            lienzo.convert("RGB").save(
                salida, format="JPEG", quality=_CALIDAD_JPEG, optimize=True, progressive=True
            )
        elif formato == "PNG":
            lienzo.save(salida, format="PNG", optimize=True)
        elif formato == "WEBP":
            lienzo.save(salida, format="WEBP", quality=_CALIDAD_WEBP, method=4)
        elif formato == "AVIF":
            lienzo.save(salida, format="AVIF", quality=_CALIDAD_AVIF)
        else:
            return archivo

        nombre = getattr(archivo, "name", "") or "imagen"
        return ContentFile(salida.getvalue(), name=nombre)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        try:
            if hasattr(archivo, "seek"):
                archivo.seek(0)
        except Exception:  # noqa: BLE001 - el archivo original se guarda igual
            pass
        return archivo
