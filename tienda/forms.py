"""Los formularios de la tienda: los datos de quien compra, su cuenta y las categorías.

El comprador puede comprar sin cuenta o crear una para guardar sus datos y ver sus
pedidos. El resto —el correo, el teléfono, la dirección de entrega y la nota— es
para poder entregarle el pedido. Las categorías se crean y se corrigen en la
aplicación, sin pasar por el admin.
"""

from __future__ import annotations

import re
from typing import Any

from django import forms
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils.http import url_has_allowed_host_and_scheme

from facturero.controles import caja, desplegable

from .models import Categoria, Pedido, Pregunta, Resena

__all__ = [
    "FormularioCategoria",
    "FormularioEntradaComprador",
    "FormularioPedido",
    "FormularioPregunta",
    "FormularioRegistroComprador",
    "FormularioResena",
    "siguiente_seguro",
]


def siguiente_seguro(request: Any, propuesto: Any, por_defecto: str) -> str:
    """El ``next`` de la cuenta, solo si lleva a una dirección de este sitio."""
    if propuesto and url_has_allowed_host_and_scheme(
        str(propuesto),
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return str(propuesto)
    return por_defecto


class FormularioEntradaComprador(forms.Form):
    """La entrada a la cuenta del comprador, con el correo como usuario."""

    email = forms.EmailField(
        label="Correo electrónico",
        max_length=254,
        widget=forms.EmailInput(
            attrs={
                "autocomplete": "email",
                "placeholder": "nombre@ejemplo.com",
                "autofocus": True,
            }
        ),
    )
    password = forms.CharField(
        label="Contraseña",
        widget=forms.PasswordInput(
            attrs={"autocomplete": "current-password", "placeholder": "Su contraseña"}
        ),
    )

    def __init__(self, *args: Any, request: Any = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.request = request

    def clean(self) -> dict:
        datos = super().clean()
        email = (datos.get("email") or "").strip().lower()
        clave = datos.get("password") or ""
        if not email or not clave:
            return datos
        usuario = (
            get_user_model()
            .objects.filter(email__iexact=email, is_active=True)
            .order_by("pk")
            .first()
        )
        autenticado = None
        if usuario is not None:
            autenticado = authenticate(
                self.request, username=usuario.get_username(), password=clave
            )
        if autenticado is None:
            raise ValidationError("El correo o la contraseña no son correctos.")
        datos["usuario"] = autenticado
        return datos


class FormularioRegistroComprador(forms.Form):
    """La cuenta nueva de un comprador: nombre, correo y contraseña."""

    nombre = forms.CharField(
        label="Nombre y apellido",
        max_length=150,
        widget=forms.TextInput(
            attrs={"autocomplete": "name", "placeholder": "Como quiere que le llamemos", "autofocus": True}
        ),
    )
    email = forms.EmailField(
        label="Correo electrónico",
        max_length=254,
        widget=forms.EmailInput(
            attrs={"autocomplete": "email", "placeholder": "nombre@ejemplo.com"}
        ),
    )
    password1 = forms.CharField(
        label="Contraseña",
        widget=forms.PasswordInput(
            attrs={"autocomplete": "new-password", "placeholder": "Mínimo 8 caracteres"}
        ),
        help_text="Use al menos 8 caracteres y algo que no sea solo números.",
    )
    password2 = forms.CharField(
        label="Repita la contraseña",
        widget=forms.PasswordInput(
            attrs={"autocomplete": "new-password", "placeholder": "La misma contraseña"}
        ),
    )

    @staticmethod
    def _usuario_libre(email: str) -> str:
        """Un ``username`` único; el correo sirve mientras no choque con otro."""
        base = (email or "comprador")[:150]
        candidato, numero = base, 2
        usuarios = get_user_model().objects
        while usuarios.filter(username__iexact=candidato).exists():
            sufijo = f"-{numero}"
            candidato = base[: 150 - len(sufijo)] + sufijo
            numero += 1
        return candidato

    def clean_email(self) -> str:
        email = (self.cleaned_data.get("email") or "").strip().lower()
        if get_user_model().objects.filter(email__iexact=email).exists():
            raise ValidationError("Ya existe una cuenta con ese correo. Inicie sesión.")
        return email

    def clean(self) -> dict:
        datos = super().clean()
        clave1 = datos.get("password1") or ""
        clave2 = datos.get("password2") or ""
        if clave1 and clave2 and clave1 != clave2:
            self.add_error("password2", "Las contraseñas no coinciden.")
        elif clave1 and datos.get("email"):
            propuesta = get_user_model()(
                username=self._usuario_libre(datos["email"]),
                email=datos["email"],
                first_name=(datos.get("nombre") or "")[:150],
            )
            try:
                validate_password(clave1, propuesta)
            except ValidationError as error:
                for mensaje in error.messages:
                    self.add_error("password1", mensaje)
        return datos

    def save(self) -> Any:
        datos = self.cleaned_data
        usuario = get_user_model()(
            username=self._usuario_libre(datos["email"]),
            email=datos["email"],
            first_name=(datos.get("nombre") or "").strip()[:150],
        )
        usuario.set_password(datos["password1"])
        usuario.save()
        return usuario


class FormularioPedido(forms.ModelForm):
    """Los datos del pedido, con la identificación tal como la escribe la gente."""

    class Meta:
        model = Pedido
        fields = ["identificacion", "nombre", "email", "telefono", "direccion", "nota"]
        labels = {
            "nombre": "Nombre y apellido",
            "identificacion": "Cédula o RUC",
            "email": "Correo",
            "telefono": "Teléfono",
            "direccion": "Dirección de entrega",
            "nota": "Nota para el pedido",
        }
        widgets = {
            "nombre": forms.TextInput(
                attrs=caja(placeholder="Como consta en la cédula")
            ),
            "identificacion": forms.TextInput(
                attrs=caja(
                    icono="user",
                    placeholder="Opcional: sin ella se factura a consumidor final",
                    autofocus=True,
                )
            ),
            "email": forms.EmailInput(attrs=caja(icono="envelope", placeholder="Para avisarle")),
            "telefono": forms.TextInput(attrs=caja(icono="phone", placeholder="Para la entrega")),
            "direccion": forms.TextInput(
                attrs=caja(icono="location", placeholder="Dónde se entrega")
            ),
            "nota": forms.Textarea(
                attrs={"rows": 3, "data-role": "textarea", "placeholder": "Opcional"}
            ),
        }

    def clean_identificacion(self) -> str:
        """Solo números, y con la longitud de una cédula o de un RUC.

        Sin identificación se factura a consumidor final, que es lo que el SRI
        permite a quien no quiere dar sus datos.
        """
        identificacion = re.sub(r"\D", "", self.cleaned_data.get("identificacion") or "")
        if identificacion and len(identificacion) not in (10, 13):
            raise forms.ValidationError("La cédula tiene 10 dígitos y el RUC, 13.")
        return identificacion


class FormularioCategoria(forms.ModelForm):
    """Una categoría del catálogo, con su sitio en el árbol."""

    class Meta:
        model = Categoria
        fields = ["nombre", "padre", "descripcion", "orden", "activa", "slug"]
        labels = {
            "nombre": "Nombre",
            "padre": "Categoría de arriba",
            "descripcion": "Descripción",
            "orden": "Orden",
            "activa": "Activa",
            "slug": "Dirección",
        }
        widgets = {
            "nombre": forms.TextInput(
                attrs=caja(icono="folder", placeholder="Ropa, repuestos, accesorios…", autofocus=True)
            ),
            "padre": forms.Select(attrs=desplegable(icono="folder")),
            "descripcion": forms.TextInput(
                attrs=caja(placeholder="Opcional: lo que se lee en la cabecera")
            ),
            "slug": forms.TextInput(
                attrs=caja(icono="link", placeholder="Si se deja vacío, se arma con el nombre")
            ),
        }

    def __init__(self, *args: Any, tienda: Any = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.tienda = tienda
        if tienda is not None and not self.instance.tienda_id:
            self.instance.tienda = tienda
        padres = Categoria.objects.all()
        if tienda is not None:
            from django.db.models import Q

            if getattr(tienda, "es_principal", False):
                padres = padres.filter(Q(tienda=tienda) | Q(tienda__isnull=True))
            else:
                padres = padres.filter(tienda=tienda)
        if self.instance.pk:
            # Una categoría no puede colgar de sí misma; de sus hijas, lo dice clean().
            padres = padres.exclude(pk=self.instance.pk)
        self.fields["padre"].queryset = padres
        self.fields["padre"].label_from_instance = lambda categoria: categoria.ruta
        self.fields["orden"].required = False

    def clean_orden(self) -> int:
        return self.cleaned_data.get("orden") or 0


class FormularioPregunta(forms.ModelForm):
    """Lo que se pregunta desde la ficha, con la cuenta del comprador."""

    #: Un campo que nadie ve: si llega lleno, es un robot.
    trampa = forms.CharField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = Pregunta
        fields = ["texto"]
        labels = {
            "texto": "Su pregunta",
        }
        widgets = {
            "texto": forms.Textarea(
                attrs={"rows": 3, "placeholder": "¿Qué quiere saber del producto?"}
            ),
        }

    def clean(self) -> dict:
        datos = super().clean()
        if (datos.get("trampa") or "").strip():
            raise forms.ValidationError("No se pudo enviar la pregunta.")
        return datos


class FormularioResena(forms.ModelForm):
    """La opinión de quien compró, con sus estrellas.

    El nombre y el correo salen de la cuenta del comprador: no se escriben a mano.
    """

    PALABRAS = {5: "Excelente", 4: "Muy bueno", 3: "Bueno", 2: "Regular", 1: "Malo"}

    ESTRELLAS = tuple(
        (nota, f"{'★' * nota}{'☆' * (5 - nota)}  {palabra}")
        for nota, palabra in PALABRAS.items()
    )

    calificacion = forms.TypedChoiceField(
        choices=ESTRELLAS, coerce=int, initial=5, label="Calificación"
    )
    trampa = forms.CharField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = Resena
        fields = ["calificacion", "comentario"]
        labels = {
            "comentario": "Su opinión",
        }
        widgets = {
            "comentario": forms.Textarea(
                attrs={"rows": 4, "placeholder": "Qué le pareció el producto"}
            ),
        }

    def clean(self) -> dict:
        datos = super().clean()
        if (datos.get("trampa") or "").strip():
            raise forms.ValidationError("No se pudo enviar la reseña.")
        return datos
