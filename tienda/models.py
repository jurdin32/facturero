"""El catálogo de la tienda: el mismo producto de siempre, con lo que la web pide.

El producto ya está definido en ``factec`` —código, descripción, unidad, precio sin
impuestos, tarifa de IVA, si es bien o servicio, si está activo— y no se duplica
aquí. :class:`ProductoTienda` **hereda** de él: es el mismo producto (misma fila,
mismo código, mismo IVA, mismo stock) más lo que el SRI no necesita y una tienda sí:

* :class:`Categoria` — el árbol con el que se navega el catálogo.
* :class:`ProductoTienda` — la extensión del producto: textos de la web, categoría,
  precio de venta y oferta, si se publica.
* :class:`ImagenProducto` — las fotos, en orden; la primera es la principal.

Un producto sin extensión se factura igual y no aparece en la tienda; se publica
—es decir, se extiende— desde su propia pantalla del admin
(:meth:`ProductoTienda.de` y :meth:`ProductoTienda.extender`). La facturación no se
entera: sigue viendo los mismos productos.

El precio de la tienda se guarda **sin impuestos**, igual que el del producto;
:attr:`ProductoTienda.precio` y :attr:`ProductoTienda.precio_anterior` lo devuelven
con IVA, que es como se muestra en una tienda.
"""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import List, Optional

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import (
    FileExtensionValidator,
    MaxValueValidator,
    MinValueValidator,
)
from django.db import models
from django.db.models import Avg
from django.utils import timezone
from django.urls import reverse
from django.utils.text import slugify
from factec.catalogos import DESCRIPCION_MOTIVO_TRASLADO, PORCENTAJE_IVA
from factec.django.documentos import Cliente, Producto
from factec.django.models import EstadoComprobante
from factec.modelos import cuantizar

from .adjuntos import EXTENSIONES_ADJUNTO, ruta_adjunto
from .iconos import ICONOS_CATEGORIA
from .imagenes import normalizar_imagen
from .texto import a_html

__all__ = [
    "Categoria",
    "CambioEnvio",
    "DireccionEntrega",
    "EnvioPedido",
    "PerfilComprador",
    "ProductoTienda",
    "ImagenProducto",
    "Pedido",
    "LineaPedido",
    "Pregunta",
    "RespuestaPregunta",
    "Conversacion",
    "Mensaje",
    "MensajeAdjunto",
    "EXTENSIONES_IMAGEN",
    "EXTENSIONES_VIDEO",
    "TAMANO_MAXIMO_IMAGEN",
    "TAMANO_MAXIMO_VIDEO",
    "ids_de_la_rama",
]

#: Lo que se acepta subir como foto. El SVG se deja fuera a propósito: puede traer
#: guion, y una foto de producto no lo necesita.
EXTENSIONES_IMAGEN = ("png", "jpg", "jpeg", "webp", "avif")

#: Y lo que se acepta como video del producto.
EXTENSIONES_VIDEO = ("mp4", "webm", "m4v", "mov")

#: 5 MB: una foto de catálogo cabe de sobra y no hincha la copia de seguridad.
TAMANO_MAXIMO_IMAGEN = 5 * 1024 * 1024

#: Un video pesa más por naturaleza; el tope es para que la web no se arrastre.
TAMANO_MAXIMO_VIDEO = 25 * 1024 * 1024


def es_video(nombre: str) -> bool:
    """¿El archivo es un video? Manda la extensión, que es lo que se acepta."""
    return (nombre or "").rsplit(".", 1)[-1].lower() in EXTENSIONES_VIDEO


def validar_tamano(archivo: object) -> None:
    """El tope depende de lo que sea: un video de catálogo pesa más que una foto."""
    if not archivo:
        return
    if es_video(getattr(archivo, "name", "")):
        if getattr(archivo, "size", 0) > TAMANO_MAXIMO_VIDEO:
            raise ValidationError("El video no puede pasar de 25 MB.")
        return
    if getattr(archivo, "size", 0) > TAMANO_MAXIMO_IMAGEN:
        raise ValidationError("La imagen no puede pasar de 5 MB. Redúzcala un poco.")


def _slug_libre(modelo: type[models.Model], base: str, propio: Optional[int]) -> str:
    """Una dirección que no choque con la de otra fila del mismo modelo.

    El slug es la dirección del producto y no debe cambiar al cambiar el nombre, así
    que solo se genera cuando está vacío. Si el nombre ya está tomado se numera:
    ``camiseta-azul``, ``camiseta-azul-2``…
    """
    maximo = modelo._meta.get_field("slug").max_length or 120
    raiz = slugify(base)[:maximo].strip("-") or "producto"
    candidato, numero = raiz, 2
    otros = modelo.objects.exclude(pk=propio)
    while otros.filter(slug=candidato).exists():
        sufijo = f"-{numero}"
        candidato = raiz[: maximo - len(sufijo)].rstrip("-") + sufijo
        numero += 1
    return candidato


def _precio_o_nada(valor: Optional[Decimal]) -> Decimal:
    return valor if valor is not None else Decimal("0")


