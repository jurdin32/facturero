"""Las direcciones de la tienda pública.

La tienda principal vive en la raíz (``/``, ``/p/<slug>/``…). Cada tienda tiene
además su propia dirección en el dominio: ``/compuventas/``, ``/compuventas/p/…``.
Las dos puertas usan las mismas vistas y conservan el prefijo en todos los enlaces.
"""

from __future__ import annotations

from django.urls import path

from . import views

app_name = "tienda"

urlpatterns = [
    path("", views.portada, name="portada"),
    path("c/<slug:slug>/", views.categoria, name="categoria"),
    path("p/<slug:slug>/", views.producto, name="producto"),
    path("p/<slug:slug>/preguntar/", views.preguntar, name="preguntar"),
    path(
        "p/<slug:slug>/pregunta/<int:pk>/responder/",
        views.responder_pregunta,
        name="responder_pregunta",
    ),
    path("p/<slug:slug>/resenar/", views.resenar, name="resenar"),
    path("seguimiento/", views.seguimiento, name="seguimiento"),
    path("mensajes/", views.mensajes, name="mensajes"),
    path("mensajes/pendientes/", views.mensajes_pendientes, name="mensajes_pendientes"),
    path("mensajes/adjunto/<int:pk>/", views.adjunto_chat, name="adjunto_chat"),
    path("mensajes/<int:pk>/nuevos/", views.mensajes_nuevos, name="mensajes_nuevos"),
    path("mensajes/<int:pk>/", views.mensajes, name="mensaje"),
    path("buscar/", views.buscar, name="buscar"),
    path("explorar/", views.explorar, name="explorar"),
    path("ofertas/", views.ofertas, name="ofertas"),
    path("productos/", views.productos, name="productos"),
    path("carrito/", views.carrito, name="carrito"),
    path("carrito/agregar/", views.agregar, name="agregar"),
    path("carrito/actualizar/", views.actualizar_carrito, name="actualizar_carrito"),
    path("carrito/linea/", views.linea_carrito, name="linea_carrito"),
    path("confirmar/", views.confirmar, name="confirmar"),
    path("gracias/<uuid:referencia>/", views.gracias, name="gracias"),
    path("cuenta/", views.cuenta, name="cuenta"),
    path("cuenta/entrar/", views.entrar, name="entrar"),
    path("cuenta/registro/", views.registrar, name="registrar"),
    path("cuenta/clave/", views.cambiar_clave, name="cambiar_clave"),
    path("cuenta/salir/", views.salir, name="salir"),
]

# La misma vitrina bajo la dirección propia de cada tienda: /<slug>/...
urlpatterns += [
    path("<slug:tienda_slug>/", views.portada, name="portada_tienda"),
    path("<slug:tienda_slug>/c/<slug:slug>/", views.categoria, name="categoria_tienda"),
    path("<slug:tienda_slug>/p/<slug:slug>/", views.producto, name="producto_tienda"),
    path(
        "<slug:tienda_slug>/p/<slug:slug>/preguntar/",
        views.preguntar,
        name="preguntar_tienda",
    ),
    path(
        "<slug:tienda_slug>/p/<slug:slug>/pregunta/<int:pk>/responder/",
        views.responder_pregunta,
        name="responder_pregunta_tienda",
    ),
    path(
        "<slug:tienda_slug>/p/<slug:slug>/resenar/",
        views.resenar,
        name="resenar_tienda",
    ),
    path("<slug:tienda_slug>/seguimiento/", views.seguimiento, name="seguimiento_tienda"),
    path("<slug:tienda_slug>/mensajes/", views.mensajes, name="mensajes_tienda"),
    path("<slug:tienda_slug>/buscar/", views.buscar, name="buscar_tienda"),
    path("<slug:tienda_slug>/explorar/", views.explorar, name="explorar_tienda"),
    path("<slug:tienda_slug>/ofertas/", views.ofertas, name="ofertas_tienda"),
    path("<slug:tienda_slug>/productos/", views.productos, name="productos_tienda"),
    path("<slug:tienda_slug>/carrito/", views.carrito, name="carrito_tienda"),
    path("<slug:tienda_slug>/carrito/agregar/", views.agregar, name="agregar_tienda"),
    path(
        "<slug:tienda_slug>/carrito/actualizar/",
        views.actualizar_carrito,
        name="actualizar_carrito_tienda",
    ),
    path(
        "<slug:tienda_slug>/carrito/linea/",
        views.linea_carrito,
        name="linea_carrito_tienda",
    ),
    path("<slug:tienda_slug>/confirmar/", views.confirmar, name="confirmar_tienda"),
    path(
        "<slug:tienda_slug>/gracias/<uuid:referencia>/",
        views.gracias,
        name="gracias_tienda",
    ),
    path("<slug:tienda_slug>/cuenta/", views.cuenta, name="cuenta_tienda"),
    path("<slug:tienda_slug>/cuenta/entrar/", views.entrar, name="entrar_tienda"),
    path("<slug:tienda_slug>/cuenta/registro/", views.registrar, name="registrar_tienda"),
    path("<slug:tienda_slug>/cuenta/clave/", views.cambiar_clave, name="cambiar_clave_tienda"),
    path("<slug:tienda_slug>/cuenta/salir/", views.salir, name="salir_tienda"),
]
