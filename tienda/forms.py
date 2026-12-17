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
from django.core.validators import URLValidator
from django.utils.http import url_has_allowed_host_and_scheme

from factec.django.documentos import Conductor, Vehiculo
from facturero.controles import caja, de_fecha, desplegable

from .mensajerias import (
    EMPRESAS_MENSAJERIA,
    construir_url,
    detectar_desde_url,
    empresa_por_nombre,
)
from .models import (
    Categoria,
    DireccionEntrega,
    EnvioPedido,
    Pedido,
    Pregunta,
    Resena,
)

__all__ = [
    "FormularioCategoria",
    "FormularioDireccionEntrega",
    "FormularioEnvioPedido",
    "FormularioEntradaComprador",
    "FormularioEstadoEnvio",
    "FormularioPedido",
    "FormularioPerfilComprador",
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


CAMPOS_DE_FACTURACION = (
    "facturacion_nombre",
    "facturacion_identificacion",
    "facturacion_email",
    "facturacion_direccion",
    "facturacion_telefono",
)


def _limpiar_datos_de_facturacion(
    datos: dict, add_error: Any, *, copiar_comprador: bool = True
) -> None:
    """Normaliza los datos de facturación y decide si son los del comprador.

    Si la casilla está marcada o no se escribió ningún dato propio, la factura
    usa los datos del comprador (nombre, identificación, correo, entrega y
    teléfono), que se copian para dejar una foto en el pedido.
    """
    propias = {}
    for campo in CAMPOS_DE_FACTURACION:
        valor = (datos.get(campo) or "").strip()
        if campo == "facturacion_identificacion":
            valor = re.sub(r"\D", "", valor)
        propias[campo] = valor
    datos.update(propias)

    if datos.get("mismos_datos_facturacion") or not any(propias.values()):
        datos["mismos_datos_facturacion"] = True
        if copiar_comprador:
            datos["facturacion_nombre"] = (datos.get("nombre") or "").strip()
            datos["facturacion_identificacion"] = datos.get("identificacion") or ""
            datos["facturacion_email"] = (datos.get("email") or "").strip()
            datos["facturacion_direccion"] = ", ".join(
                parte
                for parte in (
                    (datos.get("direccion") or "").strip(),
                    (datos.get("ciudad") or "").strip(),
                )
                if parte
            )
            datos["facturacion_telefono"] = (datos.get("telefono") or "").strip()
        return

    datos["mismos_datos_facturacion"] = False
    if not propias["facturacion_nombre"]:
        add_error(
            "facturacion_nombre",
            "Escriba el nombre o la razón social de la factura.",
        )
    identificacion = propias["facturacion_identificacion"]
    if identificacion and len(identificacion) not in (10, 13):
        add_error(
            "facturacion_identificacion",
            "La cédula tiene 10 dígitos y el RUC, 13.",
        )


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


class FormularioPerfilComprador(forms.Form):
    """Los datos personales del comprador para completar sus pedidos solos."""

    nombre = forms.CharField(
        label="Nombre y apellido",
        max_length=150,
        widget=forms.TextInput(
            attrs={"autocomplete": "name", "placeholder": "Como consta en la cédula"}
        ),
    )
    email = forms.EmailField(
        label="Correo electrónico",
        max_length=254,
        widget=forms.EmailInput(
            attrs={"autocomplete": "email", "placeholder": "nombre@ejemplo.com"}
        ),
    )
    identificacion = forms.CharField(
        label="Cédula o RUC",
        max_length=20,
        required=False,
        widget=forms.TextInput(
            attrs={
                "inputmode": "numeric",
                "autocomplete": "off",
                "placeholder": "Opcional: sin ella se factura a consumidor final",
            }
        ),
        help_text="Opcional. Con ella su factura sale a su nombre.",
    )
    telefono = forms.CharField(
        label="Teléfono",
        max_length=20,
        required=False,
        widget=forms.TextInput(
            attrs={
                "type": "tel",
                "autocomplete": "tel",
                "placeholder": "Para coordinar la entrega",
            }
        ),
    )
    mismos_datos_facturacion = forms.BooleanField(
        label="Facturar con los datos de mi cuenta",
        required=False,
        initial=True,
        widget=forms.CheckboxInput(attrs={"data-mismos-datos-facturacion": "1"}),
        help_text="Si lo desmarca, podrá indicar otros datos para la factura.",
    )
    facturacion_nombre = forms.CharField(
        label="Nombre o razón social",
        max_length=300,
        required=False,
        widget=forms.TextInput(
            attrs={
                "autocomplete": "organization",
                "placeholder": "Como consta en el RUC o la cédula",
            }
        ),
    )
    facturacion_identificacion = forms.CharField(
        label="Cédula o RUC",
        max_length=20,
        required=False,
        widget=forms.TextInput(
            attrs={
                "inputmode": "numeric",
                "autocomplete": "off",
                "placeholder": "Opcional: sin ella se factura a consumidor final",
            }
        ),
    )
    facturacion_email = forms.EmailField(
        label="Correo para la factura",
        max_length=254,
        required=False,
        widget=forms.EmailInput(
            attrs={
                "autocomplete": "email",
                "placeholder": "Para enviarle la factura",
            }
        ),
    )
    facturacion_direccion = forms.CharField(
        label="Dirección de facturación",
        max_length=300,
        required=False,
        widget=forms.TextInput(
            attrs={
                "autocomplete": "street-address",
                "placeholder": "La que sale impresa en la factura",
            }
        ),
    )
    facturacion_telefono = forms.CharField(
        label="Teléfono de facturación",
        max_length=20,
        required=False,
        widget=forms.TextInput(
            attrs={"type": "tel", "autocomplete": "tel", "placeholder": "Opcional"}
        ),
    )

    def __init__(self, *args: Any, usuario: Any = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.usuario = usuario
        if usuario is not None and not self.is_bound:
            from .servicios import datos_de_comprador

            for campo, valor in datos_de_comprador(usuario).items():
                if campo not in self.fields:
                    continue
                if valor or isinstance(valor, bool) or campo.startswith("facturacion_"):
                    self.initial.setdefault(campo, valor)
            self._completar_facturacion()

    def _completar_facturacion(self) -> None:
        self.initial.setdefault("mismos_datos_facturacion", True)
        propuestas = {
            "facturacion_nombre": self.initial.get("nombre") or "",
            "facturacion_identificacion": self.initial.get("identificacion") or "",
            "facturacion_email": self.initial.get("email") or "",
            "facturacion_telefono": self.initial.get("telefono") or "",
        }
        for campo, valor in propuestas.items():
            if not self.initial.get(campo):
                self.initial[campo] = valor

    def clean_nombre(self) -> str:
        nombre = (self.cleaned_data.get("nombre") or "").strip()
        if not nombre:
            raise forms.ValidationError("Escriba su nombre.")
        return nombre

    def clean_email(self) -> str:
        email = (self.cleaned_data.get("email") or "").strip().lower()
        usuarios = get_user_model().objects.filter(email__iexact=email)
        if self.usuario is not None:
            usuarios = usuarios.exclude(pk=self.usuario.pk)
        if usuarios.exists():
            raise forms.ValidationError("Ya existe otra cuenta con ese correo.")
        return email

    def clean_identificacion(self) -> str:
        identificacion = re.sub(r"\D", "", self.cleaned_data.get("identificacion") or "")
        if identificacion and len(identificacion) not in (10, 13):
            raise forms.ValidationError("La cédula tiene 10 dígitos y el RUC, 13.")
        return identificacion

    def clean(self) -> dict:
        datos = super().clean()
        _limpiar_datos_de_facturacion(
            datos, self.add_error, copiar_comprador=False
        )
        return datos

    def save(self) -> Any:
        from .models import PerfilComprador

        usuario = self.usuario
        usuario.first_name = self.cleaned_data["nombre"][:150]
        usuario.last_name = ""
        usuario.email = self.cleaned_data["email"]
        usuario.save(update_fields=["first_name", "last_name", "email"])
        perfil, _creado = PerfilComprador.objects.get_or_create(usuario=usuario)
        perfil.identificacion = self.cleaned_data.get("identificacion") or ""
        perfil.telefono = (self.cleaned_data.get("telefono") or "").strip()
        perfil.mismos_datos_facturacion = bool(
            self.cleaned_data.get("mismos_datos_facturacion")
        )
        for campo in CAMPOS_DE_FACTURACION:
            setattr(perfil, campo, (self.cleaned_data.get(campo) or "").strip())
        perfil.save()
        return perfil


class FormularioDireccionEntrega(forms.ModelForm):
    """Una dirección de entrega guardada por el comprador."""

    class Meta:
        model = DireccionEntrega
        fields = ["alias", "direccion", "ciudad", "observaciones", "predeterminada"]
        labels = {
            "alias": "Nombre de la dirección",
            "direccion": "Dirección de entrega",
            "ciudad": "Ciudad",
            "observaciones": "Observaciones",
            "predeterminada": "Usar como dirección principal",
        }
        widgets = {
            "alias": forms.TextInput(
                attrs={"placeholder": "Casa, trabajo, familia…", "maxlength": 80}
            ),
            "direccion": forms.TextInput(
                attrs={
                    "autocomplete": "street-address",
                    "placeholder": "Calle, número, sector, referencia",
                    "maxlength": 300,
                }
            ),
            "ciudad": forms.TextInput(
                attrs={
                    "autocomplete": "address-level2",
                    "placeholder": "Quito, Guayaquil, Cuenca…",
                    "maxlength": 120,
                }
            ),
            "observaciones": forms.Textarea(
                attrs={
                    "rows": 2,
                    "data-role": "textarea",
                    "placeholder": "Ej.: portón azul, segundo piso, llamar antes de llegar",
                    "maxlength": 300,
                }
            ),
        }

    def __init__(self, *args: Any, usuario: Any = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.usuario = usuario
        self.fields["ciudad"].required = True
        self.fields["ciudad"].error_messages["required"] = (
            "Escriba la ciudad de la dirección."
        )
        if (
            usuario is not None
            and not self.instance.pk
            and not DireccionEntrega.objects.filter(usuario=usuario).exists()
        ):
            self.fields["predeterminada"].initial = True

    def clean_ciudad(self) -> str:
        ciudad = (self.cleaned_data.get("ciudad") or "").strip()
        if not ciudad:
            raise forms.ValidationError("Escriba la ciudad de la dirección.")
        return ciudad

    def clean_direccion(self) -> str:
        direccion = (self.cleaned_data.get("direccion") or "").strip()
        ciudad = (self.cleaned_data.get("ciudad") or "").strip()
        if self.usuario is not None:
            repetidas = DireccionEntrega.objects.filter(
                usuario=self.usuario,
                direccion__iexact=direccion,
                ciudad__iexact=ciudad,
            )
            if self.instance.pk:
                repetidas = repetidas.exclude(pk=self.instance.pk)
            if repetidas.exists():
                raise forms.ValidationError("Ya tiene guardada esa dirección.")
        return direccion

    def save(self, commit: bool = True) -> Any:
        objeto = super().save(commit=False)
        if self.usuario is not None:
            objeto.usuario = self.usuario
        if commit:
            if self.usuario is not None and objeto.predeterminada:
                DireccionEntrega.objects.filter(usuario=self.usuario).exclude(
                    pk=objeto.pk
                ).update(predeterminada=False)
            if self.usuario is not None and not objeto.predeterminada:
                otras = DireccionEntrega.objects.filter(
                    usuario=self.usuario, predeterminada=True
                )
                if objeto.pk:
                    otras = otras.exclude(pk=objeto.pk)
                if not otras.exists():
                    objeto.predeterminada = True
            objeto.save()
        return objeto


class SelectorDireccionEntrega(forms.Select):
    """El desplegable de direcciones guardadas, con sus observaciones."""

    def create_option(
        self, name, value, label, selected, index, subindex=None, attrs=None
    ):
        opcion = super().create_option(
            name, value, label, selected, index, subindex, attrs
        )
        direccion = getattr(value, "instance", None)
        if direccion is not None:
            opcion["attrs"]["data-observaciones"] = direccion.observaciones or ""
        return opcion


class FormularioPedido(forms.ModelForm):
    """Los datos del pedido, con la identificación tal como la escribe la gente."""

    class Meta:
        model = Pedido
        fields = [
            "identificacion",
            "nombre",
            "email",
            "telefono",
            "direccion",
            "ciudad",
            "observaciones_entrega",
            "nota",
            "mismos_datos_facturacion",
            "facturacion_nombre",
            "facturacion_identificacion",
            "facturacion_email",
            "facturacion_direccion",
            "facturacion_telefono",
        ]
        labels = {
            "nombre": "Nombre y apellido",
            "identificacion": "Cédula o RUC",
            "email": "Correo",
            "telefono": "Teléfono",
            "direccion": "Dirección de entrega",
            "ciudad": "Ciudad",
            "observaciones_entrega": "Observaciones para la entrega",
            "nota": "Nota para el pedido",
            "mismos_datos_facturacion": "Facturar con los mismos datos de compra",
            "facturacion_nombre": "Nombre o razón social",
            "facturacion_identificacion": "Cédula o RUC",
            "facturacion_email": "Correo para la factura",
            "facturacion_direccion": "Dirección de facturación",
            "facturacion_telefono": "Teléfono de facturación",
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
                attrs=caja(icono="location", placeholder="Calle, número, referencia")
            ),
            "ciudad": forms.TextInput(
                attrs=caja(icono="location", placeholder="Quito, Guayaquil, Cuenca…")
            ),
            "observaciones_entrega": forms.Textarea(
                attrs={
                    "rows": 2,
                    "data-role": "textarea",
                    "data-observaciones-entrega": "1",
                    "maxlength": 300,
                    "placeholder": "Ej.: portón azul, llamar antes de llegar",
                }
            ),
            "nota": forms.Textarea(
                attrs={"rows": 3, "data-role": "textarea", "placeholder": "Opcional"}
            ),
            "mismos_datos_facturacion": forms.CheckboxInput(
                attrs={"data-mismos-datos-facturacion": "1"}
            ),
            "facturacion_nombre": forms.TextInput(
                attrs=caja(
                    icono="user",
                    placeholder="Como consta en el RUC o la cédula",
                )
            ),
            "facturacion_identificacion": forms.TextInput(
                attrs=caja(
                    icono="user",
                    placeholder="Opcional: sin ella se factura a consumidor final",
                )
            ),
            "facturacion_email": forms.EmailInput(
                attrs=caja(icono="envelope", placeholder="Para enviarle la factura")
            ),
            "facturacion_direccion": forms.TextInput(
                attrs=caja(
                    icono="location",
                    placeholder="La que sale impresa en la factura",
                )
            ),
            "facturacion_telefono": forms.TextInput(
                attrs=caja(icono="phone", placeholder="Opcional")
            ),
        }

    def __init__(self, *args: Any, usuario: Any = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.usuario = usuario
        self.direcciones_guardadas = []
        if getattr(usuario, "is_authenticated", False):
            consulta = DireccionEntrega.objects.filter(usuario=usuario).order_by(
                "-predeterminada", "-actualizada", "-pk"
            )
            self.direcciones_guardadas = list(consulta)
            self.fields["direccion_guardada"] = forms.ModelChoiceField(
                queryset=consulta,
                required=False,
                label="Dirección de entrega",
                empty_label="Escribir otra dirección",
                widget=SelectorDireccionEntrega(
                    attrs={"class": "campo-select", "data-direccion-guardada": "1"}
                ),
            )
            if self.direcciones_guardadas:
                self.fields["direccion"].label = "Otra dirección"
                self.fields["direccion"].widget.attrs["placeholder"] = (
                    "O escriba una dirección diferente"
                )
                self.fields["direccion"].widget.attrs["data-otra-direccion"] = "1"
                if not self.is_bound:
                    predeterminada = next(
                        (d for d in self.direcciones_guardadas if d.predeterminada),
                        self.direcciones_guardadas[0],
                    )
                    self.initial["direccion_guardada"] = predeterminada.pk
                    self.initial["ciudad"] = predeterminada.ciudad
                    self.initial.setdefault(
                        "observaciones_entrega", predeterminada.observaciones or ""
                    )
                    self.initial.pop("direccion", None)
        self.fields["ciudad"].required = False
        if not self.is_bound:
            self._completar_facturacion()

    def _completar_facturacion(self) -> None:
        """Propone los datos de compra como datos de facturación, editables."""
        self.initial.setdefault("mismos_datos_facturacion", True)
        inicial = self.initial
        direccion = self._direccion_inicial()
        propuestas = {
            "facturacion_nombre": inicial.get("nombre") or "",
            "facturacion_identificacion": inicial.get("identificacion") or "",
            "facturacion_email": inicial.get("email") or "",
            "facturacion_direccion": direccion,
            "facturacion_telefono": inicial.get("telefono") or "",
        }
        for campo, valor in propuestas.items():
            self.initial.setdefault(campo, valor)

    def _direccion_inicial(self) -> str:
        guardada_id = self.initial.get("direccion_guardada")
        if guardada_id:
            guardada = next(
                (d for d in self.direcciones_guardadas if d.pk == guardada_id), None
            )
            if guardada is not None:
                return guardada.direccion_completa
        return ", ".join(
            parte
            for parte in (
                (self.initial.get("direccion") or "").strip(),
                (self.initial.get("ciudad") or "").strip(),
            )
            if parte
        )

    def clean(self) -> dict:
        datos = super().clean()
        nueva = (datos.get("direccion") or "").strip()
        ciudad = (datos.get("ciudad") or "").strip()
        observaciones = (datos.get("observaciones_entrega") or "").strip()
        guardada = datos.get("direccion_guardada")
        if nueva:
            datos["direccion"] = nueva
            datos["ciudad"] = ciudad
            if not ciudad:
                self.add_error("ciudad", "Escriba la ciudad de entrega.")
        elif guardada is not None:
            datos["direccion"] = guardada.direccion
            datos["ciudad"] = guardada.ciudad
            if "observaciones_entrega" not in self.data:
                observaciones = (guardada.observaciones or "").strip()
        else:
            datos["direccion"] = ""
            datos["ciudad"] = ciudad
        datos["observaciones_entrega"] = observaciones[:300]
        _limpiar_datos_de_facturacion(datos, self.add_error)
        return datos

    def clean_identificacion(self) -> str:
        """Solo números, y con la longitud de una cédula o de un RUC.

        Sin identificación se factura a consumidor final, que es lo que el SRI
        permite a quien no quiere dar sus datos.
        """
        identificacion = re.sub(r"\D", "", self.cleaned_data.get("identificacion") or "")
        if identificacion and len(identificacion) not in (10, 13):
            raise forms.ValidationError("La cédula tiene 10 dígitos y el RUC, 13.")
        return identificacion


class FormularioEnvioPedido(forms.ModelForm):
    """Datos que prepara el vendedor para sacar y llevar el pedido."""

    OTRA_EMPRESA = "__otra__"

    tipo_guia = forms.ChoiceField(
        label="Tipo de guía",
        required=False,
        choices=EnvioPedido.TipoGuia.choices,
        widget=forms.RadioSelect(attrs={"class": "pedido-tipo-guia"}),
        help_text=(
            "Elija si la guía la emite la aplicación (propia) o una empresa de "
            "mensajería (de terceros)."
        ),
    )
    empresa_transporte = forms.ChoiceField(
        label="Empresa de mensajería",
        required=False,
        choices=(
            [("", "Sin transportadora externa / envío propio")]
            + [(empresa.nombre, empresa.nombre) for empresa in EMPRESAS_MENSAJERIA]
            + [(OTRA_EMPRESA, "Otra empresa de mensajería")]
        ),
        widget=forms.Select(attrs=desplegable(icono="truck")),
        help_text=(
            "Elija la empresa; con el número de guía el enlace de rastreo se arma solo."
        ),
    )
    otra_empresa = forms.CharField(
        label="Nombre de la empresa",
        max_length=120,
        required=False,
        widget=forms.TextInput(
            attrs=caja(icono="truck", placeholder="Ej.: Transportes del Pacífico")
        ),
    )
    url_seguimiento = forms.CharField(
        label="Enlace de seguimiento",
        max_length=500,
        required=False,
        widget=forms.URLInput(
            attrs=caja(
                icono="link",
                placeholder="Se completa solo con la empresa y el número de guía",
            )
        ),
        help_text=(
            "Opcional. Se arma automáticamente con el número de guía; si la empresa "
            "no está en la lista, pegue aquí su enlace de tracking."
        ),
    )

    class Meta:
        model = EnvioPedido
        fields = [
            "tipo_guia",
            "direccion_partida",
            "direccion_entrega",
            "ruta",
            "motivo_traslado",
            "fecha_ini_transporte",
            "fecha_fin_transporte",
            "conductor",
            "vehiculo",
            "empresa_transporte",
            "otra_empresa",
            "codigo_seguimiento",
            "url_seguimiento",
            "observaciones",
        ]
        labels = {
            "tipo_guia": "Tipo de guía",
            "direccion_partida": "Sale desde",
            "direccion_entrega": "Se entrega en",
            "ruta": "Ruta",
            "motivo_traslado": "Motivo del traslado",
            "conductor": "Quién transporta",
            "vehiculo": "Vehículo",
            "fecha_ini_transporte": "Inicio del transporte",
            "fecha_fin_transporte": "Fin del transporte",
            "empresa_transporte": "Empresa de mensajería",
            "otra_empresa": "Nombre de la empresa",
            "codigo_seguimiento": "Número de guía o tracking",
            "url_seguimiento": "Enlace de seguimiento",
            "observaciones": "Observaciones del envío",
        }
        widgets = {
            "direccion_partida": forms.TextInput(
                attrs=caja(icono="location", placeholder="Bodega o local de salida")
            ),
            "direccion_entrega": forms.TextInput(
                attrs=caja(icono="location", placeholder="Calle, ciudad, referencia")
            ),
            "ruta": forms.TextInput(
                attrs=caja(icono="map", placeholder="Quito → Ambato por la Panamericana")
            ),
            "motivo_traslado": forms.Select(attrs=desplegable(icono="truck")),
            "conductor": forms.Select(attrs=desplegable(icono="user")),
            "vehiculo": forms.Select(attrs=desplegable(icono="car")),
            "codigo_seguimiento": forms.TextInput(
                attrs=caja(icono="tag", placeholder="Número de guía de la transportadora")
            ),
            "observaciones": forms.Textarea(
                attrs={"rows": 2, "data-role": "textarea"}
            ),
        }

    def __init__(self, *args: Any, tienda: Any = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        from multitienda.tenencia import filtrar

        conductores = Conductor.objects.filter(activo=True)
        vehiculos = Vehiculo.objects.filter(activo=True)
        self.fields["conductor"].queryset = filtrar(conductores, "conductor", tienda)
        self.fields["vehiculo"].queryset = filtrar(vehiculos, "vehiculo", tienda)
        self.fields["conductor"].required = False
        self.fields["vehiculo"].required = False
        self.fields["conductor"].label_from_instance = lambda c: (
            f"{c.razon_social} · {c.identificacion}"
        )
        self.fields["vehiculo"].label_from_instance = lambda v: (
            f"{v.placa} {v.descripcion}".strip()
        )
        self.fields["conductor"].help_text = (
            "Se elige del catálogo de conductores y debe tener RUC de 13 dígitos; "
            "puede dejarlo para después."
        )
        self.fields["vehiculo"].help_text = (
            "La placa sale de aquí; puede dejarlo para después."
        )
        # Una empresa guardada antes del desplegable se conserva como opción.
        if not self.is_bound:
            self.initial.setdefault(
                "tipo_guia",
                getattr(self.instance, "tipo_guia", "")
                or EnvioPedido.TipoGuia.PROPIA.value,
            )
        actual = (self.instance.empresa_transporte or "").strip() if self.instance else ""
        opciones = list(self.fields["empresa_transporte"].choices)
        if actual and actual not in {valor for valor, _ in opciones}:
            opciones.insert(0, (actual, actual))
            self.fields["empresa_transporte"].choices = opciones
        for nombre in ("fecha_ini_transporte", "fecha_fin_transporte"):
            de_fecha(self.fields[nombre])

    def clean_url_seguimiento(self) -> str:
        enlace = (self.cleaned_data.get("url_seguimiento") or "").strip()
        if not enlace:
            return ""
        if not re.match(r"^https?://", enlace, re.IGNORECASE):
            enlace = "https://" + enlace
        try:
            URLValidator(schemes=["http", "https"])(enlace)
        except ValidationError:
            raise forms.ValidationError(
                "Escriba un enlace completo, por ejemplo https://www.servientrega.com.ec/Tracking/"
            )
        return enlace

    def clean(self) -> dict:
        datos = super().clean()
        conductor = datos.get("conductor")
        if conductor is not None:
            digitos = re.sub(r"\D+", "", conductor.identificacion or "")
            if len(digitos) != 13:
                self.add_error(
                    "conductor",
                    "El SRI pide un RUC de 13 dígitos para el transportista. "
                    "Corrija este conductor en el catálogo de conductores.",
                )
        inicio = datos.get("fecha_ini_transporte")
        fin = datos.get("fecha_fin_transporte")
        if inicio and fin and fin < inicio:
            self.add_error(
                "fecha_fin_transporte",
                "El fin del transporte no puede ser anterior al inicio.",
            )
        tipo = (datos.get("tipo_guia") or "").strip()
        if not tipo:
            externo = any(
                (datos.get(campo) or "").strip()
                for campo in (
                    "empresa_transporte",
                    "codigo_seguimiento",
                    "url_seguimiento",
                )
            )
            tipo = (
                EnvioPedido.TipoGuia.TERCEROS.value
                if externo
                else (
                    getattr(self.instance, "tipo_guia", "")
                    or EnvioPedido.TipoGuia.PROPIA.value
                )
            )
            datos["tipo_guia"] = tipo
        empresa = (datos.get("empresa_transporte") or "").strip()
        if empresa == self.OTRA_EMPRESA:
            nombre = (datos.get("otra_empresa") or "").strip()
            if not nombre:
                self.add_error(
                    "otra_empresa",
                    "Escriba el nombre de la empresa de mensajería.",
                )
            else:
                conocida = empresa_por_nombre(nombre)
                empresa = conocida.nombre if conocida else nombre[:120]
                datos["empresa_transporte"] = empresa
        codigo = (datos.get("codigo_seguimiento") or "").strip()
        enlace = (datos.get("url_seguimiento") or "").strip()

        # Si pegaron un enlace conocido, se reconocen la empresa y la guía.
        if enlace and (not empresa or not codigo):
            detectada, codigo_detectado = detectar_desde_url(enlace)
            if detectada:
                empresa = empresa or detectada
                codigo = codigo or codigo_detectado
                datos["empresa_transporte"] = empresa
                if codigo_detectado and not datos.get("codigo_seguimiento"):
                    datos["codigo_seguimiento"] = codigo_detectado

        if empresa and codigo:
            generado = construir_url(empresa, codigo)
            anterior = construir_url(
                getattr(self.instance, "empresa_transporte", ""),
                getattr(self.instance, "codigo_seguimiento", ""),
            )
            era_automatico = bool(
                enlace
                and anterior
                and enlace == anterior
            )
            if generado and (not enlace or era_automatico):
                datos["url_seguimiento"] = generado
        return datos


class FormularioEstadoEnvio(forms.Form):
    """El estado que se le anota al envío en este momento."""

    estado = forms.ChoiceField(
        label="Nuevo estado",
        choices=EnvioPedido.Estado.choices,
        widget=forms.Select(attrs=desplegable(icono="truck")),
    )
    estado_transportadora = forms.CharField(
        label="Estado en la transportadora",
        max_length=120,
        required=False,
        widget=forms.TextInput(
            attrs=caja(
                icono="truck",
                placeholder="Ej.: En tránsito, En reparto, Entregado…",
            )
        ),
        help_text="Opcional: lo que informa la empresa de mensajería.",
    )
    nota = forms.CharField(
        label="Nota del cambio",
        max_length=300,
        required=False,
        widget=forms.TextInput(
            attrs=caja(icono="pencil", placeholder="Ej.: salió de bodega, lo recibió el cliente…")
        ),
    )


class FormularioCategoria(forms.ModelForm):
    """Una categoría del catálogo, con su sitio en el árbol."""

    class Meta:
        model = Categoria
        fields = [
            "nombre",
            "padre",
            "descripcion",
            "icono",
            "imagen_icono",
            "orden",
            "activa",
            "slug",
        ]
        labels = {
            "nombre": "Nombre",
            "padre": "Categoría de arriba",
            "descripcion": "Descripción",
            "icono": "Icono",
            "imagen_icono": "Icono como imagen",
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
            "icono": forms.Select(attrs=desplegable(icono="star")),
            "imagen_icono": forms.ClearableFileInput(attrs={"accept": "image/*"}),
            "slug": forms.TextInput(
                attrs=caja(icono="link", placeholder="Si se deja vacío, se arma con el nombre")
            ),
        }

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        padres = Categoria.objects.all()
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
