"""Formularios del registro de proveedores y de las facturas de compra."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django import forms
from django.core.exceptions import ValidationError
from django.forms import BaseInlineFormSet, inlineformset_factory
from django.urls import reverse_lazy
from factec.django.compras import (
    FacturaCompra,
    FacturaCompraDetalle,
    Proveedor,
)
from factec.django.documentos import (
    IVA_POR_OMISION,
    OPCIONES_FORMA_PAGO,
    OPCIONES_TARIFA_IVA,
    OPCIONES_TIPO_COMPROBANTE,
    OPCIONES_TIPO_IDENTIFICACION,
    Producto,
)
from factec.sri.fechas import hoy_en_ecuador

from facturero.controles import (
    CampoImporte,
    caja,
    de_fecha,
    desplegable,
    numero,
)

class _SelectProducto(forms.Select):
    """Desplegable de productos que lleva los datos del producto para el JS."""

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        opcion = super().create_option(name, value, label, selected, index, subindex, attrs)
        producto = getattr(value, "instance", None)
        if producto is not None and hasattr(producto, "descripcion"):
            opcion["attrs"].update(
                {
                    "data-descripcion": producto.descripcion,
                    "data-costo": str(producto.precio_costo) if producto.precio_costo is not None else "",
                    "data-iva": producto.codigo_porcentaje_iva or "",
                    "data-servicio": "1" if producto.es_servicio else "0",
                }
            )
        return opcion


__all__ = [
    "FormularioProveedor",
    "FormularioFacturaCompra",
    "LineaCompraForm",
    "LineasCompraFormSet",
]


class FormularioProveedor(forms.ModelForm):
    """Alta y edición de un proveedor."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["identificacion"].widget.attrs["data-consultar-ruc"] = str(
            reverse_lazy("catalogos:consultar_identificacion")
        )

    class Meta:
        model = Proveedor
        fields = [
            "identificacion", "tipo_identificacion", "razon_social", "direccion",
            "email", "telefono", "contacto", "activo", "notas",
        ]
        labels = {
            "razon_social": "Razón social",
            "tipo_identificacion": "Tipo de identificación",
            "identificacion": "RUC o cédula",
            "direccion": "Dirección",
            "email": "Correo",
            "telefono": "Teléfono",
            "contacto": "Persona de contacto",
            "activo": "Se ofrece al registrar compras",
            "notas": "Notas",
        }
        widgets = {
            "razon_social": forms.TextInput(
                attrs=caja(icono="shop", placeholder="Como consta en el RUC")
            ),
            "tipo_identificacion": forms.Select(
                choices=OPCIONES_TIPO_IDENTIFICACION,
                attrs=desplegable(icono="person-card"),
            ),
            "identificacion": forms.TextInput(
                attrs=caja(icono="person-card", clase="mono", inputmode="numeric", autofocus=True)
            ),
            "direccion": forms.TextInput(attrs=caja(icono="location")),
            "email": forms.EmailInput(attrs=caja(icono="email")),
            "telefono": forms.TextInput(attrs=caja(icono="phone")),
            "contacto": forms.TextInput(attrs=caja(icono="person")),
            "activo": forms.CheckboxInput(),
            "notas": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": "Condiciones, plazos, datos bancarios…",
                }
            ),
        }