class Categoria(models.Model):
    """Un estante del catálogo, que puede colgar de otro.

    El árbol es libre: «Ropa › Camisetas › Manga corta». La categoría de arriba se
    puede dejar vacía, y ahí termina la rama.
    """

    nombre = models.CharField("nombre", max_length=80)
    slug = models.SlugField(
        "dirección",
        max_length=80,
        unique=True,
        blank=True,
        help_text="Lo que va en la dirección de la web. Si se deja vacío se arma con el nombre.",
    )
    descripcion = models.CharField(
        "descripción",
        max_length=300,
        blank=True,
        help_text="Opcional: un párrafo para la cabecera de la categoría.",
    )
    icono = models.CharField(
        "icono",
        max_length=30,
        blank=True,
        default="",
        choices=ICONOS_CATEGORIA,
        help_text="Icono predefinido para la categoría. Si sube una imagen, se usa la imagen.",
    )
    imagen_icono = models.ImageField(
        "icono como imagen",
        upload_to="categorias/iconos/",
        blank=True,
        null=True,
        help_text="Opcional: una imagen propia para la categoría. Tiene prioridad sobre el icono.",
    )
    padre = models.ForeignKey(
        "self",
        verbose_name="categoría de arriba",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="hijas",
        help_text="Vacío para una categoría de primer nivel.",
    )
    activa = models.BooleanField(
        "activa",
        default=True,
        help_text="Una categoría inactiva no se ofrece en el menú de la tienda.",
    )
    orden = models.PositiveIntegerField(
        "orden", default=0, help_text="Las de número menor salen primero."
    )

    class Meta:
        verbose_name = "categoría"
        verbose_name_plural = "categorías"
        ordering = ["orden", "nombre"]

    def __str__(self) -> str:
        return self.ruta

    @property
    def ruta(self) -> str:
        """«Ropa › Camisetas › Manga corta», subiendo por las categorías de arriba."""
        partes: List[str] = []
        vistas = set()
        actual: Optional[Categoria] = self
        while actual is not None and actual.pk not in vistas:
            vistas.add(actual.pk)
            partes.append(actual.nombre)
            actual = actual.padre
        return " › ".join(reversed(partes))

    def clean(self) -> None:
        super().clean()
        if not self.pk or not self.padre_id:
            return
        if self.padre_id == self.pk:
            raise ValidationError({"padre": "Una categoría no puede colgar de sí misma."})
        vistas = {self.pk}
        actual = self.padre
        while actual is not None:
            if actual.pk in vistas:
                raise ValidationError(
                    {"padre": "La categoría no puede colgar de una de sus hijas."}
                )
            vistas.add(actual.pk)
            actual = actual.padre

    def save(self, *args: object, **kwargs: object) -> None:
        if not (self.slug or "").strip():
            self.slug = _slug_libre(Categoria, self.nombre, self.pk)
        super().save(*args, **kwargs)

    def con_descendientes(self) -> List[int]:
        """Los identificadores de esta categoría y de todo lo que cuelga de ella."""
        return ids_de_la_rama(self)


def ids_de_la_rama(categoria: Optional[Categoria]) -> List[int]:
    """Los ids de una categoría y sus subcategorías, para filtrar el catálogo."""
    if categoria is None or not categoria.pk:
        return []
    ids: List[int] = []
    pendientes = [categoria.pk]
    while pendientes:
        actual = pendientes.pop()
        if actual in ids:
            continue
        ids.append(actual)
        pendientes.extend(
            Categoria.objects.filter(padre_id=actual).values_list("pk", flat=True)
        )
    return ids


class CatalogoQuerySet(models.QuerySet):
    """Las consultas que hace la tienda: lo publicado, lo destacado, por categoría."""

    def publicadas(self) -> "CatalogoQuerySet":
        """Lo que se puede enseñar: publicado y con el producto todavía activo."""
        return self.filter(publicado=True, activo=True)

    def destacadas(self) -> "CatalogoQuerySet":
        """Lo publicado que va en la portada."""
        return self.publicadas().filter(destacado=True)

    def en_categoria(self, categoria: Optional[Categoria]) -> "CatalogoQuerySet":
        """Lo publicado en esa categoría o en cualquiera de sus subcategorías."""
        ids = ids_de_la_rama(categoria)
        if not ids:
            return self.none()
        return self.publicadas().filter(categoria_id__in=ids)


