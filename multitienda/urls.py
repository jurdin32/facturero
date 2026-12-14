"""Direcciones de multitienda, control monetario y administración de cada tienda."""

from __future__ import annotations

from django.urls import path

from . import views

app_name = "multitienda"

urlpatterns = [
    # Control de la plataforma (dueño / superusuario).
    path("", views.control, name="control"),
    path("porcentaje/", views.guardar_porcentaje_global, name="porcentaje_global"),
    path("movimientos/", views.movimientos, name="movimientos"),
    path("movimientos/nuevo/", views.movimiento_nuevo, name="movimiento_nuevo"),
    path("tiendas/", views.tiendas, name="tiendas"),
    path("tiendas/nueva/", views.tienda_form, name="tienda_nueva"),
    path("tiendas/<int:pk>/", views.tienda_detalle, name="tienda_detalle"),
    path("tiendas/<int:pk>/editar/", views.tienda_form, name="tienda_editar"),
    path("invitaciones/nueva/", views.invitacion_nueva, name="invitacion_nueva"),
    path(
        "invitaciones/<int:pk>/revocar/",
        views.invitacion_revocar,
        name="invitacion_revocar",
    ),
]

urlpatterns += [
    # Administración de la propia tienda (su usuario administrador).
    path("mi-tienda/", views.mi_tienda, name="mi_tienda"),
    path("mi-tienda/usuarios/", views.usuarios_tienda, name="usuarios_tienda"),
    path("mi-tienda/usuarios/nuevo/", views.usuario_tienda_form, name="usuario_tienda_nuevo"),
    path(
        "mi-tienda/usuarios/<int:pk>/",
        views.usuario_tienda_form,
        name="usuario_tienda_editar",
    ),
    path("mi-tienda/movimientos/", views.movimientos_tienda, name="movimientos_tienda"),
    path(
        "mi-tienda/configuracion/",
        views.mi_tienda_config,
        name="mi_tienda_config",
    ),
]
