"""Tareas periódicas de la tienda."""

from __future__ import annotations

from celery import shared_task


@shared_task(name="tienda.actualizar_estados_envios")
def actualizar_estados_envios() -> dict[str, int]:
    """Consulta las transportadoras con API pública y actualiza los envíos abiertos."""
    from .envios import actualizar_estados_envios as actualizar

    resultados, errores = actualizar()
    return {"consultados": len(resultados), "errores": len(errores)}
