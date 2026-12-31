"""Direcciones cortas de multitienda: control de la plataforma y cada tienda.

La plataforma vive en ``/panel_usuario/control/`` y cada tienda en
``/panel_usuario/<su-dirección>/``: sin «multitienda» ni «mi-tienda» en medio.
"""

from __future__ import annotations

from django.urls import path

from . import views

app_name = "multitienda"

urlpatterns = [
    # Control de la plataforma (dueño / superusuario).
    path("control/", views.control, name="control"),
    path("control/porcentaje/", views.guardar_porcentaje_global, name="porcentaje_global"),
    path("control/correos/", views.correos, name="correos"),
    path("control/movimientos/", views.movimientos, name="movimientos"),
    path("control/movimientos/nuevo/", views.movimiento_nuevo, name="movimiento_nuevo"),
    path("control/tiendas/", views.tiendas, name="tiendas"),
    path("control/tiendas/nueva/", views.tienda_form, name="tienda_nueva"),
    path(
        "control/tiendas/bienvenida/",
        views.tienda_bienvenida,
        name="tienda_bienvenida",
    ),
    path("control/tiendas/<int:pk>/", views.tienda_detalle, name="tienda_detalle"),
    path("control/tiendas/<int:pk>/editar/", views.tienda_form, name="tienda_editar"),
    path(
        "control/tiendas/<int:pk>/correos/",
        views.tienda_correos,
        name="tienda_correos",
    ),
    path(
        "control/tiendas/<int:pk>/eliminar/",
        views.tienda_eliminar,
        name="tienda_eliminar",
    ),
    path("control/invitaciones/nueva/", views.invitacion_nueva, name="invitacion_nueva"),
    path(
        "control/invitaciones/<int:pk>/revocar/",
        views.invitacion_revocar,
        name="invitacion_revocar",
    ),
    # Administración de la propia tienda, con su dirección en el dominio.
    path("<slug:slug>/", views.mi_tienda, name="mi_tienda"),
    path("<slug:slug>/roles/", views.roles_tienda, name="roles_tienda"),
    path("<slug:slug>/roles/nuevo/", views.rol_tienda_form, name="rol_tienda_nuevo"),
    path("<slug:slug>/roles/<int:pk>/", views.rol_tienda_form, name="rol_tienda_editar"),
    path("<slug:slug>/usuarios/", views.usuarios_tienda, name="usuarios_tienda"),
    path(
        "<slug:slug>/usuarios/nuevo/",
        views.usuario_tienda_form,
        name="usuario_tienda_nuevo",
    ),
    path(
        "<slug:slug>/usuarios/<int:pk>/",
        views.usuario_tienda_form,
        name="usuario_tienda_editar",
    ),
    path("<slug:slug>/movimientos/", views.movimientos_tienda, name="movimientos_tienda"),
    path("<slug:slug>/configuracion/", views.mi_tienda_config, name="mi_tienda_config"),
    path("<slug:slug>/correos/", views.correos_tienda, name="correos_tienda"),
    # Las direcciones viejas, para que un marcador no se pierda.
    path("multitienda/mi-tienda/", views.legado_mi_tienda, name="legado_mi_tienda"),
    path(
        "multitienda/mi-tienda/<path:resto>",
        views.legado_mi_tienda,
        name="legado_mi_tienda_resto",
    ),
    path("multitienda/", views.legado_control, {"resto": ""}, name="legado_control"),
    path("multitienda/<path:resto>", views.legado_control, name="legado_control_resto"),
]