class ProductoTienda(Producto):
    """El producto del catálogo fiscal, extendido con lo que la tienda necesita.

    Se hereda de :class:`factec.django.documentos.Producto`: mismo ``pk``, mismo
    código, mismo precio fiscal, mismo inventario. Heredar no cambia cómo se
    factura; solo añade las columnas de la web.
    """

    slug = models.SlugField(
        "dirección",
        max_length=120,
        unique=True,
        blank=True,
        help_text="Lo que va en la dirección de la web. Si se deja vacío se arma con el nombre.",
    )
    titulo = models.CharField(
        "nombre en la web",
        max_length=120,
        blank=True,
        help_text="Opcional. Si se deja vacío se usa la descripción del producto.",
    )
    resumen = models.TextField(
        "resumen",
        max_length=500,
        blank=True,
        help_text="Resumen con formato para los listados y el buscador.",
    )
    descripcion_larga = models.TextField(
        "descripción larga",
        blank=True,
        help_text="El texto de la ficha: materiales, medidas, qué incluye…",
    )
    tienda = models.ForeignKey(
        "multitienda.Tienda",
        verbose_name="tienda",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="productos",
        help_text="Tienda a la que pertenece este producto publicado.",
    )
    categoria = models.ForeignKey(
        Categoria,
        verbose_name="categoría",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="productos",
        help_text="Dónde se encuentra en el menú de la tienda.",
    )
    publicado = models.BooleanField(
        "publicado",
        default=False,
        help_text="Nada sale a la web hasta que se marque: la tienda se enciende producto a producto.",
    )
    destacado = models.BooleanField(
        "destacado", default=False, help_text="Para la portada de la tienda."
    )
    orden = models.PositiveIntegerField(
        "orden",
        default=0,
        help_text="Dentro de su categoría, los de número menor salen primero.",
    )
    precio_web = models.DecimalField(
        "precio en la web",
        max_digits=18,
        decimal_places=6,
        null=True,
        blank=True,
        help_text=(
            "Sin impuestos, como el del producto. Si se deja vacío se usa el precio "
            "del producto fiscal."
        ),
    )
    precio_oferta = models.DecimalField(
        "precio de oferta",
        max_digits=18,
        decimal_places=6,
        null=True,
        blank=True,
        help_text="Sin impuestos. Solo se aplica mientras la oferta esté vigente y sea menor.",
    )
    oferta_desde = models.DateField(
        "oferta desde", null=True, blank=True, help_text="Vacío: la oferta empieza ya."
    )
    oferta_hasta = models.DateField(
        "oferta hasta", null=True, blank=True, help_text="Vacío: la oferta no caduca."
    )
    peso = models.DecimalField(
        "peso (kg)",
        max_digits=10,
        decimal_places=3,
        null=True,
        blank=True,
        help_text="Opcional: para calcular el envío.",
    )

    objects = CatalogoQuerySet.as_manager()

    class Meta:
        verbose_name = "producto de tienda"
        verbose_name_plural = "productos de tienda"
        ordering = ["orden", "pk"]
        indexes = [
            models.Index(fields=["publicado", "orden"], name="tienda_publicado_orden")
        ]

    def __str__(self) -> str:
        return self.nombre

    def save(self, *args: object, **kwargs: object) -> None:
        if not (self.slug or "").strip():
            self.slug = _slug_libre(ProductoTienda, self.nombre, self.pk)
        if self.tienda_id is None:
            try:
                from multitienda.models import Tienda

                principal = Tienda.principal()
                if principal is not None:
                    self.tienda = principal
            except Exception:  # noqa: BLE001
                pass
        super().save(*args, **kwargs)

    def clean(self) -> None:
        super().clean()
        if (
            self.oferta_desde is not None
            and self.oferta_hasta is not None
            and self.oferta_hasta < self.oferta_desde
        ):
            raise ValidationError(
                {"oferta_hasta": "La oferta no puede terminar antes de empezar."}
            )
        if self.precio_oferta is not None and self.precio_oferta >= self.precio_base_sin_iva:
            raise ValidationError(
                {"precio_oferta": "Una oferta tiene que ser menor que el precio normal."}
            )

    # -------------------------------------------------- extendido desde el producto

    @classmethod
    def de(cls, producto: Optional[Producto]) -> Optional["ProductoTienda"]:
        """La extensión de ese producto, si ya se publicó; ``None`` si no."""
        if producto is None or not producto.pk:
            return None
        return cls.objects.filter(pk=producto.pk).first()

    @classmethod
    def extender(cls, producto: Producto) -> "ProductoTienda":
        """Publica un producto que ya existe, sin duplicarlo.

        Crea la fila de la tienda enlazada al mismo producto, con los datos que ya
        tenía. Es idempotente: si ya estaba extendido, devuelve la extensión.
        """
        ficha = cls.de(producto)
        if ficha is not None:
            return ficha
        ficha = cls(producto_ptr=producto)
        # Al guardar la extensión, Django escribe también la fila del producto: hay
        # que llevar los campos heredados tal como están para no vaciarlos.
        for campo in Producto._meta.concrete_fields:
            setattr(ficha, campo.attname, getattr(producto, campo.attname))
        ficha.save(force_insert=True)
        return ficha

    # ------------------------------------------------------------ cómo se llama

    @property
    def nombre(self) -> str:
        """El nombre que se ve en la web: la misma descripción del producto."""
        return self.descripcion

    # ------------------------------------------------------------- los precios

    @property
    def tarifa_iva(self) -> Decimal:
        """El porcentaje de IVA del producto, según el catálogo del SRI."""
        return PORCENTAJE_IVA.get(str(self.codigo_porcentaje_iva), Decimal("0"))

    @property
    def precio_base_sin_iva(self) -> Decimal:
        """El precio normal, sin impuestos: el de la web o, si no hay, el fiscal."""
        if self.precio_web is not None:
            return self.precio_web
        return _precio_o_nada(self.precio_unitario)

    @property
    def oferta_vigente(self) -> bool:
        """¿La oferta se aplica hoy?"""
        if self.precio_oferta is None:
            return False
        hoy = timezone.localdate()
        if self.oferta_desde is not None and hoy < self.oferta_desde:
            return False
        if self.oferta_hasta is not None and hoy > self.oferta_hasta:
            return False
        return self.precio_oferta < self.precio_base_sin_iva

    @property
    def oferta_programada(self) -> bool:
        """Hay oferta cargada, con fecha de inicio futura: todavía no se aplica."""
        if self.precio_oferta is None or self.oferta_vigente:
            return False
        if self.precio_oferta >= self.precio_base_sin_iva:
            return False
        return self.oferta_desde is not None and self.oferta_desde > timezone.localdate()

    @property
    def precio_sin_iva(self) -> Decimal:
        """Lo que se cobra, sin impuestos: la oferta si está vigente; si no, el normal."""
        if self.oferta_vigente:
            return _precio_o_nada(self.precio_oferta)
        return self.precio_base_sin_iva

    @property
    def precio_anterior_sin_iva(self) -> Optional[Decimal]:
        """El precio normal cuando hay oferta, para tacharlo al lado."""
        return self.precio_base_sin_iva if self.oferta_vigente else None

    @property
    def precio(self) -> Decimal:
        """El precio de venta **con IVA**, que es como se muestra en la tienda."""
        return self._con_iva(self.precio_sin_iva)

    @property
    def precio_anterior(self) -> Optional[Decimal]:
        """El precio de antes con IVA, o ``None`` si no hay oferta."""
        anterior = self.precio_anterior_sin_iva
        return self._con_iva(anterior) if anterior is not None else None

    @property
    def descuento(self) -> int:
        """El «-15 %» de la etiqueta; 0 si no hay oferta."""
        anterior = self.precio_anterior_sin_iva
        if anterior is None or anterior <= 0:
            return 0
        return round(float((anterior - self.precio_sin_iva) / anterior) * 100)

    def _con_iva(self, valor: Decimal) -> Decimal:
        return cuantizar(valor * (1 + self.tarifa_iva / Decimal("100")))

    # --------------------------------------------------------------- el stock

    @property
    def con_stock(self) -> bool:
        """¿Se puede pedir hoy?

        Un servicio nunca se agota. De un bien se mira su existencia; si el negocio no
        lleva inventario de ese bien (no hay fila de existencia), se da por disponible
        y no se inventa un «agotado» que nadie dijo.
        """
        if self.es_servicio:
            return True
        existencia = getattr(self, "existencia", None)
        if existencia is None:
            return True
        return (existencia.cantidad or Decimal("0")) > 0

    # -------------------------------------------------------------- las fotos

    @property
    def imagen_principal(self) -> Optional["ImagenProducto"]:
        """La primera foto, que es la que sale en el listado.

        Los videos no valen de miniatura —en una tarjeta se pintan con `<img>`—,
        así que se saltan: si el producto solo tiene videos, no hay principal.
        """
        return self.imagenes.filter(es_video=False).first()

    @property
    def videos(self) -> Any:
        """Los videos del producto, en su orden."""
        return self.imagenes.filter(es_video=True)

    @property
    def url_publica(self) -> str:
        """La dirección de la ficha en la vitrina de su tienda."""
        if self.tienda_id:
            return f"{self.tienda.url_publica}p/{self.slug}/"
        return f"/p/{self.slug}/"

    @property
    def publicado_en_la_web(self) -> bool:
        """¿Sale hoy en la tienda? La ficha tiene que estar publicada y el producto activo."""
        return bool(self.publicado and self.activo)

    @property
    def descripcion_html(self) -> str:
        """La descripción larga, ya limpia y lista para la ficha.

        Se escribe en el editor visual, que entrega HTML; lo que quedó en Markdown
        de antes se sigue convirtiendo.
        """
        return a_html(self.descripcion_larga)

    @property
    def resumen_html(self) -> str:
        """El resumen enriquecido, limpio y listo para los listados y la ficha."""
        return a_html(self.resumen)

    @property
    def resenas_aprobadas(self) -> Any:
        return self.resenas.filter(aprobada=True)

    @property
    def promedio_resenas(self) -> Optional[float]:
        """Las estrellas medias, o ``None`` si todavía no hay opiniones."""
        promedio = self.resenas.filter(aprobada=True).aggregate(
            promedio=Avg("calificacion")
        )["promedio"]
        return round(promedio, 1) if promedio is not None else None

    @property
    def total_resenas(self) -> int:
        return self.resenas.filter(aprobada=True).count()

    @property
    def preguntas_publicadas(self) -> Any:
        return self.preguntas.filter(publicada=True)


