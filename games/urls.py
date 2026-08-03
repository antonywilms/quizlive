from django.urls import path

from . import views

app_name = 'games'

urlpatterns = [
    # Criar partida e POST de proposito: muda o estado do sistema.
    path('nova/<int:quiz_pk>/', views.AbrirPartidaView.as_view(), name='abrir'),
    path('<str:pin>/encerrar/', views.EncerrarPartidaView.as_view(), name='encerrar'),
    path('<str:pin>/', views.SalaHostView.as_view(), name='sala_host'),
]
