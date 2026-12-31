"""Formularios de las tiendas, sus usuarios y los movimientos monetarios."""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any, Dict, Optional

from django import forms
from django.utils.html import format_html
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from personalize_options.models import Rol
from facturero.controles import CampoImporte, caja, desplegable, numero

from .models import (
    COLOR_VALIDO,
    SLUGS_RESERVADOS,
    MiembroTienda,
    MovimientoMonetario,
    Tienda,
    normalizar_ruc,
    validar_ruc,
)

_COLOR_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


class SelectorColor(forms.TextInput):
    """Caja de color #rrggbb con una muestra que se puede pulsar para elegirlo."""

    def __init__(self, attrs: Optional[Dict[str, Any]] = None) -> None:
        super().__init__({**(attrs or {}), "data-color-texto": "true"})

    def render(self, name: str, value: Any, attrs: Any = None, renderer: Any = None) -> str:
        color = str(value or "").strip()
        if not _COLOR_HEX.match(color):
            color = "#1570ef"
        texto = super().render(name, value, attrs, renderer)
        return format_html(
            '<div class="campo-color" data-color-campo>'
            '<input type="color" class="campo-color-selector" data-color-selector '
            'value="{}" aria-label="Elegir color de la tienda">'
            "{}"
            "</div>",
            color.lower(),
            texto,
        )


__all__ = [
    "CampoRolDeTienda",
    "FormularioConfiguracionTienda",
    "FormularioRolTienda",
    "FormularioInvitacion",
    "FormularioMovimiento",
    "FormularioPorcentaje",
    "FormularioRegistroTienda",
    "FormularioTienda",
    "FormularioUsuarioTienda",
]


class FormularioPorcentaje(forms.Form):
    """El porcentaje general de ganancia de la plataforma."""

    porcentaje = forms.CharField(
        label="Porcentaje general de ganancia",
        max_length=12,
        widget=forms.TextInput(
            attrs=caja(icono="percent", placeholder="10 o 12,5", inputmode="decimal")
        ),
        help_text="Se aplica a las tiendas que no tengan un porcentaje propio.",
    )

    def clean_porcentaje(self) -> Decimal:
        texto = (self.cleaned_data.get("porcentaje") or "").strip().replace("%", "").replace(",", ".")
        try:
            valor = Decimal(texto).quantize(Decimal("0.01"))
        except (InvalidOperation, ValueError):
            raise forms.ValidationError("Escriba un número, por ejemplo 10 o 12,5.")
        if valor < 0 or valor > 100:
            raise forms.ValidationError("El porcentaje debe estar entre 0 y 100.")
        return valor


class FormularioInvitacion(forms.Form):
    """El RUC y el correo con los que el superadministrador genera el enlace."""

    email = forms.EmailField(
        label="Correo del vendedor",
        widget=forms.EmailInput(
            attrs=caja(icono="envelope", placeholder="vendedor@ejemplo.com")
        ),
        help_text="A este correo se enviará el enlace único de registro de la tienda.",
    )
    ruc = forms.CharField(
        label="RUC del vendedor",
        max_length=20,
        widget=forms.TextInput(
            attrs=caja(icono="id-card", placeholder="0703886697001", inputmode="numeric")
        ),
        help_text=(
            "Primero se verifica en el SRI que el RUC esté activo y no cerrado. "
            "El enlace queda atado a este RUC y se usa una sola vez."
        ),
    )

    def clean_ruc(self) -> str:
        try:
            return validar_ruc(self.cleaned_data.get("ruc"))
        except ValidationError as error:
            raise forms.ValidationError(error.messages[0])


