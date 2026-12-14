"""Formularios de las tiendas, sus usuarios y los movimientos monetarios."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Dict, Optional

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from personalize_options.models import Rol
from facturero.controles import CampoImporte, caja, desplegable, numero

from .models import COLOR_VALIDO, MiembroTienda, MovimientoMonetario, Tienda

__all__ = [
    "FormularioMovimiento",
    "FormularioPorcentaje",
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
            "slug",
            "descripcion",
            "color_primario",
            "porcentaje_ganancia",
            "activa",
        ]
        labels = {
            "slug": "Dirección en el dominio",
            "porcentaje_ganancia": "Porcentaje de ganancia propio",
        }
        widgets = {
            "nombre": forms.TextInput(
                attrs=caja(icono="shop", placeholder="Compuventas", autofocus=True)
            ),
            "slug": forms.TextInput(
                attrs=caja(icono="link", placeholder="compuventas")
            ),
            "descripcion": forms.TextInput(
                attrs=caja(icono="info", placeholder="Lo que vende esta tienda")
            ),
            "color_primario": forms.TextInput(
                attrs=caja(icono="palette", placeholder="#1570ef")
            ),
            "porcentaje_ganancia": forms.TextInput(
                attrs=caja(icono="percent", placeholder="Vacío = porcentaje general")
            ),
        }
        help_texts = {
            "slug": "La tienda se publica en dominio.com/<dirección>. Solo minúsculas, números y guiones.",
            "porcentaje_ganancia": "Opcional. Si se deja vacío se usa el porcentaje general de la plataforma.",
            "color_primario": "Color de acento de la vitrina: formato #rrggbb.",
        }

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["admin_role"].queryset = Rol.objects.filter(activo=True).order_by("nombre")
        if self.instance.pk and self.instance.administrador_id:
            self.fields["admin_username"].help_text = (
                "Esta tienda ya tiene administrador. Escriba otro usuario solo si desea "
                "crear y reemplazar al administrador actual."
            )
            self.fields["admin_password"].help_text = "Opcional al editar."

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
        widget=forms.Select(attrs=desplegable(icono="security")),
    )
    roles = forms.ModelMultipleChoiceField(
        queryset=Rol.objects.none(),
        required=False,
        label="Permisos de la aplicación",
        widget=forms.CheckboxSelectMultiple,
        help_text=(
            "Si no se marca ninguno se le asigna el rol operativo que corresponda "
            "(Facturador o Administrador de tienda)."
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
        self.fields["roles"].queryset = Rol.objects.filter(activo=True).order_by("nombre")
        nueva = not getattr(self.persona, "pk", None)
        if nueva:
            self.fields["is_active"].initial = True
            self.fields["clave"].required = True
            self.fields["clave"].help_text = "Al menos 8 caracteres y que no sea una clave común."
        else:
            self.fields["clave"].help_text = "Déjela en blanco para no cambiarla."
            self.fields["is_active"].help_text = (
                "Si se desmarca, la persona no puede entrar, pero no se borra nada."
            )
            membresia = MiembroTienda.objects.filter(tienda=tienda, usuario=self.persona).first()
            if membresia is not None:
                self.fields["rol"].initial = membresia.rol
            self.fields["roles"].initial = self.persona.roles.all()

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
            roles = list(self.cleaned_data.get("roles") or [])
            if not roles:
                roles = _roles_por_omision(self.cleaned_data.get("rol"))
            persona.roles.set(roles)
        return persona


def _roles_por_omision(rol_tienda: Optional[str]) -> list[Any]:
    """Qué rol de permisos se da cuando el administrador no marca ninguno."""
    try:
        from .servicios import rol_operativo

        return [rol_operativo(rol_tienda)]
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
