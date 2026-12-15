"""Carga masiva de productos y servicios desde Excel o CSV.

La plantilla y el lector comparten :data:`COLUMNAS`: así no se puede añadir un
campo al formulario del producto y olvidarlo de la carga masiva. Las columnas
obligatorias se pintan en rojo en el Excel y se validan antes de guardar nada.
"""

from __future__ import annotations

import csv
import io
import logging
import mimetypes
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable, Optional

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import transaction
from django.db.models import Q
from django.utils.html import escape
from factec.catalogos import PORCENTAJE_IVA
from factec.django.campos_adicionales import LONGITUD_CAMPO_ADICIONAL
from factec.django.documentos import (
    OPCIONES_TARIFA_IVA,
    Producto,
    TipoProducto,
    escribir_campos_adicionales,
    leer_campos_adicionales,
)
from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from tienda.models import (
    EXTENSIONES_IMAGEN,
    EXTENSIONES_VIDEO,
    TAMANO_MAXIMO_IMAGEN,
    TAMANO_MAXIMO_VIDEO,
    Categoria,
    ImagenProducto,
    ProductoTienda,
    es_video,
)
from tienda.texto import a_html

from .forms import FormularioProducto, FormularioTienda

__all__ = [
    "COLUMNAS",
    "COLUMNAS_OBLIGATORIAS",
    "MAX_FILAS",
    "ErrorCarga",
    "generar_plantilla",
    "analizar_archivo",
    "importar_archivo",
]

logger = logging.getLogger(__name__)

MAX_FILAS = 2000
MAX_BYTES_ARCHIVO = 10 * 1024 * 1024

COLOR_OBLIGATORIA = "C00000"
COLOR_OPCIONAL = "334155"

#: Sugerencias para el desplegable de unidad de medida; se puede escribir otra.
UNIDADES_MEDIDA_SUGERIDAS = (
    "UNIDAD",
    "SERVICIO",
    "CAJA",
    "DOCENA",
    "PAR",
    "KG",
    "GRAMO",
    "LITRO",
    "MILILITRO",
    "METRO",
    "CENTIMETRO",
    "PAQUETE",
    "FUNDA",
    "HORA",
    "DIA",
    "MES",
    "VISITA",
)


@dataclass(frozen=True)
class ColumnaCarga:
    clave: str
    titulo: str
    obligatoria: bool = False
    ancho: int = 24
    ayuda: str = ""
    ejemplo: str = ""


COLUMNAS: tuple[ColumnaCarga, ...] = (
    ColumnaCarga(
        "tipo", "Tipo", True, 18,
        "Producto (bien) o Servicio.",
        "Producto (bien)",
    ),
    ColumnaCarga(
        "descripcion", "Descripción", True, 34,
        "Nombre del producto o servicio. Se usa igual en la factura y en la tienda.",
        "Camiseta de algodón",
    ),
    ColumnaCarga(
        "detalle", "Detalle", False, 42,
        "Un solo texto para la ficha de la tienda y los detalles de la factura. "
        "Puede ser una frase libre o pares NOMBRE=VALOR separados por «;»: "
        "MARCA=ACME; GARANTIA=12 MESES.",
        "Incluye supervisión y hosting por 3 meses",
    ),
    ColumnaCarga(
        "precio_unitario", "Precio sin IVA", True, 18,
        "Precio del proveedor sin impuestos. Con el porcentaje de ganancia se calcula el precio de venta.",
        "10,50",
    ),
    ColumnaCarga(
        "codigo_porcentaje_iva", "IVA", True, 24,
        "Etiqueta del IVA: IVA 15%, IVA 12%, IVA 5%, Exento de IVA, etc.",
        "IVA 15%",
    ),
    ColumnaCarga(
        "porcentaje_ganancia", "Porcentaje de ganancia (%)", False, 22,
        "Porcentaje que se suma al precio del proveedor para calcular el precio de venta.",
        "15",
    ),
    ColumnaCarga(
        "unidad_medida", "Unidad de medida", False, 20,
        "Vacía: UNIDAD para un bien y SERVICIO para un servicio.",
        "UNIDAD",
    ),
    ColumnaCarga(
        "codigo_auxiliar", "Código auxiliar", False, 20,
        "Código de barras o del fabricante.",
        "CAM-001",
    ),
    ColumnaCarga(
        "stock_inicial", "Stock inicial", False, 16,
        "Solo para bienes. Queda como el primer movimiento del inventario.",
        "10",
    ),
    ColumnaCarga(
        "minimo", "Mínimo para reponer", False, 20,
        "Existencias mínimas antes de avisar. Vacío o 0: sin aviso.",
        "2",
    ),
    ColumnaCarga(
        "ubicacion", "Ubicación", False, 20,
        "Bodega, estante o lugar donde se guarda.",
        "Bodega A",
    ),
    ColumnaCarga(
        "publicado", "Publicado en la tienda", False, 22,
        "Sí o No. Si se deja vacío, queda No.",
        "Sí",
    ),
    ColumnaCarga(
        "destacado", "Destacado en la portada", False, 24,
        "Sí o No.",
        "No",
    ),
    ColumnaCarga(
        "categoria", "Categoría", False, 28,
        "Ruta o nombre de una categoría de la tienda: ROPA › CAMISETAS. Si no existe, se crea en MAYÚSCULAS.",
        "",
    ),
    ColumnaCarga(
        "precio_oferta", "Precio de oferta", False, 18,
        "Precio sin IVA; debe ser menor que el precio normal.",
        "",
    ),
    ColumnaCarga(
        "peso", "Peso (kg)", False, 14,
        "Opcional: para calcular el envío.",
        "0,250",
    ),
    ColumnaCarga(
        "oferta_desde", "Oferta desde", False, 16,
        "Fecha AAAA-MM-DD o DD/MM/AAAA. Vacío: empieza ya.",
        "",
    ),
    ColumnaCarga(
        "oferta_hasta", "Oferta hasta", False, 16,
        "Fecha AAAA-MM-DD o DD/MM/AAAA. Vacío: no caduca.",
        "",
    ),
    ColumnaCarga(
        "fotos", "Fotos (rutas de archivo)", False, 42,
        "Rutas locales de fotos o videos separadas por punto y coma o saltos de línea. Ejemplo: C:/fotos/producto.jpg. La primera es la principal.",
        "",
    ),
    ColumnaCarga(
        "fotos_alt", "Texto alternativo de las fotos", False, 32,
        "Opcional. Si hay varias fotos, sepárelos con coma o punto y coma.",
        "",
    ),
)
COLUMNAS_POR_CLAVE = {columna.clave: columna for columna in COLUMNAS}
COLUMNAS_OBLIGATORIAS = tuple(c for c in COLUMNAS if c.obligatoria)


