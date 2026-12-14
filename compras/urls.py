"""Direcciones del módulo de compras y proveedores."""

from __future__ import annotations

from django.urls import path

from . import views

app_name = "compras"

urlpatterns = [
    path("", views.facturas_compra, name="facturas_compra"),
    path("nueva/", views.factura_compra, name="factura_compra_nueva"),
    path("<int:pk>/", views.factura_compra, name="factura_compra"),
    path("<int:pk>/eliminar/", views.factura_compra_eliminar, name="factura_compra_eliminar"),
    path("proveedores/", views.proveedores, name="proveedores"),
    path("proveedores/nuevo/", views.proveedor, name="proveedor_nuevo"),
    path("proveedores/<int:pk>/", views.proveedor, name="proveedor"),
]
