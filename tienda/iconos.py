"""Iconos disponibles para las categorías del mercado.

Se guarda una clave corta en la categoría y aquí están los trazos SVG que la
vitrina pinta. La imagen que suba la plataforma tiene prioridad sobre el icono.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

ICONOS_CATEGORIA: List[Tuple[str, str]] = [
    ("etiqueta", "Etiqueta"),
    ("carpeta", "Carpeta"),
    ("ropa", "Ropa y moda"),
    ("tecnologia", "Tecnología"),
    ("celular", "Celulares"),
    ("hogar", "Hogar"),
    ("belleza", "Belleza y cuidado"),
    ("alimentos", "Alimentos y bebidas"),
    ("deportes", "Deportes"),
    ("juguetes", "Juguetes y regalos"),
    ("herramientas", "Herramientas"),
    ("libros", "Libros y papelería"),
    ("musica", "Música"),
    ("mascotas", "Mascotas"),
    ("salud", "Salud"),
    ("servicios", "Servicios"),
    ("accesorios", "Accesorios"),
    ("ofertas", "Ofertas"),
    ("calzado", "Calzado"),
    ("software", "Software"),
    ("perifericos", "Periféricos"),
    ("computadoras", "Computadoras"),
    ("electronica", "Electrónica"),
    ("electrodomesticos", "Electrodomésticos"),
    ("muebles", "Muebles"),
    ("construccion", "Construcción"),
    ("ferreteria", "Ferretería"),
    ("jardineria", "Jardinería"),
    ("automotriz", "Automotriz"),
    ("bicicletas", "Bicicletas"),
    ("joyeria", "Joyería"),
    ("relojes", "Relojes"),
    ("bebes", "Bebés y niños"),
    ("videojuegos", "Videojuegos"),
    ("peliculas", "Películas y series"),
    ("fotografia", "Fotografía"),
    ("arte", "Arte y manualidades"),
    ("oficina", "Oficina y papelería"),
    ("limpieza", "Limpieza"),
    ("seguridad", "Seguridad"),
    ("redes", "Redes y conectividad"),
    ("energia", "Energía"),
    ("transporte", "Transporte"),
    ("restaurantes", "Restaurantes y cafetería"),
    ("educacion", "Educación"),
    ("turismo", "Turismo y viajes"),
    ("inmobiliaria", "Inmobiliaria"),
    ("agricultura", "Agricultura"),
    ("finanzas", "Finanzas"),
]

TRAZOS_ICONO: Dict[str, str] = {
    "etiqueta": (
        '<path d="M20.6 13.4 11.4 4.2A2 2 0 0 0 10 3.6H4.6a1 1 0 0 0-1 1V10'
        'a2 2 0 0 0 .6 1.4l9.2 9.2a2 2 0 0 0 2.8 0l4.4-4.4a2 2 0 0 0 0-2.8z"/>'
        '<circle cx="7.5" cy="7.5" r="1.2"/>'
    ),
    "carpeta": '<path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "ropa": '<path d="M9 4 4 6l1.5 4L8 9v11h8V9l2.5 1L20 6l-5-2a3 3 0 0 1-6 0z"/>',
    "tecnologia": '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
    "celular": '<rect x="7" y="2" width="10" height="20" rx="2"/><path d="M11 18h2"/>',
    "hogar": '<path d="m3 11 9-8 9 8"/><path d="M5 10v10h14V10"/><path d="M9 20v-6h6v6"/>',
    "belleza": '<path d="M12 21s-7-4.4-7-10a4 4 0 0 1 7-2 4 4 0 0 1 7 2c0 5.6-7 10-7 10z"/>',
    "alimentos": '<path d="M4 8h16l-2 11H6z"/><path d="M8 8V6a4 4 0 0 1 8 0v2"/>',
    "deportes": '<path d="M6 7v10M3 9v6M18 7v10M21 9v6M6 12h12"/>',
    "juguetes": '<rect x="3" y="8" width="18" height="12" rx="2"/><path d="M12 8v12M3 12h18M8 8V6a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
    "herramientas": '<path d="M14.7 6.3a4 4 0 0 0-5 5L3 18l3 3 6.7-6.7a4 4 0 0 0 5-5l-2.5 2.5-2.9-2.9z"/>',
    "libros": '<path d="M4 5a2 2 0 0 1 2-2h12v16H6a2 2 0 0 0-2 2z"/><path d="M4 5v16M8 7h6"/>',
    "musica": '<path d="M9 18V5l10-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="16" cy="16" r="3"/>',
    "mascotas": '<circle cx="8" cy="8" r="1.5"/><circle cx="12" cy="6" r="1.5"/><circle cx="16" cy="8" r="1.5"/><path d="M8 14a4 4 0 0 1 8 0c0 3-4 6-4 6s-4-3-4-6z"/>',
    "salud": '<path d="M9 3h6v6h6v6h-6v6H9v-6H3V9h6z"/>',
    "servicios": '<rect x="3" y="7" width="18" height="13" rx="2"/><path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2M3 13h18"/>',
    "accesorios": '<path d="M6 8h12l1 12H5z"/><path d="M9 8V6a3 3 0 0 1 6 0v2"/>',
    "ofertas": '<path d="M19 5 5 19"/><circle cx="7" cy="7" r="2"/><circle cx="17" cy="17" r="2"/>',
    "calzado": (
        '<path d="M3 16v-5l4 1 3 3 4 1 5 2v2H3z"/>'
        '<path d="M7 10l2 2M3 18h18"/>'
    ),
    "software": (
        '<rect x="3" y="4" width="18" height="16" rx="2"/>'
        '<path d="m9 10-2 2 2 2M15 10l2 2-2 2M13 9l-2 6"/>'
    ),
    "perifericos": '<rect x="7" y="2" width="10" height="20" rx="5"/><path d="M12 6v5"/>',
    "computadoras": '<path d="M4 5h16v11H4z"/><path d="M2 19h20l-2-3H4z"/>',
    "electronica": (
        '<rect x="6" y="6" width="12" height="12" rx="2"/>'
        '<path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>'
    ),
    "electrodomesticos": (
        '<rect x="5" y="3" width="14" height="18" rx="2"/>'
        '<path d="M5 9h14"/><circle cx="12" cy="15" r="3"/>'
    ),
    "muebles": (
        '<path d="M6 11V5h12v6"/><path d="M4 11h16v6H4z"/>'
        '<path d="M6 17v3M18 17v3"/>'
    ),
    "construccion": '<path d="M4 15a8 8 0 0 1 16 0"/><path d="M2 15h20v3H2z"/><path d="M12 7v4"/>',
    "ferreteria": (
        '<path d="M14 6a4 4 0 0 0-5 5L4 16l4 4 5-5a4 4 0 0 0 5-5l-2.5 2.5-2.9-2.9z"/>'
        '<path d="m14 4 6 6"/>'
    ),
    "jardineria": (
        '<path d="M12 21V9"/>'
        '<path d="M12 13c-4 0-6-2-6-5 4 0 6 2 6 5zM12 9c0-4 2-6 6-6 0 4-2 6-6 6z"/>'
    ),
    "automotriz": (
        '<path d="M5 16 6.5 9h11L19 16"/>'
        '<rect x="3" y="15" width="18" height="4" rx="1"/>'
        '<circle cx="7" cy="19" r="1.5"/><circle cx="17" cy="19" r="1.5"/>'
    ),
    "bicicletas": (
        '<circle cx="5" cy="17" r="3"/><circle cx="19" cy="17" r="3"/>'
        '<path d="M5 17h4l4-8h4l2 8M9 9h5M13 17h6"/>'
    ),
    "joyeria": (
        '<path d="m6 4-3 5 9 11 9-11-3-5z"/>'
        '<path d="M3 9h18M9 4l-1 5 4 11 4-11-1-5"/>'
    ),
    "relojes": (
        '<circle cx="12" cy="12" r="5"/>'
        '<path d="M12 9v3l2 2M9 3h6l1 4H8zM8 17h8l-1 4H9z"/>'
    ),
    "bebes": (
        '<path d="M5 11a7 7 0 0 1 14 0z"/><path d="M4 11h17M8 11v7M17 11l2 4"/>'
        '<circle cx="8" cy="20" r="1.5"/><circle cx="16" cy="20" r="1.5"/>'
    ),
    "videojuegos": (
        '<path d="M7 9h10a4 4 0 0 1 4 4l-1 4a2 2 0 0 1-4 0l-1-2H9l-1 2a2 2 0 0 1-4 0l-1-4a4 4 0 0 1 4-4z"/>'
        '<path d="M8 11v4M6 13h4M16 12h.01M18 14h.01"/>'
    ),
    "peliculas": (
        '<rect x="3" y="8" width="18" height="12" rx="2"/>'
        '<path d="m3 8 3-5h4L7 8M11 3 8 8M15 3l-3 5M19 3l-3 5"/>'
    ),
    "fotografia": (
        '<path d="M4 7h4l2-3h4l2 3h4v12H4z"/>'
        '<circle cx="12" cy="13" r="3.5"/>'
    ),
    "arte": (
        '<path d="M12 3a9 9 0 0 0 0 18h1a2 2 0 0 0 0-4h-1a2 2 0 0 1 0-4h4a5 5 0 0 0 5-5c0-3-4-5-9-5z"/>'
        '<circle cx="7.5" cy="10.5" r="1"/><circle cx="10.5" cy="7.5" r="1"/><circle cx="14.5" cy="7.5" r="1"/>'
    ),
    "oficina": (
        '<rect x="4" y="4" width="16" height="16" rx="2"/>'
        '<path d="M8 9h8M8 13h8M8 17h5"/>'
    ),
    "limpieza": (
        '<path d="M9 3h6v5H9z"/><path d="M8 8h8l1 13H7z"/>'
        '<path d="M10 8V3M14 8V3"/>'
    ),
    "seguridad": (
        '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>'
        '<path d="m9 12 2 2 4-4"/>'
    ),
    "redes": (
        '<path d="M4 7a13 13 0 0 1 16 0M5 12.5a10 10 0 0 1 14 0"/>'
        '<path d="M8 16a5.5 5.5 0 0 1 8 0M12 19h.01"/>'
    ),
    "energia": '<path d="M13 2 4 14h7l-1 8 9-12h-7z"/>',
    "transporte": (
        '<path d="M3 7h11v9H3zM14 10h4l3 3v3h-7z"/>'
        '<circle cx="7" cy="18" r="2"/><circle cx="17" cy="18" r="2"/>'
    ),
    "restaurantes": (
        '<path d="M7 3v8a3 3 0 0 0 6 0V3M10 11v10M17 3v18M17 3c2 2 2 5 0 7"/>'
    ),
    "educacion": (
        '<path d="m2 9 10-5 10 5-10 5z"/>'
        '<path d="M6 12v5c3 2 9 2 12 0v-5M22 9v6"/>'
    ),
    "turismo": '<path d="M2 16 22 8l-8 20-3-7z"/><path d="m11 21 3-7"/>',
    "inmobiliaria": (
        '<rect x="5" y="3" width="14" height="18" rx="1"/>'
        '<path d="M9 7h2M13 7h2M9 11h2M13 11h2M9 15h2M13 15h2M10 21v-3h4v3"/>'
    ),
    "agricultura": (
        '<path d="M5 19c0-8 5-13 14-14 0 9-5 14-14 14z"/>'
        '<path d="M5 19c4-4 8-7 12-9"/>'
    ),
    "finanzas": '<path d="m3 10 9-6 9 6M4 10h16M5 10v8M9 10v8M15 10v8M19 10v8M3 21h18"/>',
}

_PISTAS_ICONO = [
    ("calzado", ("calzado", "zapato", "zapatilla", "bota", "sandalia", "tenis")),
    ("software", ("software", "programa", "licencia", "aplicacion")),
    ("perifericos", ("periferico", "mouse", "teclado", "monitor", "impresora")),
    ("computadoras", ("computadora", "laptop", "portatil", "pc", "informatica")),
    ("herramientas", ("herramienta", "taladro", "martillo")),
    ("ferreteria", ("ferreteria", "tornillo", "clavo", "llave")),
    ("ropa", ("ropa", "moda", "camisa", "pantalon", "vestido", "chaqueta")),
    ("belleza", ("belleza", "cuidado", "cosmetica", "perfume")),
    ("salud", ("salud", "medicina", "farmacia", "bienestar")),
    ("deportes", ("deporte", "gimnasio", "futbol", "balon")),
    ("alimentos", ("alimento", "supermercado", "abarrote", "bebida")),
    ("restaurantes", ("restaurante", "cafeteria", "comida")),
    ("bebes", ("bebe", "infantil", "nino", "nina")),
    ("electronica", ("electronica", "circuito", "gadget", "audio", "camara")),
    ("electrodomesticos", ("electrodomestico", "nevera", "lavadora", "microonda")),
    ("muebles", ("mueble", "silla", "mesa", "sofá", "sofa", "cama", "armario")),
    ("construccion", ("construccion", "material", "cemento", "ladrillo", "obra")),
    ("jardineria", ("jardin", "planta", "flor", "vivero", "semilla")),
    ("automotriz", ("automotriz", "carro", "auto", "vehiculo", "repuesto", "llanta")),
    ("bicicletas", ("bicicleta", "bici", "cicla")),
    ("joyeria", ("joyeria", "joya", "anillo", "collar", "pulsera")),
    ("relojes", ("reloj", "correa")),
    ("videojuegos", ("videojuego", "consola", "gamer", "gaming")),
    ("peliculas", ("pelicula", "serie", "cine")),
    ("fotografia", ("foto", "camara", "lente")),
    ("arte", ("arte", "manualidad", "pintura", "dibujo")),
    ("oficina", ("oficina", "papeleria", "utiles", "escolar")),
    ("limpieza", ("limpieza", "detergente", "aseo")),
    ("seguridad", ("seguridad", "alarma", "cerradura")),
    ("redes", ("red", "wifi", "conectividad", "internet", "router")),
    ("energia", ("energia", "electricidad", "bateria", "solar")),
    ("transporte", ("transporte", "carga", "envio", "flete")),
    ("educacion", ("educacion", "curso", "escuela", "colegio")),
    ("turismo", ("turismo", "viaje", "hotel", "vuelo")),
    ("inmobiliaria", ("inmobiliaria", "propiedad", "casa", "apartamento")),
    ("agricultura", ("agricultura", "campo", "cultivo", "ganado")),
    ("finanzas", ("finanza", "banco", "credito", "seguro")),
    ("mascotas", ("mascota", "perro", "gato", "animal")),
    ("libros", ("libro", "lectura", "revista")),
    ("musica", ("musica", "instrumento")),
    ("hogar", ("hogar", "decoracion", "cocina", "bano")),
    ("celular", ("celular", "telefono", "movil", "smartphone")),
    ("servicios", ("servicio", "profesional", "consultoria")),
    ("accesorios", ("accesorio", "bolso", "cartera", "gafas")),
    ("ofertas", ("oferta", "promocion", "descuento")),
    ("tecnologia", ("tecnologia", "tech", "equipo")),
    ("carpeta", ("categoria", "general")),
    ("etiqueta", ("etiqueta",)),
]


def _normalizar(texto: str) -> str:
    import unicodedata

    base = unicodedata.normalize("NFKD", texto or "")
    return "".join(letra for letra in base if not unicodedata.combining(letra)).lower()


def icono_sugerido(categoria: object) -> str:
    """El icono que le queda mejor a una categoría según su nombre."""
    nombre = _normalizar(getattr(categoria, "nombre", "") or "")
    slug = _normalizar(getattr(categoria, "slug", "") or "")
    texto = f"{nombre} {slug}"
    for clave, pistas in _PISTAS_ICONO:
        if any(pista in texto for pista in pistas):
            return clave
    return ICONO_POR_DEFECTO

ICONO_POR_DEFECTO = "etiqueta"