class ErrorCarga(Exception):
    """Un problema que impide leer o importar el archivo."""


class ErrorValor(ValueError):
    """Un valor de una celda que no tiene el formato esperado."""


# --------------------------------------------------------------- utilidades


def _normalizar(texto: Any) -> str:
    texto = str(texto or "").replace("*", "").strip()
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto).lower()


def _vacio(valor: Any) -> bool:
    return valor is None or (isinstance(valor, str) and not valor.strip())


def _texto(valor: Any) -> str:
    if valor is None:
        return ""
    if isinstance(valor, datetime):
        return valor.date().isoformat()
    if isinstance(valor, date):
        return valor.isoformat()
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    if isinstance(valor, Decimal):
        return format(valor, "f")
    return str(valor).strip()


def _numero_texto(valor: Any, nombre: str) -> str:
    if _vacio(valor):
        return ""
    if isinstance(valor, bool):
        raise ErrorValor(f"«{nombre}» debe ser un número.")
    if isinstance(valor, Decimal):
        return format(valor, "f")
    if isinstance(valor, float):
        return format(valor, "f").rstrip("0").rstrip(".")
    if isinstance(valor, int):
        return str(valor)
    return str(valor).strip()


def _entero(valor: Any, nombre: str) -> Optional[int]:
    texto = _numero_texto(valor, nombre)
    if not texto:
        return None
    try:
        numero = Decimal(texto.replace(",", "."))
    except (InvalidOperation, ValueError) as error:
        raise ErrorValor(f"«{nombre}» debe ser un número entero.") from error
    if numero != numero.to_integral_value():
        raise ErrorValor(f"«{nombre}» debe ser un número entero.")
    if numero < 0:
        raise ErrorValor(f"«{nombre}» no puede ser negativo.")
    return int(numero)


def _booleano(valor: Any, nombre: str, por_omision: bool = False) -> bool:
    if _vacio(valor):
        return por_omision
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, (int, float, Decimal)):
        if valor in (0, 1):
            return bool(valor)
        raise ErrorValor(f"«{nombre}» debe ser Sí o No.")
    texto = _normalizar(valor)
    if texto in ("si", "s", "1", "true", "verdadero", "x"):
        return True
    if texto in ("no", "n", "0", "false", "falso"):
        return False
    raise ErrorValor(f"«{nombre}» debe ser Sí o No.")


def _fecha(valor: Any, nombre: str) -> Optional[str]:
    if _vacio(valor):
        return ""
    if isinstance(valor, datetime):
        return valor.date().isoformat()
    if isinstance(valor, date):
        return valor.isoformat()
    texto = str(valor).strip()
    for formato in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(texto, formato).date().isoformat()
        except ValueError:
            continue
    raise ErrorValor(f"«{nombre}» no es una fecha válida. Use AAAA-MM-DD o DD/MM/AAAA.")


def _tipo(valor: Any) -> str:
    if _vacio(valor):
        raise ErrorValor("La columna «Tipo» es obligatoria.")
    texto = _normalizar(valor)
    if texto in (
        "producto",
        "producto (bien)",
        "producto/bien",
        "bien",
        "bienes",
        TipoProducto.PRODUCTO.value,
    ):
        return TipoProducto.PRODUCTO.value
    if texto in ("servicio", "servicios", TipoProducto.SERVICIO.value):
        return TipoProducto.SERVICIO.value
    raise ErrorValor("«Tipo» debe ser «Producto (bien)» o «Servicio».")