class ImagenProducto(models.Model):
    """Una foto del producto de tienda. La de menor orden es la principal."""

    producto = models.ForeignKey(
        ProductoTienda,
        verbose_name="producto",
        on_delete=models.CASCADE,
        related_name="imagenes",
    )
    imagen = models.FileField(
        "archivo",
        upload_to="tienda/productos/",
        validators=[
            FileExtensionValidator(
                EXTENSIONES_IMAGEN + EXTENSIONES_VIDEO,
                "Tiene que ser una imagen PNG, JPG, WEBP o AVIF, o un video MP4 o WEBM.",
            ),
            validar_tamano,
        ],
        help_text="PNG, JPG, WEBP o AVIF hasta 5 MB; MP4 o WEBM hasta 25 MB.",
    )
    es_video = models.BooleanField(
        "es un video",
        default=False,
        help_text="Se marca solo al subirlo, por la extensión del archivo.",
    )
    alt = models.CharField(
        "texto alternativo",
        max_length=160,
        blank=True,
        help_text="Lo que se lee cuando la imagen no carga. Ayuda al buscador.",
    )
    orden = models.PositiveIntegerField(
        "orden", default=0, help_text="La de número menor es la principal."
    )

    class Meta:
        verbose_name = "imagen"
        verbose_name_plural = "imágenes"
        ordering = ["orden", "pk"]

    def __str__(self) -> str:
        return self.alt or f"Imagen de {self.producto_id}"

    def save(self, *args: object, **kwargs: object) -> None:
        if self.imagen and not self.es_video:
            normalizada = normalizar_imagen(self.imagen)
            if normalizada is not self.imagen:
                self.imagen = normalizada
                campos = kwargs.get("update_fields")
                if campos is not None:
                    kwargs["update_fields"] = list(set(campos) | {"imagen"})
        super().save(*args, **kwargs)

    @property
    def extension(self) -> str:
        return (self.imagen.name or "").rsplit(".", 1)[-1].lower()

    @property
    def peso(self) -> Optional[int]:
        """Cuánto ocupa el archivo, en bytes; ``None`` si ya no está en disco."""
        if not self.imagen:
            return None
        try:
            return self.imagen.size
        except (OSError, ValueError):
            return None

    @property
    def nombre_archivo(self) -> str:
        """El nombre del archivo, sin la carpeta donde se guardó."""
        return (self.imagen.name or "").rsplit("/", 1)[-1]


# ------------------------------------------------------------------- los pedidos


