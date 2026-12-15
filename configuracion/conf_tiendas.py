"""Resuelve la configuración del SRI según la tienda de la petición.

El paquete factec guarda las configuraciones de emisor, pero no sabe de tiendas.
Aquí se envuelve su resolución para que:

* el administrador de una tienda solo vea y use las configuraciones de su tienda;
* una tienda nueva empiece sin configuración (formulario en blanco);
* el superadministrador conserve las configuraciones globales que ya existían;
* solo la tienda principal heredada (anterior a las tiendas con RUC) siga viendo
  esas configuraciones globales en la vitrina pública.
"""

from __future__ import annotations

from typing import Any, Optional

from factec.catalogos import Ambiente, leer_ambiente
from factec.django import conf

from .tienda_contexto import fijar_tienda, soltar_tienda, tienda_actual

__all__ = ["hay_configuracion_activa", "instalar", "configuracion_activa", "logo_de_tienda"]

_instalada = False
_original_configuracion_activa = None
_original_ambiente = None


def _global_sin_tienda(ambiente: Optional[int] = None) -> Optional[Any]:
    """La configuración global (sin tienda) activa, como la usaba el sistema."""
    try:
        if not conf.obtener("USAR_BASE_DE_DATOS", True):
            return _original_configuracion_activa(ambiente) if _original_configuracion_activa else None
        from factec.django.models import ConfiguracionEmisor

        consulta = ConfiguracionEmisor.objects.filter(
            activo=True, tienda_asociada__isnull=True
        )
        if ambiente is not None:
            return consulta.filter(ambiente=int(ambiente)).order_by("-ambiente").first()
        preferido = leer_ambiente(conf.obtener("AMBIENTE", int(Ambiente.PRUEBAS)))
        elegida = consulta.filter(ambiente=preferido).order_by("-pk").first()
        if elegida is not None:
            return elegida
        return consulta.order_by("-ambiente").first()
    except Exception:  # noqa: BLE001
        if _original_configuracion_activa is not None:
            return _original_configuracion_activa(ambiente)
        return None


def _hereda_la_global(tienda: Any) -> bool:
    """Si la tienda es la principal histórica, anterior a las tiendas con RUC.

    Las tiendas nuevas siempre nacen con RUC y su propia configuración: nunca
    deben heredar el emisor que quedó de antes en la configuración global.
    """
    if not getattr(tienda, "es_principal", False):
        return False
    return not (getattr(tienda, "ruc", None) or "").strip()


def configuracion_activa(ambiente: Optional[int] = None) -> Optional[Any]:
    tienda = tienda_actual()
    if tienda is not None:
        try:
            from factec.django.models import ConfiguracionEmisor

            from .models import EmisorDeTienda

            relaciones = list(
                EmisorDeTienda.objects.filter(tienda=tienda, activo=True).select_related(
                    "configuracion"
                )
            )
            activas = [rel.configuracion for rel in relaciones if rel.configuracion_id]
            if ambiente is not None:
                activas = [c for c in activas if int(c.ambiente) == int(ambiente)]
            if activas:
                return sorted(activas, key=lambda c: (int(c.ambiente), c.pk))[-1]
            if _hereda_la_global(tienda):
                return _global_sin_tienda(ambiente)
            return None
        except Exception:  # noqa: BLE001 - base sin migrar o durante pruebas
            if _hereda_la_global(tienda):
                return _global_sin_tienda(ambiente)
            return None
    return _global_sin_tienda(ambiente)


def hay_configuracion_activa() -> bool:
    """Si existe alguna configuración activa, global o de alguna tienda.

    Lo consulta el chequeo del SRI para no reportar E009 cuando la configuración
    activa pertenece a una tienda y no al ámbito global.
    """
    try:
        from factec.django.models import ConfiguracionEmisor

        from .models import EmisorDeTienda

        if EmisorDeTienda.objects.filter(activo=True).exists():
            return True
        return ConfiguracionEmisor.objects.filter(
            activo=True, tienda_asociada__isnull=True
        ).exists()
    except Exception:  # noqa: BLE001
        return False


def _ambiente() -> int:
    activa = configuracion_activa()
    if activa is not None:
        return int(activa.ambiente)
    return leer_ambiente(conf.obtener("AMBIENTE", int(Ambiente.PRUEBAS)))


def instalar() -> None:
    """Sustituye la resolución de factec por la que conoce las tiendas."""
    global _instalada, _original_configuracion_activa, _original_ambiente
    if _instalada:
        return
    _original_configuracion_activa = conf.configuracion_activa
    _original_ambiente = conf.ambiente
    conf.configuracion_activa = configuracion_activa
    conf.ambiente = _ambiente
    conf.hay_configuracion_activa = hay_configuracion_activa
    _instalada = True


def logo_de_tienda(tienda: Optional[Any] = None) -> str:
    """La dirección del logo de la tienda, si su emisor activo tiene uno."""
    from factec.django import conf

    from .models import LogoEmisor

    token = fijar_tienda(tienda) if tienda is not None else None
    try:
        if tienda is not None:
            try:
                conf.limpiar_cache()
            except Exception:  # noqa: BLE001
                pass
        emisor = configuracion_activa()
        logo = LogoEmisor.de(emisor)
        return logo.url if logo is not None else ""
    finally:
        if token is not None:
            soltar_tienda(token)
            try:
                conf.limpiar_cache()
            except Exception:  # noqa: BLE001
                pass