class FormularioConfiguracionTienda(forms.ModelForm):
    """Los datos de la vitrina que el administrador de la tienda puede cambiar."""

    class Meta:
        model = Tienda
        fields = ["nombre", "descripcion", "resena", "color_primario", "whatsapp"]
        labels = {
            "nombre": "Nombre de la tienda",
            "descripcion": "Descripción corta",
            "resena": "Reseña de la tienda (qué vende)",
        }
        widgets = {
            "nombre": forms.TextInput(attrs=caja(icono="shop", placeholder="Compuventas")),
            "descripcion": forms.TextInput(
                attrs=caja(icono="info", placeholder="Lo que vende la tienda")
            ),
            "resena": forms.Textarea(
                attrs={
                    "rows": 4,
                    "placeholder": "Cuente qué vende su tienda: productos, marcas, especialidades…",
                }
            ),
            "color_primario": SelectorColor(
                attrs=caja(icono="palette", placeholder="#1570ef")
            ),
            "whatsapp": forms.TextInput(
                attrs=caja(
                    icono="whatsapp",
                    placeholder="+593 999 999 999",
                    inputmode="tel",
                )
            ),
        }
        help_texts = {
            "descripcion": "Texto corto que acompaña el nombre de la tienda.",
            "resena": (
                "Se muestra en el banner de la tienda pública. Describa qué vende."
            ),
            "color_primario": (
                "Elija el color en la muestra o escriba su código #rrggbb."
            ),
            "whatsapp": (
                "Número con código de país. Se usa en el botón de WhatsApp de cada "
                "producto; si queda vacío, el botón no aparece."
            ),
        }

    def clean_color_primario(self) -> str:
        color = (self.cleaned_data.get("color_primario") or "").strip()
        try:
            COLOR_VALIDO(color)
        except ValidationError as error:
            raise forms.ValidationError(error.message)
        return color


