"""Formularios del catálogo: productos, servicios y clientes."""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

from django import forms
from django.urls import reverse_lazy
from factec.django.documentos import (
    OPCIONES_TARIFA_IVA,
    OPCIONES_TIPO_IDENTIFICACION,
    UNIDAD_POR_TIPO,
    Cliente,
    Conductor,
    Producto,
    TipoProducto,
    Vehiculo,
)

from facturero.controles import caja, de_fecha, desplegable, fecha, numero
from facturacion.forms import CampoImporte
from tienda.models import Categoria, ImagenProducto, ProductoTienda

__all__ = [
    "FormularioProducto",
    "FormularioCliente",
    "FormularioConductor",
    "FormularioVehiculo",
    "FormularioTienda",
    "FormularioImagen",
    "FormsetImagenes",
]


class FormularioProducto(forms.ModelForm):
    """Un bien o un servicio del catálogo.

    Si es un bien, se le puede decir con cuánto empieza: eso queda como el primer
    movimiento del inventario, para que el kardex tenga sentido desde el principio.
    """

    stock_inicial = CampoImporte(
        required=False, min_value=Decimal("0"), label="Con cuánto empieza",
        help_text="Solo al crearlo: queda como el primer movimiento del inventario.",
    )
    minimo = CampoImporte(
        required=False, min_value=Decimal("0"), label="Mínimo para reponer",
        help_text="Con 0 no se avisa de nada.",
    )
    ubicacion = forms.CharField(
        required=False, max_length=60, label="Ubicación",
        widget=forms.TextInput(
            attrs=caja(icono="location", placeholder="bodega, estante…")
        ),
    )

    class Meta:
        model = Producto
        fields = [
            "tipo", "codigo_principal", "descripcion", "unidad_medida",
            "precio_unitario", "porcentaje_ganancia", "codigo_porcentaje_iva",
            "codigo_auxiliar", "datos_adicionales", "activo",
        ]
        labels = {
            "tipo": "¿Qué es?",
            "codigo_principal": "Código",
            "descripcion": "Descripción",
            "unidad_medida": "Unidad",
            "precio_unitario": "Precio sin IVA",
            "porcentaje_ganancia": "Porcentaje de ganancia (%)",
            "codigo_porcentaje_iva": "IVA",
            "codigo_auxiliar": "Código auxiliar",
            "datos_adicionales": "Detalles adicionales",
            "activo": "Se puede facturar",
        }
        widgets = {
            "tipo": forms.Select(attrs=desplegable(icono="cube")),
            "codigo_principal": forms.TextInput(
                attrs=caja(icono="tag", placeholder="Se genera automático")
            ),
            "descripcion": forms.TextInput(
                attrs=caja(placeholder="Qué es, como sale en la factura")
            ),
            "unidad_medida": forms.TextInput(
                attrs=caja(placeholder="unidad, caja, kg, hora…")
            ),
            "codigo_porcentaje_iva": forms.Select(
                choices=OPCIONES_TARIFA_IVA, attrs=desplegable(icono="percent")
            ),
            "codigo_auxiliar": forms.TextInput(attrs=caja(icono="barcode")),
            "activo": forms.CheckboxInput(),
            "datos_adicionales": forms.TextInput(
                attrs=caja(placeholder="MARCA=ACME; GARANTIA=12 MESES")
            ),
        }

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.fields["codigo_principal"].required = False
        self.fields["precio_unitario"] = CampoImporte(
            required=True, min_value=Decimal("0"), decimal_places=6,
            label="Precio sin IVA",
            error_messages={"required": "Indique el precio sin IVA."},
        )
        self.fields["porcentaje_ganancia"] = CampoImporte(
            required=False, min_value=Decimal("0"), decimal_places=2,
            label="Porcentaje de ganancia (%)",
        )
        for nombre in (
            "precio_unitario", "porcentaje_ganancia", "stock_inicial", "minimo"
        ):
            self.fields[nombre].widget.attrs.update(numero())
        if self.instance.pk:
            # La entrada del precio es el precio del proveedor, no el de venta ya calculado.
            if self.instance.precio_costo is not None:
                self.initial["precio_unitario"] = self.instance.precio_costo
            # El stock no se cambia aquí: se mueve con entradas, salidas y ajustes.
            self.fields.pop("stock_inicial")
            existencia = getattr(self.instance, "existencia", None)
            self.fields["minimo"].initial = existencia.minimo if existencia else None
            self.fields["ubicacion"].initial = existencia.ubicacion if existencia else ""

    def clean(self) -> dict:
        datos = super().clean()
        if self.instance.pk and not datos.get("codigo_principal"):
            datos["codigo_principal"] = self.instance.codigo_principal
        if datos.get("descripcion"):
            datos["descripcion"] = datos["descripcion"].upper()
        if not datos.get("unidad_medida"):
            tipo = datos.get("tipo") or TipoProducto.PRODUCTO.value
            datos["unidad_medida"] = UNIDAD_POR_TIPO.get(tipo, "UNIDAD")

        precio = datos.get("precio_unitario")
        porcentaje = datos.get("porcentaje_ganancia")
        if precio in (None, "") and not self.errors.get("precio_unitario"):
            self.add_error("precio_unitario", "Indique el precio sin IVA.")
        elif precio not in (None, ""):
            self.instance.precio_costo = precio
            datos["precio_costo"] = precio
            if porcentaje is not None:
                datos["precio_unitario"] = Producto.calcular_precio_con_ganancia(
                    precio, porcentaje
                )
            else:
                datos["precio_unitario"] = precio
        return datos

    def save(self, commit: bool = True) -> Producto:
        producto = super().save(commit=False)
        costo = self.cleaned_data.get("precio_costo")
        if costo not in (None, ""):
            producto.precio_costo = costo
        if commit:
            producto.save()
            self.save_m2m()
        return producto

    @property
    def es_bien(self) -> bool:
        return (self.instance.tipo or TipoProducto.PRODUCTO.value) == TipoProducto.PRODUCTO.value


