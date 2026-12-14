"""El admin de Django para tiendas y movimientos monetarios."""

from __future__ import annotations

from django.contrib import admin

from .models import MiembroTienda, MovimientoMonetario, Tienda


@admin.register(Tienda)
class TiendaAdmin(admin.ModelAdmin):
    list_display = ["nombre", "slug", "administrador", "porcentaje_ganancia", "activa"]
    search_fields = ["nombre", "slug", "administrador__username"]
    prepopulated_fields = {"slug": ["nombre"]}


@admin.register(MiembroTienda)
class MiembroTiendaAdmin(admin.ModelAdmin):
    list_display = ["tienda", "usuario", "rol", "activo"]
    list_filter = ["tienda", "rol", "activo"]
    search_fields = ["usuario__username", "tienda__nombre"]


@admin.register(MovimientoMonetario)
class MovimientoMonetarioAdmin(admin.ModelAdmin):
    list_display = [
        "fecha",
        "tienda",
        "tipo",
        "monto",
        "porcentaje_ganancia",
        "ganancia",
        "numero_referencia",
    ]
    list_filter = ["tienda", "tipo", "estado"]
    search_fields = ["descripcion", "numero_referencia", "tienda__nombre"]
    date_hierarchy = "fecha"
