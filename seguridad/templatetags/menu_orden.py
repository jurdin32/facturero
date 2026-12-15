"""El orden del menú, también para los apartados.

El menú tiene los apartados escritos a mano para conservar sus iconos y sus
enlaces. Para que se puedan mover enteros sin reescribir la plantilla, cada
apartado y cada opción llevan un ``order`` de CSS sacado del campo ``orden``:
así el orden que se guarda al arrastrar vale igual para un apartado conocido
que para uno creado desde la aplicación.
"""

from __future__ import annotations

from typing import Any, Dict, Tuple

from django import template
from django.db.models import Min
from personalize_options.models import Opcion

register = template.Library()


def _mapas(context: Any) -> Tuple[Dict[str, int], Dict[str, int]]:
    """Los puestos de los apartados y el orden de cada opción.

    Se calcula una sola vez por petición: el menú se pinta dos veces (lateral y
    panel del móvil) y no tiene sentido consultar dos veces la misma tabla.
    """
    peticion = context.get("request")
    guardados = getattr(peticion, "_orden_del_menu", None) if peticion else None
    if guardados is not None:
        return guardados

    # El apartado va donde va su primera opción en el menú.
    filas = (
        Opcion.objects.filter(activo=True, en_menu=True)
        .values("grupo")
        .annotate(primero=Min("orden"))
        .order_by("primero", "grupo")
    )
    apartados = {fila["grupo"]: puesto for puesto, fila in enumerate(filas, start=1)}
    opciones = dict(
        Opcion.objects.filter(activo=True).values_list("clave", "orden")
    )
    guardados = (apartados, opciones)
    if peticion is not None:
        peticion._orden_del_menu = guardados
    return guardados


@register.simple_tag(takes_context=True)
def orden_apartado(context: Any, grupo: str) -> int:
    """El puesto del apartado dentro del menú (1 = primero)."""
    return _mapas(context)[0].get(grupo, 9999)


@register.simple_tag(takes_context=True)
def orden_opcion(context: Any, clave: str) -> int:
    """El orden de una opción dentro de su apartado."""
    return _mapas(context)[1].get(clave, 9998)


def _vecinos(context: Any) -> Dict[int, Tuple[bool, bool]]:
    """Para cada opción, si tiene con quién cambiar de puesto.

    Se mira el orden de verdad (``orden`` dentro de su apartado), no el que tenga
    la tabla en ese momento: aunque la lista esté ordenada por nombre, las flechas
    mueven dentro del apartado.
    """
    peticion = context.get("request")
    guardados = getattr(peticion, "_vecinos_de_las_opciones", None) if peticion else None
    if guardados is not None:
        return guardados

    guardados: Dict[int, Tuple[bool, bool]] = {}
    por_grupo: Dict[str, list] = {}
    for pk, grupo in Opcion.objects.order_by("grupo", "orden", "nombre", "pk").values_list(
        "pk", "grupo"
    ):
        por_grupo.setdefault(grupo, []).append(pk)
    for puestos in por_grupo.values():
        for indice, pk in enumerate(puestos):
            guardados[pk] = (indice > 0, indice < len(puestos) - 1)

    if peticion is not None:
        peticion._vecinos_de_las_opciones = guardados
    return guardados


@register.simple_tag(takes_context=True)
def puede_subir(context: Any, pk: int) -> bool:
    """¿Tiene esa opción otra antes en su apartado?"""
    return _vecinos(context).get(pk, (False, False))[0]


@register.simple_tag(takes_context=True)
def puede_bajar(context: Any, pk: int) -> bool:
    """¿Tiene esa opción otra después en su apartado?"""
    return _vecinos(context).get(pk, (False, False))[1]


# --------------------------------------------------------- la opción activa

#: La dirección de la aplicación: la opción raíz (el tablero) solo se marca en su
#: propia página; el resto de opciones también cuando se está en una hija suya.
RAIZ_PRIVADA = "/panel_usuario/"

#: Opciones del menú cuyas direcciones llevan la tienda en el camino: no se pueden
#: comparar con una dirección fija, así que se reconocen por el nombre de la ruta.
CLAVES_POR_RUTA = {
    "mi_tienda": "mi_tienda",
    "roles_tienda": "roles_tienda",
    "rol_tienda_nuevo": "roles_tienda",
    "rol_tienda_editar": "roles_tienda",
    "usuarios_tienda": "usuarios_tienda",
    "usuario_tienda_nuevo": "usuarios_tienda",
    "usuario_tienda_editar": "usuarios_tienda",
    "mi_tienda_config": "configuracion_tienda",
    "movimientos_tienda": "movimientos_tienda",
    "control": "control_monetario",
    "porcentaje_global": "control_monetario",
    "movimientos": "control_monetario",
    "movimiento_nuevo": "control_monetario",
    "tiendas": "tiendas",
    "tienda_nueva": "tiendas",
    "tienda_detalle": "tiendas",
    "tienda_editar": "tiendas",
    "invitacion_nueva": "tiendas",
    "invitacion_revocar": "tiendas",
}


def _coincide(ruta: str, url: str) -> bool:
    """¿La ruta actual es esa opción o una pantalla que cuelga de ella?"""
    url = (url or "").strip()
    if not url.startswith("/"):
        return False
    if ruta == url:
        return True
    if url in ("/", RAIZ_PRIVADA):
        return False
    return ruta.startswith(url.rstrip("/") + "/")


def _estado_del_menu(context: Any) -> Tuple[str, set]:
    """La clave de la opción activa y los apartados que deben quedar abiertos.

    Se calcula una sola vez por petición: el menú se pinta dos veces y cada
    apartado y opción consulta lo mismo.
    """
    peticion = context.get("request")
    guardado = getattr(peticion, "_estado_del_menu", None) if peticion else None
    if guardado is not None:
        return guardado

    ruta = getattr(peticion, "path", "") or ""
    filas = list(
        Opcion.objects.filter(activo=True).exclude(url="").values_list("clave", "grupo", "url")
    )
    activa = ""
    mejor_largo = -1
    abiertos = set()
    for clave, grupo, url in filas:
        if not _coincide(ruta, url):
            continue
        abiertos.add(grupo)
        largo = len((url or "").strip())
        if largo > mejor_largo:
            mejor_largo = largo
            activa = clave
    if ruta.startswith("/panel_usuario/admin/"):
        abiertos.add("Sistema")

    resolver = getattr(peticion, "resolver_match", None) if peticion is not None else None
    nombre_ruta = getattr(resolver, "url_name", "") if resolver is not None else ""
    clave_ruta = CLAVES_POR_RUTA.get(nombre_ruta)
    if clave_ruta:
        fila = next((fila for fila in filas if fila[0] == clave_ruta), None)
        if fila is not None:
            activa = clave_ruta
            abiertos.add(fila[1])

    guardado = (activa, abiertos)
    if peticion is not None:
        peticion._estado_del_menu = guardado
    return guardado


@register.simple_tag(takes_context=True)
def menu_activa(context: Any) -> str:
    """La clave de la opción que corresponde a la pantalla en la que se está."""
    return _estado_del_menu(context)[0]


@register.simple_tag(takes_context=True)
def menu_abiertos(context: Any) -> set:
    """Los apartados que deben salir desplegados en esta pantalla."""
    return _estado_del_menu(context)[1]