def _iva(valor: Any) -> str:
    if _vacio(valor):
        raise ErrorValor("La columna «IVA» es obligatoria.")
    texto = _normalizar(valor)
    etiquetas = {_normalizar(etiqueta): codigo for codigo, etiqueta in OPCIONES_TARIFA_IVA}
    if texto in etiquetas:
        return etiquetas[texto]
    if texto in PORCENTAJE_IVA:
        return texto
    if isinstance(valor, (int, float, Decimal)) or re.fullmatch(r"\d+(?:[.,]\d+)?%?", texto):
        numero = str(valor).strip().replace("%", "").replace(",", ".")
        try:
            porcentaje = Decimal(numero)
        except InvalidOperation as error:
            raise ErrorValor(
                "«IVA» debe ser una tarifa de la lista (IVA 15%, Exento de IVA…)."
            ) from error
        if porcentaje == porcentaje.to_integral_value():
            codigo_entero = str(int(porcentaje))
            if codigo_entero in PORCENTAJE_IVA:
                return codigo_entero
        for codigo, tasa in PORCENTAJE_IVA.items():
            if tasa == porcentaje:
                return codigo
        raise ErrorValor(
            "«IVA» no corresponde a una tarifa del SRI. Use la lista del desplegable."
        )
    raise ErrorValor(
        "«IVA» debe ser una tarifa de la lista (IVA 15%, Exento de IVA…)."
    )


def _errores_de_formulario(formulario: Any) -> list[str]:
    errores: list[str] = []
    for campo, mensajes in formulario.errors.items():
        if campo == "__all__":
            etiqueta = "General"
        else:
            try:
                etiqueta = formulario.fields[campo].label or campo
            except KeyError:
                etiqueta = campo
        for mensaje in mensajes:
            errores.append(f"{etiqueta}: {mensaje}")
    return errores


def _categorias_disponibles(tienda: Any) -> Any:
    """Las categorías son globales; la tienda no cambia el catálogo disponible."""
    return Categoria.objects.all().select_related("padre")


def _partes_de_categoria(valor: Any) -> list[str]:
    """Separa una ruta de categoría y la deja en MAYÚSCULAS.

    Acepta los separadores que usa la aplicación (``›``), la barra y ``>``.
    Cada parte se guarda en mayúsculas para no depender de cómo se escribió en
    el archivo.
    """
    texto = _texto(valor).replace("›", "/").replace(">", "/")
    return [
        parte.strip().upper()
        for parte in re.split(r"[/\\]+", texto)
        if parte.strip()
    ]


def _crear_categoria(valor: Any, tienda: Any) -> Categoria:
    """Crea la rama de categorías que falte, en MAYÚSCULAS, y devuelve la hoja."""
    partes = _partes_de_categoria(valor)
    if not partes:
        raise ErrorValor("El nombre de la categoría está vacío.")
    disponibles = list(_categorias_disponibles(tienda))
    padre = None
    for parte in partes:
        padre_id = padre.pk if padre is not None else None
        buscada = _normalizar(parte)
        existente = next(
            (
                categoria
                for categoria in disponibles
                if categoria.padre_id == padre_id
                and _normalizar(categoria.nombre) == buscada
            ),
            None,
        )
        if existente is None:
            existente = Categoria.objects.create(
                nombre=parte,
                padre=padre,
            )
            disponibles.append(existente)
        padre = existente
    return padre


def _resolver_categoria(valor: Any, tienda: Any, crear: bool = False) -> str:
    """Devuelve el id de la categoría; si no existe y ``crear``, la crea.

    En la vista previa (``crear=False``) una categoría nueva no se guarda: se
    valida el nombre y se crea al confirmar la importación.
    """
    if _vacio(valor):
        return ""
    texto = _normalizar(valor)
    consulta = _categorias_disponibles(tienda)
    if isinstance(valor, (int, float, Decimal)) or texto.isdigit():
        try:
            categoria = consulta.filter(pk=int(Decimal(str(valor)))).first()
        except (InvalidOperation, ValueError):
            categoria = None
        if categoria is not None:
            return str(categoria.pk)
        raise ErrorValor(f"No existe la categoría con número «{valor}» en esta tienda.")
    posibles = []
    for categoria in consulta:
        if _normalizar(categoria.ruta) == texto or _normalizar(categoria.nombre) == texto:
            posibles.append(categoria)
    if len(posibles) > 1:
        raise ErrorValor(
            f"La categoría «{_texto(valor)}» coincide con varias. Escriba su ruta completa."
        )
    if posibles:
        return str(posibles[0].pk)
    if not crear:
        raise ErrorValor(
            f"La categoría «{_texto(valor)}» no existe en el mercado. "
            "Pida a la plataforma que la cree o elija una de las que ya hay."
        )
    return str(_crear_categoria(valor, tienda).pk)


def _rutas_fotos(valor: Any) -> list[str]:
    if _vacio(valor):
        return []
    return [parte.strip() for parte in re.split(r"[\n;]+", str(valor)) if parte.strip()]


def _alts_fotos(valor: Any) -> list[str]:
    if _vacio(valor):
        return []
    return [parte.strip() for parte in re.split(r"[\n,;]+", str(valor)) if parte.strip()]