class Pedido(models.Model):
    """Lo que alguien pidió en la tienda, antes de facturarlo.

    Guarda los datos del comprador y el precio de cada línea como estaban al
    confirmar: si mañana cambia el precio en la web, el pedido de ayer sigue
    diciendo lo que se cobró. Facturarlo es cosa de la aplicación, no de la tienda.
    """

    referencia = models.UUIDField(
        "referencia", default=uuid.uuid4, unique=True, editable=False,
        help_text="La que va en la dirección del acuse, para no adivinarla.",
    )
    tienda = models.ForeignKey(
        "multitienda.Tienda",
        verbose_name="tienda",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="pedidos",
        help_text="La tienda en la que se confirmó el pedido.",
    )
    nombre = models.CharField("nombre", max_length=160)
    identificacion = models.CharField(
        "identificación", max_length=20, blank=True,
        help_text="RUC o cédula. Vacía si compra como consumidor final.",
    )
    email = models.EmailField("correo", blank=True)
    telefono = models.CharField("teléfono", max_length=20, blank=True)
    direccion = models.CharField("dirección de entrega", max_length=300, blank=True)
    ciudad = models.CharField("ciudad de entrega", max_length=120, blank=True)
    observaciones_entrega = models.CharField(
        "observaciones para la entrega",
        max_length=300,
        blank=True,
        help_text="Indicaciones para encontrar el domicilio o entregar el pedido.",
    )
    nota = models.TextField("nota", blank=True, help_text="Lo que dejó dicho el cliente.")
    mismos_datos_facturacion = models.BooleanField(
        "facturar con los datos del comprador",
        default=True,
        help_text=(
            "La factura sale con los datos de quien compró; si no, con los datos "
            "de facturación que se indiquen."
        ),
    )
    facturacion_nombre = models.CharField(
        "nombre o razón social de facturación", max_length=300, blank=True
    )
    facturacion_identificacion = models.CharField(
        "identificación para la factura", max_length=20, blank=True
    )
    facturacion_email = models.EmailField("correo de facturación", blank=True)
    facturacion_direccion = models.CharField(
        "dirección de facturación", max_length=300, blank=True
    )
    facturacion_telefono = models.CharField(
        "teléfono de facturación", max_length=20, blank=True
    )
    cliente = models.ForeignKey(
        Cliente,
        verbose_name="cliente",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="pedidos_de_tienda",
        help_text="Al que se le factura: se busca por la identificación o se crea.",
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="cuenta del comprador",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="pedidos_de_tienda",
        help_text="La cuenta con la que se confirmó el pedido, si había sesión.",
    )
    factura = models.OneToOneField(
        "sri_fe.Factura",
        verbose_name="factura",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="pedido_de_tienda",
        help_text="La factura que salió de este pedido, si ya se hizo.",
    )
    anulado = models.BooleanField(
        "anulado", default=False, help_text="Un pedido anulado no se factura."
    )
    subtotal = models.DecimalField(
        "subtotal", max_digits=14, decimal_places=2, default=0,
        help_text="Sin impuestos, como estaba al confirmar.",
    )
    iva = models.DecimalField("IVA", max_digits=14, decimal_places=2, default=0)
    total = models.DecimalField("total", max_digits=14, decimal_places=2, default=0)
    creado = models.DateTimeField("creado", auto_now_add=True)

    class Meta:
        verbose_name = "pedido"
        verbose_name_plural = "pedidos"
        ordering = ["-creado", "-pk"]
        indexes = [models.Index(fields=["anulado", "-creado"], name="tienda_pedido_fecha")]

    def __str__(self) -> str:
        return f"{self.numero} · {self.nombre}"

    @property
    def numero(self) -> str:
        """El número que se le da al cliente: ``P-000123``."""
        return f"P-{self.pk:06d}"

    @property
    def facturado(self) -> bool:
        """¿La factura de este pedido ya está autorizada por el SRI?"""
        if not self.factura_id:
            return False
        comprobante = getattr(self.factura, "comprobante", None)
        return bool(comprobante and comprobante.estado == EstadoComprobante.AUTORIZADO)

    @property
    def estado(self) -> str:
        """Cómo va: pendiente, en facturación, facturado o anulado."""
        if self.anulado:
            return "Anulado"
        if self.factura_id:
            return "Facturado" if self.facturado else "En facturación"
        return "Pendiente"

    @property
    def se_puede_facturar(self) -> bool:
        return not self.anulado and not self.factura_id

    @property
    def direccion_completa(self) -> str:
        """La dirección con su ciudad, como se lee en la ficha y en la guía."""
        partes = [
            (self.direccion or "").strip(),
            (self.ciudad or "").strip(),
        ]
        return ", ".join(parte for parte in partes if parte)

    @property
    def datos_de_facturacion(self) -> dict:
        """Con qué datos sale la factura: los del comprador o unos propios."""
        if self.mismos_datos_facturacion:
            return {
                "nombre": self.nombre,
                "identificacion": self.identificacion,
                "direccion": self.direccion_completa,
                "email": self.email,
                "telefono": self.telefono,
            }
        return {
            "nombre": self.facturacion_nombre or self.nombre,
            "identificacion": self.facturacion_identificacion,
            "direccion": self.facturacion_direccion,
            "email": self.facturacion_email,
            "telefono": self.facturacion_telefono,
        }

    def calcular_totales(self) -> None:
        """Suma las líneas y deja el total escrito en el pedido."""
        lineas = list(self.lineas.all())
        self.subtotal = cuantizar(sum((linea.subtotal for linea in lineas), Decimal("0")))
        self.iva = cuantizar(sum((linea.iva for linea in lineas), Decimal("0")))
        self.total = cuantizar(self.subtotal + self.iva)


class LineaPedido(models.Model):
    """Un producto del pedido, con el precio y el IVA que tenía en la web."""

    pedido = models.ForeignKey(
        Pedido, verbose_name="pedido", on_delete=models.CASCADE, related_name="lineas"
    )
    producto = models.ForeignKey(
        ProductoTienda,
        verbose_name="producto",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="lineas_de_pedido",
        help_text="Si el producto se borra, la línea conserva lo que se vendió.",
    )
    codigo = models.CharField("código", max_length=25, blank=True)
    descripcion = models.CharField("descripción", max_length=300)
    cantidad = models.DecimalField("cantidad", max_digits=18, decimal_places=3, default=1)
    precio_unitario = models.DecimalField(
        "precio unitario", max_digits=18, decimal_places=6, default=0,
        help_text="Sin impuestos, como estaba en la web.",
    )
    tarifa_iva = models.DecimalField(
        "tarifa de IVA", max_digits=5, decimal_places=2, default=0,
        help_text="El porcentaje que se aplicó.",
    )

    class Meta:
        verbose_name = "línea del pedido"
        verbose_name_plural = "líneas del pedido"
        ordering = ["pk"]

    def __str__(self) -> str:
        return f"{self.descripcion} × {self.cantidad}"

    @property
    def subtotal(self) -> Decimal:
        """Cantidad por precio, sin impuestos."""
        return cuantizar(self.cantidad * self.precio_unitario)

    @property
    def iva(self) -> Decimal:
        return cuantizar(self.subtotal * self.tarifa_iva / Decimal("100"))

    @property
    def total(self) -> Decimal:
        return cuantizar(self.subtotal + self.iva)


# ------------------------------------------------------ preguntas y reseñas


