"""Las direcciones WebSocket de la tienda."""

from django.urls import re_path

from . import consumers

websocket_urlpatterns = [
    re_path(r"^ws/chat/(?P<pk>\d+)/$", consumers.ChatConsumer.as_asgi()),
    re_path(r"^ws/notificaciones/$", consumers.NotificacionConsumer.as_asgi()),
]