def _ruta_local_foto(valor: Any) -> Path:
    """La ruta local del archivo, aceptando comillas y el formato de Windows.

    No se aceptan URL: se pide expresamente una ruta del disco para no confundir
    una dirección de internet con un archivo.
    """
    texto = str(valor or "").strip().strip('"').strip("'")
    if re.match(r"^(?:https?|ftp)://", texto, re.IGNORECASE):
        raise ErrorValor(
            f"«{texto}» es una URL. Escriba la ruta local del archivo "
            "(por ejemplo C:/fotos/producto.jpg)."
        )
    if not texto:
        raise ErrorValor("La ruta de la foto está vacía.")
    ruta = Path(texto).expanduser()
    if not ruta.exists():
        raise ErrorValor(f"No existe la foto en la ruta «{texto}».")
    if not ruta.is_file():
        raise ErrorValor(f"La ruta «{texto}» no es un archivo.")
    extension = ruta.suffix.lower().lstrip(".")
    if extension not in EXTENSIONES_IMAGEN + EXTENSIONES_VIDEO:
        raise ErrorValor(
            f"La foto «{texto}» no tiene un formato permitido "
            "(PNG, JPG, WEBP, AVIF o video MP4/WEBM)."
        )
    limite = (
        TAMANO_MAXIMO_VIDEO
        if extension in EXTENSIONES_VIDEO
        else TAMANO_MAXIMO_IMAGEN
    )
    if ruta.stat().st_size > limite:
        raise ErrorValor(f"La foto «{texto}» supera el tamaño máximo permitido.")
    if ruta.stat().st_size == 0:
        raise ErrorValor(f"La foto «{texto}» está vacía.")
    return ruta


def _validar_ruta_foto(ruta: str) -> None:
    _ruta_local_foto(ruta)


def _preparar_detalle(valor: Any) -> tuple[str, str]:
    """Devuelve el detalle para la factura y para la ficha de la tienda.

    Un texto libre se publica tal cual en la tienda y se envía a la factura como
    ``DETALLE=...``. Si ya trae pares ``NOMBRE=VALOR`` se respetan como detalles
    adicionales del SRI y se muestran como lista en la ficha de la tienda.
    """
    texto = _texto(valor)
    if not texto:
        return "", ""
    try:
        campos = leer_campos_adicionales(texto)
    except ValidationError:
        campos = None
    if campos:
        campos = {
            nombre.upper(): dato.upper() for nombre, dato in campos.items()
        }
        datos = escribir_campos_adicionales(campos)
        html = "".join(
            f"<p><strong>{escape(nombre)}:</strong> {escape(dato)}</p>"
            for nombre, dato in campos.items()
        )
        return datos, html
    fiscal = re.sub(r"[;\r\n]+", " ", texto).strip()
    if not fiscal:
        raise ErrorValor("El detalle está vacío o solo tiene separadores.")
    if len(fiscal) > LONGITUD_CAMPO_ADICIONAL:
        raise ErrorValor(
            "El detalle supera los 300 caracteres que admite la factura. "
            "Escríbalo más corto o use el formato NOMBRE=VALOR; OTRO=VALOR."
        )
    return f"DETALLE={fiscal.upper()}", str(a_html(texto))


# --------------------------------------------------------------- la plantilla


def _estilo_cabecera(obligatoria: bool) -> tuple[PatternFill, Font]:
    color = COLOR_OBLIGATORIA if obligatoria else COLOR_OPCIONAL
    return (
        PatternFill(start_color=color, end_color=color, fill_type="solid"),
        Font(color="FFFFFF", bold=True),
    )


def _estilo_hoja_productos(hoja: Any) -> dict[str, str]:
    letras: dict[str, str] = {}
    borde = Border(
        left=Side(style="thin", color="FFFFFF"),
        right=Side(style="thin", color="FFFFFF"),
        top=Side(style="thin", color="FFFFFF"),
        bottom=Side(style="thin", color="FFFFFF"),
    )
    for indice, columna in enumerate(COLUMNAS, 1):
        letra = get_column_letter(indice)
        letras[columna.clave] = letra
        celda = hoja.cell(row=1, column=indice, value=columna.titulo)
        relleno, fuente = _estilo_cabecera(columna.obligatoria)
        celda.fill = relleno
        celda.font = fuente
        celda.border = borde
        celda.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        comentario = Comment(
            ("Obligatoria. " if columna.obligatoria else "Opcional. ") + columna.ayuda,
            "Facturero",
        )
        comentario.width = 260
        comentario.height = 90
        celda.comment = comentario
        hoja.column_dimensions[letra].width = columna.ancho
    hoja.row_dimensions[1].height = 38
    hoja.freeze_panes = "A2"
    hoja.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNAS))}1"
    return letras


