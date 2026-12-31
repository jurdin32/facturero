"""Tiendas, sus miembros y los movimientos monetarios de la plataforma.

Cada tienda es un espacio propio dentro de la instalación: tiene su dirección en el
dominio (``dominio.com/compuventas``), su administrador y su porcentaje de ganancia.
Sobre todas ellas, el dueño de la plataforma ve el control de todos los movimientos
monetarios y la ganancia que deja cada venta concretada.
"""

from __future__ import annotations

import re
import uuid
from decimal import Decimal
from typing import Optional

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone
from django.utils import timezone as django_timezone
from django.urls import reverse
from django.utils.text import slugify

from facturero.colores import paleta_marca

__all__ = [
    "Tienda",
    "MiembroTienda",
    "RolTienda",
    "MovimientoMonetario",
    "InvitacionTienda",
    "SLUGS_RESERVADOS",
    "normalizar_ruc",
    "SecuencialDeTienda",
    "validar_ruc",
]

#: Primeros segmentos que no pueden ser el de una tienda: son de la aplicación, de
#: los estáticos o de la administración.
SLUGS_RESERVADOS = {
    "panel_usuario",
    "registro",
    "admin",
    "static",
    "media",
    "entrar",
    "salir",
    "bloquear",
    "bloqueado",
    "desbloquear",
    "tienda",
    "tiendas",
    "cuenta",
    "t",
    "control",
    "buscar",
    "explorar",
    "mensajes",
    "facturar",
    "facturas",
    "comprobantes",
    "catalogos",
    "inventario",
    "compras",
    "contabilidad",
    "caja",
    "supervision",
    "configuracion",
    "seguridad",
    "reportes",
    "multitienda",
    "cambiar-clave",
    "favicon.ico",
    "robots.txt",
    "sitemap.xml",
}

COLOR_VALIDO = RegexValidator(
    r"^#[0-9a-fA-F]{6}$",
    "Escriba un color en formato hexadecimal, por ejemplo #1570ef.",
)

RUC_VALIDO = RegexValidator(r"^\d{13}$", "El RUC debe tener 13 dígitos.")


def normalizar_ruc(valor: object) -> str:
    """Deja el RUC solo con sus dígitos."""
    return re.sub(r"\D", "", str(valor or ""))


def validar_ruc(valor: object) -> str:
    """Valida un RUC ecuatoriano de 13 dígitos y lo devuelve normalizado."""
    ruc = normalizar_ruc(valor)
    if len(ruc) != 13:
        raise ValidationError("El RUC debe tener 13 dígitos.")
    if len(set(ruc)) == 1:
        raise ValidationError("El RUC no es válido.")
    return ruc


