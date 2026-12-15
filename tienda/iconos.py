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
}

ICONO_POR_DEFECTO = "etiqueta"