def generar_plantilla(tienda: Any = None) -> bytes:
    """Devuelve el libro Excel con las columnas del asistente de productos."""
    libro = Workbook()
    hoja = libro.active
    hoja.title = "Productos"
    letras = _estilo_hoja_productos(hoja)

    def validar_lista(
        columna: str,
        valores: list[str],
        formula: str,
        estricta: bool = True,
        ayuda: str = "",
    ) -> None:
        if not valores:
            return
        letra = letras[columna]
        validacion = DataValidation(
            type="list",
            formula1=formula,
            allow_blank=True,
            showErrorMessage=estricta,
            showInputMessage=True,
            showDropDown=False,
            errorTitle="Valor no válido",
            error="Elija un valor de la lista desplegable.",
            promptTitle="Elija de la lista",
            prompt=ayuda or "Seleccione un valor de la lista desplegable.",
        )
        if not estricta:
            # Categorías y unidades nuevas se permiten escribir a mano.
            validacion.errorStyle = "warning"
        hoja.add_data_validation(validacion)
        validacion.add(f"{letra}2:{letra}{MAX_FILAS + 1}")

    validar_lista("tipo", ["Producto (bien)", "Servicio"], '"Producto (bien),Servicio"')
    validar_lista("codigo_porcentaje_iva", [e for _, e in OPCIONES_TARIFA_IVA],
                  '"' + ",".join(etiqueta for _, etiqueta in OPCIONES_TARIFA_IVA) + '"')
    for columna in ("publicado", "destacado"):
        validar_lista(
            columna,
            ["Sí", "No"],
            '"Sí,No"',
            ayuda="Seleccione Sí o No.",
        )
    validar_lista(
        "unidad_medida",
        list(UNIDADES_MEDIDA_SUGERIDAS),
        '"' + ",".join(UNIDADES_MEDIDA_SUGERIDAS) + '"',
        estricta=False,
        ayuda="Elija una unidad o escriba la suya (por ejemplo CAJA, HORA).",
    )

    rutas = [categoria.ruta for categoria in _categorias_disponibles(tienda)]
    if rutas:
        hoja_listas = libro.create_sheet("Listas")
        hoja_listas.column_dimensions["A"].width = 45
        for indice, ruta in enumerate(rutas, 1):
            hoja_listas.cell(row=indice, column=1, value=ruta)
        hoja_listas.sheet_state = "hidden"
        validar_lista(
            "categoria",
            rutas,
            f"Listas!$A$1:$A${len(rutas)}",
            estricta=False,
            ayuda="Elija una categoría o escriba una nueva; se crea en MAYÚSCULAS.",
        )

    instrucciones = libro.create_sheet("Instrucciones")
    instrucciones.column_dimensions["A"].width = 34
    instrucciones.column_dimensions["B"].width = 86
    instrucciones.column_dimensions["C"].width = 18
    instrucciones["A1"] = "Plantilla de carga masiva de productos y servicios"
    instrucciones["A1"].font = Font(size=15, bold=True, color="1F2937")
    instrucciones.merge_cells("A1:C1")
    instrucciones["A3"] = "Obligatoria"
    instrucciones["A3"].fill = PatternFill(start_color=COLOR_OBLIGATORIA, end_color=COLOR_OBLIGATORIA, fill_type="solid")
    instrucciones["A3"].font = Font(color="FFFFFF", bold=True)
    instrucciones["A3"].alignment = Alignment(horizontal="center")
    instrucciones["B3"] = "Columna con el encabezado en rojo: debe completarse en cada fila."
    instrucciones["B3"].alignment = Alignment(wrap_text=True)
    instrucciones["A4"] = "Opcional"
    instrucciones["A4"].fill = PatternFill(start_color=COLOR_OPCIONAL, end_color=COLOR_OPCIONAL, fill_type="solid")
    instrucciones["A4"].font = Font(color="FFFFFF", bold=True)
    instrucciones["A4"].alignment = Alignment(horizontal="center")
    instrucciones["B4"] = "Puede dejarse vacía; se aplica el valor por omisión del asistente."
    instrucciones["B4"].alignment = Alignment(wrap_text=True)

    instrucciones["A6"] = "Columna"
    instrucciones["B6"] = "Cómo se llena"
    instrucciones["C6"] = "¿Obligatoria?"
    for celda in ("A6", "B6", "C6"):
        instrucciones[celda].font = Font(bold=True, color="FFFFFF")
        instrucciones[celda].fill = PatternFill(start_color="1F2937", end_color="1F2937", fill_type="solid")
        instrucciones[celda].alignment = Alignment(horizontal="center")
    for fila, columna in enumerate(COLUMNAS, 7):
        instrucciones.cell(row=fila, column=1, value=columna.titulo)
        instrucciones.cell(row=fila, column=2, value=columna.ayuda).alignment = Alignment(wrap_text=True)
        celda = instrucciones.cell(
            row=fila, column=3, value="Sí" if columna.obligatoria else "No"
        )
        if columna.obligatoria:
            celda.fill = PatternFill(start_color=COLOR_OBLIGATORIA, end_color=COLOR_OBLIGATORIA, fill_type="solid")
            celda.font = Font(color="FFFFFF", bold=True)
        celda.alignment = Alignment(horizontal="center")

    fila_nota = len(COLUMNAS) + 9
    instrucciones.cell(
        row=fila_nota,
        column=1,
        value=(
            "Escriba los productos desde la fila 2 de la hoja «Productos». "
            "Las filas vacías se ignoran. Descripción, Precio sin IVA y Detalle se "
            "usan igual en el catálogo y en la tienda. Las columnas Fotos aceptan "
            "rutas locales de fotos o videos (por ejemplo C:/fotos/producto.jpg). "
            "Las categorías que no existan se crean en MAYÚSCULAS al importar."
        ),
    )
    instrucciones.merge_cells(start_row=fila_nota, start_column=1, end_row=fila_nota, end_column=3)
    instrucciones.cell(row=fila_nota, column=1).alignment = Alignment(wrap_text=True)
    instrucciones.row_dimensions[fila_nota].height = 45

    ejemplo = libro.create_sheet("Ejemplo")
    _estilo_hoja_productos(ejemplo)
    valores_ejemplo = {columna.clave: columna.ejemplo for columna in COLUMNAS}
    for indice, columna in enumerate(COLUMNAS, 1):
        ejemplo.cell(row=2, column=indice, value=valores_ejemplo.get(columna.clave, ""))

    libro.active = libro.sheetnames.index("Productos")
    salida = io.BytesIO()
    libro.save(salida)
    return salida.getvalue()