class FormularioRegistroTienda(forms.Form):
    """Registro público de la tienda con el enlace único del superadministrador."""

    ruc = forms.CharField(
        label="RUC de la tienda",
        max_length=20,
        widget=forms.TextInput(
            attrs={
                **caja(icono="id-card", inputmode="numeric"),
                "readonly": "readonly",
            }
        ),
        help_text="Verificado por el enlace de registro.",
    )
    nombre = forms.CharField(
        label="Nombre de la tienda",
        max_length=120,
        widget=forms.TextInput(attrs=caja(icono="shop", placeholder="Compuventas")),
    )
    slug = forms.CharField(
        label="Dirección en el dominio",
        max_length=60,
        required=False,
        widget=forms.TextInput(attrs=caja(icono="link", placeholder="compuventas")),
        help_text="La tienda saldrá en dominio.com/<dirección>/. Si se deja vacío se arma con el nombre.",
    )
    descripcion = forms.CharField(
        label="Descripción",
        max_length=300,
        required=False,
        widget=forms.TextInput(attrs=caja(icono="info", placeholder="Lo que vende la tienda")),
    )
    color_primario = forms.CharField(
        label="Color de la tienda",
        max_length=7,
        initial="#1570ef",
        widget=SelectorColor(attrs=caja(icono="palette", placeholder="#1570ef")),
        help_text="Elija el color en la muestra o escriba su código #rrggbb.",
    )
    whatsapp = forms.CharField(
        label="WhatsApp del vendedor",
        max_length=30,
        required=False,
        widget=forms.TextInput(
            attrs=caja(icono="whatsapp", placeholder="+593 999 999 999", inputmode="tel")
        ),
        help_text="Opcional. Número con código de país para que los clientes le escriban por WhatsApp.",
    )
    confirmar_datos = forms.BooleanField(
        label="Confirmo que los datos del RUC son correctos y deseo activar mi tienda",
        required=True,
        widget=forms.CheckboxInput(),
        error_messages={
            "required": "Confirme que los datos son correctos para activar su tienda."
        },
    )
    username = forms.CharField(
        label="Usuario administrador",
        max_length=150,
        widget=forms.TextInput(
            attrs=caja(icono="person", placeholder="admin_tienda", autocomplete="off")
        ),
    )
    first_name = forms.CharField(
        label="Nombres", required=False, widget=forms.TextInput(attrs=caja(icono="user"))
    )
    last_name = forms.CharField(
        label="Apellidos", required=False, widget=forms.TextInput(attrs=caja(icono="user"))
    )
    email = forms.EmailField(
        label="Correo",
        required=False,
        widget=forms.EmailInput(attrs=caja(icono="envelope")),
    )
    clave = forms.CharField(
        label="Clave",
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "data-role": "input",
                "data-prepend": "<span class='mif-key'></span>",
                "autocomplete": "new-password",
            }
        ),
    )
    clave2 = forms.CharField(
        label="Repetir la clave",
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "data-role": "input",
                "data-prepend": "<span class='mif-key'></span>",
                "autocomplete": "new-password",
            }
        ),
    )

    def __init__(self, *args: Any, invitacion: Any, **kwargs: Any) -> None:
        self.invitacion = invitacion
        super().__init__(*args, **kwargs)
        self.fields["ruc"].initial = invitacion.ruc
        self.fields["username"].initial = ""
        self.fields["clave"].help_text = "Al menos 8 caracteres y que no sea una clave común."
        nombre_sugerido = (getattr(invitacion, "nombre_sugerido", "") or "").strip()
        if nombre_sugerido:
            self.fields["nombre"].initial = nombre_sugerido[:120]
            self.fields["nombre"].help_text = (
                "Lo cargamos de los datos verificados en el SRI; puede ajustarlo."
            )
            from django.utils.text import slugify

            slug_sugerido = slugify(nombre_sugerido)[:60].strip("-")
            if (
                slug_sugerido
                and slug_sugerido not in SLUGS_RESERVADOS
                and not Tienda.objects.filter(slug=slug_sugerido).exists()
            ):
                self.fields["slug"].initial = slug_sugerido

    def clean_ruc(self) -> str:
        ruc = normalizar_ruc(self.cleaned_data.get("ruc"))
        if ruc != self.invitacion.ruc:
            raise forms.ValidationError("El RUC no coincide con el del enlace de registro.")
        return ruc

    def clean_slug(self) -> str:
        from django.utils.text import slugify

        slug = (self.cleaned_data.get("slug") or "").strip().lower()
        if not slug:
            slug = slugify(self.cleaned_data.get("nombre") or "")
        if slug in SLUGS_RESERVADOS:
            raise forms.ValidationError("Esa dirección está reservada. Elija otra.")
        if Tienda.objects.filter(slug=slug).exists():
            raise forms.ValidationError("Ya hay una tienda con esa dirección.")
        return slug

    def clean_color_primario(self) -> str:
        color = (self.cleaned_data.get("color_primario") or "#1570ef").strip()
        try:
            COLOR_VALIDO(color)
        except ValidationError as error:
            raise forms.ValidationError(error.message)
        return color

    def clean_username(self) -> str:
        username = (self.cleaned_data.get("username") or "").strip()
        if get_user_model().objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Ya existe una cuenta con ese nombre de usuario.")
        return username

    def clean(self) -> Dict[str, Any]:
        datos = super().clean()
        clave = datos.get("clave") or ""
        repetida = datos.get("clave2") or ""
        if clave and repetida:
            if clave != repetida:
                self.add_error("clave2", "Las dos claves no son iguales.")
            else:
                try:
                    validate_password(clave)
                except ValidationError as error:
                    for mensaje in error.messages:
                        self.add_error("clave", mensaje)
        else:
            if not clave:
                self.add_error("clave", "Escriba una clave.")
            if not repetida:
                self.add_error("clave2", "Repita la clave.")
        return datos

    def guardar(self):
        from .servicios import registrar_tienda_desde_invitacion

        datos = {
            clave: valor
            for clave, valor in self.cleaned_data.items()
            if clave != "confirmar_datos"
        }
        return registrar_tienda_desde_invitacion(self.invitacion, datos)


