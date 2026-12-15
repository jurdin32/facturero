"""Catálogo de empresas de mensajería de Ecuador y consulta de sus guías.

Cada empresa sabe cómo armar su enlace de rastreo a partir del número de guía. Las
que tienen una consulta pública se usando para actualizar el estado del envío sin
tener que abrir el navegador; las demás dejan el enlace listo para revisar el
estado a mano.

La lista es deliberadamente un catálogo de código para poder ampliarla sin tocar
las pantallas: basta añadir una :class:`EmpresaMensajeria` con su plantilla.
"""

from __future__ import annotations

import html as html_lib
import json
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Optional, Sequence

__all__ = [
    "ConsultaTransportadoraError",
    "EmpresaMensajeria",
    "ResultadoConsulta",
    "consultar_transportadora",
    "construir_url",
    "detectar_desde_url",
    "empresa_por_nombre",
    "empresas_para_json",
    "estado_interno_desde_texto",
]


class ConsultaTransportadoraError(Exception):
    """No se pudo consultar el estado en la empresa de mensajería."""


@dataclass(frozen=True)
class EmpresaMensajeria:
    nombre: str
    url_rastreo: str = ""
    url_plantilla: str = ""
    ayuda: str = ""
    consulta: str = ""
    dominios: tuple[str, ...] = ()
    parametro_guia: str = "guia"
    ejemplo: str = ""


@dataclass(frozen=True)
class ResultadoConsulta:
    encontrado: bool
    estado_texto: str
    detalle: str = ""
    estado_interno: str = ""


#: Empresas de mensajería y courier con operación en Ecuador. El orden es el que
#: se ve en el desplegable: primero las de reparto nacional más usadas y después
#: las internacionales.
EMPRESAS_MENSAJERIA: tuple[EmpresaMensajeria, ...] = (
    EmpresaMensajeria(
        nombre="Servientrega",
        url_rastreo="https://www.servientrega.com.ec/Tracking/",
        url_plantilla="https://www.servientrega.com.ec/Tracking/?guia={guia}&tipo=GUIA",
        ayuda="Escriba el número de guía; el enlace se arma solo (ej.: 9037936325).",
        consulta="servientrega",
        dominios=("servientrega.com.ec", "servientrega.com"),
        parametro_guia="guia",
        ejemplo="9037936325",
    ),
    EmpresaMensajeria(
        nombre="Laar Courier",
        url_rastreo="https://fenix.laarcourier.com/Tracking/",
        url_plantilla="https://fenix.laarcourier.com/Tracking/?guia={guia}",
        ayuda="Escriba el número de guía; el enlace se arma solo.",
        consulta="laar",
        dominios=("laarcourier.com",),
        parametro_guia="guia",
    ),
    EmpresaMensajeria(
        nombre="Tramaco Express",
        url_rastreo="https://www.tramaco.com.ec/rastreo.html",
        url_plantilla="https://www.tramaco.com.ec/rastreo.html?guia={guia}",
        ayuda="Escriba el número de guía de 15 dígitos; el enlace se arma solo.",
        consulta="tramaco",
        dominios=("tramaco.com.ec",),
        parametro_guia="guia",
    ),
    EmpresaMensajeria(
        nombre="Urbano Envíos",
        url_rastreo="https://www.urbano.com.ec/",
        ayuda=(
            "Urbano usa un enlace cifrado que caduca; abra su página de rastreo y "
            "pegue allí el número de guía."
        ),
        dominios=("urbano.com.ec",),
        parametro_guia="guia",
    ),
    EmpresaMensajeria(
        nombre="Servicios Postales del Ecuador (SPE)",
        url_rastreo="https://sipostal.serviciopostal.gob.ec/tracking",
        ayuda="Abra el rastreo de SPE e ingrese el número de guía.",
        consulta="spe",
        dominios=(
            "sipostal.serviciopostal.gob.ec",
            "correosdelecuador.gob.ec",
            "serviciopostal.gob.ec",
        ),
        parametro_guia="guia",
        ejemplo="EC000000000EC",
    ),
    EmpresaMensajeria(
        nombre="DHL Express",
        url_rastreo="https://www.dhl.com/ec-es/home/rastreo.html",
        url_plantilla=(
            "https://www.dhl.com/ec-es/home/rastreo.html?tracking-id={guia}"
        ),
        ayuda="Escriba el número de guía; el enlace se arma solo.",
        dominios=("dhl.com", "dhl.com.ec"),
        parametro_guia="tracking-id",
    ),
    EmpresaMensajeria(
        nombre="FedEx",
        url_rastreo="https://www.fedex.com/fedextrack/",
        url_plantilla="https://www.fedex.com/fedextrack/?trknbr={guia}",
        ayuda="Escriba el número de guía; el enlace se arma solo.",
        dominios=("fedex.com",),
        parametro_guia="trknbr",
    ),
    EmpresaMensajeria(
        nombre="UPS",
        url_rastreo="https://www.ups.com/track?loc=es_EC",
        url_plantilla="https://www.ups.com/track?loc=es_EC&tracknum={guia}",
        ayuda="Escriba el número de guía; el enlace se arma solo.",
        dominios=("ups.com",),
        parametro_guia="tracknum",
    ),
    EmpresaMensajeria(
        nombre="TNT",
        url_rastreo="https://www.tnt.com/express/es_ec/site/tracking.html",
        ayuda="Abra el rastreo de TNT e ingrese el número de guía.",
        dominios=("tnt.com",),
        parametro_guia="searchString",
    ),
    EmpresaMensajeria(
        nombre="Geomil",
        url_rastreo="https://envia.grupogeomil.com/track.aspx?C=ECU&SOURCE=ENVIA",
        ayuda="Abra el rastreo de Geomil e ingrese el número de guía.",
        dominios=("grupogeomil.com",),
        parametro_guia="guia",
    ),
    EmpresaMensajeria(
        nombre="Costamar Express",
        url_rastreo="https://costamarexpress.com/rastreo/guia",
        ayuda="Abra el rastreo de Costamar e ingrese el número de guía.",
        dominios=("costamarexpress.com",),
        parametro_guia="guia",
    ),
    EmpresaMensajeria(
        nombre="Goo Envíos",
        url_rastreo="https://gooenvios.com/rastrear",
        ayuda="Abra el rastreo de Goo Envíos e ingrese el número de guía.",
        dominios=("gooenvios.com",),
        parametro_guia="number",
    ),
    EmpresaMensajeria(
        nombre="Nostra Logistics",
        url_rastreo="https://nostralogistic.ec/",
        ayuda="Abra el sitio de Nostra Logistics para consultar su envío.",
        dominios=("nostralogistic.ec",),
        parametro_guia="guia",
    ),
)