class Tienda(models.Model):
    """Un negocio con su propia vitrina, su administrador y su porcentaje de ganancia."""

    nombre = models.CharField("nombre", max_length=120)
    ruc = models.CharField(
        "RUC",
        max_length=13,
        unique=True,
        null=True,
        blank=True,
        help_text="RUC del vendedor que identifica la tienda. Una tienda por RUC.",
    )
    slug = models.SlugField(
        "dirección en el dominio",
        max_length=60,
        unique=True,
        help_text="Lo que va después del dominio: dominio.com/mi-tienda.",
    )
    descripcion = models.CharField("descripción", max_length=300, blank=True)
    resena = models.TextField(
        "reseña de la tienda",
        blank=True,
        help_text=(
            "Cuente qué vende la tienda, qué productos o marcas ofrece. "
            "Se muestra en el banner público de la tienda."
        ),
    )
    administrador = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="usuario administrador",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="tiendas_administradas",
        help_text="Quien puede crear y administrar los usuarios de esta tienda.",
    )
    porcentaje_ganancia = models.DecimalField(
        "porcentaje de ganancia",
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))],
        help_text=(
            "Si se deja vacío se usa el porcentaje general de la plataforma. Se guarda "
            "en cada venta el porcentaje que estaba vigente al concretarse."
        ),
    )
    color_primario = models.CharField(
        "color de la tienda",
        max_length=7,
        default="#1570ef",
        validators=[COLOR_VALIDO],
        help_text="Color de acento de la vitrina pública.",
    )
    whatsapp = models.CharField(
        "WhatsApp del vendedor",
        max_length=30,
        blank=True,
        help_text=(
            "Número con código de país, por ejemplo +593 999 999 999. Si se deja "
            "vacío, la ficha del producto no muestra el botón de WhatsApp."
        ),
    )
    activa = models.BooleanField(
        "activa",
        default=True,
        help_text="Una tienda inactiva no se publica en el dominio.",
    )
    creada = models.DateTimeField("creada", auto_now_add=True)
    actualizada = models.DateTimeField("actualizada", auto_now=True)

    class Meta:
        verbose_name = "tienda"
        verbose_name_plural = "tiendas"
        ordering = ["nombre", "pk"]

    def __str__(self) -> str:
        return self.nombre

    def clean(self) -> None:
        super().clean()
        self.slug = (self.slug or slugify(self.nombre)).strip().lower()
        if self.ruc:
            try:
                self.ruc = validar_ruc(self.ruc)
            except ValidationError as error:
                raise ValidationError({"ruc": error.messages[0]})
        if self.slug in SLUGS_RESERVADOS:
            raise ValidationError(
                {"slug": "Esa dirección está reservada por la aplicación. Elija otra."}
            )
        if self.administrador_id:
            repetida = Tienda.objects.filter(
                administrador_id=self.administrador_id
            ).exclude(pk=self.pk)
            if repetida.exists():
                raise ValidationError(
                    {
                        "administrador": (
                            "Esa persona ya administra otra tienda. Cada tienda debe tener "
                            "su propio administrador."
                        )
                    }
                )

    @property
    def paleta(self) -> dict[str, str]:
        return paleta_marca(self.color_primario)

    @property
    def resena_html(self):
        """La reseña de la tienda como texto enriquecido ya saneado."""
        from tienda.texto import a_html

        return a_html(self.resena or "")

    @property
    def logo_url(self) -> str:
        """El logo de la tienda; vacío si no tiene uno configurado."""
        from configuracion.conf_tiendas import logo_de_tienda

        return logo_de_tienda(self)

    @property
    def whatsapp_digitos(self) -> str:
        """El número listo para ``wa.me``: solo dígitos, con el código de país."""
        return re.sub(r"\D", "", self.whatsapp or "")

    @property
    def color_oscuro(self) -> str:
        return self.paleta["marca_osc"]

    @property
    def color_tinte(self) -> str:
        return self.paleta["marca_tinte"]

    @property
    def color_fondo(self) -> str:
        return self.paleta["marca_fondo"]

    @property
    def es_principal(self) -> bool:
        """La tienda que se enseña en la raíz del dominio."""
        return self.pk is not None and self.pk == Tienda.principal_id()

    @classmethod
    def principal_id(cls) -> Optional[int]:
        tienda = (
            cls.objects.filter(activa=True).order_by("pk").only("pk").first()
        )
        return tienda.pk if tienda is not None else None

    @classmethod
    def principal(cls) -> Optional["Tienda"]:
        return cls.objects.filter(activa=True).order_by("pk").first()

    @property
    def url_publica(self) -> str:
        return f"/{self.slug}/"

    @property
    def porcentaje_aplicado(self) -> Decimal:
        from .servicios import porcentaje_de

        return porcentaje_de(self)

    @property
    def visitar(self) -> str:
        from django.urls import reverse

        return reverse("tienda:portada_tienda", args=[self.slug])

    @property
    def reputacion(self) -> dict:
        """La reputación calculada a partir de las reseñas aprobadas de sus productos."""
        from .servicios import reputacion_de_tienda

        return reputacion_de_tienda(self)