class FormularioTienda(forms.ModelForm):
    """Alta y edición de una tienda; al crear, también su usuario administrador."""

    admin_username = forms.CharField(
        label="Usuario administrador",
        required=False,
        max_length=150,
        widget=forms.TextInput(
            attrs=caja(icono="person", placeholder="admin_compuventas", autocomplete="off")
        ),
        help_text="Obligatorio al crear la tienda: cada tienda debe tener su administrador.",
    )
    admin_first_name = forms.CharField(
        label="Nombres del administrador",
        required=False,
        widget=forms.TextInput(attrs=caja(icono="user")),
    )
    admin_last_name = forms.CharField(
        label="Apellidos del administrador",
        required=False,
        widget=forms.TextInput(attrs=caja(icono="user")),
    )
    admin_email = forms.EmailField(
        label="Correo del administrador",
        required=False,
        widget=forms.EmailInput(attrs=caja(icono="envelope")),
    )
    admin_password = forms.CharField(
        label="Clave inicial",
        required=False,
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "data-role": "input",
                "data-prepend": "<span class='mif-key'></span>",
                "autocomplete": "new-password",
            }
        ),
        help_text="Al menos 8 caracteres. Déjela en blanco al editar para no cambiarla.",
    )
    admin_role = forms.ModelChoiceField(
        queryset=Rol.objects.none(),
        required=False,
        label="Rol de permisos del administrador",
        widget=forms.Select(attrs=desplegable(icono="security")),
        help_text=(
            "Se le asigna el rol «Administrador de tienda» si se deja vacío. Además, "
            "podrá crear los demás usuarios de su tienda."
        ),
    )

    class Meta:
        model = Tienda
        fields = [
            "nombre",
            "ruc",
            "slug",
            "descripcion",
            "resena",
            "color_primario",
            "whatsapp",
            "porcentaje_ganancia",
            "activa",
        ]
        labels = {
            "ruc": "RUC de la tienda",
            "slug": "Dirección en el dominio",
            "descripcion": "Descripción corta",
            "resena": "Reseña de la tienda (qué vende)",
            "porcentaje_ganancia": "Porcentaje de ganancia propio",
        }
        widgets = {
            "nombre": forms.TextInput(
                attrs=caja(icono="shop", placeholder="Compuventas", autofocus=True)
            ),
            "ruc": forms.TextInput(
                attrs=caja(icono="id-card", placeholder="0703886697001", inputmode="numeric")
            ),
            "slug": forms.TextInput(
                attrs=caja(icono="link", placeholder="compuventas")
            ),
            "descripcion": forms.TextInput(
                attrs=caja(icono="info", placeholder="Lo que vende esta tienda")
            ),
            "resena": forms.Textarea(
                attrs={
                    "rows": 4,
                    "placeholder": "Cuente qué vende esta tienda: productos, marcas, especialidades…",
                }
            ),
            "color_primario": SelectorColor(
                attrs=caja(icono="palette", placeholder="#1570ef")
            ),
            "whatsapp": forms.TextInput(
                attrs=caja(
                    icono="whatsapp",
                    placeholder="+593 999 999 999",
                    inputmode="tel",
                )
            ),
            "porcentaje_ganancia": forms.TextInput(
                attrs=caja(icono="percent", placeholder="Vacío = porcentaje general")
            ),
        }
        help_texts = {
            "resena": "Se muestra en el banner público de la tienda. Describa qué vende.",
            "slug": "La tienda se publica en dominio.com/<dirección>. Solo minúsculas, números y guiones.",
            "porcentaje_ganancia": "Opcional. Si se deja vacío se usa el porcentaje general de la plataforma.",
            "color_primario": "Elija el color en la muestra o escriba su código #rrggbb.",
            "whatsapp": "Número con código de país para el botón de WhatsApp de los productos.",
        }

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["admin_role"].queryset = Rol.objects.filter(activo=True).order_by("nombre")
        self.fields["ruc"].required = True
        if self.instance.pk and self.instance.administrador_id:
            self.fields["admin_username"].help_text = (
                "Esta tienda ya tiene administrador. Escriba otro usuario solo si desea "
                "crear y reemplazar al administrador actual."
            )
            self.fields["admin_password"].help_text = "Opcional al editar."

    def clean_ruc(self) -> str:
        try:
            ruc = validar_ruc(self.cleaned_data.get("ruc"))
        except ValidationError as error:
            raise forms.ValidationError(error.messages[0])
        repetida = Tienda.objects.filter(ruc=ruc)
        if self.instance.pk:
            repetida = repetida.exclude(pk=self.instance.pk)
        if repetida.exists():
            raise forms.ValidationError("Ya hay una tienda registrada con ese RUC.")
        return ruc

    def clean_slug(self) -> str:
        slug = (self.cleaned_data.get("slug") or "").strip().lower()
        if not slug:
            from django.utils.text import slugify

            slug = slugify(self.cleaned_data.get("nombre") or "")
        return slug

    def clean_porcentaje_ganancia(self):
        valor = self.cleaned_data.get("porcentaje_ganancia")
        if isinstance(valor, str):
            texto = valor.strip().replace("%", "").replace(",", ".")
            if not texto:
                return None
            try:
                valor = Decimal(texto)
            except InvalidOperation:
                raise forms.ValidationError("Escriba un porcentaje válido, por ejemplo 12,5.")
        return valor

    def clean_admin_username(self) -> str:
        usuario = (self.cleaned_data.get("admin_username") or "").strip()
        if not usuario:
            return ""
        Persona = get_user_model()
        if Persona.objects.filter(username__iexact=usuario).exists():
            raise forms.ValidationError("Ya existe una cuenta con ese nombre de usuario.")
        return usuario

    def clean(self) -> Dict[str, Any]:
        datos = super().clean()
        tiene_admin = bool(self.instance.pk and self.instance.administrador_id)
        nuevo_admin = datos.get("admin_username")
        if not tiene_admin and not nuevo_admin:
            self.add_error(
                "admin_username",
                "Cada tienda debe tener un administrador. Escriba el usuario de la persona que la administrará.",
            )
        if nuevo_admin:
            clave = datos.get("admin_password") or ""
            if not clave:
                self.add_error("admin_password", "Escriba la clave inicial del administrador.")
            else:
                try:
                    validate_password(clave)
                except ValidationError as error:
                    for mensaje in error.messages:
                        self.add_error("admin_password", mensaje)
        color = datos.get("color_primario")
        if color:
            try:
                COLOR_VALIDO(color)
            except ValidationError as error:
                self.add_error("color_primario", error)
        return datos