#: Nombres anteriores o formas cortas que pueden venir escritos a mano.
_ALIAS: dict[str, str] = {
    "servientrega": "Servientrega",
    "servientrega ecuador": "Servientrega",
    "servientrega s.a.": "Servientrega",
    "laar": "Laar Courier",
    "laar courier": "Laar Courier",
    "laarcourier": "Laar Courier",
    "laar courier express": "Laar Courier",
    "tramaco": "Tramaco Express",
    "tramaco express": "Tramaco Express",
    "tmc": "Tramaco Express",
    "grupo tramaco": "Tramaco Express",
    "urbano": "Urbano Envíos",
    "urbano express": "Urbano Envíos",
    "urbano envios": "Urbano Envíos",
    "urbano envíos": "Urbano Envíos",
    "spe": "Servicios Postales del Ecuador (SPE)",
    "servicios postales": "Servicios Postales del Ecuador (SPE)",
    "servicios postales del ecuador": "Servicios Postales del Ecuador (SPE)",
    "servicios postales del ecuador (spe)": "Servicios Postales del Ecuador (SPE)",
    "correos del ecuador": "Servicios Postales del Ecuador (SPE)",
    "dhl": "DHL Express",
    "dhl express": "DHL Express",
    "dhl ecuador": "DHL Express",
    "fedex": "FedEx",
    "fedex ecuador": "FedEx",
    "ups": "UPS",
    "ups ecuador": "UPS",
    "tnt": "TNT",
    "tnt ecuador": "TNT",
    "geomil": "Geomil",
    "grupo geomil": "Geomil",
    "costamar": "Costamar Express",
    "costamar express": "Costamar Express",
    "goo": "Goo Envíos",
    "goo envios": "Goo Envíos",
    "goo envíos": "Goo Envíos",
    "nostra": "Nostra Logistics",
    "nostra logistics": "Nostra Logistics",
    "nostra logistic": "Nostra Logistics",
}