class FormularioFacturaCompra(forms.ModelForm):
    """La cabecera de la factura emitida por el proveedor."""

    class Meta:
        model = FacturaCompra
        fields = [
            "proveedor", "tipo_comprobante", "numero", "autorizacion", "fecha",
            "concepto", "cod_sustento", "forma_pago", "propina",
        ]
        labels = {
            "proveedor": "Proveedor",
            "tipo_comprobante": "Tipo de comprobante",
            "numero": "Número",
            "autorizacion": "Autorización",
            "fecha": "Fecha de emisión",
            "concepto": "Concepto",
            "cod_sustento": "Código de sustento",
            "forma_pago": "Forma de pago",
            "propina": "Propina",
        }
        widgets = {
            "proveedor": forms.Select(attrs=desplegable(icono="shop")),
            "tipo_comprobante": forms.Select(
                choices=OPCIONES_TIPO_COMPROBANTE,
                attrs=desplegable(icono="receipt"),
            ),
            "numero": forms.TextInput(
                attrs=caja(
                    icono="tag", clase="mono", inputmode="numeric",
                    placeholder="001001000000123",
                )
            ),
            "autorizacion": forms.TextInput(
                attrs=caja(icono="key", placeholder="49 dígitos (opcional)")
            ),
            "fecha": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "concepto": forms.TextInput(
                attrs=caja(icono="pencil", placeholder="Qué se compró")
            ),
            "cod_sustento": forms.TextInput(
                attrs=caja(icono="tag", placeholder="01", maxlength=2)
            ),
            "forma_pago": forms.Select(
                choices=OPCIONES_FORMA_PAGO, attrs=desplegable(icono="credit-card")
            ),
            "propina": forms.TextInput(attrs=numero(icono="dollar")),
        }

    def __init__(self, *args: Any, tienda: Any = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        from multitienda.tenencia import filtrar_clientes
        from django.db.models import Q

        proveedores = filtrar_clientes(Proveedor.objects.all(), tienda).order_by("razon_social")
        if self.instance.pk and self.instance.proveedor_id:
            proveedores = filtrar_clientes(
                Proveedor.objects.filter(
                    Q(activo=True) | Q(pk=self.instance.proveedor_id)
                ),
                tienda,
            ).order_by("razon_social")
        else:
            proveedores = proveedores.filter(activo=True)
        campo_proveedor = self.fields["proveedor"]
        campo_proveedor.queryset = proveedores
        campo_proveedor.label_from_instance = (
            lambda p: f"{p.razon_social} · {p.identificacion}"
        )
        campo_proveedor.empty_label = "Elija el proveedor"
        self.fields["autorizacion"].required = False
        self.fields["concepto"].required = False
        self.fields["propina"].required = False
        self.fields["propina"] = CampoImporte(
            required=False, min_value=Decimal("0"), decimal_places=2,
            label="Propina", initial=Decimal("0.00"),
        )
        self.fields["propina"].widget.attrs.update(numero(icono="dollar"))
        de_fecha(self.fields["fecha"])
        self.fields["fecha"].input_formats = ["%Y-%m-%d", "%d/%m/%Y"]
        if not self.instance.pk:
            self.initial.setdefault("fecha", hoy_en_ecuador())
            self.initial.setdefault("cod_sustento", "01")
            self.initial.setdefault("forma_pago", "01")

    def clean_numero(self) -> str:
        numero = "".join(c for c in (self.cleaned_data.get("numero") or "") if c.isdigit())
        if len(numero) != 15:
            raise forms.ValidationError(
                "El número debe tener 15 dígitos, sin guiones (001001000000123)."
            )
        return numero

    def clean(self) -> dict:
        datos = super().clean()
        proveedor = datos.get("proveedor")
        tipo = datos.get("tipo_comprobante")
        numero = datos.get("numero")
        if proveedor and tipo and numero:
            repetida = FacturaCompra.objects.filter(
                proveedor=proveedor, tipo_comprobante=tipo, numero=numero
            ).exclude(pk=self.instance.pk)
            if repetida.exists():
                raise ValidationError(
                    "Ya hay una factura de compra de ese proveedor con ese tipo y número."
                )
        return datos


class LineaCompraForm(forms.ModelForm):
    """Una línea de la factura de compra."""

    producto = forms.ModelChoiceField(
        queryset=Producto.objects.none(),
        required=False,
        label="Producto / servicio",
        widget=_SelectProducto(attrs=desplegable(icono="cube")),
    )
    descripcion = forms.CharField(required=False, max_length=300, label="Descripción")
    cantidad = CampoImporte(
        min_value=Decimal("0.000001"), initial=Decimal("1"), label="Cantidad"
    )
    precio_unitario = CampoImporte(
        min_value=Decimal("0"), required=True, decimal_places=6,
        label="Costo unitario",
    )
    descuento = CampoImporte(
        required=False, min_value=Decimal("0"), decimal_places=2, label="Descuento"
    )
    codigo_porcentaje_iva = forms.ChoiceField(
        choices=OPCIONES_TARIFA_IVA, initial=IVA_POR_OMISION, label="IVA"
    )
    ingresa_inventario = forms.BooleanField(
        required=False, initial=True, label="Inventario"
    )

    class Meta:
        model = FacturaCompraDetalle
        fields = [
            "producto", "descripcion", "cantidad", "precio_unitario", "descuento",
            "codigo_porcentaje_iva", "ingresa_inventario",
        ]

    def __init__(self, *args: Any, tienda: Any = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        from multitienda.tenencia import filtrar_productos
        from django.db.models import Q

        productos = filtrar_productos(
            Producto.objects.filter(activo=True), tienda
        ).order_by("descripcion")
        if self.instance.pk and self.instance.producto_id:
            productos = filtrar_productos(
                Producto.objects.filter(
                    Q(activo=True) | Q(pk=self.instance.producto_id)
                ),
                tienda,
            ).order_by("descripcion")
        self.fields["producto"].queryset = productos
        self.fields["producto"].label_from_instance = (
            lambda p: f"{p.codigo_principal} · {p.descripcion}"
        )
        self.fields["producto"].empty_label = "Sin producto del catálogo"
        self.fields["descripcion"].widget = forms.TextInput(
            attrs=caja(icono="pencil", placeholder="Qué se compró")
        )
        self.fields["cantidad"].widget.attrs.update(numero(icono="cube"))
        self.fields["precio_unitario"].widget.attrs.update(numero(icono="dollar"))
        self.fields["descuento"].widget.attrs.update(numero(icono="percent"))
        self.fields["codigo_porcentaje_iva"].widget = forms.Select(
            attrs=desplegable(icono="percent")
        )
        self.fields["producto"].widget.attrs["columna"] = "col-producto"
        self.fields["descripcion"].widget.attrs["columna"] = "col-descripcion"
        self.fields["cantidad"].widget.attrs["columna"] = "col-cantidad"
        self.fields["precio_unitario"].widget.attrs["columna"] = "col-precio"
        self.fields["descuento"].widget.attrs["columna"] = "col-descuento"
        self.fields["codigo_porcentaje_iva"].widget.attrs["columna"] = "col-iva"
        self.fields["ingresa_inventario"].widget.attrs["columna"] = "col-inventario"

    def clean(self) -> dict:
        datos = super().clean()
        producto = datos.get("producto")
        descripcion = (datos.get("descripcion") or "").strip()
        if not descripcion and producto is not None:
            descripcion = producto.descripcion
            datos["descripcion"] = descripcion
        if not descripcion:
            self.add_error(
                "descripcion", "Escriba qué se compró o elija un producto del catálogo."
            )
        if datos.get("precio_unitario") is None:
            self.add_error("precio_unitario", "Escriba el costo unitario.")
        if producto is not None and producto.es_servicio:
            datos["ingresa_inventario"] = False
        return datos


class BaseLineasCompraFormSet(BaseInlineFormSet):
    """Comprueba que la factura tenga al menos una línea."""

    def clean(self) -> None:
        super().clean()
        if any(self.errors):
            return
        cuantas = 0
        for formulario in self.forms:
            if not formulario.cleaned_data:
                continue
            if formulario.cleaned_data.get("DELETE"):
                continue
            cuantas += 1
        if cuantas < 1:
            raise ValidationError("Agregue al menos una línea a la factura de compra.")


LineasCompraFormSet = inlineformset_factory(
    FacturaCompra,
    FacturaCompraDetalle,
    form=LineaCompraForm,
    formset=BaseLineasCompraFormSet,
    extra=0,
    can_delete=True,
)