class FormularioTienda(forms.ModelForm):
    """La parte de tienda del producto: cómo se ve y a cuánto se vende en la web.

    Es la extensión del mismo producto: no crea otro. Los campos de la izquierda
    (código, descripción fiscal, IVA) siguen siendo los del catálogo.
    """

    class Meta:
        model = ProductoTienda
        fields = [
            "publicado", "destacado", "categoria", "resumen",
            "descripcion_larga", "precio_web", "precio_oferta", "oferta_desde",
            "oferta_hasta", "peso",
        ]
        labels = {
            "publicado": "Publicado",
            "destacado": "Destacado",
            "categoria": "Categoría",
            "resumen": "Resumen",
            "descripcion_larga": "Descripción larga",
            "precio_web": "Precio en la web",
            "precio_oferta": "Precio de oferta",
            "oferta_desde": "Oferta desde",
            "oferta_hasta": "Oferta hasta",
            "peso": "Peso (kg)",
        }
        widgets = {
            "categoria": forms.Select(attrs=desplegable(icono="books")),
            "resumen": forms.Textarea(
                attrs={
                    "rows": 4,
                    "data-editor-markdown": "si",
                    "placeholder": "Resumen para el listado y el buscador…",
                }
            ),
            "descripcion_larga": forms.Textarea(
                attrs={
                    "rows": 16,
                    "data-editor-markdown": "si",
                    "placeholder": "Materiales, medidas, qué incluye… Se puede escribir Markdown: títulos, listas y tablas.",
                }
            ),
            "oferta_desde": forms.DateInput(format="%Y-%m-%d", attrs=fecha()),
            "oferta_hasta": forms.DateInput(format="%Y-%m-%d", attrs=fecha()),
        }

    def __init__(self, *args: Any, tienda: Any = None, **kwargs: Any) -> None:
        from multitienda.tenencia import TIENDA_NINGUNA, tiene_tienda

        super().__init__(*args, **kwargs)
        self.tienda = tienda
        if tiene_tienda(tienda) and not self.instance.tienda_id:
            self.instance.tienda = tienda
        for nombre, etiqueta, decimales in (
            ("precio_web", "Precio en la web", 6),
            ("precio_oferta", "Precio de oferta", 6),
            ("peso", "Peso (kg)", 3),
        ):
            self.fields[nombre] = CampoImporte(
                required=False, min_value=Decimal("0"), decimal_places=decimales,
                label=etiqueta,
            )
            self.fields[nombre].widget.attrs.update(numero())
        for nombre in ("oferta_desde", "oferta_hasta"):
            de_fecha(self.fields[nombre])
            self.fields[nombre].input_formats = ["%Y-%m-%d", "%d/%m/%Y"]
        categorias = self.fields["categoria"]
        categorias.queryset = Categoria.objects.all()
        categorias.label_from_instance = lambda categoria: categoria.ruta

    def save(self, commit: bool = True) -> ProductoTienda:
        tienda = super().save(commit=False)
        tienda.titulo = ""
        if commit:
            tienda.save()
            self.save_m2m()
        return tienda

    @property
    def tiene_datos(self) -> bool:
        """¿Hay algo que guardar en la tienda?

        Un producto se extiende cuando se publica o se escribe algo de la web; si el
        formulario llega vacío, se queda fuera del catálogo web. Si la extensión ya
        existe, se guarda siempre: así se puede despublicar y vaciar.
        """
        if not self.is_bound:
            return False
        if self.instance.pk is not None:
            return True
        datos = self.cleaned_data
        return any(
            (
                datos.get("publicado"),
                datos.get("destacado"),
                datos.get("categoria"),
                (datos.get("resumen") or "").strip(),
                (datos.get("descripcion_larga") or "").strip(),
                datos.get("precio_web") is not None,
                datos.get("precio_oferta") is not None,
                datos.get("oferta_desde"),
                datos.get("oferta_hasta"),
                datos.get("peso") is not None,
            )
        )