class Pregunta(models.Model):
    """Lo que alguien pregunta sobre un producto antes de comprarlo.

    Se responde desde la aplicación y la respuesta se ve en la ficha, junto a la
    pregunta. Nada se publica sin que el vendedor conteste.
    """

    producto = models.ForeignKey(
        ProductoTienda,
        verbose_name="producto",
        on_delete=models.CASCADE,
        related_name="preguntas",
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="usuario",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="preguntas_de_tienda",
        help_text="La cuenta que hizo la pregunta.",
    )
    nombre = models.CharField("nombre", max_length=120)
    email = models.EmailField("correo", blank=True)
    texto = models.TextField("pregunta", max_length=1000)
    respuesta = models.TextField("respuesta", max_length=2000, blank=True)
    publicada = models.BooleanField(
        "publicada", default=True, help_text="Se puede ocultar sin borrarla."
    )
    respondida = models.DateTimeField("respondida", null=True, blank=True)
    respondida_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="quién respondió",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="preguntas_respondidas",
    )
    creada = models.DateTimeField("creada", auto_now_add=True)

    class Meta:
        verbose_name = "pregunta"
        verbose_name_plural = "preguntas"
        ordering = ["-creada", "-pk"]

    def __str__(self) -> str:
        return f"{self.nombre}: {self.texto[:60]}"

    @property
    def contestada(self) -> bool:
        return bool(self.respuesta.strip())

    @property
    def espera_vendedor(self) -> bool:
        """¿La pregunta necesita respuesta del vendedor?

        También cuenta cuando el comprador acaba de replicar: la conversación
        vuelve a quedar pendiente hasta que el vendedor conteste.
        """
        if not self.respuesta.strip():
            return True
        ultima = self.respuestas.last()
        return ultima is not None and not ultima.es_vendedor

    def responder(self, texto: str, usuario: Any = None) -> Optional["RespuestaPregunta"]:
        """Deja una respuesta del vendedor y la añade a la conversación."""
        limpio = (texto or "").strip()
        if not limpio:
            return None
        self.respuesta = limpio
        self.respondida = timezone.now()
        self.respondida_por = usuario
        self.save(update_fields=["respuesta", "respondida", "respondida_por"])
        nombre = ""
        if usuario is not None:
            nombre = (
                getattr(usuario, "get_full_name", lambda: "")()
                or getattr(usuario, "first_name", "")
                or getattr(usuario, "username", "")
            )
        return RespuestaPregunta.objects.create(
            pregunta=self,
            usuario=usuario if getattr(usuario, "pk", None) else None,
            nombre=(nombre or "Vendedor")[:120],
            texto=limpio,
            es_vendedor=True,
        )


class RespuestaPregunta(models.Model):
    """Un mensaje de la conversación de una pregunta: del comprador o del vendedor."""

    pregunta = models.ForeignKey(
        Pregunta,
        verbose_name="pregunta",
        on_delete=models.CASCADE,
        related_name="respuestas",
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="usuario",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="respuestas_de_tienda",
        help_text="Cuenta que escribió este mensaje.",
    )
    nombre = models.CharField("nombre", max_length=120)
    texto = models.TextField("respuesta", max_length=2000)
    es_vendedor = models.BooleanField(
        "es del vendedor", default=False,
        help_text="Distingue la respuesta del vendedor de la del comprador.",
    )
    creada = models.DateTimeField("creada", auto_now_add=True)

    class Meta:
        verbose_name = "respuesta a pregunta"
        verbose_name_plural = "respuestas a preguntas"
        ordering = ["creada", "pk"]

    def __str__(self) -> str:
        papel = "Vendedor" if self.es_vendedor else "Comprador"
        return f"{papel} · {self.nombre}: {self.texto[:50]}"


class Conversacion(models.Model):
    """Un hilo de chat entre un comprador con cuenta y una tienda.

    Hay uno por tienda y comprador: el comprador escribe desde la vitrina y el
    vendedor desde la trastienda, sin perder el hilo cuando se tratan varios
    productos o pedidos.
    """

    tienda = models.ForeignKey(
        "multitienda.Tienda",
        verbose_name="tienda",
        on_delete=models.CASCADE,
        related_name="conversaciones",
        help_text="La tienda que atiende esta conversación.",
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="cliente",
        on_delete=models.CASCADE,
        related_name="conversaciones_de_tienda",
        help_text="La cuenta del comprador que escribe.",
    )
    nombre = models.CharField("nombre", max_length=160)
    email = models.EmailField("correo", blank=True)
    creada = models.DateTimeField("creada", auto_now_add=True)
    actualizada = models.DateTimeField("actualizada", auto_now=True)

    class Meta:
        verbose_name = "conversación"
        verbose_name_plural = "conversaciones"
        ordering = ["-actualizada", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["tienda", "usuario"], name="tienda_conversacion_unica"
            )
        ]

    def __str__(self) -> str:
        return f"{self.nombre} · {self.tienda}"

    @property
    def ultimo_mensaje(self) -> Optional["Mensaje"]:
        return self.mensajes.order_by("-creado", "-pk").first()

    @property
    def no_leidos_para_vendedor(self) -> int:
        return self.mensajes.filter(
            es_vendedor=False, leido_por_vendedor=False
        ).count()

    @property
    def no_leidos_para_cliente(self) -> int:
        return self.mensajes.filter(
            es_vendedor=True, leido_por_cliente=False
        ).count()