class MiembroTienda(models.Model):
    """Una persona que trabaja en una tienda, con el papel que cumple en ella."""

    class Rol(models.TextChoices):
        ADMINISTRADOR = "administrador", "Administrador"
        VENDEDOR = "vendedor", "Vendedor"
        CAJERO = "cajero", "Cajero"
        CONTADOR = "contador", "Contador"
        LECTURA = "lectura", "Solo lectura"

    tienda = models.ForeignKey(
        Tienda, verbose_name="tienda", on_delete=models.CASCADE, related_name="miembros"
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="usuario",
        on_delete=models.CASCADE,
        related_name="tiendas",
    )
    rol = models.CharField(
        "rol en la tienda", max_length=20, choices=Rol.choices, default=Rol.VENDEDOR
    )
    activo = models.BooleanField("activo", default=True)
    creado = models.DateTimeField("creado", auto_now_add=True)

    class Meta:
        verbose_name = "miembro de la tienda"
        verbose_name_plural = "miembros de la tienda"
        ordering = ["tienda", "usuario__username"]
        constraints = [
            models.UniqueConstraint(
                fields=["tienda", "usuario"], name="multitienda_miembro_unico"
            )
        ]

    def __str__(self) -> str:
        return f"{self.usuario} · {self.tienda} ({self.get_rol_display()})"

    @property
    def es_administrador(self) -> bool:
        return self.rol == self.Rol.ADMINISTRADOR


def hoy_en_ecuador_default():
    try:
        from factec.sri.fechas import hoy_en_ecuador

        return hoy_en_ecuador()
    except Exception:  # noqa: BLE001
        return timezone.localdate()


class RolTienda(models.Model):
    """Un rol de permisos que pertenece a una tienda.

    El paquete de permisos guarda los roles en una tabla global con nombre único;
    aquí se le da dueño y nombre visible por tienda. Así dos tiendas pueden llamar
    «Vendedor» a su rol sin pisarse, y cada administrador solo ve y reparte los
    roles de su propia tienda.
    """

    tienda = models.ForeignKey(
        Tienda,
        verbose_name="tienda",
        on_delete=models.CASCADE,
        related_name="roles_de_tienda",
    )
    rol = models.OneToOneField(
        "personalize_options.Rol",
        verbose_name="rol de permisos",
        on_delete=models.CASCADE,
        related_name="de_tienda",
    )
    nombre = models.CharField("nombre del rol", max_length=80)
    creado = models.DateTimeField("creado", auto_now_add=True)
    actualizado = models.DateTimeField("actualizado", auto_now=True)

    class Meta:
        verbose_name = "rol de tienda"
        verbose_name_plural = "roles de tienda"
        ordering = ["tienda__nombre", "nombre"]
        constraints = [
            models.UniqueConstraint(
                fields=["tienda", "nombre"], name="multitienda_rol_tienda_unico"
            )
        ]

    def __str__(self) -> str:
        return f"{self.tienda} · {self.nombre}"