# --------------------------------------------------------------- el lector


def _leer_xlsx(contenido: bytes) -> tuple[list[str], list[tuple[int, list[Any]]]]:
    try:
        libro = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
    except Exception as error:  # noqa: BLE001 - openpyxl lanza de todo
        raise ErrorCarga("No se pudo leer el archivo de Excel. Verifique que no esté dañado.") from error
    hoja = None
    for nombre in libro.sheetnames:
        if nombre.strip().lower() == "productos":
            hoja = libro[nombre]
            break
    if hoja is None:
        hoja = libro.worksheets[0]
    filas_leidas: list[tuple[int, list[Any]]] = []
    cabeceras: list[str] = []
    for numero, fila in enumerate(hoja.iter_rows(values_only=True), 1):
        valores = list(fila)
        if all(_vacio(valor) for valor in valores):
            continue
        if not cabeceras:
            cabeceras = [_texto(valor) for valor in valores]
            continue
        filas_leidas.append((numero, valores))
        if len(filas_leidas) > MAX_FILAS:
            raise ErrorCarga(
                f"El archivo tiene más de {MAX_FILAS} filas. Divídalo en varias cargas."
            )
    libro.close()
    if not cabeceras:
        raise ErrorCarga("El archivo está vacío: no se encontró la fila de encabezados.")
    return cabeceras, filas_leidas


def _leer_csv(contenido: bytes) -> tuple[list[str], list[tuple[int, list[Any]]]]:
    try:
        texto = contenido.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ErrorCarga("El CSV no está en UTF-8. Guárdelo como Excel .xlsx o en UTF-8.") from error
    lineas = [linea for linea in texto.splitlines() if linea.strip()]
    if not lineas:
        raise ErrorCarga("El archivo está vacío: no se encontró la fila de encabezados.")
    delimitador = ";" if lineas[0].count(";") > lineas[0].count(",") else ","
    lector = csv.reader(io.StringIO("\n".join(lineas)), delimiter=delimitador)
    cabeceras: list[str] = []
    filas_leidas: list[tuple[int, list[Any]]] = []
    for numero, valores in enumerate(lector, 1):
        if not valores or all(_vacio(valor) for valor in valores):
            continue
        if not cabeceras:
            cabeceras = [_texto(valor) for valor in valores]
            continue
        filas_leidas.append((numero, valores))
        if len(filas_leidas) > MAX_FILAS:
            raise ErrorCarga(
                f"El archivo tiene más de {MAX_FILAS} filas. Divídalo en varias cargas."
            )
    if not cabeceras:
        raise ErrorCarga("El archivo está vacío: no se encontró la fila de encabezados.")
    return cabeceras, filas_leidas


def _leer_archivo(archivo: Any) -> tuple[dict[str, int], list[tuple[int, list[Any]]]]:
    nombre = (getattr(archivo, "name", "") or "").lower()
    if not nombre.endswith((".xlsx", ".csv")):
        raise ErrorCarga("El archivo debe ser Excel (.xlsx) o CSV (.csv).")
    if getattr(archivo, "size", 0) > MAX_BYTES_ARCHIVO:
        raise ErrorCarga("El archivo supera los 10 MB. Divídalo en varios archivos.")
    contenido = archivo.read()
    archivo.seek(0)
    if not contenido:
        raise ErrorCarga("El archivo está vacío.")
    if nombre.endswith(".xlsx"):
        cabeceras, filas = _leer_xlsx(contenido)
    else:
        cabeceras, filas = _leer_csv(contenido)

    indices: dict[str, int] = {}
    for indice, cabecera in enumerate(cabeceras):
        norm = _normalizar(cabecera)
        for columna in COLUMNAS:
            if _normalizar(columna.titulo) == norm:
                indices[columna.clave] = indice
                break
    faltan = [
        columna.titulo
        for columna in COLUMNAS
        if columna.obligatoria and columna.clave not in indices
    ]
    if faltan:
        raise ErrorCarga(
            "Faltan columnas obligatorias en el archivo: " + ", ".join(faltan) + "."
        )
    if not filas:
        raise ErrorCarga("El archivo no tiene filas de productos para importar.")
    return indices, filas


# --------------------------------------------------------- validar e importar


def _valor(valores: list[Any], indices: dict[str, int], clave: str) -> Any:
    indice = indices.get(clave)
    if indice is None or indice >= len(valores):
        return None
    return valores[indice]