class CampoRolDeTienda(forms.ModelChoiceField):
    """Muestra el nombre visible del rol de la tienda, no el interno."""

    def label_from_instance(self, obj: Any) -> str:
        from .servicios import etiqueta_de_rol

        return etiqueta_de_rol(obj)


class FormularioRolTienda(forms.Form):
    """Datos de un rol propio de la tienda."""

    nombre = forms.CharField(
        label="Nombre del rol",
        max_length=80,
        widget=forms.TextInput(attrs=caja(icono="security", placeholder="Vendedor, Cajero, Bodega…")),
    )
    descripcion = forms.CharField(
        label="Para qué es",
        max_length=200,
        required=False,
        widget=forms.TextInput(attrs=caja(icono="info", placeholder="Para qué es este rol")),
    )
    activo = forms.BooleanField(
        label="Activo",
        required=False,
        initial=True,
        help_text="Un rol apagado no da permisos a quien lo lleve.",
    )


class FormularioUsuarioTienda(forms.ModelForm):
    """Alta y edición de un usuario de la tienda por su administrador."""

    clave = forms.CharField(
        label="Clave",
        required=False,
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "data-role": "input",
                "data-prepend": "<span class='mif-key'></span>",
                "autocomplete": "new-password",
            }
        ),
    )
    clave2 = forms.CharField(
        label="Repetir la clave",
        required=False,
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "data-role": "input",
                "data-prepend": "<span class='mif-key'></span>",
                "autocomplete": "new-password",
            }
        ),
    )
    rol = forms.ChoiceField(
        label="Rol en la tienda",
        choices=MiembroTienda.Rol.choices,
        initial=MiembroTienda.Rol.VENDEDOR,
        widget=forms.RadioSelect,
    )
    roles = CampoRolDeTienda(
        queryset=Rol.objects.none(),
        required=False,
        empty_label=None,
        label="Rol de permisos de la tienda",
        widget=forms.RadioSelect,
        help_text=(
            "Elija un solo rol de esta tienda: sus permisos ya vienen dados por él."
        ),
    )

    class Meta:
        model = get_user_model()
        fields = ["username", "first_name", "last_name", "email", "is_active"]
        labels = {
            "username": "Usuario",
            "first_name": "Nombres",
            "last_name": "Apellidos",
            "email": "Correo",
            "is_active": "Puede entrar",
        }
        widgets = {
            "username": forms.TextInput(
                attrs=caja(icono="person", autocomplete="off", placeholder="vendedor1")
            ),
            "first_name": forms.TextInput(attrs=caja(icono="user")),
            "last_name": forms.TextInput(attrs=caja(icono="user")),
            "email": forms.EmailInput(attrs=caja(icono="envelope")),
        }

    def __init__(self, *args: Any, tienda: Tienda, persona: Any = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.tienda = tienda
        self.persona = persona or self.instance
        from .servicios import roles_de_tienda

        self.fields["roles"].queryset = roles_de_tienda(tienda).filter(activo=True)
        nueva = not getattr(self.persona, "pk", None)
        self.fields["is_active"].help_text = (
            "Si se desactiva, no entra, pero no se borra."
        )
        self.fields["username"].help_text = "Letras, números y @/./+/-/_."
        if nueva:
            self.fields["is_active"].initial = True
            self.fields["clave"].required = True
            self.fields["clave"].help_text = "Al menos 8 caracteres; no una clave común."
        else:
            self.fields["clave"].help_text = "Déjela en blanco para no cambiarla."
            membresia = MiembroTienda.objects.filter(tienda=tienda, usuario=self.persona).first()
            if membresia is not None:
                self.fields["rol"].initial = membresia.rol
            primer_rol = self.persona.roles.filter(de_tienda__tienda=tienda).first()
            if primer_rol is not None:
                self.fields["roles"].initial = primer_rol.pk

    def clean_username(self) -> str:
        usuario = (self.cleaned_data["username"] or "").strip()
        repetido = get_user_model().objects.filter(username__iexact=usuario)
        if getattr(self.persona, "pk", None):
            repetido = repetido.exclude(pk=self.persona.pk)
        if repetido.exists():
            raise forms.ValidationError("Ya hay una cuenta con ese nombre de usuario.")
        return usuario

    def clean(self) -> Dict[str, Any]:
        datos = super().clean()
        clave = datos.get("clave") or ""
        repetida = datos.get("clave2") or ""
        if clave or repetida:
            if clave != repetida:
                self.add_error("clave2", "Las dos claves no son iguales.")
            else:
                try:
                    validate_password(clave, self.persona)
                except ValidationError as error:
                    for mensaje in error.messages:
                        self.add_error("clave", mensaje)
        return datos

    def save(self, commit: bool = True) -> Any:
        persona = super().save(commit=False)
        persona.is_staff = False
        persona.is_superuser = False
        clave = self.cleaned_data.get("clave") or ""
        if clave:
            persona.set_password(clave)
        if commit:
            persona.save()
            MiembroTienda.objects.update_or_create(
                tienda=self.tienda,
                usuario=persona,
                defaults={
                    "rol": self.cleaned_data.get("rol") or MiembroTienda.Rol.VENDEDOR,
                    "activo": True,
                },
            )
            rol_elegido = self.cleaned_data.get("roles")
            if rol_elegido is not None:
                roles = [rol_elegido]
            else:
                roles = _roles_por_omision(self.cleaned_data.get("rol"), self.tienda)
            persona.roles.set(roles)
        return persona


def _roles_por_omision(rol_tienda: Optional[str], tienda: Any = None) -> list[Any]:
    """Qué rol de permisos se da cuando el administrador no elige ninguno."""
    try:
        from .models import RolTienda
        from .servicios import clonar_rol_para_tienda, etiqueta_de_rol, rol_operativo

        plantilla = rol_operativo(rol_tienda)
        if tienda is None:
            return [plantilla]
        visible = etiqueta_de_rol(plantilla)
        existente = (
            RolTienda.objects.filter(tienda=tienda, nombre__iexact=visible)
            .select_related("rol")
            .first()
        )
        if existente is not None:
            return [existente.rol]
        return [clonar_rol_para_tienda(tienda, plantilla, nombre=visible).rol]
    except Exception:  # noqa: BLE001
        return []


class FormularioMovimiento(forms.ModelForm):
    """Un ingreso, egreso o ajuste manual en el control monetario."""

    monto = CampoImporte(
        label="Monto",
        max_digits=14,
        decimal_places=2,
        widget=forms.TextInput(attrs=numero(icono="money", placeholder="0,00")),
    )
    porcentaje_ganancia = forms.DecimalField(
        label="Porcentaje de ganancia (opcional)",
        required=False,
        max_digits=5,
        decimal_places=2,
        min_value=Decimal("0"),
        max_value=Decimal("100"),
        widget=forms.TextInput(
            attrs=caja(icono="percent", placeholder="Vacío = porcentaje de la tienda")
        ),
    )

    class Meta:
        model = MovimientoMonetario
        fields = ["tienda", "tipo", "monto", "fecha", "descripcion"]
        labels = {
            "tienda": "Tienda",
            "tipo": "Tipo de movimiento",
            "monto": "Monto",
            "fecha": "Fecha",
            "descripcion": "Descripción",
        }
        widgets = {
            "tienda": forms.Select(attrs=desplegable(icono="shop")),
            "tipo": forms.Select(attrs=desplegable(icono="money")),
            "fecha": forms.DateInput(
                attrs={"type": "date", "class": "campo-fecha"},
                format="%Y-%m-%d",
            ),
            "descripcion": forms.TextInput(
                attrs=caja(icono="info", placeholder="Compra de suministros, ajuste de caja…")
            ),
        }

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["tienda"].queryset = Tienda.objects.filter(activa=True).order_by("nombre")
        self.fields["fecha"].input_formats = ["%Y-%m-%d", "%d/%m/%Y"]
        if not self.instance.pk:
            self.fields["fecha"].initial = MovimientoMonetario._meta.get_field("fecha").get_default()
            self.fields["tipo"].initial = MovimientoMonetario.Tipo.EGRESO

    def save(self, commit: bool = True) -> MovimientoMonetario:
        from .servicios import registrar_movimiento

        datos = self.cleaned_data
        if commit:
            return registrar_movimiento(
                tienda=datos["tienda"],
                tipo=datos["tipo"],
                monto=datos["monto"],
                descripcion=datos.get("descripcion") or "",
                fecha=datos.get("fecha"),
                porcentaje=datos.get("porcentaje_ganancia"),
                usuario=getattr(self, "usuario", None),
            )
        return super().save(commit=False)


class FormularioCorreo(forms.Form):
    """Correo personalizado del administrador con la plantilla base de Factiz."""

    DESTINOS = (
        ("todas_tiendas", "Todas las tiendas (vendedores)"),
        ("todos_compradores", "Todos los compradores"),
        ("tienda", "Vendedores de una tienda"),
        ("compradores_tienda", "Compradores de una tienda"),
        ("correo", "Un correo específico"),
    )

    destinatarios = forms.ChoiceField(
        label="Destinatarios",
        choices=DESTINOS,
        widget=forms.Select(attrs=desplegable(icono="person")),
    )
    tienda = forms.ModelChoiceField(
        label="Tienda",
        queryset=Tienda.objects.none(),
        required=False,
        widget=forms.Select(attrs=desplegable(icono="shop")),
        help_text="Solo si eligió vendedores o compradores de una tienda.",
    )
    correo = forms.EmailField(
        label="Correo específico",
        required=False,
        widget=forms.EmailInput(attrs=caja(icono="envelope", placeholder="persona@ejemplo.com")),
    )
    asunto = forms.CharField(
        label="Asunto",
        max_length=200,
        widget=forms.TextInput(attrs=caja(icono="info", placeholder="Asunto del correo")),
    )
    mensaje = forms.CharField(
        label="Mensaje",
        widget=forms.Textarea(
            attrs={"rows": 12, "placeholder": "Escriba aquí su mensaje…"}
        ),
        help_text=(
            "Puede escribir con Markdown o HTML: párrafos, listas, negritas, tablas, "
            "enlaces e imágenes con URL (por ejemplo ![foto](https://…)). "
            "La plantilla base de Factiz pone el diseño."
        ),
    )
    imagen = forms.ImageField(
        label="Imagen (opcional)",
        required=False,
        help_text="Se mostrará arriba del mensaje y se adjuntará desde el servidor.",
    )

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["tienda"].queryset = Tienda.objects.order_by("nombre")

    def clean(self) -> Dict[str, Any]:
        datos = super().clean()
        tipo = datos.get("destinatarios")
        if tipo in ("tienda", "compradores_tienda") and not datos.get("tienda"):
            self.add_error("tienda", "Elija la tienda para este envío.")
        if tipo == "correo" and not datos.get("correo"):
            self.add_error("correo", "Escriba el correo al que desea enviar.")
        if not (datos.get("mensaje") or "").strip() and not datos.get("imagen"):
            self.add_error("mensaje", "Escriba el mensaje o adjunte una imagen.")
        return datos


class FormularioCorreoTienda(forms.Form):
    """Correo personalizado del administrador de una tienda a su público."""

    DESTINOS = (
        ("compradores_tienda", "Compradores de mi tienda"),
        ("tienda", "Usuarios y vendedores de mi tienda"),
        ("correo", "Un correo específico"),
    )

    destinatarios = forms.ChoiceField(
        label="Destinatarios",
        choices=DESTINOS,
        widget=forms.Select(attrs=desplegable(icono="person")),
    )
    correo = forms.EmailField(
        label="Correo específico",
        required=False,
        widget=forms.EmailInput(attrs=caja(icono="envelope", placeholder="persona@ejemplo.com")),
    )
    asunto = forms.CharField(
        label="Asunto",
        max_length=200,
        widget=forms.TextInput(attrs=caja(icono="info", placeholder="Asunto del correo")),
    )
    mensaje = forms.CharField(
        label="Mensaje",
        widget=forms.Textarea(
            attrs={"rows": 12, "placeholder": "Escriba aquí su mensaje…"}
        ),
        help_text=(
            "Puede escribir con Markdown o HTML: párrafos, listas, negritas, tablas, "
            "enlaces e imágenes con URL (por ejemplo ![foto](https://…)). "
            "La plantilla base de Factiz pone el diseño y el logo de su tienda."
        ),
    )
    imagen = forms.ImageField(
        label="Imagen (opcional)",
        required=False,
        help_text="Se mostrará arriba del mensaje y se adjuntará desde el servidor.",
    )

    def clean(self) -> Dict[str, Any]:
        datos = super().clean()
        if datos.get("destinatarios") == "correo" and not datos.get("correo"):
            self.add_error("correo", "Escriba el correo al que desea enviar.")
        if not (datos.get("mensaje") or "").strip() and not datos.get("imagen"):
            self.add_error("mensaje", "Escriba el mensaje o adjunte una imagen.")
        return datos