class MovimientoMonetario(models.Model):
    """Un movimiento de dinero de una tienda, con la ganancia que deja si es venta."""

    class Tipo(models.TextChoices):
        VENTA = "venta", "Venta"
        NOTA_CREDITO = "nota_credito", "Nota de crédito / devolución"
        INGRESO = "ingreso", "Ingreso"
        EGRESO = "egreso", "Egreso"
        AJUSTE = "ajuste", "Ajuste"

    class Estado(models.TextChoices):
        CONFIRMADO = "confirmado", "Confirmado"
        ANULADO = "anulado", "Anulado"

    tienda = models.ForeignKey(
        Tienda, verbose_name="tienda", on_delete=models.PROTECT, related_name="movimientos"
    )
    tipo = models.CharField("tipo", max_length=15, choices=Tipo.choices, db_index=True)
    monto = models.DecimalField("monto", max_digits=14, decimal_places=2, default=0)
    porcentaje_ganancia = models.DecimalField(
        "porcentaje de ganancia aplicado",
        max_digits=5,
        decimal_places=2,
        default=0,
        help_text="El porcentaje que estaba vigente cuando se registró el movimiento.",
    )
    ganancia = models.DecimalField(
        "ganancia",
        max_digits=14,
        decimal_places=2,
        default=0,
        help_text="Lo que le corresponde al dueño de la plataforma por este movimiento.",
    )
    descripcion = models.CharField("descripción", max_length=255, blank=True)
    fecha = models.DateField("fecha", default=hoy_en_ecuador_default, db_index=True)
    referencia_tipo = models.CharField("tipo de referencia", max_length=20, blank=True)
    referencia_id = models.PositiveBigIntegerField("id de la referencia", null=True, blank=True)
    numero_referencia = models.CharField("número de referencia", max_length=60, blank=True)
    estado = models.CharField(
        "estado", max_length=12, choices=Estado.choices, default=Estado.CONFIRMADO
    )
    creado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="registrado por",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="movimientos_monetarios",
    )
    creado = models.DateTimeField("creado", auto_now_add=True)

    class Meta:
        verbose_name = "movimiento monetario"
        verbose_name_plural = "movimientos monetarios"
        ordering = ["-fecha", "-creado", "-pk"]
        indexes = [
            models.Index(fields=["tienda", "-fecha"], name="multitienda_mov_fecha"),
            models.Index(fields=["tipo", "-fecha"], name="multitienda_mov_tipo"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["tienda", "tipo", "referencia_tipo", "referencia_id"],
                condition=Q(referencia_id__isnull=False),
                name="multitienda_mov_referencia_unica",
            )
        ]

    def __str__(self) -> str:
        return f"{self.get_tipo_display()} · {self.tienda} · {self.monto}"

    @property
    def es_venta(self) -> bool:
        return self.tipo in (self.Tipo.VENTA, self.Tipo.NOTA_CREDITO, self.Tipo.INGRESO)

    @property
    def signo_monto(self) -> Decimal:
        if self.tipo in (self.Tipo.NOTA_CREDITO, self.Tipo.EGRESO):
            return -self.monto
        return self.monto

    @property
    def signo_ganancia(self) -> Decimal:
        if self.tipo in (self.Tipo.NOTA_CREDITO, self.Tipo.EGRESO):
            return -self.ganancia
        return self.ganancia

    def save(self, *args: object, **kwargs: object) -> None:
        if self.tipo in (self.Tipo.VENTA, self.Tipo.INGRESO):
            self.ganancia = _redondear(self.monto * self.porcentaje_ganancia / Decimal("100"))
        elif self.tipo == self.Tipo.NOTA_CREDITO:
            self.ganancia = -_redondear(self.monto * self.porcentaje_ganancia / Decimal("100"))
        elif self.ganancia is None:
            self.ganancia = Decimal("0")
        super().save(*args, **kwargs)


class InvitacionTienda(models.Model):
    """Enlace único y exclusivo para que un vendedor registre y configure su tienda.

    Lo genera el superadministrador con el RUC del vendedor. Ese RUC queda atado al
    enlace: la persona que se registre crea la tienda y queda como su primer
    usuario administrador (sin ser superusuario de la plataforma).
    """

    class Estado(models.TextChoices):
        PENDIENTE = "pendiente", "Pendiente"
        USADO = "usado", "Usado"
        REVOCADO = "revocado", "Revocado"

    token = models.UUIDField(
        "token", default=uuid.uuid4, unique=True, editable=False, db_index=True
    )
    ruc = models.CharField("RUC", max_length=13, db_index=True)
    email = models.EmailField("correo del vendedor", blank=True)
    razon_social = models.CharField("razón social", max_length=300, blank=True)
    nombre_comercial = models.CharField("nombre comercial", max_length=300, blank=True)
    dir_matriz = models.CharField("dirección de la matriz", max_length=300, blank=True)
    estado_ruc = models.CharField("estado del RUC en el SRI", max_length=60, blank=True)
    regimen = models.CharField("régimen", max_length=60, blank=True)
    categoria = models.CharField("categoría", max_length=60, blank=True)
    tipo_contribuyente = models.CharField("tipo de contribuyente", max_length=80, blank=True)
    actividad_economica = models.CharField("actividad económica", max_length=300, blank=True)
    fecha_inicio_actividades = models.CharField(
        "inicio de actividades", max_length=20, blank=True
    )
    obligado_contabilidad = models.BooleanField(
        "obligado a llevar contabilidad", default=False
    )
    verificado_en = models.DateTimeField("verificado en el SRI", null=True, blank=True)
    estado = models.CharField(
        "estado", max_length=12, choices=Estado.choices, default=Estado.PENDIENTE
    )
    tienda = models.OneToOneField(
        Tienda,
        verbose_name="tienda",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="invitacion",
    )
    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        verbose_name="usuario administrador",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="invitacion_tienda",
    )
    creada_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="creada por",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="invitaciones_creadas",
    )
    creada = models.DateTimeField("creada", auto_now_add=True)
    usada = models.DateTimeField("usada", null=True, blank=True)

    class Meta:
        verbose_name = "enlace de registro de tienda"
        verbose_name_plural = "enlaces de registro de tiendas"
        ordering = ["-creada", "-pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["ruc"],
                condition=Q(estado="pendiente"),
                name="multitienda_invitacion_pendiente_unica",
            )
        ]

    def __str__(self) -> str:
        return f"Registro de tienda RUC {self.ruc} · {self.get_estado_display()}"

    @property
    def nombre_sugerido(self) -> str:
        """El nombre de la tienda que se propone al vendedor, sacado del SRI."""
        return (self.nombre_comercial or self.razon_social or "").strip()

    @property
    def tiene_datos_sri(self) -> bool:
        return bool(self.razon_social or self.nombre_comercial or self.dir_matriz)

    @property
    def url_registro(self) -> str:
        return reverse("registro_tienda:tienda", args=[self.token])

    @property
    def disponible(self) -> bool:
        return self.estado == self.Estado.PENDIENTE