def _analizar_fila(
    numero: int,
    valores: list[Any],
    indices: dict[str, int],
    tienda: Any,
    crear_categorias: bool = False,
) -> dict[str, Any]:
    crudos = {columna.clave: _valor(valores, indices, columna.clave) for columna in COLUMNAS}
    errores: list[str] = []

    for columna in COLUMNAS_OBLIGATORIAS:
        if _vacio(crudos[columna.clave]):
            errores.append(f"La columna «{columna.titulo}» es obligatoria.")

    def probar(funcion: Callable[..., Any], *args: Any) -> Any:
        try:
            return funcion(*args)
        except ErrorValor as error:
            errores.append(str(error))
            return None

    descripcion = _texto(crudos["descripcion"]).upper()
    tipo = probar(_tipo, crudos["tipo"]) if not _vacio(crudos["tipo"]) else None
    iva = None
    if not _vacio(crudos["codigo_porcentaje_iva"]):
        try:
            iva = _iva(crudos["codigo_porcentaje_iva"])
        except ErrorValor:
            # Si es un número que es un código válido, _iva ya lo resuelve.
            errores.append(
                "«IVA» debe ser una tarifa de la lista (IVA 15%, Exento de IVA…)."
            )

    def texto_numero(clave: str, nombre: str) -> str:
        return probar(_numero_texto, crudos[clave], nombre) or ""

    precio_unitario = texto_numero("precio_unitario", "Precio sin IVA")
    if _vacio(crudos["precio_unitario"]):
        precio_unitario = ""
    porcentaje_ganancia = texto_numero("porcentaje_ganancia", "Porcentaje de ganancia")
    stock_inicial = texto_numero("stock_inicial", "Stock inicial")
    minimo = texto_numero("minimo", "Mínimo para reponer")
    precio_oferta = texto_numero("precio_oferta", "Precio de oferta")
    peso = texto_numero("peso", "Peso (kg)")

    publicado = probar(_booleano, crudos["publicado"], "Publicado en la tienda", False)
    destacado = probar(_booleano, crudos["destacado"], "Destacado en la portada", False)
    categoria = probar(
        _resolver_categoria, crudos["categoria"], tienda, crear_categorias
    )
    oferta_desde = probar(_fecha, crudos["oferta_desde"], "Oferta desde")
    oferta_hasta = probar(_fecha, crudos["oferta_hasta"], "Oferta hasta")

    datos_adicionales = ""
    descripcion_larga = ""
    if not _vacio(crudos["detalle"]):
        detalle = probar(_preparar_detalle, crudos["detalle"])
        if detalle is not None:
            datos_adicionales, descripcion_larga = detalle

    fotos = _rutas_fotos(crudos["fotos"])
    for ruta in fotos:
        probar(_validar_ruta_foto, ruta)

    datos_producto = {
        "tipo": tipo or "",
        "descripcion": descripcion,
        "unidad_medida": _texto(crudos["unidad_medida"]),
        "precio_unitario": precio_unitario,
        "porcentaje_ganancia": porcentaje_ganancia,
        "codigo_porcentaje_iva": iva or "",
        "codigo_auxiliar": _texto(crudos["codigo_auxiliar"]),
        "datos_adicionales": datos_adicionales,
        "activo": "on",
        "stock_inicial": stock_inicial,
        "minimo": minimo,
        "ubicacion": _texto(crudos["ubicacion"]),
    }
    datos_tienda = {
        "publicado": "on" if publicado else "",
        "destacado": "on" if destacado else "",
        "categoria": categoria or "",
        "resumen": "",
        "descripcion_larga": descripcion_larga,
        "precio_web": "",
        "precio_oferta": precio_oferta,
        "oferta_desde": oferta_desde or "",
        "oferta_hasta": oferta_hasta or "",
        "peso": peso,
    }

    formulario = None
    formulario_tienda = None
    if not errores:
        formulario = FormularioProducto(datos_producto, instance=Producto())
        if not formulario.is_valid():
            errores.extend(_errores_de_formulario(formulario))
        else:
            from multitienda.tenencia import tiene_tienda

            extension = ProductoTienda(tienda=tienda if tiene_tienda(tienda) else None)
            for campo in Producto._meta.concrete_fields:
                if campo.attname in formulario.cleaned_data:
                    setattr(extension, campo.attname, formulario.cleaned_data[campo.attname])
            formulario_tienda = FormularioTienda(
                datos_tienda, instance=extension, tienda=tienda
            )
            if not formulario_tienda.is_valid():
                errores.extend(_errores_de_formulario(formulario_tienda))

    return {
        "numero": numero,
        "descripcion": descripcion,
        "valido": not errores,
        "errores": errores,
        "fotos": fotos,
        "fotos_alt": _alts_fotos(crudos["fotos_alt"]),
        "_formulario": formulario if not errores else None,
        "_formulario_tienda": formulario_tienda if not errores else None,
    }


def _analizar(
    archivo: Any, tienda: Any = None, crear_categorias: bool = False
) -> tuple[Optional[list[dict[str, Any]]], Optional[str]]:
    try:
        indices, filas = _leer_archivo(archivo)
    except ErrorCarga as error:
        return None, str(error)
    resultados: list[dict[str, Any]] = []
    for numero, valores in filas:
        resultados.append(
            _analizar_fila(numero, valores, indices, tienda, crear_categorias)
        )
    return resultados, None


def _publica(fila: dict[str, Any], estado: Optional[str] = None) -> dict[str, Any]:
    datos = {
        "numero": fila["numero"],
        "descripcion": fila["descripcion"],
        "valido": fila["valido"],
        "errores": fila["errores"],
        "fotos": len(fila.get("fotos") or []),
    }
    if estado is not None:
        datos["estado"] = estado
    return datos


def analizar_archivo(archivo: Any, tienda: Any = None) -> dict[str, Any]:
    """Lee y valida el archivo sin guardar nada."""
    filas, error = _analizar(archivo, tienda)
    if error is not None:
        return {"ok": False, "error": error}
    validos = sum(1 for fila in filas if fila["valido"])
    return {
        "ok": True,
        "resumen": {
            "total": len(filas),
            "validos": validos,
            "con_errores": len(filas) - validos,
        },
        "filas": [_publica(fila) for fila in filas],
    }