class FormularioImagen(forms.ModelForm):
    """Una foto del producto en la tienda."""

    class Meta:
        model = ImagenProducto
        fields = ["imagen", "alt", "orden"]
        labels = {"imagen": "Foto", "alt": "Texto alternativo", "orden": "Orden"}

    def clean_imagen(self) -> Any:
        """Marca si lo que se subió es un video, para pintarlo como tal.

        Se mira la extensión y no el tipo que declara el navegador, que no siempre
        viene. Solo se toca cuando hay archivo: al corregir una fila sin volver a
        subirla, lo que ya estaba guardado se queda como estaba.
        """
        archivo = self.cleaned_data.get("imagen")
        if archivo and getattr(archivo, "name", ""):
            from tienda.models import es_video

            self.instance.es_video = es_video(archivo.name)
        return archivo
        widgets = {
            # Sin el «Actualmente: …» de Django: la foto ya se ve en la miniatura.
            "imagen": forms.FileInput(
                attrs={"accept": ".png,.jpg,.jpeg,.webp,.avif,.mp4,.webm,.m4v,.mov"}
            ),
            "alt": forms.TextInput(attrs=caja(placeholder="Qué se ve en la foto")),
            "orden": forms.NumberInput(attrs=numero()),
        }


#: Las fotos se editan junto al producto: se añaden, se reordenan y se borran.
FormsetImagenes = forms.inlineformset_factory(
    ProductoTienda, ImagenProducto, form=FormularioImagen, extra=1, can_delete=True
)


class FormularioCliente(forms.ModelForm):
    """Quién compra: los datos que van en la factura."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # Solo al darlo de alta: al corregir un cliente ya guardado no hay que
        # salir al SRI ni pisar lo que está escrito.
        if not self.instance.pk:
            self.fields["identificacion"].widget.attrs["data-consultar-ruc"] = str(
                reverse_lazy("catalogos:consultar_identificacion")
            )

    class Meta:
        model = Cliente
        fields = [
            "identificacion", "tipo_identificacion", "razon_social", "direccion",
            "email", "telefono",
        ]
        labels = {
            "razon_social": "Razón social",
            "tipo_identificacion": "Tipo",
            "identificacion": "RUC o cédula",
            "direccion": "Dirección",
            "email": "Correo",
            "telefono": "Teléfono",
        }
        widgets = {
            "razon_social": forms.TextInput(
                attrs=caja(icono="shop", placeholder="Como sale en la factura")
            ),
            "tipo_identificacion": forms.Select(
                choices=OPCIONES_TIPO_IDENTIFICACION, attrs=desplegable(icono="person-card")
            ),
            "identificacion": forms.TextInput(
                attrs=caja(icono="person-card", clase="mono", inputmode="numeric", autofocus=True)
            ),
            "direccion": forms.TextInput(attrs=caja(icono="location")),
            "email": forms.EmailInput(attrs=caja(icono="email")),
            "telefono": forms.TextInput(attrs=caja(icono="phone")),
        }


class FormularioConductor(forms.ModelForm):
    """Quién transporta: los datos que el SRI pide como transportista.

    Es la otra mitad de la guía de remisión, junto con el vehículo: se da de alta
    una vez y después se elige en cada guía.
    """

    class Meta:
        model = Conductor
        fields = ["identificacion", "tipo_identificacion", "razon_social", "telefono", "activo"]
        labels = {
            "razon_social": "Nombre o razón social",
            "tipo_identificacion": "Tipo",
            "identificacion": "RUC del transportista",
            "telefono": "Teléfono",
            "activo": "Se ofrece al hacer la guía",
        }
        widgets = {
            "razon_social": forms.TextInput(
                attrs=caja(icono="shop", placeholder="Como consta en el RUC")
            ),
            "tipo_identificacion": forms.Select(
                choices=OPCIONES_TIPO_IDENTIFICACION, attrs=desplegable(icono="person-card")
            ),
            "identificacion": forms.TextInput(
                attrs=caja(icono="person-card", clase="mono", autofocus=True)
            ),
            "telefono": forms.TextInput(attrs=caja(icono="phone")),
            "activo": forms.CheckboxInput(),
        }

    def clean_identificacion(self) -> str:
        identificacion = re.sub(r"\D+", "", self.cleaned_data.get("identificacion") or "")
        if len(identificacion) != 13:
            raise forms.ValidationError(
                "El SRI pide el RUC de 13 dígitos del transportista. Si transporta "
                "usted mismo, escriba su RUC completo."
            )
        return identificacion

    def clean(self) -> dict[str, Any]:
        datos = super().clean()
        if datos.get("identificacion"):
            datos["tipo_identificacion"] = "04"
        return datos


class FormularioVehiculo(forms.ModelForm):
    """El vehículo: de aquí sale la placa que pide la guía de remisión."""

    class Meta:
        model = Vehiculo
        fields = ["placa", "descripcion", "activo"]
        labels = {
            "placa": "Placa",
            "descripcion": "Descripción",
            "activo": "Se ofrece al hacer la guía",
        }
        widgets = {
            "placa": forms.TextInput(
                attrs=caja(icono="truck", clase="mono", placeholder="PBX-1234", autofocus=True)
            ),
            "descripcion": forms.TextInput(
                attrs=caja(placeholder="Marca, modelo o como lo llamen en el taller")
            ),
            "activo": forms.CheckboxInput(),
        }
