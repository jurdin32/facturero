"""Pantallas de proveedores y facturas de compra."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Optional

from django.apps import apps
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST
from factec.django.compras import (
    FacturaCompra,
    Proveedor,
    anular_factura_compra,
    sincronizar_factura_compra,
)
from factec.sri.fechas import hoy_en_ecuador
from personalize_options.decoradores import (
    exigir_escritura,
    requiere_lectura,
    requiere_escritura,
)

from facturero.marco import marco
from multitienda.tenencia import (
    asignar,
    filtrar,
    filtrar_clientes,
    olvidar,
    tienda_de_trabajo,
    tiene_tienda,
)

from .forms import (
    FormularioFacturaCompra,
    FormularioProveedor,
    LineasCompraFormSet,
)

__all__ = [
    "facturas_compra",
    "factura_compra",
    "factura_compra_eliminar",
    "proveedores",
    "proveedor",
]


def _hoy() -> date:
    return hoy_en_ecuador()


def _inicio_mes(valor: date) -> date:
    return valor.replace(day=1)


def _fin_mes(valor: date) -> date:
    siguiente = (valor.replace(day=28) + timedelta(days=4)).replace(day=1)
    return siguiente - timedelta(days=1)


def _fechas(request: HttpRequest) -> tuple[date, date]:
    hoy = _hoy()
    desde = parse_date(request.GET.get("desde") or "") or _inicio_mes(hoy)
    hasta = parse_date(request.GET.get("hasta") or "") or _fin_mes(hoy)
    if desde > hasta:
        desde, hasta = hasta, desde
    return desde, hasta


def _contexto(request: HttpRequest, **extra: Any) -> dict[str, Any]:
    contexto = {**marco(request), "hoy": _hoy()}
    contexto.update(extra)
    return contexto


def _compra_contable(factura: FacturaCompra, tienda: Any = None) -> Any:
    if not apps.is_installed("conta_ec.django"):
        return None
    try:
        from conta_ec.django.models import Compra
    except Exception:  # noqa: BLE001
        return None
    consulta = Compra.objects.select_related("asiento", "cuenta").filter(
        proveedor_id=factura.proveedor_id,
        tipo_comprobante=factura.tipo_comprobante,
        numero=factura.numero,
    )
    return filtrar(consulta, "compra", tienda).first()


def _movimientos_de_inventario(factura: FacturaCompra) -> list[Any]:
    if not apps.is_installed("inventario"):
        return []
    try:
        from inventario.models import Movimiento
    except Exception:  # noqa: BLE001
        return []
    return list(
        Movimiento.objects.select_related("producto")
        .filter(referencia=f"COMPRA-{factura.pk}")
        .order_by("producto__descripcion", "pk")
    )


@login_required
@requiere_lectura("facturas_compra")
def facturas_compra(request: HttpRequest) -> HttpResponse:
    """Listado de facturas de compra registradas."""
    desde, hasta = _fechas(request)
    texto = (request.GET.get("q") or "").strip()
    estado = request.GET.get("estado") or ""

    tienda = tienda_de_trabajo(request)
    lista = (
        filtrar(
            FacturaCompra.objects.select_related("proveedor"),
            "factura_compra",
            tienda,
        )
        .filter(fecha__gte=desde, fecha__lte=hasta)
        .order_by("-fecha", "-pk")
    )
    if texto:
        lista = lista.filter(
            Q(proveedor__razon_social__icontains=texto)
            | Q(proveedor__identificacion__icontains=texto)
            | Q(numero__icontains=texto)
            | Q(concepto__icontains=texto)
        )
    if estado == "contabilizadas":
        lista = lista.filter(contabilizada=True)
    elif estado == "pendientes":
        lista = lista.filter(contabilizada=False)

    filas = list(lista)
    totales = lista.aggregate(subtotal=Sum("base_iva"), iva=Sum("valor_iva"), total=Sum("total"))
    contexto = _contexto(
        request,
        filas=filas,
        desde=desde,
        hasta=hasta,
        filtros={"q": texto, "estado": estado},
        total=Decimal(str(totales["total"] or 0)),
        base_iva=Decimal(str(totales["subtotal"] or 0)),
        valor_iva=Decimal(str(totales["iva"] or 0)),
        pendientes=sum(1 for fila in filas if not fila.contabilizada),
    )
    return render(request, "compras/facturas_compra.html", contexto)


@login_required
@requiere_lectura("facturas_compra")
def factura_compra(request: HttpRequest, pk: Optional[int] = None) -> HttpResponse:
    """Detalle, alta o edición de una factura de compra."""
    tienda = tienda_de_trabajo(request)
    factura = (
        get_object_or_404(
            filtrar(FacturaCompra.objects.all(), "factura_compra", tienda), pk=pk
        )
        if pk
        else FacturaCompra()
    )
    es_nueva = factura.pk is None

    if request.method == "POST":
        exigir_escritura(request, "facturas_compra")
        if factura.pk and factura.contabilizada:
            messages.error(
                request,
                "Esta compra ya está contabilizada: no se puede modificar. "
                "Anule primero el asiento contable si necesita corregirla.",
            )
            return redirect("compras:factura_compra", pk=factura.pk)

        formulario = FormularioFacturaCompra(request.POST, instance=factura, tienda=tienda)
        formset = LineasCompraFormSet(
            request.POST, instance=factura, prefix="detalles",
            form_kwargs={"tienda": tienda},
        )
        if formulario.is_valid() and formset.is_valid():
            try:
                with transaction.atomic():
                    factura = formulario.save()
                    asignar(factura, "factura_compra", tienda)
                    formset.instance = factura
                    formset.save()
                    resultado = sincronizar_factura_compra(
                        factura, usuario=request.user, contabilizar=True
                    )
            except ValidationError as error:
                for texto in error.messages:
                    messages.error(request, texto)
                # Si la transacción se deshizo y era nueva, se vuelve a dejar sin
                # identificar para no apuntar a una fila que ya no existe.
                if es_nueva:
                    formulario.instance.pk = None
                    formset.instance = formulario.instance
            else:
                movimientos = resultado.get("movimientos") or []
                contabilidad = resultado.get("contabilidad") or {}
                asiento = contabilidad.get("asiento")
                if asiento is not None:
                    messages.success(
                        request,
                        f"Factura de compra registrada. Asiento contable {asiento.numero} generado.",
                    )
                else:
                    messages.success(request, "Factura de compra registrada.")
                if movimientos:
                    messages.success(
                        request,
                        f"Se ingresaron {len(movimientos)} línea(s) al inventario.",
                    )
                if tiene_tienda(tienda) and apps.is_installed("conta_ec.django"):
                    from conta_ec.django.models import Asiento, Compra

                    compra_contable = contabilidad.get("compra")
                    if isinstance(compra_contable, Compra):
                        asignar(compra_contable, "compra", tienda)
                    if isinstance(asiento, Asiento):
                        asignar(asiento, "asiento", tienda)
                for aviso in contabilidad.get("avisos") or []:
                    messages.warning(request, aviso)
                return redirect("compras:factura_compra", pk=factura.pk)
        else:
            for errores in formulario.errors.values():
                for texto in errores:
                    messages.error(request, texto)
            for error in formset.non_form_errors():
                messages.error(request, error)
    else:
        formulario = FormularioFacturaCompra(instance=factura, tienda=tienda)
        formset = LineasCompraFormSet(
            instance=factura, prefix="detalles", form_kwargs={"tienda": tienda}
        )

    if not es_nueva and factura.contabilizada:
        for campo in formulario.fields.values():
            campo.disabled = True
        for fila in formset.forms:
            for campo in fila.fields.values():
                campo.disabled = True

    contable = _compra_contable(factura, tienda) if factura.pk else None
    movimientos = _movimientos_de_inventario(factura) if factura.pk else []
    contexto = _contexto(
        request,
        factura=factura,
        es_nueva=es_nueva,
        formulario=formulario,
        formset=formset,
        compra_contable=contable,
        movimientos_inventario=movimientos,
        proveedores_activos=filtrar_clientes(
            Proveedor.objects.filter(activo=True), tienda
        ).count(),
    )
    return render(request, "compras/factura_compra.html", contexto)


@login_required
@require_POST
@requiere_escritura("facturas_compra")
def factura_compra_eliminar(request: HttpRequest, pk: int) -> HttpResponse:
    """Anula una factura de compra de la que todavía no hay asiento contable."""
    tienda = tienda_de_trabajo(request)
    factura = get_object_or_404(
        filtrar(FacturaCompra.objects.all(), "factura_compra", tienda), pk=pk
    )
    if factura.contabilizada:
        messages.error(
            request,
            "La compra ya está contabilizada: anule primero el asiento contable.",
        )
        return redirect("compras:factura_compra", pk=factura.pk)
    numero = factura.numero_con_guiones
    compra_contable = _compra_contable(factura, tienda)
    factura_id = factura.pk
    anular_factura_compra(factura, usuario=request.user)
    olvidar("factura_compra", factura_id)
    if compra_contable is not None and apps.is_installed("conta_ec.django"):
        import conta_ec.django.models as contabilidad

        if not contabilidad.Compra.objects.filter(pk=compra_contable.pk).exists():
            olvidar("compra", compra_contable.pk)
    messages.success(request, f"Factura de compra {numero} anulada.")
    return redirect("compras:facturas_compra")


@login_required
@requiere_lectura("proveedores")
def proveedores(request: HttpRequest) -> HttpResponse:
    """Listado de proveedores."""
    texto = (request.GET.get("q") or "").strip()
    estado = request.GET.get("estado") or ""
    tienda = tienda_de_trabajo(request)
    lista = filtrar_clientes(
        Proveedor.objects.all(), tienda
    ).order_by("razon_social")
    if texto:
        lista = lista.filter(
            Q(razon_social__icontains=texto)
            | Q(identificacion__icontains=texto)
            | Q(contacto__icontains=texto)
            | Q(email__icontains=texto)
        )
    if estado == "activos":
        lista = lista.filter(activo=True)
    elif estado == "inactivos":
        lista = lista.filter(activo=False)
    filas = list(lista)
    for fila in filas:
        fila.cuantas_compras = fila.facturas_compra.count()
    contexto = _contexto(
        request,
        proveedores=filas,
        filtros={"q": texto, "estado": estado},
        cuantos=len(filas),
    )
    return render(request, "compras/proveedores.html", contexto)


@login_required
@requiere_lectura("proveedores")
def proveedor(request: HttpRequest, pk: Optional[int] = None) -> HttpResponse:
    """Alta y edición de un proveedor."""
    tienda = tienda_de_trabajo(request)
    objeto = (
        get_object_or_404(
            filtrar_clientes(Proveedor.objects.all(), tienda), pk=pk
        )
        if pk
        else Proveedor()
    )
    if request.method == "POST":
        exigir_escritura(request, "proveedores")
        formulario = FormularioProveedor(request.POST, instance=objeto)
        if formulario.is_valid():
            objeto = formulario.save()
            asignar(objeto, "cliente", tienda)
            messages.success(
                request, f"Proveedor «{objeto.razon_social}» guardado."
            )
            return redirect("compras:proveedores")
        for errores in formulario.errors.values():
            for texto in errores:
                messages.error(request, texto)
    else:
        formulario = FormularioProveedor(instance=objeto)
    contexto = _contexto(
        request,
        proveedor=objeto,
        formulario=formulario,
        es_nuevo=objeto.pk is None,
    )
    return render(request, "compras/proveedor.html", contexto)