_POR_NOMBRE = {empresa.nombre: empresa for empresa in EMPRESAS_MENSAJERIA}


def _normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", texto.strip().lower())


def empresa_por_nombre(nombre: str) -> Optional[EmpresaMensajeria]:
    """Busca una empresa aunque venga con otro uso de mayúsculas o un alias."""
    if not nombre:
        return None
    clave = (nombre or "").strip()
    if clave in _POR_NOMBRE:
        return _POR_NOMBRE[clave]
    normalizado = _normalizar(clave)
    if normalizado in _POR_NOMBRE:
        return _POR_NOMBRE[normalizado]
    canonico = _ALIAS.get(normalizado)
    if canonico:
        return _POR_NOMBRE.get(canonico)
    for empresa in EMPRESAS_MENSAJERIA:
        if _normalizar(empresa.nombre) == normalizado:
            return empresa
    return None


def empresas_para_json() -> list[dict[str, Any]]:
    """Los datos que el navegador necesita para armar el enlace mientras se escribe."""
    return [
        {
            "nombre": empresa.nombre,
            "url_rastreo": empresa.url_rastreo,
            "url_plantilla": empresa.url_plantilla,
            "ayuda": empresa.ayuda,
            "dominios": list(empresa.dominios),
            "parametro_guia": empresa.parametro_guia,
            "ejemplo": empresa.ejemplo,
        }
        for empresa in EMPRESAS_MENSAJERIA
    ]


def construir_url(empresa: str | EmpresaMensajeria, codigo: str) -> str:
    """Arma el enlace de rastreo de la empresa con el número de guía."""
    datos = empresa if isinstance(empresa, EmpresaMensajeria) else empresa_por_nombre(empresa)
    guia = (codigo or "").strip()
    if datos is None or not guia:
        return ""
    if datos.url_plantilla and "{guia}" in datos.url_plantilla:
        return datos.url_plantilla.replace("{guia}", urllib.parse.quote(guia, safe=""))
    return datos.url_rastreo


def detectar_desde_url(url: str) -> tuple[str, str]:
    """Reconoce la empresa y la guía de un enlace de rastreo pegado a mano."""
    enlace = (url or "").strip()
    if not enlace:
        return "", ""
    if not re.match(r"^https?://", enlace, re.IGNORECASE):
        enlace = "https://" + enlace
    try:
        partes = urllib.parse.urlparse(enlace)
    except ValueError:
        return "", ""
    host = (partes.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    consulta = urllib.parse.parse_qs(partes.query, keep_blank_values=True)

    for empresa in EMPRESAS_MENSAJERIA:
        if not any(host == dominio or host.endswith("." + dominio) for dominio in empresa.dominios):
            continue
        codigo = ""
        for clave in (empresa.parametro_guia, "guia", "tracking", "tracknum", "trknbr", "tracking-id"):
            if clave and consulta.get(clave):
                codigo = (consulta[clave][0] or "").strip()
                if codigo:
                    break
        return empresa.nombre, codigo
    return "", ""


def estado_interno_desde_texto(texto: str) -> str:
    """Traduce el texto de una transportadora al estado que maneja la tienda."""
    normalizado = _normalizar(texto)
    if not normalizado:
        return ""
    if "anulacion negada" in normalizado or "anulación negada" in normalizado:
        return ""
    if any(
        pista in normalizado
        for pista in (
            "devuelt",
            "returned",
            "rechazad",
            "devolucion",
            "reintegro",
        )
    ):
        return "devuelto"
    if any(pista in normalizado for pista in ("cancelad", "anulad", "canceled", "cancelled")):
        return "cancelado"
    if any(
        pista in normalizado
        for pista in (
            "entregad",
            "delivered",
            "entrega al destinatario",
            "recibido por el destinatario",
        )
    ):
        return "entregado"
    if any(
        pista in normalizado
        for pista in (
            "transito",
            "en ruta",
            "en reparto",
            "distribucion",
            "despach",
            "recolect",
            "admitido",
            "en bodega",
            "en camino",
            "en proceso",
            "procesamiento",
            "out for delivery",
            "in transit",
            "picked up",
            "shipment",
        )
    ):
        return "en_transito"
    if any(
        pista in normalizado
        for pista in (
            "generad",
            "cread",
            "pendiente",
            "por recolectar",
            "recolectar",
            "preparando",
            "preparacion",
        )
    ):
        return "preparando"
    return ""


def _bajar(url: str, cabeceras: Optional[dict[str, str]] = None) -> str:
    peticion = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; Facturero/1.0)",
            **(cabeceras or {}),
        },
    )
    with urllib.request.urlopen(peticion, timeout=30) as respuesta:
        return respuesta.read().decode("utf-8", errors="ignore")