class Mensaje(models.Model):
    """Un mensaje de la conversación entre el cliente y la tienda."""

    conversacion = models.ForeignKey(
        Conversacion,
        verbose_name="conversación",
        on_delete=models.CASCADE,
        related_name="mensajes",
    )
    autor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="autor",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="mensajes_de_tienda",
    )
    nombre = models.CharField("nombre", max_length=160)
    texto = models.TextField("mensaje", max_length=2000, blank=True)
    es_vendedor = models.BooleanField(
        "es del vendedor",
        default=False,
        help_text="Distingue los mensajes de la tienda de los del comprador.",
    )
    leido_por_vendedor = models.BooleanField(
        "leído por el vendedor", default=False
    )
    leido_por_cliente = models.BooleanField(
        "leído por el cliente", default=False
    )
    creado = models.DateTimeField("creado", auto_now_add=True)

    class Meta:
        verbose_name = "mensaje"
        verbose_name_plural = "mensajes"
        ordering = ["creado", "pk"]

    def __str__(self) -> str:
        papel = "Vendedor" if self.es_vendedor else "Cliente"
        return f"{papel} · {self.nombre}: {self.resumen[:50]}"

    @property
    def es_cliente(self) -> bool:
        return not self.es_vendedor

    @property
    def resumen(self) -> str:
        """Lo que se enseña en la lista o en un aviso si el mensaje no trae texto."""
        texto = (self.texto or "").strip()
        if texto:
            return texto
        adjuntos = list(self.adjuntos.all())
        if not adjuntos:
            return ""
        if len(adjuntos) == 1:
            return f"Archivo adjunto: {adjuntos[0].nombre}"
        return f"{len(adjuntos)} archivos adjuntos"


class MensajeAdjunto(models.Model):
    """Un archivo que viaja dentro de un mensaje del chat."""

    mensaje = models.ForeignKey(
        Mensaje,
        verbose_name="mensaje",
        on_delete=models.CASCADE,
        related_name="adjuntos",
    )
    archivo = models.FileField(
        "archivo",
        upload_to=ruta_adjunto,
        validators=[
            FileExtensionValidator(
                EXTENSIONES_ADJUNTO,
                "El archivo tiene que ser una imagen o un documento permitido.",
            )
        ],
    )
    nombre = models.CharField("nombre", max_length=255)
    tipo = models.CharField("tipo", max_length=100, blank=True)
    tamano = models.PositiveBigIntegerField("tamaño", default=0)
    creado = models.DateTimeField("creado", auto_now_add=True)

    class Meta:
        verbose_name = "adjunto del mensaje"
        verbose_name_plural = "adjuntos del mensaje"
        ordering = ["pk"]

    def __str__(self) -> str:
        return self.nombre

    @property
    def es_imagen(self) -> bool:
        return bool((self.tipo or "").startswith("image/"))

    @property
    def tamano_legible(self) -> str:
        tamano = self.tamano or 0
        if tamano < 1024:
            return f"{tamano} B"
        if tamano < 1024 * 1024:
            return f"{tamano / 1024:.0f} KB".replace(".", ",")
        return f"{tamano / (1024 * 1024):.1f} MB".replace(".", ",")

    @property
    def url(self) -> str:
        return reverse("tienda:adjunto_chat", kwargs={"pk": self.pk})

    @property
    def url_descarga(self) -> str:
        return f"{self.url}?descargar=1"


class Resena(models.Model):
    """La opinión de quien compró, con su calificación de una a cinco.

    No se publica sola: queda pendiente hasta que se aprueba, para que la ficha no
    se llene de lo que no tiene que ver con el producto.
    """

    producto = models.ForeignKey(
        ProductoTienda,
        verbose_name="producto",
        on_delete=models.CASCADE,
        related_name="resenas",
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="usuario",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="resenas_de_tienda",
        help_text="Quien calificó. Cada usuario puede calificar una vez por compra.",
    )
    pedido = models.ForeignKey(
        Pedido,
        verbose_name="pedido",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="resenas",
        help_text="La compra que dio lugar a esta opinión, si la hubo.",
    )
    nombre = models.CharField("nombre", max_length=120)
    email = models.EmailField("correo", blank=True)
    calificacion = models.PositiveSmallIntegerField(
        "calificación",
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        help_text="De 1 a 5 estrellas.",
    )
    comentario = models.TextField("comentario", max_length=2000)
    aprobada = models.BooleanField(
        "aprobada", default=False, help_text="Solo las aprobadas salen en la ficha."
    )
    creada = models.DateTimeField("creada", auto_now_add=True)

    class Meta:
        verbose_name = "reseña"
        verbose_name_plural = "reseñas"
        ordering = ["-creada", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["producto", "usuario", "pedido"],
                name="tienda_resena_unica_por_compra",
            )
        ]

    def __str__(self) -> str:
        return f"{self.calificacion}★ · {self.nombre}"

    @property
    def estrellas(self) -> str:
        """«★★★★☆», para pintarlas sin imágenes."""
        llenas = "★" * self.calificacion
        vacias = "☆" * (5 - self.calificacion)
        return f"{llenas}{vacias}"


class PerfilComprador(models.Model):
    """Los datos del comprador que se completan solos al confirmar un pedido.

    El correo y el nombre viven en la cuenta; aquí quedan la identificación, el
    teléfono y la dirección para no volver a escribirlos en cada compra.
    """

    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        verbose_name="usuario",
        on_delete=models.CASCADE,
        related_name="perfil_comprador",
    )
    identificacion = models.CharField("cédula o RUC", max_length=20, blank=True)
    telefono = models.CharField("teléfono", max_length=20, blank=True)
    mismos_datos_facturacion = models.BooleanField(
        "facturar con los datos de la cuenta",
        default=True,
        help_text=(
            "La factura sale con los datos de la cuenta; si no, con los datos de "
            "facturación que se indiquen."
        ),
    )
    facturacion_nombre = models.CharField(
        "nombre o razón social de facturación", max_length=300, blank=True
    )
    facturacion_identificacion = models.CharField(
        "identificación para la factura", max_length=20, blank=True
    )
    facturacion_email = models.EmailField("correo de facturación", blank=True)
    facturacion_direccion = models.CharField(
        "dirección de facturación", max_length=300, blank=True
    )
    facturacion_telefono = models.CharField(
        "teléfono de facturación", max_length=20, blank=True
    )
    actualizado = models.DateTimeField("actualizado", auto_now=True)

    class Meta:
        verbose_name = "perfil de comprador"
        verbose_name_plural = "perfiles de compradores"

    def __str__(self) -> str:
        return f"Perfil de {self.usuario.get_username()}"