def _redondear(valor: Decimal) -> Decimal:
    return valor.quantize(Decimal("0.01"))


class RecursoDeTienda(models.Model):
    """A qué tienda pertenece un dato de otro módulo.

    Los catálogos y comprobantes fiscales viven en paquetes compartidos sin columna
    de tienda. Esta tabla lleva esa propiedad sin tocar sus modelos: el tipo dice
    qué clase de dato es (cliente, conductor, compra…) y el identificador apunta a
    su fila. Cada dato pertenece a una sola tienda.
    """

    tienda = models.ForeignKey(
        Tienda,
        verbose_name="tienda",
        on_delete=models.CASCADE,
        related_name="recursos",
    )
    tipo = models.CharField("tipo de dato", max_length=40, db_index=True)
    objeto_id = models.PositiveBigIntegerField("id del dato", db_index=True)

    class Meta:
        verbose_name = "dato de la tienda"
        verbose_name_plural = "datos de las tiendas"
        ordering = ["tienda", "tipo", "objeto_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["tipo", "objeto_id"],
                name="multitienda_recurso_unico",
            )
        ]

    def __str__(self) -> str:
        return f"{self.tipo} #{self.objeto_id} · {self.tienda}"


class SecuencialDeTienda(models.Model):
    """Contador de secuenciales del SRI propio de cada tienda.

    El paquete factec guarda un contador por tipo, serie y ambiente sin saber de
    tiendas; dos tiendas con la misma serie se pisarían la numeración. Este
    contador separa los números por tienda y deja el contador global para el
    modo sin tiendas.
    """

    tienda = models.ForeignKey(
        Tienda,
        verbose_name="tienda",
        on_delete=models.CASCADE,
        related_name="secuenciales_sri",
    )
    tipo_comprobante = models.CharField("tipo de comprobante", max_length=2)
    estab = models.CharField("establecimiento", max_length=3)
    pto_emi = models.CharField("punto de emisión", max_length=3)
    ambiente = models.PositiveSmallIntegerField("ambiente", default=1)
    ultimo = models.PositiveIntegerField("último usado", default=0)
    actualizado = models.DateTimeField("actualizado", auto_now=True)

    class Meta:
        verbose_name = "secuencial de tienda"
        verbose_name_plural = "secuenciales de tienda"
        ordering = ["tienda", "tipo_comprobante", "estab", "pto_emi", "ambiente"]
        constraints = [
            models.UniqueConstraint(
                fields=["tienda", "tipo_comprobante", "estab", "pto_emi", "ambiente"],
                name="multitienda_secuencial_tienda_unico",
            )
        ]

    def __str__(self) -> str:
        return (
            f"{self.tienda} · {self.tipo_comprobante} {self.estab}-{self.pto_emi} "
            f"({self.ambiente}): {self.ultimo}"
        )