def _texto(valor: Any) -> str:
    return re.sub(r"\s+", " ", html_lib.unescape(str(valor or ""))).strip()


def _consultar_servientrega(codigo: str) -> ResultadoConsulta:
    url = construir_url("Servientrega", codigo)
    pagina = _bajar(url, {"Accept": "text/html"})
    actual = re.search(
        r"Estado actual:\s*(?:<[^>]+>\s*)*([^<]+)",
        pagina,
        flags=re.IGNORECASE,
    )
    eventos = re.findall(
        r'<div class="timeline-item">.*?<h6>(.*?)</h6>\s*<p>(.*?)</p>\s*<p>(.*?)</p>',
        pagina,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not eventos and not actual:
        raise ConsultaTransportadoraError(
            "No se encontró la guía en Servientrega. Revise el número ingresado."
        )
    estado = ""
    if actual:
        estado = _texto(actual.group(1))
    if not estado and eventos:
        estado = _texto(eventos[0][0])
    detalle = ""
    if eventos:
        detalle = " · ".join(_texto(parte) for parte in eventos[0][1:] if _texto(parte))
    return ResultadoConsulta(
        encontrado=True,
        estado_texto=estado[:120],
        detalle=detalle[:500],
        estado_interno=estado_interno_desde_texto(f"{estado} {detalle}"),
    )


def _consultar_laar(codigo: str) -> ResultadoConsulta:
    url = "https://fenix.laarcourier.com/Tracking/api/buscar/guia?" + urllib.parse.urlencode(
        {"guia": codigo}
    )
    cuerpo = _bajar(
        url,
        {
            "Accept": "application/json",
            "API_KEY_LAAR": "hL4bA4nB4yI0vI0fC8fH7eT6",
            "Authorization": "Basic YWRtaW46YWRtaW4=",
        },
    )
    datos = json.loads(cuerpo)
    if not datos.get("isSuccess"):
        raise ConsultaTransportadoraError(
            "Laar Courier no pudo consultar esa guía. Inténtelo más tarde."
        )
    filas = datos.get("objetoADeserializar") or []
    if not filas:
        raise ConsultaTransportadoraError(
            "No se encontró la guía en Laar Courier. Revise el número ingresado."
        )
    fila = filas[0]
    estado = _texto(fila.get("estado") or "")
    partes: list[str] = []
    producto = _texto(fila.get("producto"))
    if producto:
        partes.append(f"Producto: {producto}")
    origen = _texto(fila.get("ciudadOrigen"))
    destino = _texto(fila.get("ciudadDestino"))
    if origen and destino:
        partes.append(f"{origen} → {destino}")
    entrega = _texto(fila.get("fechaEntrega"))
    if entrega:
        partes.append(f"Entrega: {entrega}")
    detalle = " · ".join(partes)
    if not estado:
        estado = "En tránsito"
    return ResultadoConsulta(
        encontrado=True,
        estado_texto=estado[:120],
        detalle=detalle[:500],
        estado_interno=estado_interno_desde_texto(f"{estado} {detalle}"),
    )


def _consultar_tramaco(codigo: str) -> ResultadoConsulta:
    url = "https://www.tramaco.com.ec/apis/tracking_web.php?" + urllib.parse.urlencode(
        {"campo": "guia", "valor": codigo}
    )
    cuerpo = _bajar(
        url,
        {"Accept": "application/json", "Referer": "https://www.tramaco.com.ec/rastreo.html"},
    )
    datos = json.loads(cuerpo)
    respuesta = datos.get("cuerpoRespuesta") or {}
    mensaje = _texto(respuesta.get("mensaje")).upper()
    if mensaje.startswith("EXEPC") or mensaje.startswith("EXCEPC"):
        raise ConsultaTransportadoraError(
            "Tramaco Express no pudo consultar esa guía. Revise el número ingresado."
        )
    filas = datos.get("lstSalidaTrackGuiaWs") or []
    transaccion = datos.get("transaccion") or {}
    if not filas and not transaccion:
        raise ConsultaTransportadoraError(
            "No se encontró la guía en Tramaco Express. Revise el número ingresado."
        )
    fila = filas[0] if filas and isinstance(filas[0], dict) else {}
    estado = _texto(fila.get("estado") or fila.get("descripcion") or "")
    detalle = " · ".join(
        parte
        for parte in (
            _texto(fila.get("fechaHora")),
            _texto(fila.get("descripcion")),
        )
        if parte
    )
    if not estado:
        estado = _texto(transaccion.get("estado") or transaccion.get("estadoActual") or "")
    if not estado:
        estado = "En tránsito"
    return ResultadoConsulta(
        encontrado=True,
        estado_texto=estado[:120],
        detalle=detalle[:500],
        estado_interno=estado_interno_desde_texto(f"{estado} {detalle}"),
    )


def _consultar_spe(codigo: str) -> ResultadoConsulta:
    url = (
        "https://sipostal.serviciopostal.gob.ec/api-core/api/v1/public/shipments/"
        + urllib.parse.quote(codigo, safe="")
        + "/tracking?page=1"
    )
    cuerpo = _bajar(url, {"Accept": "application/json"})
    datos = json.loads(cuerpo)
    informacion = datos.get("data") or {}
    if not informacion.get("encontrado"):
        raise ConsultaTransportadoraError(
            "No se encontró la guía en Servicios Postales del Ecuador."
        )
    eventos = informacion.get("eventos") or []
    if not eventos:
        raise ConsultaTransportadoraError(
            "Servicios Postales del Ecuador todavía no registra movimientos para esa guía."
        )
    evento = eventos[0] if isinstance(eventos[0], dict) else {}
    estado = _texto(evento.get("gestion") or evento.get("descripcion") or "")
    detalle = " · ".join(
        _texto(parte)
        for parte in (
            evento.get("fecha"),
            evento.get("hora"),
            evento.get("descripcion"),
            evento.get("oficina"),
        )
        if _texto(parte)
    )
    if not estado:
        estado = "En tránsito"
    return ResultadoConsulta(
        encontrado=True,
        estado_texto=estado[:120],
        detalle=detalle[:500],
        estado_interno=estado_interno_desde_texto(f"{estado} {detalle}"),
    )


_CONSULTAS = {
    "servientrega": _consultar_servientrega,
    "laar": _consultar_laar,
    "tramaco": _consultar_tramaco,
    "spe": _consultar_spe,
}


def consultar_transportadora(empresa: str, codigo: str) -> ResultadoConsulta:
    """Consulta el estado de una guía en la empresa configurada."""
    datos_empresa = empresa_por_nombre(empresa)
    if datos_empresa is None:
        raise ConsultaTransportadoraError(
            "Elija la empresa de mensajería para poder consultar el estado."
        )
    codigo = (codigo or "").strip()
    if not codigo:
        raise ConsultaTransportadoraError(
            "Escriba el número de guía de la transportadora antes de consultar."
        )
    consulta = _CONSULTAS.get(datos_empresa.consulta)
    if consulta is None:
        raise ConsultaTransportadoraError(
            f"{datos_empresa.nombre} no tiene consulta automática configurada. "
            "Abra el enlace de rastreo y registre el estado manualmente."
        )
    try:
        return consulta(codigo)
    except ConsultaTransportadoraError:
        raise
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as error:
        raise ConsultaTransportadoraError(
            f"No se pudo conectar con {datos_empresa.nombre}. Revise el número de guía "
            "o inténtelo más tarde."
        ) from error
    except (ValueError, TypeError, json.JSONDecodeError) as error:
        raise ConsultaTransportadoraError(
            f"{datos_empresa.nombre} respondió de una forma que no se pudo leer. "
            "Inténtelo más tarde."
        ) from error
