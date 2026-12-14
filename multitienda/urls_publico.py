"""Direcciones públicas del registro de tiendas.

El enlace lo genera el superadministrador con el RUC del vendedor y se comparte
sin sesión: quien lo abre registra su tienda y crea su primer usuario administrador.
"""

from __future__ import annotations

from django.urls import path

from . import views

app_name = "registro_tienda"

urlpatterns = [
    path("<uuid:token>/", views.registro_tienda, name="tienda"),
]