def _leer_foto(ruta: str, indice: int, alt: str, descripcion: str) -> tuple[SimpleUploadedFile, str]:
    ruta_local = _ruta_local_foto(ruta)
    extension = ruta_local.suffix.lower().lstrip(".")
    try:
        contenido = ruta_local.read_bytes()
    except OSError as error:
        raise ErrorValor(f"No se pudo leer la foto «{ruta}»: {error}") from error
    tipo = mimetypes.guess_type(str(ruta_local))[0] or ""
    texto_alt = (alt or descripcion or "Foto del producto").strip()[:160]
    archivo = SimpleUploadedFile(
        f"foto-{indice + 1}.{extension}",
        contenido,
        content_type=tipo or None,
    )
    return archivo, texto_alt


def _cargar_fotos(fila: dict[str, Any]) -> list[tuple[SimpleUploadedFile, str]]:
    rutas = fila.get("fotos") or []
    if not rutas:
        return []
    alts = fila.get("fotos_alt") or []
    archivos = []
    for indice, ruta in enumerate(rutas):
        if len(alts) == len(rutas):
            alt = alts[indice]
        elif alts:
            alt = alts[0]
        else:
            alt = fila.get("descripcion") or "Foto del producto"
        archivos.append(_leer_foto(ruta, indice, alt, fila.get("descripcion") or ""))
    return archivos


def _guardar_fila(
    fila: dict[str, Any],
    archivos: list[tuple[SimpleUploadedFile, str]],
    peticion: Any,
    tienda_trabajo: Any,
) -> None:
    from inventario.models import Existencia, Movimiento, TipoMovimiento

    formulario = fila["_formulario"]
    formulario_tienda = fila["_formulario_tienda"]
    guardado = formulario.save()

    minimo = formulario.cleaned_data.get("minimo") or Decimal("0")
    ubicacion = formulario.cleaned_data.get("ubicacion") or ""
    if guardado.es_producto:
        existencia, _ = Existencia.objects.get_or_create(producto=guardado)
        existencia.minimo = minimo
        existencia.ubicacion = ubicacion
        existencia.save()
        inicial = formulario.cleaned_data.get("stock_inicial")
        if inicial and not Movimiento.objects.filter(producto=guardado).exists():
            Movimiento.objects.create(
                producto=guardado,
                fecha=guardado.creado.date() if guardado.creado else None,
                tipo=TipoMovimiento.ENTRADA.value,
                cantidad=inicial,
                motivo="Inventario inicial",
                usuario=getattr(peticion, "user", None),
            )

    from multitienda.tenencia import asignar, tiene_tienda

    asignar(guardado, "producto", tienda_trabajo)
    hay_fotos = bool(archivos)
    if formulario_tienda.tiene_datos or hay_fotos or tiene_tienda(tienda_trabajo):
        tienda = ProductoTienda.extender(guardado)
        if tiene_tienda(tienda_trabajo) and tienda.tienda_id != tienda_trabajo.pk:
            tienda.tienda = tienda_trabajo
        for nombre, valor in formulario_tienda.cleaned_data.items():
            setattr(tienda, nombre, valor)
        tienda.save()
        for indice, (archivo, alt) in enumerate(archivos):
            es_video_archivo = es_video(archivo.name)
            if not es_video_archivo:
                from tienda.imagenes import normalizar_imagen

                archivo = normalizar_imagen(archivo)
            imagen = ImagenProducto(
                producto=tienda,
                alt=alt[:160],
                orden=indice,
                es_video=es_video_archivo,
            )
            imagen.imagen.save(archivo.name, archivo, save=False)
            imagen.save()


def importar_archivo(
    archivo: Any, peticion: Any = None, tienda: Any = None
) -> dict[str, Any]:
    """Valida e importa las filas válidas; cada fila se guarda por separado.

    Las categorías del mercado las crea la plataforma: la importación solo puede
    usar las que ya existen.
    """
    filas, error = _analizar(archivo, tienda, crear_categorias=False)
    if error is not None:
        return {"ok": False, "error": error}
    resultados: list[dict[str, Any]] = []
    importados = 0
    con_errores = 0
    for fila in filas:
        if not fila["valido"]:
            con_errores += 1
            resultados.append(_publica(fila, estado="error"))
            continue
        try:
            archivos = _cargar_fotos(fila)
            with transaction.atomic():
                _guardar_fila(fila, archivos, peticion, tienda)
            importados += 1
            resultados.append(_publica(fila, estado="importado"))
        except (ErrorValor, ValidationError, OSError, ValueError) as exc:
            con_errores += 1
            resultado = _publica(fila, estado="error")
            resultado["valido"] = False
            resultado["errores"] = [str(exc)]
            resultados.append(resultado)
        except Exception as exc:  # noqa: BLE001 - una fila mala no rompe las demás
            logger.exception("No se pudo importar la fila %s", fila.get("numero"))
            con_errores += 1
            resultado = _publica(fila, estado="error")
            resultado["valido"] = False
            resultado["errores"] = [f"No se pudo guardar la fila: {exc}"]
            resultados.append(resultado)
    return {
        "ok": True,
        "total": len(resultados),
        "importados": importados,
        "con_errores": con_errores,
        "filas": resultados,
    }