class DireccionEntrega(models.Model):
    """Una dirección guardada por el comprador para elegirla al hacer el pedido."""

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="usuario",
        on_delete=models.CASCADE,
        related_name="direcciones_entrega",
    )
    alias = models.CharField(
        "nombre de la dirección",
        max_length=80,
        help_text="Casa, oficina, casa de un familiar…",
    )
    direccion = models.CharField("dirección de entrega", max_length=300)
    ciudad = models.CharField("ciudad", max_length=120, blank=True)
    observaciones = models.CharField(
        "observaciones",
        max_length=300,
        blank=True,
        help_text="Referencias para encontrar el domicilio o indicaciones para el repartidor.",
    )
    predeterminada = models.BooleanField("dirección principal", default=False)
    creada = models.DateTimeField("creada", auto_now_add=True)
    actualizada = models.DateTimeField("actualizada", auto_now=True)

    class Meta:
        verbose_name = "dirección de entrega"
        verbose_name_plural = "direcciones de entrega"
        ordering = ["-predeterminada", "-actualizada", "alias"]

    def __str__(self) -> str:
        return f"{self.alias} · {self.direccion_completa}"

    @property
    def direccion_completa(self) -> str:
        partes = [
            (self.direccion or "").strip(),
            (self.ciudad or "").strip(),
        ]
        return ", ".join(parte for parte in partes if parte)


class EnvioPedido(models.Model):
    """La preparación del envío de un pedido y su estado de entrega.

    Nace junto con el pedido y su guía de remisión en borrador. El vendedor completa
    por dónde sale y quién lo lleva, emite la guía y va registrando lo que pasa con
    la entrega: en tránsito, entregado, devuelto…
    """

    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        PREPARANDO = "preparando", "En preparación"
        EN_TRANSITO = "en_transito", "En tránsito"
        ENTREGADO = "entregado", "Entregado"
        DEVUELTO = "devuelto", "Devuelto"
        CANCELADO = "cancelado", "Cancelado"

    class TipoGuia(models.TextChoices):
        PROPIA = "propia", "Guía propia (SRI)"
        TERCEROS = "terceros", "Guía de terceros"

    pedido = models.OneToOneField(
        Pedido,
        verbose_name="pedido",
        on_delete=models.CASCADE,
        related_name="envio",
    )
    estado = models.CharField(
        "estado de la entrega",
        max_length=15,
        choices=Estado.choices,
        default=Estado.PENDIENTE.value,
    )
    tipo_guia = models.CharField(
        "tipo de guía",
        max_length=10,
        choices=TipoGuia.choices,
        default=TipoGuia.PROPIA.value,
        help_text="Propia: la emite la aplicación. Terceros: la emite la mensajería.",
    )
    direccion_partida = models.CharField(
        "dirección de partida", max_length=300, blank=True
    )
    direccion_entrega = models.CharField(
        "dirección de entrega", max_length=300, blank=True
    )
    ruta = models.CharField("ruta", max_length=300, blank=True)
    motivo_traslado = models.CharField(
        "motivo del traslado",
        max_length=2,
        choices=list(DESCRIPCION_MOTIVO_TRASLADO.items()),
        default="01",
    )
    conductor = models.ForeignKey(
        "sri_fe.Conductor",
        verbose_name="transportista",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="envios_pedido",
    )
    vehiculo = models.ForeignKey(
        "sri_fe.Vehiculo",
        verbose_name="vehículo",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="envios_pedido",
    )
    fecha_ini_transporte = models.DateField("inicio del transporte", null=True, blank=True)
    fecha_fin_transporte = models.DateField("fin del transporte", null=True, blank=True)
    empresa_transporte = models.CharField(
        "empresa de envío",
        max_length=120,
        blank=True,
        help_text="Si usa un transportista externo: Servientrega, DHL, Correos…",
    )
    codigo_seguimiento = models.CharField(
        "código de seguimiento", max_length=80, blank=True
    )
    url_seguimiento = models.URLField(
        "enlace de seguimiento",
        max_length=500,
        blank=True,
        help_text="El enlace de tracking que le dio la transportadora.",
    )
    estado_transportadora = models.CharField(
        "estado en la transportadora",
        max_length=120,
        blank=True,
        help_text="Último estado informado por la empresa de mensajería.",
    )
    detalle_transportadora = models.CharField(
        "detalle del estado de la transportadora",
        max_length=500,
        blank=True,
    )
    ultima_consulta_transportadora = models.DateTimeField(
        "última consulta a la transportadora", null=True, blank=True
    )
    observaciones = models.TextField("observaciones del envío", blank=True)
    guia = models.OneToOneField(
        "sri_fe.GuiaRemision",
        verbose_name="guía de remisión",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="envio_pedido",
    )
    creado = models.DateTimeField("creado", auto_now_add=True)
    actualizado = models.DateTimeField("actualizado", auto_now=True)

    class Meta:
        verbose_name = "envío de pedido"
        verbose_name_plural = "envíos de pedidos"

    def __str__(self) -> str:
        return f"Envío de {self.pedido.numero} · {self.get_estado_display()}"

    @property
    def via_de_entrega(self) -> str:
        """Quién lleva el pedido: la mensajería contratada o el propio vendedor."""
        if self.tipo_guia == self.TipoGuia.TERCEROS.value:
            if self.empresa_transporte:
                return f"Servicio de mensajería · {self.empresa_transporte}"
            return "Servicio de mensajería"
        return "Entrega por el vendedor"


class CambioEnvio(models.Model):
    """Cada estado que se le va registrando a un envío."""

    envio = models.ForeignKey(
        EnvioPedido,
        verbose_name="envío",
        on_delete=models.CASCADE,
        related_name="cambios",
    )
    estado = models.CharField(
        "estado", max_length=15, choices=EnvioPedido.Estado.choices
    )
    nota = models.CharField("nota", max_length=300, blank=True)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="registrado por",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="cambios_envio",
    )
    creado = models.DateTimeField("creado", auto_now_add=True)

    class Meta:
        verbose_name = "cambio de envío"
        verbose_name_plural = "cambios de envío"
        ordering = ["-creado", "-pk"]

    def __str__(self) -> str:
        return f"{self.envio.pedido.numero} · {self.get_estado_display()}"
