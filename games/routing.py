from django.urls import re_path

from . import consumers

# O PIN e sempre 6 digitos, entao a propria rota ja recusa lixo antes de chegar
# no consumer.
websocket_urlpatterns = [
    re_path(r'^ws/partida/(?P<pin>\d{6})/$', consumers.GameConsumer.as_asgi()),
]
