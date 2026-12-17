"""Los archivos que se adjuntan a un mensaje del chat.

Se aceptan imágenes y documentos de uso corriente. El archivo se guarda con un
nombre aleatorio dentro de la carpeta de la conversación y se sirve por una vista
con permiso, no por la carpeta pública de medios.
"""

from __future__ import annotations

import mimetypes
import os
import uuid
from typing import Any, Iterable, List

from django.core.exceptions import ValidationError

__all__ = [
    "EXTENSIONES_ADJUNTO",
    "EXTENSIONES_IMAGEN_ADJUNTO",
    "MAX_ADJUNTOS",
    "TAMANO_MAXIMO_ADJUNTO",
    "extension_de",
    "guardar_adjuntos",
    "ruta_adjunto",
    "validar_adjuntos",
]

#: Lo que se puede adjuntar en un mensaje. Se deja fuera el SVG y todo lo que el
#: navegador pueda ejecutar como página.
EXTENSIONES_ADJUNTO = (
    "jpg", "jpeg", "png", "webp", "gif",
    "pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx",
    "txt", "csv", "zip",
)

EXTENSIONES_IMAGEN_ADJUNTO = ("jpg", "jpeg", "png", "webp", "gif")

#: 10 MB por archivo y hasta cinco archivos por mensaje.
TAMANO_MAXIMO_ADJUNTO = 10 * 1024 * 1024
MAX_ADJUNTOS = 5

_TIPOS = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
    "gif": "image/gif",
    "pdf": "application/pdf",
    "doc": "application/msword",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xls": "application/vnd.ms-excel",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "ppt": "application/vnd.ms-powerpoint",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "txt": "text/plain",
    "csv": "text/csv",
    "zip": "application/zip",
}


def extension_de(nombre: str) -> str:
    return os.path.splitext(os.path.basename(nombre or ""))[1].lstrip(".").lower()


def _nombre_limpio(archivo: Any) -> str:
    return os.path.basename(str(getattr(archivo, "name", "") or "")).strip()


def validar_adjuntos(archivos: Iterable[Any]) -> List[Any]:
    """Revisa los archivos recibidos y devuelve la lista limpia."""
    lista = [archivo for archivo in (archivos or []) if archivo is not None]
    if len(lista) > MAX_ADJUNTOS:
        raise ValidationError(
            f"Puede adjuntar como máximo {MAX_ADJUNTOS} archivos por mensaje."
        )
    for archivo in lista:
        nombre = _nombre_limpio(archivo)
        if not nombre:
            raise ValidationError("Uno de los archivos no tiene nombre.")
        extension = extension_de(nombre)
        if extension not in EXTENSIONES_ADJUNTO:
            raise ValidationError(
                f"«{nombre}» no es un tipo de archivo permitido. "
                "Adjunte imágenes o documentos PDF, Word, Excel, PowerPoint, texto o ZIP."
            )
        tamano = getattr(archivo, "size", 0) or 0
        if tamano <= 0:
            raise ValidationError(f"«{nombre}» está vacío.")
        if tamano > TAMANO_MAXIMO_ADJUNTO:
            raise ValidationError(f"«{nombre}» no puede pasar de 10 MB.")
    return lista


def ruta_adjunto(instancia: Any, nombre: str) -> str:
    """Nombre interno del archivo dentro de la carpeta de su conversación."""
    extension = extension_de(nombre) or "bin"
    conversacion_id = getattr(
        getattr(getattr(instancia, "mensaje", None), "conversacion", None),
        "pk",
        None,
    )
    return f"adjuntos_chat/{conversacion_id or 'sin-conversacion'}/{uuid.uuid4().hex}.{extension}"


def guardar_adjuntos(mensaje: Any, archivos: Iterable[Any]) -> List[Any]:
    """Guarda los adjuntos ya validados de un mensaje."""
    from .models import MensajeAdjunto

    guardados = []
    for archivo in archivos or []:
        nombre = _nombre_limpio(archivo)[:255]
        extension = extension_de(nombre)
        tipo = _TIPOS.get(extension) or mimetypes.guess_type(nombre)[0] or "application/octet-stream"
        guardados.append(
            MensajeAdjunto.objects.create(
                mensaje=mensaje,
                archivo=archivo,
                nombre=nombre,
                tipo=tipo,
                tamano=getattr(archivo, "size", 0) or 0,
            )
        )
    return guardados
